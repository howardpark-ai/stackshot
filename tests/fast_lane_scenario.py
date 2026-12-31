#!/usr/bin/env python3
"""Scenario test for the fast lane of CI (tools/fastlane.py and its wiring in .github/workflows/tests.yml): a change of small copy, colors or docs skips the six measure shards.
Fixture data only: a throwaway git repository in a scratch folder (global git config off), a suite map written to a file, and the module's own functions plus its command line as a subprocess.

Covers:
  * the qualifier (`decide`): the copy catalog alone, the theme stylesheet alone and a docs page alone are fast, and so are the three together; exactly 40 added plus deleted lines is fast, 41 is not (additions and deletions both count);
    one file off the list makes it not fast (a .py, a file under tests/, .github/ or tools/, pyproject.toml, uv.lock, a .sh, a .html, a .md outside docs/, a docs file that is not .md, a path with a space); a rename, a delete,
    a binary file, a mode change and a symlink are not fast; an empty diff is not; the merge base is what counts (what the base branch did since the fork is not counted);
  * the docs rule, on a real part and its generated page: fast, and the suites to run are exactly those that opened either file (the map's `files`), those whose own file names one, and those the map has not measured;
    not fast when one of them drives a browser, is not a suite of the commit or has no recorded time, when their recorded seconds pass 300, when too many suites are unmeasured, or when no suite is known to read a page;
    a new page runs the suites that listed its folder; a missing, unreadable or file-less map makes a docs page not fast and leaves the catalog and the stylesheet fast;
  * fail closed: a missing base or head, an option-looking revision, no argument, a repository that is not one, garbage in place of git's output, and an environment with nothing in it all give fast=false and exit 0;
  * the diff per event (`revs`): a pull request is its head against the base branch, a merge-queue entry and a push to queue/** are against the tip of main, a push to main, a manual run and anything else have none;
  * the judge of the `suites` check, over every combination of fast (true, false, empty, garbage) with the results of fast-check and of the plan and the shards: it passes only for a kept lane or for the full path with fast-check skipped;
  * the css brace check (balanced, a missing close, an extra close, a brace in a comment or a string, an unclosed comment or string, the real stylesheet);
  * the wiring in tests.yml: `changes` runs whatever `route` did and has the outputs the others read; `fast-check` needs it and runs only when `fast` is exactly `true`; `shards` is skipped when fast (and so the `measure` jobs, which need the
    plan); `suites` needs `changes` and `fast-check`, judges the lane in a step of its own with the four results, and every step that runs suites or reads the shards' reports is off when fast; the verdict step passes a fast change;
    the suites fast-check names exist.

    tests/run-suite fast_lane   (or python3, stdlib and PyYAML)   → exit 0 / 1"""
import importlib.util, json, os, re, shutil, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="fastlane-")
TOOL = os.path.join(STACK, "tools", "fastlane.py")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)

spec = importlib.util.spec_from_file_location("fastlane_tool", TOOL)
fl = importlib.util.module_from_spec(spec); spec.loader.exec_module(fl)

ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LANG": "C.UTF-8",
       "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
os.environ.update({k: v for k, v in ENV.items() if k.startswith("GIT_")})

def git(repo, *args):
    r = subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()

CAT, CSS = fl.CATALOG, fl.THEME
repo = os.path.join(tmp, "repo"); os.makedirs(repo)
def write(rel, text):
    p = os.path.join(repo, rel); os.makedirs(os.path.dirname(p) or repo, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(text)
def lines(n, tag="line"): return "".join(f"{tag} {i}\n" for i in range(1, n + 1))

git(repo, "init", "-q", "-b", "main")
for rel in (CAT, CSS, "docs/free.md", "docs/read.md", "docs/named.md", "docs/sub/deep.md", "docs/notes.txt", "README.md", "stackshot/web/app.py", "tools/y.py", "tests/x_scenario.py",
            ".github/workflows/w.yml", "pyproject.toml", "uv.lock", "page.html"):
    write(rel, lines(100))
write("run.sh", "x\n"); os.chmod(os.path.join(repo, "run.sh"), 0o755)
write("tests/other.py", 'open("docs/named.md")\n')
write("tests/y_scenario.py", "pass\n")
with open(os.path.join(repo, "logo.bin"), "wb") as f: f.write(b"\0\1\2" * 300)
git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "base")
BASE = git(repo, "rev-parse", "HEAD")
MAP = os.path.join(tmp, "map.json")
def write_map(m, path=MAP):
    with open(path, "w") as f: f.write(m if isinstance(m, str) else json.dumps(m))
