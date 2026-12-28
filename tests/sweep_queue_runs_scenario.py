"""tests/sweep_queue_runs_scenario.py - tools/sweep_queue_runs.py and its call in release.sh.

Checked with a fake `gh` first on PATH in a scratch folder (no network, no real GitHub; fake data: a repository acme/widgets):

  a  the ref list cannot be read (gh fails, the answer is not JSON, not a list, a page that is not a list): nothing is cancelled, exit 1
  b  only runs of event merge_group are touched: a pull_request or push run on a queue-named branch that is not live stays
  c  only a head branch starting gh-readonly-queue/ is touched: a merge_group run of another branch stays
  d  a run whose branch is live is never cancelled; a finished run is not either
  e  the runs are listed BEFORE the refs (an entry made in between has its branch in the ref list)
  f  --dry-run cancels nothing and says what it would
  g  a dead run is cancelled, one `cancel <id> <branch>` line each and a summary; a failed cancel is exit 1 and the others still go
  i  a run younger than 10 minutes by its createdAt (or with no readable createdAt) is never cancelled
  j  an empty live ref list that gh answered cancels nothing when unfinished queue runs exist, and says so in one line
  k  the cancel is the force-cancel endpoint, never the plain one; the run list is capped at the 100 the docs name
  h  release.sh's sweep_queue is soft: a sweep that fails, hangs up or prints nothing returns 0 and logs one line; one that cancels logs the summary;
     an empty RELEASE_SWEEP_QUEUE runs nothing; a release waiting on the merge queue starts the checkout's sweep, or the program RELEASE_SWEEP_QUEUE names

    tests/run-suite sweep_queue_runs      -> exit 0 / 1"""
import datetime, json, os, pathlib, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
os.environ["RELEASE_SUITE_PAR"] = "1"   # the release harness starts no run ahead: this suite is not a list of its calls
import _scratch
from _release_harness import dirs, scenario

T = pathlib.Path(_scratch.mkdtemp(prefix="sweepq-"))
TOOL = os.path.join(STACK, "tools", "sweep_queue_runs.py")
BIN = T / "bin"; BIN.mkdir()
STATE = T / "state"; STATE.mkdir()
ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


# the fake gh: runs.json / refs.json in $FAKE_STATE are the answers (refs.json is the text printed, as is), every call is one line in calls.log
(BIN / "gh").write_text('''#!/usr/bin/env python3
import os, sys
S = os.environ["FAKE_STATE"]; a = sys.argv[1:]
def rd(n):
    return open(os.path.join(S, n)).read()
open(os.path.join(S, "calls.log"), "a").write(" ".join(a) + "\\n")
if a[:2] == ["run", "list"]:
    sys.stdout.write(rd("runs.json")); sys.exit(0)
if a[0] == "api" and "matching-refs" in " ".join(a):
    if os.path.exists(os.path.join(S, "refs.fail")):
        print("HTTP 502", file=sys.stderr); sys.exit(1)
    sys.stdout.write(rd("refs.json")); sys.exit(0)
if a[0] == "api" and a[1:3] == ["-X", "POST"] and (a[3].endswith("/cancel") or a[3].endswith("/force-cancel")):
    rid = a[3].split("/")[-2]
    if rid in os.environ.get("FAKE_CANCEL_FAIL", "").split(","):
        print("HTTP 409", file=sys.stderr); sys.exit(1)
    open(os.path.join(S, "cancelled.log"), "a").write(rid + "\\n"); sys.exit(0)
sys.exit(9)
''')
os.chmod(BIN / "gh", 0o755)

Q = "gh-readonly-queue/main/pr-"
LIVE = Q + "10-aaa"; OLD1 = Q + "10-bbb"; OLD2 = Q + "11-ccc"


def ago(minutes):
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(i, branch, status="in_progress", event="merge_group", created=None):
    return {"databaseId": i, "headBranch": branch, "status": status, "event": event, "createdAt": created or ago(60)}


