"""Scenario test for the rerun and the quarantine of tests/suitemap.py `run` (a failed suite is run once more; a quarantined suite has an owner and an expiry) -
a throwaway git repo whose tests/run-suite is a fake that exits as a per-suite plan says, never a real suite.

A plan is the exit codes of a suite's successive runs ("1 0": fails, then passes; the last repeats). What is checked:
a suite that fails and passes on its rerun is green, flagged flaky in the report, the log, a warning annotation and the step summary; a suite that fails twice fails the run and the
report says it was run again; a timeout (exit 124) is not run again; a quarantined suite that fails does not fail the run but its owner and expiry are in the log, the report and the
summary; an entry past its expiry is no quarantine (its failure fails the run) and `quarantine-check` fails on it; a malformed quarantine file (no owner, no expiry, a bad date, an unknown
suite, an expiry over 30 days away, ...) is refused by `run` and by `quarantine-check`; `complete` passes with a flaky suite and a quarantined failure and still fails on a missing suite.

    tests/run-suite suitemap_flaky        → exit 0 / 1"""
import datetime, json, os, pathlib, re, subprocess, sys, textwrap
SCR = os.path.dirname(os.path.abspath(__file__))
import _scratch
tmp = _scratch.mkdtemp(prefix="suitemapflaky-"); T = pathlib.Path(tmp)   # removed, and locked while it is there, by _scratch
R = T / "repo"
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def git(*a): return subprocess.run(["git", "-C", str(R), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout

SUITES = ["clean", "flaky", "broken", "slow", "quar", "quarpass", "late"]
R.mkdir(); git("init", "-q", "-b", "main")
(R / "tests").mkdir()
for n in SUITES: (R / "tests" / f"{n}_scenario.py").write_text("# the fake run-suite ignores this file\n")
RS = R / "tests" / "run-suite"
RS.write_text(textwrap.dedent("""\
    #!/bin/sh
    n=$1; c=$(cat "$FAKE_STATE/$n.count" 2>/dev/null || echo 0); c=$((c + 1)); echo "$c" > "$FAKE_STATE/$n.count"
    rc=$(echo $(cat "$FAKE_STATE/$n.plan") | cut -d' ' -f"$c"); [ -n "$rc" ] || rc=$(echo $(cat "$FAKE_STATE/$n.plan") | awk '{print $NF}')
    echo "ran $n, attempt $c"
    [ "$rc" = 0 ] || echo "FAIL $n: check $c broke"
    exit "$rc"
"""))
RS.chmod(0o755)
git("add", "-A"); git("commit", "-qm", "fake suites")
HEAD = git("rev-parse", "HEAD").strip()
STATE = T / "state"; SUMMARY = T / "summary.md"; QFILE = R / "tests" / "quarantine.toml"
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "SUITEMAP_", "GITHUB_"))}
ENV.update(SUITEMAP_ROOT=str(R), STACKSHOT_TEST_LAUNCHER="", FAKE_STATE=str(STATE), GITHUB_STEP_SUMMARY=str(SUMMARY), SUITEMAP_CACHE_DIR=str(T / "cache"))

def today(): return datetime.datetime.now(datetime.timezone.utc).date()
def day(n): return today() + datetime.timedelta(days=n)
def tool(*a): return subprocess.run([sys.executable, os.path.join(SCR, "suitemap.py"), *a], capture_output=True, text=True, env=ENV, cwd=str(R), timeout=120)
def plans(**p):
    """a fresh state folder and summary: every suite passes unless a plan says otherwise"""
    for f in STATE.glob("*"): f.unlink()
    STATE.mkdir(exist_ok=True); SUMMARY.unlink(missing_ok=True)
    for n in SUITES: (STATE / f"{n}.plan").write_text(p.get(n, "0"))
def count(n):
    f = STATE / f"{n}.count"
    return int(f.read_text()) if f.exists() else 0
def summary(): return SUMMARY.read_text() if SUMMARY.exists() else ""
def quarantine(*entries):
    QFILE.write_text("".join(f'[[quarantine]]\nsuite = "{s}"\n' + (f'owner = "{o}"\n' if o is not None else "") + (f"expires = {e}\n" if e is not None else "") + 'reason = "https://example.invalid/issues/1"\n\n' for s, o, e in entries))
def report(path): return json.loads(pathlib.Path(path).read_text())["suites"]
REP = str(T / "report.json")

# ---- 1 a suite that fails once and passes on the rerun
QFILE.unlink(missing_ok=True); plans(flaky="1 0")
r = tool("run", "--report", REP, "clean", "flaky"); rep = report(REP)
check("flaky: fail then pass exits 0", r.returncode == 0, (r.returncode, r.stdout[-600:], r.stderr[-300:]))
check("flaky: the suite ran twice, a clean one once", count("flaky") == 2 and count("clean") == 1, (count("flaky"), count("clean")))
check("flaky: the report says ok and flaky, with the first failure's FAIL line; the clean suite has neither key",
      rep["flaky"]["ok"] is True and rep["flaky"]["flaky"] is True and "FAIL flaky: check 1 broke" in rep["flaky"]["first_failure"] and rep["clean"] == {"ok": True, "seconds": rep["clean"]["seconds"]}, rep)