def entry(files=(), dirs=(), seconds=1.0): return {"ok": True, "plain_seconds": seconds, "files": list(files), "dirs": list(dirs)}
GOOD = {"format": 1, "commit": BASE, "strace": True, "suites": {"x": entry(["docs/free.md", "docs/read.md", "docs/sub/deep.md", "stackshot/web/app.py"], ["", "docs"], 10.0), "y": entry(dirs=["tests"])}}
write_map(GOOD)

def reset(): git(repo, "checkout", "-q", "-f", BASE); git(repo, "clean", "-q", "-fdx")
def grow(rel, n):
    with open(os.path.join(repo, rel), "a") as f: f.write(lines(n, "new"))
def head():
    git(repo, "add", "-A"); git(repo, "commit", "-q", "--allow-empty", "-m", "c"); return git(repo, "rev-parse", "HEAD")
def decide(base=None, mapfile=MAP):
    h = head(); cwd = os.getcwd(); os.chdir(repo)
    try: return fl.decide(base or BASE, h, mapfile)
    finally: os.chdir(cwd)
def expect(label, want, **kw):
    try: fast, why, outs = decide(**kw)
    except Exception as e: fast, why, outs = None, f"raised {type(e).__name__}: {e}", {}
    check(f"qualifier: {label} -> fast={str(want).lower()} ({why[:80]})", fast is want, (fast, why))
    reset(); return outs

# ---- the allow list and the size
outs = (grow(CAT, 3), expect("the copy catalog alone", True))[1]
check("qualifier: the catalog run names its suites and the catalog flag", outs.get("catalog") is True and outs.get("css") is False and outs["suites"] == "i18n_catalog locale locale_pages", outs)
outs = (grow(CSS, 3), expect("the theme stylesheet alone", True))[1]
check("qualifier: the stylesheet run names its suites and the css flag", outs.get("css") is True and outs.get("catalog") is False and outs["suites"] == "theme_css color_trial ui_guards", outs)
outs = (grow("docs/free.md", 3), expect("a docs page", True))[1]
check("qualifier: the docs run names the suite that reads the page", outs["suites"] == "x" and outs.get("catalog") is False and outs.get("css") is False, outs)
grow(CAT, 1); grow(CSS, 1); grow("docs/sub/deep.md", 1); outs = expect("the catalog, the stylesheet and a docs page together", True)
check("qualifier: the three kinds name each suite once", outs["suites"].split() == ["i18n_catalog", "locale", "locale_pages", "theme_css", "color_trial", "ui_guards", "x"], outs)
grow("docs/free.md", 40); expect("exactly 40 lines", True)
grow("docs/free.md", 41); expect("41 lines", False)
grow(CAT, 20); grow(CSS, 20); expect("40 lines over two files", True)
grow(CAT, 20); grow(CSS, 21); expect("41 lines over two files", False)
grow("docs/free.md", 20); subprocess.run(["sed", "-i", "1,21d", os.path.join(repo, "docs/free.md")], check=True); expect("added plus deleted counts (20 + 21 = 41)", False)
grow("docs/free.md", 20); subprocess.run(["sed", "-i", "1,20d", os.path.join(repo, "docs/free.md")], check=True); expect("added plus deleted counts (20 + 20 = 40)", True)
for rel, label in (("stackshot/web/app.py", "a .py file"), ("tools/y.py", "a .py file under tools/"), ("tests/x_scenario.py", "a file under tests/"), (".github/workflows/w.yml", "a file under .github/"),
                   ("pyproject.toml", "pyproject.toml"), ("uv.lock", "uv.lock"), ("page.html", "a .html file"), ("README.md", "a .md file outside docs/"), ("docs/notes.txt", "a non-.md file under docs/")):
    grow(rel, 1); expect(label, False)
grow(CAT, 1); grow("tools/y.py", 1); expect("one allowed file and one that is not", False)
write("run.sh", "x\ny\n"); expect("a .sh file", False)
write("docs/new name.md", "x\n"); expect("a path with a space", False)
write("docs/a$b.md", "x\n"); expect("a path with a shell character", False)
write("stackshot/web/i18n_catalog.json.bak", "x\n"); expect("a name that only starts like the catalog", False)
git(repo, "mv", CAT, "stackshot/web/moved.json"); expect("a rename", False)
git(repo, "rm", "-q", CSS); expect("a delete", False)
with open(os.path.join(repo, "docs/sub/blob.md"), "wb") as f: f.write(b"\0\1\2" * 300)
expect("a binary file named .md", False)
os.chmod(os.path.join(repo, "docs/free.md"), 0o755); expect("a mode change", False)
os.remove(os.path.join(repo, "docs/free.md")); os.symlink("read.md", os.path.join(repo, "docs/free.md")); expect("a symlink in place of a page", False)
expect("an empty diff", False)