RUNS = [
    run(1, LIVE),                                  # live: stays
    run(2, OLD1),                                  # dead: cancelled
    run(3, OLD2, "queued"),                        # dead: cancelled
    run(4, OLD1, "completed"),                     # finished: stays
    run(5, OLD1, event="pull_request"),            # not merge_group: stays
    run(6, OLD1, event="push"),                    # not merge_group: stays
    run(7, "feature/x"),                           # not a queue branch: stays
    run(8, "main"),                                # stays
    run(9, "x/" + Q + "1-z"),                      # prefix is not at the start: stays
    run(10, OLD2, "waiting"),                      # dead: cancelled
]
REFS = [[{"ref": "refs/heads/" + LIVE}]]


def go(runs=RUNS, refs=REFS, refs_text=None, refs_fail=False, args=(), extra_env=None):
    for f in ("calls.log", "cancelled.log", "refs.fail"):
        (STATE / f).unlink(missing_ok=True)
    (STATE / "runs.json").write_text(json.dumps(runs))
    (STATE / "refs.json").write_text(refs_text if refs_text is not None else json.dumps(refs))
    if refs_fail:
        (STATE / "refs.fail").write_text("")
    env = {**os.environ, "PATH": f"{BIN}:{os.environ['PATH']}", "FAKE_STATE": str(STATE), "HOME": str(T)}
    env.update(extra_env or {})
    r = subprocess.run([sys.executable, TOOL, "--repo", "acme/widgets", *args], capture_output=True, text=True, env=env, timeout=60)
    c = STATE / "cancelled.log"
    cancelled = sorted(c.read_text().split()) if c.exists() else []
    calls = (STATE / "calls.log").read_text().splitlines() if (STATE / "calls.log").exists() else []
    return r, cancelled, calls


# g + b + c + d: the dead merge_group runs of queue branches go, nothing else
r, cancelled, calls = go()
check("g: the dead runs 2, 3 and 10 are cancelled and no other", cancelled == ["10", "2", "3"], (cancelled, r.stderr))
check("g: exit 0", r.returncode == 0, (r.returncode, r.stderr))
check("g: one `cancel <id> <branch>` line per cancel", all(f"cancel {i} {b}" in r.stdout.splitlines() for i, b in ((2, OLD1), (3, OLD2), (10, OLD2))), r.stdout)
check("g: a summary line", "cancelled 3" in r.stdout.splitlines()[-1], r.stdout)
check("b: pull_request and push runs on a dead queue-named branch stay", not {"5", "6"} & set(cancelled), cancelled)
check("c: runs of other branches stay (feature, main, a prefix not at the start)", not {"7", "8", "9"} & set(cancelled), cancelled)
check("d: the live branch's run stays and so does a finished one", not {"1", "4"} & set(cancelled), cancelled)

# e: runs first, refs after
li = [i for i, c in enumerate(calls) if c.startswith("run list")]
ai = [i for i, c in enumerate(calls) if "matching-refs" in c]
check("e: the run list is read before the ref list", li and ai and li[0] < ai[0], calls)
check("e: the run list asks for event merge_group", any("--event merge_group" in c for c in calls), calls)

# a: refs unreadable, nothing is cancelled
for label, kw in (("gh fails", dict(refs_fail=True)), ("not JSON", dict(refs_text="<html>")), ("an object", dict(refs_text='{"message":"Not Found"}')),
                  ("a page that is not a list", dict(refs_text='[{"ref":"refs/heads/' + LIVE + '"}]')), ("a string", dict(refs_text='"x"')),
                  ("an entry with no ref", dict(refs_text='[[{"sha":"1"}]]')), ("a ref that is no queue branch", dict(refs_text='[[{"ref":"refs/heads/main"}]]'))):
    r, cancelled, calls = go(**kw)
    check(f"a: refs unreadable ({label}): nothing cancelled, exit 1", cancelled == [] and r.returncode == 1 and not any("POST" in c for c in calls), (cancelled, r.returncode, r.stderr))
