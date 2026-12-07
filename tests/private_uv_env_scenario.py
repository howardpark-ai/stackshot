"""Scenario test: no suite runs install.sh, or `uv run --extra server`, in the shared test uv environment — no server, no network, nothing run, the suites are read as text.

install.sh runs `uv run --project <checkout> --locked --extra server python ...` (its server_python), which installs the project, editable, into the environment uv uses. A suite that
runs it without a UV_PROJECT_ENVIRONMENT of its own puts that install into the one environment tests/run-suite gives every suite on the box, and a suite running at the same time (the
namespace stub in release_scenario) then imports the checkout's package from the wrong place. A suite that runs install.sh sets UV_PROJECT_ENVIRONMENT to a folder under its own scratch
folder (tests/install_scenario.py is the pattern), or does not run the real one. Covers:
  * every tests/*.py that runs the real install.sh (a `join(<dir>, "install.sh")` argument), or names the server extra as an argument (`"--extra", "server"`), sets UV_PROJECT_ENVIRONMENT
  * the scan finds what it must: it flags a sample that runs install.sh with no such line, and passes the same sample with one; it finds the suites known to run install.sh
  * tests/*.sh: the one script that runs the program on a box of its own is named, with why it is not held to the rule

    tests/run-suite private_uv_env        → exit 0 / 1"""
import os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:700]}")

RUNS_INSTALL = re.compile(r"""join\(\s*[\w.]+\s*,\s*["']install\.sh["']\s*\)""")      # os.path.join(STACK, "install.sh") as a program to run
RUNS_SERVER_EXTRA = re.compile(r"""["']--extra["']\s*,\s*["']server["']""")      # "--extra", "server" in an argument list
HAS_OWN_ENV = re.compile(r"""UV_PROJECT_ENVIRONMENT["']?\s*[\]\)]?\s*[=:]""")      # UV_PROJECT_ENVIRONMENT set (an assignment, or a key of a dict)

def offence(text):
    """why a suite's text runs uv in the shared environment: '' when it does not"""
    runs = [what for rx, what in ((RUNS_INSTALL, "runs install.sh"), (RUNS_SERVER_EXTRA, "runs uv with --extra server")) if rx.search(text)]
    return "" if not runs or HAS_OWN_ENV.search(text) else " and ".join(runs) + " and sets no UV_PROJECT_ENVIRONMENT of its own"

TESTS = pathlib.Path(STACK) / "tests"
scanned = {p.name: p.read_text(encoding="utf-8") for p in sorted(TESTS.glob("*.py"))}
bad = {n: offence(t) for n, t in scanned.items() if offence(t)}
check("every suite that runs install.sh or `uv run --extra server` has a UV_PROJECT_ENVIRONMENT of its own", not bad, "\n     ".join(f"tests/{n}: {w}" for n, w in bad.items()))

# the scan reads what it should: the suites known to run install.sh are among those it finds, and a sample without the line is flagged
found = sorted(n for n, t in scanned.items() if RUNS_INSTALL.search(t))
for n in ("install_scenario.py", "setup_scenario.py", "splitter_boards_scenario.py", "frontdoor_units_scenario.py", "frontdoor_realcall_scenario.py"):
    check(f"the scan finds that tests/{n} runs install.sh", n in found, found)
SAMPLE = 'import subprocess, os\nr = subprocess.run([os.path.join(STACK, "install.sh"), "render"])\n'
check("a sample that runs install.sh with no UV_PROJECT_ENVIRONMENT is flagged", offence(SAMPLE) != "", offence(SAMPLE))
check("the same sample with `ENV[\"UV_PROJECT_ENVIRONMENT\"] = ...` is not", offence(SAMPLE + 'ENV["UV_PROJECT_ENVIRONMENT"] = str(T / "uv-env")\n') == "")
check("a sample that runs uv with the server extra and no UV_PROJECT_ENVIRONMENT is flagged", offence('subprocess.run(["uv", "run", "--extra", "server", "x"])') != "")
check("a sample that only reads install.sh as text is not flagged", offence('inst = (pathlib.Path(STACK) / "install.sh").read_text()') == "")

# the shell scripts: two-users.sh runs `bin/stackshot setup` as two users on a box of its own (root, systemd, the network; not a CI job, not run by tests/run-suite), each user's
# checkout and uv environment is that user's own; no other script of tests/ runs the program
SH_NOT_HELD = {"two-users.sh": "runs as root for two real users, each with a checkout and a uv environment of their own; not run by tests/run-suite"}
sh = sorted(p.name for p in TESTS.glob("*.sh"))
check("every shell script of tests/ is a suite-less script named here with its reason", all(n in SH_NOT_HELD for n in sh), sh)
check("every name in the list of scripts not held to the rule is still a script", all(n in sh for n in SH_NOT_HELD), sh)

print(("ok" if not fails else "FAILED") + f": private uv environment scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
sys.exit(1 if fails else 0)