# ---- the merge base is the start of the diff
git(repo, "checkout", "-q", "-b", "other", BASE); grow("tools/y.py", 5); git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "main moved")
OTHER = git(repo, "rev-parse", "HEAD"); git(repo, "checkout", "-q", "-f", BASE); git(repo, "branch", "-q", "-D", "other") if False else None
git(repo, "checkout", "-q", "-b", "work", BASE); grow(CAT, 2); h = head()
cwd = os.getcwd(); os.chdir(repo)
try: fast, why, outs = fl.decide(OTHER, h, MAP)
finally: os.chdir(cwd)
check("qualifier: what the base branch did since the fork (a .py file) is not counted", fast is True, why)
git(repo, "checkout", "-q", "-f", BASE); git(repo, "branch", "-q", "-D", "work")

# ---- the docs rule
write("docs/brand-new.md", "x\n"); outs = expect("a new page in a folder a suite listed", True)
check("qualifier: a new page runs the suites that listed its folder", outs.get("suites") == "x", outs)
write("docs/sub/brand-new.md", "x\n"); expect("a new page in a folder no suite listed", False)
grow("docs/named.md", 1); expect("a page no suite is known to read", False)
grow("docs/free.md", 1); grow("docs/named.md", 1); expect("a read page beside one nobody is known to read", False)