# j: an empty list read properly may still be a transient empty read: with unfinished queue runs about, nothing is cancelled and one line says so
r, cancelled, calls = go(refs=[[]])
check("j: an empty live ref list with unfinished queue runs cancels nothing, exit 0", cancelled == [] and r.returncode == 0 and not any("POST" in c for c in calls), (cancelled, r.returncode, r.stderr))
check("j: ... and says so in one line", len(r.stdout.splitlines()) == 1 and "no live queue branch" in r.stdout and "nothing cancelled" in r.stdout, r.stdout)
r, cancelled, calls = go(refs=[[]], args=("--dry-run",))
check("j: the same under --dry-run: no `would cancel`, one line", "would cancel" not in r.stdout and len(r.stdout.splitlines()) == 1 and r.returncode == 0, r.stdout)
# an empty live list and no unfinished queue run: nothing to hold back, nothing to cancel, the usual summary
r, cancelled, calls = go(runs=[run(4, OLD1, "completed"), run(7, "feature/x")], refs=[[]])
check("j: an empty live list with no unfinished queue run is the usual summary, exit 0", cancelled == [] and r.returncode == 0 and "cancelled 0" in r.stdout, (cancelled, r.stdout))
# the run list unreadable: nothing cancelled either
r, cancelled, calls = go(runs={})
check("a: a run list that is not a list cancels nothing, exit 1", cancelled == [] and r.returncode == 1, (cancelled, r.returncode))

# i: the 10 minute grace, by createdAt as the run list gives it
def with_created(created):
    runs = [run(1, LIVE), run(2, OLD1, created=created), run(3, OLD2, "queued", created=created)]
    return go(runs=runs)


r, cancelled, calls = with_created(ago(2))
check("i: a dead run 2 minutes old is kept", cancelled == [], (cancelled, r.stdout))
r, cancelled, calls = with_created(ago(9))
check("i: a dead run 9 minutes old is kept", cancelled == [], (cancelled, r.stdout))
r, cancelled, calls = with_created(ago(11))
check("i: a dead run 11 minutes old is cancelled", cancelled == ["2", "3"], (cancelled, r.stdout))
r, cancelled, calls = go(runs=[run(1, LIVE), run(2, OLD1, created=ago(2)), run(3, OLD2, "queued", created=ago(30))])
check("i: young and old side by side: only the old one goes", cancelled == ["3"], (cancelled, r.stdout))
for label, created in (("missing", None), ("empty", ""), ("not a date", "yesterday"), ("a number", 12345), ("no zone", "2020-01-01T00:00:00")):
    rs = [run(1, LIVE), run(2, OLD1)]
    if created is None:
        del rs[1]["createdAt"]
    else:
        rs[1]["createdAt"] = created
    r, cancelled, calls = go(runs=rs)
    check(f"i: a createdAt that is {label} counts as young: kept, exit 0", cancelled == [] and r.returncode == 0, (cancelled, r.returncode, r.stderr))

# k: the force-cancel endpoint, and the run list cap the docs name
r, cancelled, calls = go()
posts = [c for c in calls if "POST" in c]
check("k: every cancel is the force-cancel endpoint", len(posts) == 3 and all(c.endswith("/actions/runs/%s/force-cancel" % c.split("/")[-2]) for c in posts), posts)
check("k: the run list is capped at 100 and the docs say newest 100", any("--limit 100" in c for c in calls) and "newest 100" in pathlib.Path(STACK, "docs", "development.md").read_text(), calls)

# f: dry run
r, cancelled, calls = go(args=("--dry-run",))
check("f: --dry-run cancels nothing and makes no POST", cancelled == [] and not any("POST" in c for c in calls) and r.returncode == 0, (cancelled, calls))
check("f: --dry-run says what it would cancel", "would cancel 2 " + OLD1 in r.stdout and "would cancel 3" in r.stdout, r.stdout)

# g: a failed cancel is exit 1 and the others still go
r, cancelled, calls = go(extra_env={"FAKE_CANCEL_FAIL": "2"})
check("g: a failed cancel is exit 1, the others are cancelled", r.returncode == 1 and cancelled == ["10", "3"], (r.returncode, cancelled, r.stderr))