check("flaky: the log has the FLAKY line and a warning annotation, and the first failure's tail before the rerun",
      "== flaky: FLAKY (failed once, passed on rerun)" in r.stdout and "::warning::flaky suite flaky" in r.stdout
      and r.stdout.index("failed, last lines of the first run") < r.stdout.index("attempt 2") and "FLAKY" not in r.stdout.split("== flaky")[0], r.stdout)
check("flaky: the step summary names it in a Flaky suites table", "### Flaky suites" in summary() and "| flaky | FAIL flaky: check 1 broke |" in summary() and "clean" not in summary(), summary())

# ---- 2 a suite that fails twice
plans(broken="1 1")
r = tool("run", "--report", REP, "broken", "clean"); rep = report(REP)
check("always-fail: exit 1, run twice, the other suite still runs", r.returncode == 1 and count("broken") == 2 and count("clean") == 1, (r.returncode, count("broken")))
check("always-fail: the report says not ok and retried, and no flaky mark; the log says FAILED again on the rerun",
      rep["broken"]["ok"] is False and rep["broken"].get("retried") is True and "flaky" not in rep["broken"] and "== broken: FAILED (again on the rerun)" in r.stdout and "FLAKY" not in r.stdout, (rep, r.stdout))
check("always-fail: no Flaky suites table", "Flaky suites" not in summary(), summary())

# ---- 3 a timeout is not run again
plans(slow="124")
r = tool("run", "--report", REP, "slow"); rep = report(REP)
check("timeout: exit 124 fails the run and is not run again", r.returncode == 1 and count("slow") == 1 and rep["slow"]["ok"] is False and "retried" not in rep["slow"] and "run once more" not in r.stdout, (r.returncode, count("slow"), r.stdout))

# ---- 4 a quarantined suite that fails
plans(quar="1 1", quarpass="0"); quarantine(("quar", "agent-x", day(10)), ("quarpass", "dev-y", day(5)))
r = tool("run", "--report", REP, "quar", "quarpass", "clean"); rep = report(REP)
check("quarantine: a failing quarantined suite leaves the exit code 0, and it still ran twice", r.returncode == 0 and count("quar") == 2, (r.returncode, r.stdout[-600:], r.stderr[-300:]))
check("quarantine: its report entry has ok false, quarantined, failed, the owner and the expiry",
      rep["quar"]["ok"] is False and rep["quar"]["quarantined"] is True and rep["quar"]["failed"] is True and rep["quar"]["owner"] == "agent-x" and rep["quar"]["expires"] == str(day(10)), rep)
check("quarantine: a quarantined suite that passes is ok, quarantined, not failed", rep["quarpass"]["ok"] is True and rep["quarpass"]["quarantined"] is True and "failed" not in rep["quarpass"] and "quarantined" not in rep["clean"], rep)
check("quarantine: the log names owner and expiry on the QUARANTINED line and on the FAILED line",
      f"== quar: QUARANTINED (owner agent-x, expires {day(10)})" in r.stdout and f"== quar: FAILED, quarantined (owner agent-x, expires {day(10)})" in r.stdout, r.stdout)
check("quarantine: the step summary lists every quarantined suite of the run with owner, expiry and whether it failed",
      f"| quar | agent-x | {day(10)} |" in summary() and "FAILED |" in summary() and f"| quarpass | dev-y | {day(5)} |" in summary() and "passed |" in summary() and "clean" not in summary(), summary())
check("quarantine-check: nothing expired, exit 0, the entries listed", tool("quarantine-check").returncode == 0 and "quarantine entry quar: owner agent-x" in tool("quarantine-check").stdout)

# ---- 5 an expired entry is no quarantine
plans(late="1 1"); quarantine(("late", "dev-z", day(-1)))
r = tool("run", "--report", REP, "late"); rep = report(REP)
check("expired: the failure of a suite whose entry expired fails the run, and the log says why",
      r.returncode == 1 and rep["late"]["ok"] is False and rep["late"]["quarantined"] is False and "failed" not in rep["late"] and f"its quarantine expired {day(-1)} (owner dev-z)" in r.stdout, (r.returncode, rep, r.stdout))
c = tool("quarantine-check")
check("expired: quarantine-check exits 1 with the error line naming suite, date and owner", c.returncode == 1 and f"::error::quarantine entry late expired {day(-1)} (owner dev-z)" in c.stdout, (c.returncode, c.stdout))
quarantine(("late", "dev-z", day(0)))
plans(late="1 1")
check("expired: an entry's last day still holds (expires today)", tool("run", "late").returncode == 0 and tool("quarantine-check").returncode == 0)