# a real part and its generated page, with the suites that read them on main and about their recorded seconds
PART, PAGE = "docs/item-model/01-a-close-keeps-the-description.md", "docs/item-model" + ".md"
EVERY_PAGE = ["browser_workflow", "color_trial", "docs_split", "locale", "retired_terms", "suitemap", "ui_guards"]
PAGE_ONLY = ["admission", "ask_leaves", "audit_run", "text_pack", "until_write", "wait_list"]
git(repo, "checkout", "-q", "-f", BASE)
shutil.copytree(os.path.join(STACK, "docs", "item-model"), os.path.join(repo, "docs", "item-model"))
shutil.copy(os.path.join(STACK, PAGE), os.path.join(repo, PAGE))
shutil.copy(os.path.join(STACK, "tools", "docs_parts.py"), os.path.join(repo, "tools", "docs_parts.py"))
for s in EVERY_PAGE + PAGE_ONLY: write(f"tests/{s}_scenario.py", "pass  # ms-playwright and `import playwright` in a comment drive nothing\n")
write("tests/names_it_scenario.py", f'PAGE = "{PAGE}"\n')
PAIRBASE = head()
PAIR = {**GOOD["suites"], **{s: entry([PART, PAGE], seconds=18.0) for s in EVERY_PAGE}, **{s: entry([PAGE], seconds=8.0) for s in PAGE_ONLY}, "names_it": entry(seconds=3.0)}
def pair(label, want, suites=PAIR, files=None):
    """Edit the real part, regenerate its page with the real tool, add `files`, and judge the commit with a map of `suites`."""
    git(repo, "checkout", "-q", "-f", PAIRBASE); git(repo, "clean", "-q", "-fdx")
    grow(PART, 2)
    r = subprocess.run([sys.executable, "-B", "tools/docs_parts.py", "item-model"], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    for rel, text in (files or {}).items(): write(rel, text)
    h = head(); mf = os.path.join(tmp, "pair.json"); write_map({**GOOD, "commit": PAIRBASE, "suites": suites}, mf)
    base = PAIRBASE
    if files:   # the extra suite files are on the base branch too: only the pages are the change
        git(repo, "checkout", "-q", "-f", PAIRBASE)
        for rel, text in files.items(): write(rel, text)
        base = head(); git(repo, "checkout", "-q", h, "--", PART, PAGE); h = head()
    cwd = os.getcwd(); os.chdir(repo)
    try:
        changed = git(repo, "diff", "--name-only", base, h).split()
        fast, why, outs = fl.decide(base, h, mf)
    finally: os.chdir(cwd)
    check(f"pair: the change is the part and its generated page ({label})", sorted(changed) == sorted([PART, PAGE]), changed)
    check(f"pair: {label} -> fast={str(want).lower()} ({why[:90]})", fast is want, why)
    reset(); return outs.get("suites", "").split()
run = pair("a part with its regenerated page", True)
check("pair: the suites to run are exactly the readers of the two files and the suite that names the page", run == sorted(EVERY_PAGE + PAGE_ONLY + ["names_it"]), run)
BROWSER = "from playwright.sync_api import sync_playwright\n"
pair("a reader that drives a browser", False, {**PAIR, "drives": entry([PAGE])}, {"tests/drives_scenario.py": BROWSER})
pair("a suite that names the page and drives a browser", False, {**PAIR, "drives": entry()}, {"tests/drives_scenario.py": f'    import playwright\nPAGE = "{PAGE}"\n'})
pair("a reader that is not a suite of this commit", False, {**PAIR, "no_such_suite": entry([PAGE])})
pair("a reader with no recorded time", False, {**PAIR, "ask_leaves": {"ok": True, "files": [PAGE]}})
spent = sum(PAIR[s]["plain_seconds"] for s in EVERY_PAGE + PAGE_ONLY + ["names_it"]) - PAIR["ask_leaves"]["plain_seconds"]
pair("readers of exactly 300 recorded seconds", True, {**PAIR, "ask_leaves": entry([PAGE], seconds=300 - spent)})
pair("readers of 301 recorded seconds", False, {**PAIR, "ask_leaves": entry([PAGE], seconds=301 - spent)})
run = pair("a suite newer than the map", True, files={"tests/newer_scenario.py": "pass\n"})
check("pair: a suite the map has not measured runs too", "newer" in run, run)
run = pair("a suite that failed in the map's run", True, {**PAIR, "failed": {**entry(), "ok": False}}, {"tests/failed_scenario.py": "pass\n"})
check("pair: a suite with no clean measurement runs too", "failed" in run, run)
pair("a suite newer than the map that drives a browser", False, files={"tests/newer_scenario.py": BROWSER})
pair("more unmeasured suites than the limit", False, files={f"tests/newer{i}_scenario.py": "pass\n" for i in range(fl.MAX_UNMEASURED + 1)})
# the map's reads of a suite hold only for the file it measured: `y` reads no page in it, and what its edited file reads is not known
run = pair("a suite edited after the map was measured", True, {**PAIR, "y": entry()}, {"tests/y_scenario.py": "pass  # now builds a page's path\n"})
check("pair: a suite edited after the map was measured runs too", "y" in run, run)
run = pair("a suite added after the map's commit under a name the map has", True, {**PAIR, "again": entry()}, {"tests/again_scenario.py": "pass\n"})
check("pair: a suite added after the map's commit runs even when the map has its name", "again" in run, run)
pair("a suite edited after the map that now drives a browser", False, {**PAIR, "y": entry()}, {"tests/y_scenario.py": BROWSER})
pair("a reader recorded over the limit, edited after the map", False, {**PAIR, "y": entry([PAGE], seconds=5000.0)}, {"tests/y_scenario.py": "pass  # edited\n"})
pair("an edited suite recorded over the limit that the map names no read of", False, {**PAIR, "y": entry(seconds=5000.0)}, {"tests/y_scenario.py": "pass  # edited\n"})
many = [f"newer{i}" for i in range(fl.MAX_UNMEASURED + 1)]
pair("more suites changed since the map than the limit", False, {**PAIR, **{n: entry() for n in many}}, {f"tests/{n}_scenario.py": "pass\n" for n in many})
check("the browser check does not match this suite's own file (it reads real pages, so it is one of their readers)", not fl.DRIVES_BROWSER.search(open(__file__, encoding="utf-8").read()))
reset()
for label, m in (("no map file", os.path.join(tmp, "absent.json")), ("a map that is not JSON", "not json"), ("a map that is not an object", "[1]"), ("a map without suites", {"strace": True}),
                 ("a map without a file measurement", {**GOOD, "strace": False}), ("a map where no suite opened any file", {"strace": True, "suites": {"x": {"files": [], "dirs": []}}}),
                 ("a map whose suite entry is not an object", {"strace": True, "suites": {"x": 5}})):
    if isinstance(m, str) and m.endswith("absent.json"): mf = m
    else: write_map(m, os.path.join(tmp, "bad.json")); mf = os.path.join(tmp, "bad.json")
    grow("docs/free.md", 1); expect(f"a docs page with {label}", False, mapfile=mf)
    grow(CAT, 1); expect(f"the catalog with {label} (it needs no map)", True, mapfile=mf)
    grow(CSS, 1); expect(f"the stylesheet with {label} (it needs no map)", True, mapfile=mf)

for label, commit in (("no commit", None), ("a commit that is not in the checkout", "1" * 40), ("an option for a commit", "--help")):
    write_map({**GOOD, "commit": commit}, os.path.join(tmp, "bad.json"))
    grow("docs/free.md", 1)
    try: fast = decide(mapfile=os.path.join(tmp, "bad.json"))[0]
    except subprocess.CalledProcessError: fast = False   # the command line turns this into fast=false
    check(f"qualifier: a docs page with a map that names {label} -> not fast", fast is False)
    reset()
    grow(CAT, 1); expect(f"the catalog with a map that names {label} (it needs no map)", True, mapfile=os.path.join(tmp, "bad.json"))

# ---- fail closed
h = head(); cwd = os.getcwd(); os.chdir(repo)
try:
    def refuses(label, *a):
        try: fast, why, _ = fl.decide(*a)
        except Exception as e: fast = False   # the command line turns this into fast=false
        check(f"fail closed: {label}", fast is False)
    refuses("a missing base", "no-such-rev", h); refuses("a missing head", h, "no-such-rev"); refuses("an option-looking base", "--help", h); refuses("an empty base", "", h)
finally: os.chdir(cwd)
def cli(env, cwd=repo, *args):
    r = subprocess.run([sys.executable, "-I", TOOL, *(args or ("decide",))], cwd=cwd, env={**{"PATH": ENV["PATH"], "HOME": tmp}, **env}, capture_output=True, text=True, timeout=60)
    return r.returncode, dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l), r.stdout
