"""Scenario test for `tests/suitemap.py pickstat`, the measure of how many suites the picker selects per merged pull request: a throwaway git
repo with a fixed history of merge commits and a hand-written map, no coverage run, no network.

    tests/run-suite pickstat        → exit 0 / 1"""
import json, os, pathlib, shutil, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__))
import _scratch
T = pathlib.Path(_scratch.mkdtemp(prefix="pickstattest-"))
R = T / "repo"
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def git(*a): return subprocess.run(["git", "-C", str(R), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout
def write(rel, text): p = R / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
def commit(msg): git("add", "-A"); git("commit", "-qm", msg); return git("rev-parse", "HEAD").strip()
def merge(number, edit):
    """a branch from main with one commit made by `edit`, merged into main with a merge commit the way GitHub titles it"""
    git("checkout", "-q", "-B", f"b{number}", "main"); edit(); commit(f"change {number}")
    git("checkout", "-q", "main"); git("merge", "-q", "--no-ff", "-m", f"Merge pull request #{number} from org/b{number}", f"b{number}")

ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "SUITEMAP_", "GITHUB_"))}
ENV.update(STACKSHOT_TEST_LAUNCHER="", SUITEMAP_ROOT=str(R), SUITEMAP_CACHE_DIR=str(T / "cache"))
def pickstat(*a):
    return subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), "pickstat", "--map", str(T / "map.json"), *a], capture_output=True, text=True, env=ENV, cwd=str(R))

try:
    R.mkdir()
    git("init", "-q", "-b", "main")
    write("tests/suitemap.py", '"""stand-in for the harness file of the throwaway repo"""\nFORMAT = 1\n')
    shutil.copy(os.path.join(SCR, "_instance.py"), R / "tests" / "_instance.py")
    for s in ("s1", "s2", "s3", "s4"): write(f"tests/{s}_scenario.py", "print('x')\n")
    for f in ("a.txt", "b.txt", "c.txt"): write(f, "one\n")
    write(".github/workflows/tests.yml", "name: tests\n")
    base = commit("base")
    ent = lambda files: {"ok": True, "failed": False, "files": files, "dirs": ["", "tests"], "whole": [], "py": {}, "seconds": 1}
    (T / "map.json").write_text(json.dumps({"format": 1, "commit": base, "strace": True, "suites": {
        "s1": ent(["a.txt"]), "s2": ent(["a.txt", "b.txt"]), "s3": ent(["b.txt"]), "s4": ent(["c.txt"])}}))
    # oldest first: picks 1, 2, 3, then two harness PRs (every suite: 4), then a commit that is no pull request
    merge(1, lambda: write("c.txt", "two\n"))
    merge(2, lambda: write("a.txt", "two\n"))
    merge(3, lambda: (write("a.txt", "three\n"), write("b.txt", "two\n")))
    merge(4, lambda: write("tests/suitemap.py", '"""stand-in"""\nFORMAT = 1\nX = 1\n'))
    merge(5, lambda: write(".github/workflows/tests.yml", "name: tests2\n"))
    write("c.txt", "three\n"); commit("a direct commit on main, no pull request")

    r = pickstat("--rev", "main")
    lines = r.stdout.splitlines()
    check("pickstat: exits 0", r.returncode == 0, (r.returncode, r.stdout, r.stderr))
    per = [l for l in lines if l.startswith("PR ")]
    check("per PR: its number, the suites picked and the total, newest first, the direct commit not listed",
          [l.split("  ")[0] for l in per] == ["PR 5: 4 of 4 suites", "PR 4: 4 of 4 suites", "PR 3: 3 of 4 suites", "PR 2: 2 of 4 suites", "PR 1: 1 of 4 suites"], per)
    check("the two harness PRs are marked as left out of the median", [("PR 5" in l or "PR 4" in l) for l in per if "not in the median" in l] == [True, True] and sum("not in the median" in l for l in per) == 2, per)
    check("a line says how many harness PRs were excluded", any(l.startswith("excluded from the median: 2 harness PR") for l in lines), lines)
    check("the median is over the three others: 2 (it would be 3 with the harness PRs in)", "median over 3 PR(s): 2 suites" in lines, lines)

    r = pickstat("--rev", "main", "--last", "4")
    check("--last N takes the newest N pull requests: PRs 5 to 2, median of 3 and 2 = 2.5", "median over 2 PR(s): 2.5 suites" in r.stdout and "PR 1:" not in r.stdout, r.stdout)
    r = pickstat("--rev", "main", "--last", "2")
    check("only harness PRs: it says no PR is left, exit 0", r.returncode == 0 and "median: no PR left after the harness ones" in r.stdout, (r.returncode, r.stdout))
    r = subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), "pickstat", "--map", str(T / "none.json")], capture_output=True, text=True, env=ENV, cwd=str(R))
    check("no map: exit 1 and one line on stderr", r.returncode == 1 and r.stdout == "" and "no usable map" in r.stderr, (r.returncode, r.stdout, r.stderr))
finally:
    shutil.rmtree(T, ignore_errors=True)

if fails:
    print(f"{len(fails)} check(s) failed"); sys.exit(1)
print("ok")
