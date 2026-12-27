"""Scenario test for the suites as pytest items (tests/_pytest_suites.py, tests/conftest.py) on a throwaway repository of fake
suites -- no network. Covers: `suitemap.py run` runs the named suites in the order named, one twice when named twice, with the
rerun, the quarantine, a name with no file and the report, also from a python without pytest; a bare `pytest` runs a suite's file without importing it and takes
`-k`; and in this checkout `pytest` collects exactly the suites `suitemap.py list` names.

    tests/run-suite pytest_runner        → exit 0 / 1"""
import json, os, pathlib, shutil, subprocess, sys
import _scratch

SCR = pathlib.Path(__file__).resolve().parent
ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[-1500:]}" if got is not None else ""))

T = pathlib.Path(_scratch.mkdtemp(prefix="pytestrunner-"))
R = T / "repo"; (R / "tests").mkdir(parents=True); MARK = T / "marks"
for f in ("run-suite", "suitemap.py", "_pytest_suites.py", "conftest.py", "_launcher.py"): shutil.copy(SCR / f, R / "tests" / f)
for f in ("pyproject.toml", "uv.lock"): shutil.copy(SCR.parent / f, R / f)
MARKED = f"import sys\nopen({str(MARK)!r}, 'a').write('{{0}} ' + __name__ + '\\n')\n"
def suite(name, body=""): (R / f"tests/{name}_scenario.py").write_text(MARKED.format(name) + body)
suite("a"); suite("b")
suite("bad", "print('FAIL the bad one'); sys.exit(1)\n")
suite("once", f"import os\np = {str(T / 'seen')!r}\nif not os.path.exists(p):\n    open(p, 'w').close(); sys.exit(1)\n")
for c in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "k"]):
    subprocess.run(["git", "-C", str(R), *c], check=True)

os.environ["STACKSHOT_TEST_LAUNCHER"] = ""   # the runs below stay here
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "SUITEMAP_", "GITHUB_", "PYTEST_", "VIRTUAL_ENV"))}

def call(*cmd, cwd=R):
    MARK.write_text("")
    r = subprocess.run([*cmd], cwd=cwd, env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr, MARK.read_text().split("\n")[:-1]
def run(*a): return call(sys.executable, "tests/suitemap.py", "run", "-T", "120", *a)
def pytest(*a, cwd=R): return call(sys.executable, "-m", "pytest", *a, cwd=cwd)

REPORT = T / "report.json"
rc, out, marks = run("--report", str(REPORT), "b", "a", "b")
check("run: the named suites run in the order named, a name given twice twice, and each as a script", rc == 0 and marks == ["b __main__", "a __main__", "b __main__"], (rc, marks, out))
check("run: the report names the suites that ran", set(json.loads(REPORT.read_text())["suites"]) == {"a", "b"}, REPORT.read_text())
rc, out, marks = run("--report", str(REPORT), "bad", "once", "a")
got = json.loads(REPORT.read_text())["suites"]
check("run: a failed suite is run once more and fails the run, a flaky one passes, and the suites after them run",
      rc == 1 and [m.split()[0] for m in marks] == ["bad", "bad", "once", "once", "a"] and not got["bad"]["ok"] and got["bad"]["retried"] and got["once"]["flaky"] and got["a"]["ok"], (rc, marks, got, out))
rc, out, marks = call(sys.executable, "-S", "tests/suitemap.py", "run", "-T", "120", "a")   # -S: a python with no pytest, as a bare python3 is
check("run: typed on a python without pytest, it runs the suite in the test environment", rc == 0 and marks == ["a __main__"], (rc, marks, out))
for opt in ("--collect-only", "--setup-only", "--setup-plan"):
    ENV["PYTEST_ADDOPTS"] = opt
    rc, out, marks = run("a")
    check(f"run: PYTEST_ADDOPTS={opt} in the shell does not turn a run into a green run of nothing", rc == 0 and marks == ["a __main__"], (rc, marks, out))
del ENV["PYTEST_ADDOPTS"]
rc, out, marks = run("gone", "a")
check("run: a name with no suite file fails the run, and the named suites after it run", rc == 1 and "no such suite" in out and marks == ["a __main__"], (rc, marks, out))
(R / "tests/quarantine.toml").write_text(f'[[quarantine]]\nsuite = "bad"\nowner = "t"\nexpires = {__import__("datetime").date.today()}\nreason = "r"\n')
rc, out, marks = run("bad")
check("run: a quarantined suite that fails leaves the run green and pytest shows it as xfailed", rc == 0 and "FAILED, quarantined" in out and "1 xfailed" in out, (rc, out))
(R / "tests/quarantine.toml").unlink()

rc, out, marks = pytest("tests/a_scenario.py")
check("pytest: a suite's file is run as a script, once, never imported", rc == 0 and marks == ["a __main__"] and "1 passed" in out, (rc, marks, out))
rc, out, marks = pytest("tests", "-k", "bad or once")
check("pytest: -k picks suites, and a failing one fails the run", rc == 1 and sorted(m.split()[0] for m in marks) == ["bad", "bad", "once"] and "1 failed, 1 passed" in out, (rc, marks, out))

_, listed, _ = call(sys.executable, "tests/suitemap.py", "list", cwd=SCR.parent)
rc, out, _ = pytest("--collect-only", "-q", cwd=SCR.parent)
collected = sorted(line.rsplit("::", 1)[-1] for line in out.splitlines() if "::" in line)
check("pytest: in this checkout it collects exactly the suites `suitemap.py list` names", rc == 0 and collected == listed.split(), (rc, len(collected), len(listed.split()), out[-800:]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