git(repo, "update-ref", "refs/remotes/origin/main", BASE)
grow(CAT, 2); H = head()
rc, o, out = cli({"EVENT": "pull_request", "REF": "refs/pull/7/merge", "BASE_REF": "main", "PR_HEAD": H, "MAP": MAP})
check("command line: a pull request's head against the base branch -> fast=true, exit 0", rc == 0 and o.get("fast") == "true" and o.get("catalog") == "true" and o.get("suites") == "i18n_catalog locale locale_pages", out)
grow(CAT, 2); H2 = head()
git(repo, "checkout", "-q", "-f", H)
rc, o, out = cli({"EVENT": "merge_group", "REF": "refs/heads/gh-readonly-queue/main/pr-7-abc", "MAP": MAP})
check("command line: a merge-queue entry against the tip of main -> fast=true", rc == 0 and o.get("fast") == "true", out)
rc, o, out = cli({"EVENT": "push", "REF": "refs/heads/queue/main/g1", "MAP": MAP})
check("command line: a push to a queue branch against the tip of main -> fast=true", rc == 0 and o.get("fast") == "true", out)
git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD~0"))   # main moved onto the entry: nothing is left to change
rc, o, out = cli({"EVENT": "merge_group", "REF": "x", "MAP": MAP})
check("command line: an entry with nothing against the tip of main -> fast=false", rc == 0 and o.get("fast") == "false", out)
git(repo, "update-ref", "refs/remotes/origin/main", BASE)
for label, env in (("a push to main", {"EVENT": "push", "REF": "refs/heads/main"}), ("a manual run", {"EVENT": "workflow_dispatch", "REF": "refs/heads/x"}), ("a push to another branch", {"EVENT": "push", "REF": "refs/heads/feature"}),
                   ("an unknown event", {"EVENT": "schedule", "REF": "refs/heads/main"}), ("no environment at all", {}), ("a pull request with no head", {"EVENT": "pull_request", "BASE_REF": "main"}),
                   ("a pull request whose head is not a commit id", {"EVENT": "pull_request", "BASE_REF": "main", "PR_HEAD": "HEAD"}), ("an option-looking base branch", {"EVENT": "pull_request", "BASE_REF": "--help", "PR_HEAD": H})):
    rc, o, out = cli({**env, "MAP": MAP})
    check(f"command line: {label} -> fast=false, exit 0, every key present", rc == 0 and o.get("fast") == "false" and {"catalog", "css", "suites"} <= set(o) and o["suites"] == "", out)
rc, o, out = cli({"EVENT": "merge_group", "MAP": MAP}, cwd=tmp)
check("command line: outside a repository -> fast=false, exit 0", rc == 0 and o.get("fast") == "false", out)
rc, o, out = cli({"EVENT": "pull_request", "BASE_REF": "main", "PR_HEAD": "0" * 40, "MAP": MAP})
check("command line: a head that does not exist -> fast=false, exit 0", rc == 0 and o.get("fast") == "false", out)
rc, o, out = cli({}, repo, "decide", "extra")
check("command line: a bad call prints the usage and exits 2", rc == 2, out)
check("revs: a pull request, an entry, a queue push, main, a manual run",
      fl.revs("pull_request", "r", "main", "a" * 40) == ("origin/main", "a" * 40) and fl.revs("merge_group", "r", "", "") == ("origin/main", "HEAD") and fl.revs("push", "refs/heads/queue/main/g", "", "") == ("origin/main", "HEAD")
      and fl.revs("push", "refs/heads/main", "", "") is None and fl.revs("workflow_dispatch", "refs/heads/queue/x", "", "") is None and fl.revs("push", "refs/heads/queuex", "", "") is None)