# h: release.sh's sweep_queue, taken out of the script and run with the log functions stubbed
src = pathlib.Path(STACK, "release.sh").read_text()
a = src.index("sweep_queue() {"); b = src.index("\n}\n", a) + 3
fn = src[a:b]
LOG = T / "say.log"


def sweep(script_body, env_extra=None):
    LOG.unlink(missing_ok=True)
    # release.sh runs the sweep as `python3 <file>`: the fake is a python file that hands over to the shell body (so a body can exit, print or kill itself)
    body = T / "body.sh"; body.write_text(script_body)
    prog = T / "prog.py"; prog.write_text(f'import os\nos.execv("/bin/sh", ["sh", {str(body)!r}])\n')
    harness = (f'set -u\ntrace() {{ :; }}\nsay() {{ printf "%s\\n" "$*" >> {LOG}; }}\nREPO=acme/widgets\nSWEEP_QUEUE="${{SWEEP_QUEUE_TEST-{prog}}}"\n'
               f'{fn}\nsweep_queue; echo "rc=$?"\n')
    r = subprocess.run(["bash", "-c", harness], capture_output=True, text=True, env={**os.environ, **(env_extra or {})}, timeout=60)
    return r, (LOG.read_text().splitlines() if LOG.exists() else [])


# the wiring, on whole releases through the release harness: which program a release starts as its sweep while it waits on GitHub's merge queue
SWEPT = 'import os, sys\nopen(os.environ["RT_DIR"] + "/swept", "a").write("{name} " + " ".join(sys.argv[1:]) + "\\n")\nprint("cancel 2 b")\nprint("sweep_queue_runs: {name} ran, cancelled 1")\n'
(T / "unset.sh").write_text("unset RELEASE_SWEEP_QUEUE\n")   # the harness sets it empty (off); bash reads BASH_ENV before the script, so the release starts with it unset
(T / "other.py").write_text(SWEPT.format(name="other"))


def release_sweeps(name, extra):
    s = scenario(name, merge="ok", gq="queued,queued,merged", files={"box/tools/sweep_queue_runs.py": SWEPT.format(name="default")}, extra=extra)
    ran_as = (s["dir"] / "swept").read_text().splitlines() if (s["dir"] / "swept").exists() else []
    return s, ran_as


s, got = release_sweeps("sweep-default", {"BASH_ENV": str(T / "unset.sh")})
check("h: with RELEASE_SWEEP_QUEUE unset, a release waiting on the merge queue runs the checkout's tools/sweep_queue_runs.py for its repository, and logs what it says, before the PR is merged",
      s["rc"] == 0 and got and set(got) == {"default --repo example-owner/stackshot"} and "queue sweep: sweep_queue_runs: default ran" in s["log"] and s["log"].index("default ran") < s["log"].index("merged by the merge queue"), (s["rc"], got, s["log"][-1500:]))
s, got = release_sweeps("sweep-named", {"RELEASE_SWEEP_QUEUE": str(T / "other.py")})
check("h: RELEASE_SWEEP_QUEUE names another program, which runs in place of it", s["rc"] == 0 and got and set(got) == {"other --repo example-owner/stackshot"}, (s["rc"], got))
s, got = release_sweeps("sweep-off", {})
check("h: RELEASE_SWEEP_QUEUE empty turns the sweep off", s["rc"] == 0 and got == [], (s["rc"], got))
# one sweep per box every 3 min: release.sh's sweep_due against the stamp another release on the box left
a = src.index("sweep_due() {"); due_fn = src[a:src.index("\n}\n", a) + 3]
STAMP = T / "sweep.stamp"


def due(age=None, text=None):
    STAMP.unlink(missing_ok=True)
    if age is not None:
        text = f"{int(time.time()) - age}\n"
    if text is not None:
        STAMP.write_text(text)
    harness = f'set -u\nSWEEP_EVERY=180\nSWEEP_STAMP={STAMP}\n{due_fn}\nsweep_due; echo "first=$?"; sweep_due; echo "second=$?"\n'
    return subprocess.run(["bash", "-c", harness], capture_output=True, text=True, timeout=60).stdout.split()