# ---- 6 a malformed entry
def bad(label, text, want):
    QFILE.write_text(text); plans(); c = tool("quarantine-check"); r = tool("run", "clean")
    check(f"malformed ({label}): quarantine-check exits 1 naming it, and run refuses (exit 2) before any suite runs",
          c.returncode == 1 and want in c.stdout and r.returncode == 2 and want in r.stdout and count("clean") == 0, (c.returncode, c.stdout, r.returncode, r.stdout))
ok_reason = 'reason = "https://example.invalid/issues/1"\n'
bad("no owner", f'[[quarantine]]\nsuite = "quar"\nexpires = {day(3)}\n{ok_reason}', "`owner` is missing")
bad("empty owner", f'[[quarantine]]\nsuite = "quar"\nowner = "  "\nexpires = {day(3)}\n{ok_reason}', "`owner` is missing")
bad("no expiry", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\n{ok_reason}', "`expires` is missing")
bad("a date that is no date", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = 2026-13-45\n{ok_reason}', "cannot be read")
bad("a string for a date", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = "soon"\n{ok_reason}', "`expires` must be a date")
bad("an unknown suite", f'[[quarantine]]\nsuite = "nosuch"\nowner = "a"\nexpires = {day(3)}\n{ok_reason}', "`suite` must name a suite of this checkout")
bad("expiry 31 days away", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = {day(31)}\n{ok_reason}', "more than 30 days after today")
bad("no reason", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = {day(3)}\n', "`reason` is missing")
bad("twice", f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = {day(3)}\n{ok_reason}\n[[quarantine]]\nsuite = "quar"\nowner = "b"\nexpires = {day(4)}\n{ok_reason}', "quarantined twice")
QFILE.write_text(f'[[quarantine]]\nsuite = "quar"\nowner = "a"\nexpires = {day(30)}\n{ok_reason}')
check("malformed: an expiry exactly 30 days away is accepted", tool("quarantine-check").returncode == 0)

# ---- 7 complete
plans(flaky="1 0", quar="1 1"); quarantine(("quar", "agent-x", day(10)))
r = tool("run", "--report", REP, *SUITES[:5], "quarpass", "late")
c = tool("complete", REP)
check("complete: every suite in the report, one flaky and one quarantined failure: exit 0, both named",
      r.returncode == 0 and c.returncode == 0 and "flaky" in c.stderr and "quarantined and failed, not counted: quar" in c.stderr and "::warning::suitemap complete: quarantined suite quar failed" in c.stdout, (r.returncode, c.returncode, c.stdout, c.stderr))
check("complete: the step summary names the flaky and the quarantined suite", "Flaky (passed on the rerun): flaky" in summary() and "Quarantined and failed (not counted): quar" in summary(), summary())
rep = json.loads(pathlib.Path(REP).read_text()); del rep["suites"]["clean"]; pathlib.Path(REP).write_text(json.dumps(rep))
c = tool("complete", REP)
check("complete: a suite missing from the report still fails it, named", c.returncode == 1 and "in no report (not run): clean" in c.stdout, (c.returncode, c.stdout))
plans(broken="1 1"); quarantine()
r = tool("run", "--report", REP, *SUITES)
check("complete: a failure that is not quarantined fails it", r.returncode == 1 and tool("complete", REP).returncode == 1 and "failed: broken" in tool("complete", REP).stdout)
plans(late="1 1"); quarantine(("late", "dev-z", day(-2)))
tool("run", "--report", REP, *SUITES)
check("complete: a failure of an expired entry fails it", tool("complete", REP).returncode == 1 and "failed: late" in tool("complete", REP).stdout)

# ---- 8 which jobs can write the "flaky suite" warning. A reader of a run's annotations asks only these jobs (one request each), so a job added to tests.yml that runs suites
# must be added both to this list and to that reader, or its flaky suites are never counted
NOTE_JOBS = {"fast-lane checks", "main shard ${{ matrix.shard }}", "start set, real registry", "suites"}
yml = (pathlib.Path(SCR).parent / ".github/workflows/tests.yml").read_text().split("\njobs:\n", 1)[1]
emit = set()
for block in re.split(r"(?m)^(?=  [\w-]+:\s*$)", yml):
    code = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("#"))
    if re.search(r"suitemap\.py (run|shard)\b", code):
        named = re.search(r"(?m)^    name: (.+?)\s*$", code)
        emit.add(named.group(1) if named else block.split(":", 1)[0].strip())
check("the jobs of tests.yml that run suites, so can write the flaky warning, are the listed ones", emit == NOTE_JOBS, sorted(emit ^ NOTE_JOBS))

# [final]
print(("ok" if not fails else "FAILED") + f": suitemap flaky scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