# ---- garbage in place of git's output
def jd(raw, num, readers=lambda docs: (["x"], "")): return fl.judge_diff(raw, num, readers)[0]
M = b":100644 100644 aaaa bbbb M\0docs/free.md\0"; N = b"3\t4\tdocs/free.md\0"
check("judge_diff: a well-formed diff is fast", jd(M, N) is True)
for label, raw, num in (("garbage raw output", b"garbage", N), ("garbage numstat", M, b"garbage"), ("nothing", b"", b""), ("a binary count", M, b"-\t-\tdocs/free.md\0"),
                        ("two views naming different files", M, b"3\t4\tdocs/other.md\0"), ("a path that climbs out of docs/", b":100644 100644 aaaa bbbb M\0docs/../tests/x.py\0", b"1\t1\tdocs/../tests/x.py\0"),
                        ("a truncated entry", b":100644 100644 aaaa bbbb M\0", N), ("bytes that are not UTF-8", b":100644 100644 aaaa bbbb M\0docs/\xff.md\0", b"1\t1\tdocs/\xff.md\0"),
                        ("a symlink mode", b":100644 120000 aaaa bbbb T\0docs/free.md\0", N), ("an executable mode", b":100644 100755 aaaa bbbb M\0docs/free.md\0", N),
                        ("a rename entry", b":100644 100644 aaaa bbbb R100\0docs/a.md\0docs/free.md\0", N), ("a copy entry", b":100644 100644 aaaa bbbb C100\0docs/a.md\0docs/free.md\0", N),
                        ("a delete entry", b":100644 000000 aaaa bbbb D\0docs/free.md\0", N)):
    check(f"judge_diff: {label} -> not fast", jd(raw, num) is False)
check("judge_diff: readers that cannot all run -> not fast", jd(M, N, lambda docs: (None, "no")) is False)

# ---- the judge of the `suites` check
fast_vals = {"true": "t", "false": "f", "": "e", "True": "g", "yes": "g", "TRUE": "g", "true ": "g"}
bad = []
for fast, kind in fast_vals.items():
    for fc in ("success", "failure", "cancelled", "skipped", ""):
        for sh in ("skipped", "success", "failure", "cancelled", ""):
            for me in ("skipped", "success", "failure", "cancelled", ""):
                ok, why = fl.judge(fast, fc, sh, me)
                want = (fc == "success" and sh == "skipped" and me == "skipped") if kind == "t" else (fc == "skipped")
                if ok is not want: bad.append((fast, fc, sh, me, ok))
check("judge: every combination of fast, fast-check, the plan and the shards (7 x 5 x 5 x 5 rows): a kept lane or a full path with fast-check skipped passes, all else fails", not bad, bad[:5])
for label, env, rc in (("fast true, fast-check passed, no shard", {"GATE_FAST": "true", "GATE_FAST_CHECK": "success", "GATE_SHARDS": "skipped", "GATE_MEASURE": "skipped"}, 0),
                       ("fast true, fast-check failed", {"GATE_FAST": "true", "GATE_FAST_CHECK": "failure", "GATE_SHARDS": "skipped", "GATE_MEASURE": "skipped"}, 1),
                       ("fast true, fast-check skipped", {"GATE_FAST": "true", "GATE_FAST_CHECK": "skipped", "GATE_SHARDS": "skipped", "GATE_MEASURE": "skipped"}, 1),
                       ("fast true, a shard ran beside a passed fast-check", {"GATE_FAST": "true", "GATE_FAST_CHECK": "success", "GATE_SHARDS": "success", "GATE_MEASURE": "success"}, 1),
                       ("fast false, the full path", {"GATE_FAST": "false", "GATE_FAST_CHECK": "skipped", "GATE_SHARDS": "success", "GATE_MEASURE": "success"}, 0),
                       ("fast empty, the full path", {"GATE_FAST": "", "GATE_FAST_CHECK": "skipped", "GATE_SHARDS": "success", "GATE_MEASURE": "success"}, 0),
                       ("fast garbage with a passed fast-check", {"GATE_FAST": "yes", "GATE_FAST_CHECK": "success", "GATE_SHARDS": "skipped", "GATE_MEASURE": "skipped"}, 1),
                       ("nothing given", {}, 1)):
    r = subprocess.run([sys.executable, "-I", TOOL, "judge"], env={"PATH": ENV["PATH"], **env}, capture_output=True, text=True, timeout=60)
    check(f"judge command: {label} -> exit {rc}", r.returncode == rc, (r.returncode, r.stdout, r.stderr))

# ---- the css brace check
def css(text):
    p = os.path.join(tmp, "t.css")
    with open(p, "w", encoding="utf-8") as f: f.write(text)
    return subprocess.run([sys.executable, "-I", TOOL, "css", p], capture_output=True, text=True, timeout=60).returncode
for label, text, rc in (("balanced rules", "a { color: red; } @media (x) { b { margin: 0; } }", 0), ("a missing close", "a { color: red;", 1), ("an extra close", "a { color: red; } }", 1),
                        ("a brace in a comment", "/* } { */ a { color: red; }", 0), ("a brace in a string", 'a::before { content: "}"; }', 0), ("an unclosed comment", "a { color: red; } /* oops", 1),
                        ("an unclosed string", 'a { content: "x; }', 1), ("an apostrophe in a comment", "/* it's */ a { color: red; }", 0), ("an empty file", "", 0)):
    check(f"css: {label} -> exit {rc}", css(text) == rc)