for label, got, want in (("no stamp: the first release takes the turn, the next does not", due(), ["first=0", "second=1"]),
                         ("a sweep 60 s ago: not due", due(age=60), ["first=1", "second=1"]),
                         ("a sweep 200 s ago: due again, once", due(age=200), ["first=0", "second=1"]),
                         ("a stamp that is no number does not stop the sweep", due(text="junk\n"), ["first=0", "second=1"]),
                         ("a stamp from the future does not stop the sweep", due(age=-900), ["first=0", "second=1"])):
    check(f"h: {label}", got == want, got)


# the shared turn cannot be taken or recorded: the release still sweeps, on its own SWEEP_EVERY timer. A link into a missing folder fails to open for every user
def alone(stamp, hold=False):
    held = f'exec 8>>{stamp}.lock; flock -n 8\n' if hold else ""
    harness = (f'set -u\nSWEEP_EVERY=180\nSWEEP_STAMP={stamp}\nsweep_at=0\n{due_fn}\n{held}sweep_due; echo "first=$?"; sweep_due; echo "second=$?"\n'
               'sweep_at=$(($(date +%s) - 200)); sweep_due; echo "later=$?"\n')
    return subprocess.run(["bash", "-c", harness], capture_output=True, text=True, timeout=60).stdout.split()


(T / "no-stamp").symlink_to(T / "missing" / "x")
(T / "no-lock.lock").symlink_to(T / "missing" / "x")
(T / "dir-stamp").mkdir()
for label, name in (("a stamp that cannot be written", "no-stamp"), ("a lock that cannot be written", "no-lock"), ("a stamp path that is a directory", "dir-stamp")):
    got = alone(T / name)
    check(f"h: {label}: the release sweeps on its own timer, once per turn", got == ["first=0", "second=1", "later=0"], got)
got = alone(T / "held", hold=True)
check("h: a lock another release holds is no turn, and the release's own timer does not take one", got == ["first=1", "second=1", "later=1"], got)
r, say = sweep("#!/bin/sh\necho 'sweep_queue_runs: gh run failed' >&2\nexit 1\n")
check("h: a sweep that exits 1 is rc 0 and one log line", "rc=0" in r.stdout and len(say) == 1 and "queue sweep: exit 1" in say[0] and "release goes on" in say[0], (r.stdout, say))
r, say = sweep("#!/bin/sh\nkill -9 $$\n")
check("h: a sweep that is killed is rc 0 and one log line", "rc=0" in r.stdout and len(say) == 1, (r.stdout, say))
r, say = sweep("#!/bin/sh\nexit 127\n")
check("h: a sweep that is not runnable is rc 0 and one log line", "rc=0" in r.stdout and len(say) == 1, (r.stdout, say))
r, say = sweep("#!/bin/sh\necho 'cancel 2 b'\necho 'sweep_queue_runs: 3 read, cancelled 1'\n")
check("h: a sweep that cancels logs its summary", "rc=0" in r.stdout and say == ["queue sweep: sweep_queue_runs: 3 read, cancelled 1"], (r.stdout, say))
r, say = sweep("#!/bin/sh\necho 'sweep_queue_runs: 3 read, cancelled 0'\n")
check("h: a sweep that cancels nothing logs nothing", "rc=0" in r.stdout and say == [], (r.stdout, say))
r, say = sweep("#!/bin/sh\necho ran >> " + str(T / "ran.txt") + "\n", {"SWEEP_QUEUE_TEST": ""})
check("h: an empty RELEASE_SWEEP_QUEUE runs nothing", "rc=0" in r.stdout and not (T / "ran.txt").exists() and say == [], (r.stdout, say))

check("the tool is executable", os.access(TOOL, os.X_OK))
for d in dirs: shutil.rmtree(d, ignore_errors=True)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