r = subprocess.run([sys.executable, "-I", TOOL, "css", os.path.join(tmp, "absent.css")], capture_output=True, text=True); check("css: an unreadable file -> exit 1", r.returncode == 1)
r = subprocess.run([sys.executable, "-I", TOOL, "css"], capture_output=True, text=True); check("css: no file -> usage, exit 2", r.returncode == 2)
r = subprocess.run([sys.executable, "-I", TOOL, "css", os.path.join(STACK, CSS)], capture_output=True, text=True); check("css: the real stylesheet balances", r.returncode == 0, r.stdout)

# ---- the wiring in tests.yml
import yaml
WF = os.path.join(STACK, ".github", "workflows", "tests.yml")
text = open(WF, encoding="utf-8").read(); y = yaml.safe_load(text); J = y["jobs"]
def norm(s): return " ".join(str(s).replace("${{", " ").replace("}}", " ").split())
cj, fj, sj, mj, uj = J["changes"], J["fast-check"], J["shards"], J["measure"], J["suites"]
check("tests.yml: `changes` runs whatever `route` did (never on a draft), needs it alone, and hands on fast, catalog, css and suites from the step `fast`",
      norm(cj["if"]) == "!cancelled() && github.event.pull_request.draft != true" and cj["needs"] == "route" and cj["outputs"] == {k: "${{ steps.fast.outputs.%s }}" % k for k in ("fast", "catalog", "css", "suites")} and any(st.get("id") == "fast" for st in cj["steps"]), cj.get("outputs"))
fstep = next(st for st in cj["steps"] if st.get("id") == "fast")
check("tests.yml: the step `fast` runs `tools/fastlane.py decide` with the event, the ref, the base branch, the head and the map, and falls back to fast=false",
      "tools/fastlane.py decide" in fstep["run"] and "fast=false" in fstep["run"] and fstep["env"] == {"EVENT": "${{ github.event_name }}", "REF": "${{ github.ref }}", "BASE_REF": "${{ github.base_ref }}", "PR_HEAD": "${{ github.event.pull_request.head.sha }}"}, fstep)
check("tests.yml: `changes` checks out the whole history (the merge base is the start of the diff)", next(st for st in cj["steps"] if "checkout" in st.get("uses", ""))["with"]["fetch-depth"] == 0)
check("tests.yml: `fast-check` needs `changes` and runs only when fast is exactly `true`", fj["needs"] == ["route", "changes"] and norm(fj["if"]) == "!cancelled() && needs.changes.result == 'success' && needs.changes.outputs.fast == 'true'", (fj.get("needs"), fj.get("if")))
fsuites = next(st for st in fj["steps"] if st.get("name") == "the suites that read these files")
check("tests.yml: `fast-check` runs the suites `changes` names (as data), with `suitemap.py run`, and the css and catalog checks only for their file",
      fsuites["env"]["SUITES"] == "${{ needs.changes.outputs.suites }}" and "suitemap.py run" in fsuites["run"] and "$SUITES" in fsuites["run"]
      and any("fastlane.py css stackshot/core/theme.css" in st.get("run", "") and "outputs.css == 'true'" in st.get("if", "") for st in fj["steps"])
      and any("i18n_catalog_check.py" in st.get("run", "") and "outputs.catalog == 'true'" in st.get("if", "") for st in fj["steps"]), fsuites)
check("tests.yml: `shards` needs `changes` and is off when fast; `measure` needs the plan (so it is off with it)",
      sj["needs"] == ["route", "proof", "changes"] and "needs.changes.outputs.fast != 'true'" in norm(sj["if"]) and "!cancelled()" in sj["if"] and "shards" in mj["needs"] and "needs.shards.result == 'success'" in mj["if"], (sj.get("needs"), sj.get("if")))
check("tests.yml: `suites` needs `changes`, `fast-check` and the plan and the shards, and is never skipped", sorted(uj["needs"]) == ["changes", "client-probe", "fast-check", "measure", "proof", "route", "shards", "start-set"] and norm(uj["if"]) == "!cancelled()", uj.get("needs"))
steps = {st.get("name"): st for st in uj["steps"]}
judge_step = steps["the fast lane was kept"]
check("tests.yml: the `suites` job judges the lane in one step, from the four results, before any suite runs",
      judge_step["env"] == {"GATE_FAST": "${{ needs.changes.outputs.fast }}", "GATE_FAST_CHECK": "${{ needs.fast-check.result }}", "GATE_SHARDS": "${{ needs.shards.result }}", "GATE_MEASURE": "${{ needs.measure.result }}"}
      and "tools/fastlane.py judge" in judge_step["run"] and "if" not in judge_step and list(steps).index("the fast lane was kept") < list(steps).index("run the suites the change reaches"), judge_step)
for name in ("run the suites the change reaches", "the shards' reports", "check that every suite ran"):
    check(f"tests.yml: the step `{name}` is off when fast", norm(steps[name]["if"]).startswith("needs.changes.outputs.fast != 'true' &&"), steps[name]["if"])
check("tests.yml: the step `check that every suite ran` has the condition of the reports", steps["check that every suite ran"]["if"] == steps["the shards' reports"]["if"])
verdict = steps["run every suite, measured"]
check("tests.yml: the verdict step reads fast and passes a fast change at once", verdict["env"]["FAST"] == "${{ needs.changes.outputs.fast }}" and re.search(r'if \[ "\$FAST" = true \]; then.*?exit 0\s+fi', verdict["run"], re.S), verdict["run"][:300])
def verdict_rc(**env):
    e = {"PATH": ENV["PATH"], "PROVEN": "", "RUN_ID": "", "PLAN": "skipped", "SHARDS": "skipped", "CHECKED": "skipped", "FAST": "", **env}
    return subprocess.run(["bash", "-e", "-c", verdict["run"]], capture_output=True, text=True, env=e).returncode
check("tests.yml: the verdict step passes with fast=true and nothing run, and still fails the same nothing-run state when fast is not true", verdict_rc(FAST="true") == 0 and verdict_rc(FAST="") == 1 and verdict_rc(FAST="false") == 1 and verdict_rc(FAST="yes") == 1)
check("tests.yml: every other job is as it was (the proof, tool-text and single-writer have no need on the fast lane)", all("changes" not in str(J[n].get("needs", "")) for n in ("proof", "tool-text", "single-writer")))
# the map's artifact is taken from this repository's own main only: a fork's branch may be called main too. The filter of each step, run on the shape the artifacts API answers with
def artifact(run, branch="main", head_repo=1, expired=False):
    return {"name": "suitemap", "expired": expired, "workflow_run": {"id": run, "repository_id": 1, "head_repository_id": head_repo, "head_branch": branch, "head_sha": "0" * 40}}
unknown = artifact(6); del unknown["workflow_run"]["head_repository_id"], unknown["workflow_run"]["repository_id"]
for job in ("changes", "shards"):
    dl = next(st for st in J[job]["steps"] if st.get("name") == "the suite map, from main's newest refresh")
    query = re.search(r"--jq '([^']+)'", dl["run"]).group(1)
    def picked(*artifacts):
        r = subprocess.run(["jq", "-r", query], input=json.dumps({"total_count": len(artifacts), "artifacts": list(artifacts)}), capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()
    got = picked(artifact(2, head_repo=99), artifact(3, branch="feature"), artifact(4, expired=True), artifact(5))
    check(f"tests.yml: `{job}` skips a newer map from a fork's branch named main and takes this repository's", got == "5", got)
    for label, a in (("a fork's branch named main", artifact(2, head_repo=99)), ("a run that names no repository", unknown), ("a run whose head repository is gone", artifact(7, head_repo=None))):
        got = picked(a)
        check(f"tests.yml: `{job}` takes no map from {label}", got == "", got)
# a suite that skips its node or psql checks reads as a pass, so fast-check fails on a runner without the tool, before it runs a suite
TOOLS = "the tools the suites use are on the runner"
fnames = [st.get("name") for st in fj["steps"]]
tools_step = next((st for st in fj["steps"] if st.get("name") == TOOLS), {})
measured_tools = next(st for st in mj["steps"] if st.get("name") == TOOLS)
check("tests.yml: `fast-check` checks for the tools the suites use, as `measure` does, on every runner and before any suite runs",
      tools_step.get("run") == measured_tools["run"] and "if" not in tools_step and fnames.index(TOOLS) < fnames.index("the suites that read these files"), (tools_step, fnames))
names_ok = all(os.path.exists(os.path.join(SCR, f"{n}_scenario.py")) for names in fl.SUITES.values() for n in names)
check("the suites fast-check runs all exist (tests/<name>_scenario.py)", names_ok, fl.SUITES)
drives = [n for names in fl.SUITES.values() for n in names if fl.DRIVES_BROWSER.search(open(os.path.join(SCR, f"{n}_scenario.py"), encoding="utf-8").read())]
check("no suite fast-check runs for the catalog or the stylesheet drives a browser", not drives, drives)
check("tests.yml: `fast-check` sets up no browser (why a suite that drives one is never fast)", "browser-setup" not in str(fj) and "playwright install" not in str(fj))

if fails: print(f"FAILED: fast lane scenario, {len(ran)} checks, {len(fails)} failed", flush=True); os._exit(1)
print(f"fast lane scenario: {len(ran)} checks passed", flush=True); os._exit(0)
