"""Scenario test for release.sh --repo: releasing another repository by that repository's own release.toml.
No network, no real gh, git, systemd or deploy: release.sh is copied into a temp dir beside stubs (tests/_release_harness.py), and the other repository is a throwaway folder beside it with its own
release.toml and deploy.sh.

A release of that folder merges, runs its deploy check and its deploy there, and records the last good commit in its state folder; the unit is named by its unit_prefix and runs a copy of the engine.
A release.toml that cannot be read, or asks for what the engine does only for its own repository, stops everything and says so in the PR's release log.

    tests/run-suite release_repo        → exit 0 / 1"""
import os, pathlib, re, shlex, subprocess, sys, time
import _scratch
from _release_harness import BASE, ENV0, GOOD, HEADSHA, LATER, MERGE, NEWER, STACK, check, check_run, dirs, enqueues, fast, finish, matrix_rollup, scenario

os.environ["RELEASE_SUITE_PAR"] = "1"          # nothing here is started ahead: some runs continue one folder

TOML = """[repo]
name = "salamander"
unit_prefix = "salamander-release-"
state_dir = "@DIR@/releases"
tests_check = ["suites", "lint"]

[report]
to = "projects/demo-other"

[wait]
checks_s = 2700
poll_s = 60
queue_s = 7200
orphan_queued_s = 1800
lock_s = 900

[merge]
mode = "auto"
start_max = 4
host_mq = false

[review]
codex = false

[deploy]
cmd = "./deploy.sh"
check_cmd = "./deploy.sh --check"
per_batch = true
ssh = ""
last_good_copy = false
running_notice = false

[session]
enabled = false

[snapshot_mend]
enabled = false

[warm]
cmd = ""
"""
def read(s, rel): return (s["dir"] / rel).read_text() if (s["dir"] / rel).exists() else ""
def exists(s, rel): return (s["dir"] / rel).exists()
def nothing(s): return not enqueues(s) and not exists(s, "deployed") and not exists(s, "started")
def green(m): return "| --release | green |" in m

# ---------------------------------------------------------------- one release, end to end
s = fast("repo-run", other=TOML)
other = str(s["dir"] / "other")
check("repo: the release ends well", s["rc"] == 0, (s["rc"], s["out"], s["log"]))
check("repo: it releases the folder's repository", f"release of PR #23 starts in {other} (example-owner/salamander)" in s["log"], s["log"])
check("repo: the PR is enqueued", bool(enqueues(s)), s["gh"])
check("repo: the folder's deploy check ran there", read(s, "checks").split() == [other], (read(s, "checks"), s["log"]))
check("repo: the folder's deploy ran, not the engine's", exists(s, "deployed") and not exists(s, "engine-deployed"), s["log"])
check("repo: the deploy lock was held", read(s, "lock_during").strip() == "held", s["log"])
check("repo: the last good commit is recorded in its state folder", read(s, "releases/last-good").strip() == MERGE, (read(s, "releases/last-good"), s["log"]))
check("repo: no server box is touched", not exists(s, "ssh.log"), read(s, "ssh.log"))
check("repo: the report goes to its own page", s["msgs"] and all("projects/demo-other" in m for m in s["msgs"]), s["msgs"])
check("repo: the report is green and claims no health check (the check_cmd here runs before the merge)", len(s["msgs"]) == 1 and green(s["msgs"][0]) and "healthz" not in s["msg"], s["msgs"])
check("repo: no stackshot-only step ran", not exists(s, "sala.log") and "suitemap warm: started" not in s["log"], (read(s, "sala.log"), s["log"]))

s = fast("repo-check-fails", other=TOML, check_rc="1")
check("repo: a failing deploy check stops before the merge", s["rc"] != 0 and not enqueues(s) and not exists(s, "deployed") and "FAILED at deploy check" in s["log"], (s["rc"], s["log"]))

s = fast("repo-check-missing", other=TOML.replace('["suites", "lint"]', '["suites", "web"]').replace("checks_s = 2700", "checks_s = 120"))
check("repo: every check of tests_check must be reported", s["rc"] != 0 and not enqueues(s), (s["rc"], s["log"]))

# ---------------------------------------------------------------- the queue, the unit and its copy of the engine
q = scenario("repo-queue", raw=["queue", "23"], units="", other=TOML)
args = read(q, "started-args")
copy = q["dir"] / "releases/engine/salamander-release-23"
check("queue: the unit has the repository's name", "--unit salamander-release-23 " in args, (q["out"], args))
check("queue: the unit works in the repository", f"WorkingDirectory={q['dir'] / 'other'} " in args, args)
check("queue: the unit runs a copy of the engine, told the repository", f"{copy}/release.sh --repo {q['dir'] / 'other'} --run 23" in args, args)
check("queue: the unit knows where the engine lives", f"--setenv=RELEASE_ENGINE_LIVE={q['dir'] / 'box'}" in args, args)
check("queue: the copy is the engine as it was", (copy / "release.sh").exists() and (copy / "release.sh").read_text() == (q["dir"] / "box/release.sh").read_text() and (copy / "tools/release_config.py").exists(), list(copy.glob("*")))
if (copy / "release.sh").exists():
    s = fast("repo-queue", other=TOML, reuse=q, frozen="releases/engine/salamander-release-23", extra={"RELEASE_ENGINE_LIVE": str(q["dir"] / "box")})
    check("queue: the copy releases the PR: deploy and last good commit", s["rc"] == 0 and exists(s, "deployed") and read(s, "releases/last-good").strip() == MERGE, (s["rc"], s["out"], s["log"]))

# ---------------------------------------------------------------- what stops it
for name, toml in (("no file", ""), ("not TOML", "[deploy\n"), ("an unknown key", TOML + "\nnope = 1\n")):
    s = scenario("repo-unreadable", raw=["23"], units="", other=toml)
    log = read(s, "home/.local/state/other/releases/pr-23.log")
    check(f"unreadable ({name}): nothing starts", s["rc"] != 0 and nothing(s), (s["rc"], s["out"]))
    check(f"unreadable ({name}): the PR's release log says why", "release.toml could not be read" in log, (log, s["out"]))
s = scenario("repo-unreadable-run", other="")
check("unreadable: a unit's own run stops too", s["rc"] != 0 and nothing(s) and "release.toml could not be read" in read(s, "home/.local/state/other/releases/pr-23.log"), (s["rc"], s["out"]))

for name, toml, key in (("a server box", TOML.replace('ssh = ""', 'ssh = "host:somewhere"'), "deploy.ssh"),
                        ("no ssh key", TOML.replace('ssh = ""\n', ""), "deploy.ssh"),
                        ("the session steps", TOML.replace("[session]\nenabled = false", "[session]\nenabled = true"), "session.enabled"),
                        ("the engine's own mend", TOML.replace("[snapshot_mend]\nenabled = false", "[snapshot_mend]\nenabled = true"), "snapshot_mend.list")):
    s = scenario("repo-refused", raw=["23"], units="", other=toml)
    log = read(s, "releases/pr-23.log")
    check(f"refused ({name}): nothing starts and the log names the key", s["rc"] != 0 and nothing(s) and "STOPPED" in log and key in log, (s["rc"], s["out"], log))

# ---------------------------------------------------------------- another repository never takes the engine's own state folder or unit names
OWN = "home/.local/state/stackshot/releases"   # where the engine's own releases are with no host file
def wrote_in(s, rel): return sorted(p.name for p in (s["dir"] / rel).rglob("*")) if (s["dir"] / rel).exists() else []
bare = TOML.replace('unit_prefix = "salamander-release-"\n', "").replace('state_dir = "@DIR@/releases"\n', "")
for name, toml, key, kw in (
        ("its unit prefix", TOML.replace('"salamander-release-"', '"stackshot-release-"'), "repo.unit_prefix", {}),
        ("its name alone", bare.replace('name = "salamander"', 'name = "stackshot"'), "repo.", {}),
        ("its name, a unit prefix of its own", TOML.replace('name = "salamander"', 'name = "stackshot"').replace('state_dir = "@DIR@/releases"\n', ""), "repo.state_dir", {}),
        ("its configured state folder, spelled another way", TOML.replace("@DIR@/releases", "@DIR@/x/../engine-state/"), "repo.state_dir", {}),
        ("a link to its state folder", TOML.replace("@DIR@/releases", "@DIR@/link"), "repo.state_dir", {"link": True})):
    d = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-own-")); dirs.append(d); (d / "engine-state").mkdir()
    if kw.get("link"): (d / "link").symlink_to(d / "engine-state")
    s = scenario("repo-own", raw=["23"], units="", other=toml, reuse={"dir": d})
    check(f"own ({name}): refused, naming the key, and nothing starts", s["rc"] != 0 and nothing(s) and "STOPPED" in s["out"] and key in s["out"], (s["rc"], s["out"]))
    check(f"own ({name}): nothing is written in the engine's state folders", not wrote_in(s, "engine-state") and not wrote_in(s, OWN), (wrote_in(s, "engine-state"), wrote_in(s, OWN)))
    check(f"own ({name}): the reason is still in a release log of the PR", any("STOPPED" in p.read_text() for p in d.rglob("pr-23.log")), s["out"])

for name, folder, kw in (("a second clone named as the engine's", "stackshot", {}), ("the folder the engine's host file names", "other", {"engine_state": "@DIR@/home/.local/state/other/releases"})):
    s = scenario("repo-clone", raw=["23"], units="", other="[deploy\n", other_name=folder, **kw)
    mine = f"home/.local/state/{folder}/releases"
    check(f"unreadable in {name}: nothing is written in the engine's state folder", s["rc"] != 0 and nothing(s) and not wrote_in(s, mine) and not wrote_in(s, OWN), (s["out"], wrote_in(s, mine)))
    logs = [p for p in s["dir"].rglob("pr-23.log") if "release.toml could not be read" in p.read_text()]
    check(f"unreadable in {name}: the PR's release log is beside it, and the output names it", len(logs) == 1 and str(logs[0]) in s["out"], (logs, s["out"]))

# ---------------------------------------------------------------- the real engine's copy runs: its client and config load from the copied files alone
real = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-copy-")); dirs.append(real)
fn = re.search(r"(?ms)^engine_for_unit\(\) \{.*?^\}\n", (pathlib.Path(STACK) / "release.sh").read_text())
if fn:
    r = subprocess.run(["bash", "-c", fn[0] + 'OTHER=1; ENGINE="$1"; LOGDIR="$2"; HERE=/nowhere; engine_for_unit u', "_", STACK, str(real)], capture_output=True, text=True)
    c = real / "engine/u"
    env = {**ENV0, "HOME": str(real)}
    a = subprocess.run([sys.executable, str(c / "stackshot/fleet/client.py"), "--help"], cwd=str(real), env=env, capture_output=True, text=True)
    b = subprocess.run([sys.executable, str(c / "stackshot/core/config.py"), "state", "releases"], cwd=str(real), env=env, capture_output=True, text=True)
    check("copy: the client and the config of the copied engine load", r.returncode == 0 and "puller.py" in a.stdout and "Traceback" not in a.stderr and b.returncode == 0, (r.stderr, a.stderr[-300:], b.stderr[-300:]))   # the client exits 1 after its help
else:
    check("copy: release.sh has engine_for_unit", False)

# ---------------------------------------------------------------- a rollback is reported only when the checkout moved there; [deploy] rollback_cmd
def with_deploy(line): return TOML.replace('cmd = "./deploy.sh"\n', f'cmd = "./deploy.sh"\n{line}\n', 1)
def with_repo(line): return TOML.replace('[repo]\n', f'[repo]\n{line}\n', 1)
BROKE = dict(merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE)   # the deploy moves the checkout, then fails
RB = with_deploy('rollback_cmd = "./deploy.sh --rollback"')
s = fast("repo-rb-cmd", other=RB, **BROKE)
check("rollback_cmd: a failed deploy is rolled back with it, told the target", s["rc"] == 1 and read(s, "deploy_args").splitlines() == ["", "--rollback"] and s["deploys"] == [MERGE, f"rollback {GOOD}"] and "rolled back to 600d000" in s["msg"], (read(s, "deploy_args"), s["deploys"], s["msg"]))
s = fast("repo-rb-noop", other=TOML, rollback_noop="1", **BROKE)
check("rollback after a failed deploy: a command that exits 0 and moves nothing is reported as failed", s["rc"] == 1 and "the rollback to 600d000 FAILED" in s["msg"] and "rolled back to" not in s["msg"] + s["log"], (s["msg"], s["log"][-600:]))
s = fast("repo-rb-main-noop", other=RB, merge="ok", main="fail", heads=NEWER, rollback_noop="1")
check("rollback after main's tests failed: the same, FAILED at rollback with the command to run by hand", s["rc"] == 1 and "FAILED at rollback" in s["msg"] and "rolled back to" not in s["msg"] + s["log"] and "./deploy.sh --rollback" in s["msg"], (s["msg"], s["log"][-600:]))
s = fast("repo-rb-main-cmd", other=RB, merge="ok", main="fail", heads=NEWER)
check("rollback after main's tests failed: rollback_cmd runs and the move is reported", s["rc"] == 1 and read(s, "deploy_args").splitlines() == ["--rollback"] and "FAILED at main's tests: rolled back to 600d000" in s["msg"], (read(s, "deploy_args"), s["msg"]))

# ---------------------------------------------------------------- the queue file is not the `queue` folder another release script left
s = scenario("repo-queue-olddir", raw=["queue", "23"], units="", other=TOML, files={"releases/queue/pr-9": ""})
check("queue: with an old `queue` folder in the state folder, the PR is queued and its release starts", s["rc"] == 0 and "--run 23" in read(s, "started-args") and read(s, "releases/release-queue").split() == ["23"], (s["rc"], s["out"], read(s, "started-args")))
check("queue: the old folder is left as it was", sorted(p.name for p in (s["dir"] / "releases/queue").iterdir()) == ["pr-9"], sorted(p.name for p in (s["dir"] / "releases/queue").iterdir()))

# ---------------------------------------------------------------- [repo] main_step
NOSTEP = with_repo('main_step = ""')
s = fast("repo-nostep", other=NOSTEP, merge="ok", main="lateabsent")   # a green run of main with no step results
check('main_step = "": a green run of main passes on its conclusion, with no wait for a step', s["rc"] == 0 and read(s, "releases/last-good").strip() == MERGE and "step results" not in s["log"], (s["rc"], s["log"][-600:]))
s = fast("repo-nostep-red", other=NOSTEP, merge="ok", main="fail", heads=NEWER)
check('main_step = "": a failed run of main still rolls back', s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], s["msg"])
s = fast("repo-step-named", other=with_repo('main_step = "save the map"'), merge="ok", main="savefail", heads=NEWER)
check("main_step: the named step decides", s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], s["msg"])

# ---------------------------------------------------------------- [deploy] env
s = fast("repo-env", other=with_deploy('env = ["SALA_DEPLOY_LOCK_WAIT=900", "SALA_RELEASE_RUN=1"]'), **BROKE)
check("deploy env: the deploy and its rollback both see it", read(s, "deploy_env").splitlines() == ["900 1", "900 1"], read(s, "deploy_env"))

# ---------------------------------------------------------------- a rollback to a short last-good, and the by-hand command
s = fast("repo-rb-short", other=TOML, merge="ok", main="fail", heads=NEWER, lastgood=GOOD[:7], rolled_head=GOOD,
         history=",".join([GOOD[:7], GOOD, BASE, HEADSHA, MERGE, LATER, NEWER]))   # the stub's history is matched by name, so the short one is listed too
check("rollback: a 7-character last-good that the checkout reaches counts as rolled back", s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], (s["msg"], s["log"][-600:]))
QUOTED = "true 'two words'"
s = fast("repo-rb-quote", other=with_deploy(f'rollback_cmd = "{QUOTED}"'), rollback_noop="1", **BROKE)
by_hand = "bash -c '" + QUOTED.replace("'", "'\\''") + "'"
check("rollback_cmd with a single quote: the by-hand command in the report pastes into a shell as written", shlex.split(by_hand) == ["bash", "-c", QUOTED] and by_hand in s["msg"], (by_hand, s["msg"]))

# ---------------------------------------------------------------- the deploy pause: [deploy] hold_until_resume
HOLD = with_deploy("hold_until_resume = true")
s = fast("repo-refusal", other=HOLD, merge="ok", deploy_fail="1")
check("hold: a deploy that never moved the checkout is reported, and deploys are not paused", s["rc"] == 1 and "FAILED at deploy" in s["msg"] and "healthz did not answer" in s["msg"] and "deploys are not paused" in s["msg"] and s["dpaused"] == "", (s["rc"], s["msg"], s["dpaused"]))
s = fast("repo-move-restore", other=HOLD, merge="ok", deploy_fail="1", move_restore="1")
check("hold: a deploy that moved the checkout and put it back itself pauses deploys", s["rc"] == 1 and "failed at deploy" in s["dpaused"] and "half done" in s["msg"] and "deploys are not paused" not in s["msg"] + s["log"], (s["rc"], s["msg"], s["dpaused"]))
s = fast("repo-no-reflog", other=HOLD, merge="ok", deploy_fail="1", no_reflog="1")
check("hold: with no reflog to read, an unmoved HEAD proves nothing, so deploys pause", s["rc"] == 1 and "failed at deploy" in s["dpaused"], (s["rc"], s["msg"], s["dpaused"]))
PAUSE = "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"
s = fast("repo-paused", other=HOLD, merge="ok", files={"releases/deploy.paused": PAUSE})
check("hold: a later release merges and does not deploy past the pause", s["rc"] == 1 and not s["deploys"] and bool(enqueues(s)) and "FAILED at deploy paused" in s["msg"] and "deploy --resume" in s["msg"] and s["dpaused"] == PAUSE, (s["rc"], s["deploys"], s["msg"], s["dpaused"]))
r = scenario("repo-paused-resume", raw=["deploy", "--resume"], units="", other=HOLD, reuse=s)
check("hold: deploy --resume lifts it", r["rc"] == 0 and r["dpaused"] == "" and "deploys resumed" in r["out"], (r["rc"], r["out"]))
s = fast("repo-nohold-refusal", other=TOML, merge="ok", deploy_fail="1")
check("no hold (the default): any failed deploy pauses, as before", s["rc"] == 1 and "failed at deploy" in s["dpaused"], (s["rc"], s["msg"], s["dpaused"]))
s = fast("repo-nohold-paused", other=TOML, merge="ok", files={"releases/deploy.paused": PAUSE})
check("no hold: a later release deploys past an older pause and clears it", s["rc"] == 0 and bool(s["deploys"]) and s["dpaused"] == "", (s["rc"], s["deploys"], s["msg"], s["dpaused"]))

# ---------------------------------------------------------------- [merge] retry_failed_checks: one more try after the merge group failed its checks
RETRY = TOML.replace("host_mq = false", "host_mq = false\nretry_failed_checks = true")
DROP = dict(merge="ok", gq_reason="failed_checks")
REMOVED = "queued,open,open,open,open,open"   # the reads wait_merged makes before it believes the PR left the queue
THEN_MERGED = REMOVED + ",queued,merged"
s = fast("repo-retry", other=RETRY, gq=THEN_MERGED, **DROP)
check("retry: queued again on the same head, merged and deployed", s["rc"] == 0 and len(enqueues(s)) == 2 and enqueues(s)[0] == enqueues(s)[1] and exists(s, "deployed"), (s["rc"], enqueues(s), s["log"]))
check("retry: the report says so and names the failed run", "queued twice: the first merge group failed its required checks (run 4242, failed jobs: suites)" in s["msg"], s["msg"])
check("retry: the report is delivered, not green: a merge group failed", len(s["msgs"]) == 1 and not green(s["msg"]), s["msgs"])
s = fast("repo-retry-matrix", other=RETRY, gq=THEN_MERGED, checks="pass,matrix", rollup=matrix_rollup(check_run("main shard 0")), **DROP)
check("retry: a replaced unexpanded matrix row among the PR's checks does not make them red", s["rc"] == 0 and len(enqueues(s)) == 2 and exists(s, "deployed"), (s["rc"], enqueues(s), s["msg"]))
s = fast("repo-retry-off", other=TOML, gq=THEN_MERGED, **DROP)
check("retry: off by default", s["rc"] == 1 and len(enqueues(s)) == 1 and not exists(s, "deployed"), (s["rc"], enqueues(s), s["log"]))
s = fast("repo-retry-twice", other=RETRY, gq=REMOVED + ",queued,open", **DROP)
check("retry: never a second one", s["rc"] == 1 and len(enqueues(s)) == 2 and not exists(s, "deployed") and "twice, the second time after the one retry" in s["msg"], (s["rc"], enqueues(s), s["msg"]))
for name, kw, said in (("no job of the group failed", dict(groupfail="none"), "no failed job on a merge group built from the queued head"),
                       ("the group is not of this head", dict(group_parent="f00d" * 10), "no failed job on a merge group built from the queued head"),
                       ("the PR is a draft", dict(draft="1"), "the PR is a draft")):
    s = fast("repo-retry-no", other=RETRY, gq=THEN_MERGED, **DROP, **kw)
    check(f"retry: none when {name}", s["rc"] == 1 and len(enqueues(s)) == 1 and "not queued again" in s["msg"] and said in s["msg"], (s["rc"], enqueues(s), s["msg"]))
s = fast("repo-retry-conflict", other=RETRY, gq=THEN_MERGED, merge="ok", gq_reason="merge_conflict")
check("retry: only for failed checks, never a conflict", s["rc"] == 1 and len(enqueues(s)) == 1, (s["rc"], enqueues(s), s["msg"]))

# ---------------------------------------------------------------- [snapshot_mend] list: a conflict is mended by the repository's own list
stub = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-regen-")); dirs.append(stub)
(stub / "snapshot_regen.py").write_text('import os, sys\nopen(os.environ["RT_DIR"] + "/regen.log", "a").write(" ".join(sys.argv[1:]) + "\\n")\nprint(os.environ["RT_REGEN"])\n')
MEND = TOML.replace("[snapshot_mend]\nenabled = false", '[snapshot_mend]\nenabled = true\nlist = ".github/single-writer-files"').replace('["suites", "lint"]', '["suites"]')
H1 = "d00d1000000000000000000000000000000000d1"
s = fast("repo-mend", other=MEND, merge="ok", mergeable="CONFLICTING,UNKNOWN,MERGEABLE", prheads=f"{HEADSHA},{H1},{H1}", regen=f"pushed {H1}", checks="pass,pending,pass", extra={"RELEASE_SNAPSHOT_REGEN": str(stub / "snapshot_regen.py")})
check("mend: the helper is given the repository's list, and the new head is merged", s["rc"] == 0 and read(s, "regen.log").splitlines() == [f"--repo {s['dir']}/other --branch=agent/topic --head {HEADSHA} --list=.github/single-writer-files"]
      and enqueues(s) == [f"id=PRNODE23 h={H1}"], (s["rc"], read(s, "regen.log"), enqueues(s), s["log"]))
check("mend: the report says so", "a merge conflict in generated files was mended" in s["msg"], s["msg"])
s = fast("repo-mend-off", other=TOML, merge="ok", mergeable="CONFLICTING", regen=f"pushed {H1}", extra={"RELEASE_SNAPSHOT_REGEN": str(stub / "snapshot_regen.py")})
check("mend: off by default", s["rc"] == 1 and not enqueues(s) and not exists(s, "regen.log"), (s["rc"], read(s, "regen.log"), s["log"]))

# ---------------------------------------------------------------- [deploy] after_cmd
AFTER = with_deploy('after_cmd = "echo \\"$RELEASE_PR $RELEASE_COMMIT [$RELEASE_CHANGED]\\" >> \\"$RT_DIR/after.txt\\""')
s = fast("repo-after", other=AFTER, merge="ok", changed="web, server")
check("after_cmd: runs after the deploy, told the PR, the commit and what changed", s["rc"] == 0 and read(s, "after.txt") == f"23 {MERGE} [web, server]\n", (s["rc"], read(s, "after.txt"), s["log"], read(s, "releases/after-23.log")))
check("after_cmd: one that ends well adds no message, and the report stays green", len(s["msgs"]) == 1 and green(s["msgs"][0]), s["msgs"])
check("after_cmd: in a unit of its own", "--unit after-deploy-salamander-release-23-" in read(s, "sysrun-after.log") and read(s, "sysrun-after.log").rstrip().endswith("--after"), read(s, "sysrun-after.log"))
s = fast("repo-after-nounit", other=AFTER, merge="ok", changed="nothing", after_sysrun="fail")
for _ in range(200):
    if read(s, "after.txt").endswith("\n"): break
    time.sleep(0.05)
check("after_cmd: with no user manager it is started detached, and runs when nothing changed too", s["rc"] == 0 and read(s, "after.txt") == f"23 {MERGE} [nothing]\n", (s["rc"], read(s, "after.txt"), s["log"]))
s = fast("repo-after-failed", other=AFTER, merge="ok", deploy_fail="1")
check("after_cmd: not run after a failed deploy", s["rc"] == 1 and not exists(s, "after.txt") and not exists(s, "sysrun-after.log"), (s["rc"], s["log"]))
s = fast("repo-after-crash", other=with_deploy('after_cmd = "exit 7"'), merge="ok", changed="web")
told = [m for m in s["msgs"] if "after_cmd" in m]
check("after_cmd: one that fails is reported, in a message that is not green, with its exit status and its log", s["rc"] == 0 and len(told) == 1 and "PR #23" in told[0] and "FAILED (exit 7)" in told[0] and "releases/after-23.log" in told[0] and not green(told[0]), (s["rc"], s["msgs"], read(s, "releases/after-23.log")))
# a file where the engine's copies go, so the copy for the after-deploy unit cannot be made. quiet_unchanged must not swallow it
s = fast("repo-after-nostart", other=AFTER.replace('to = "projects/demo-other"', 'to = "projects/demo-other"\nquiet_unchanged = true'), merge="ok", changed="nothing", files={"releases/engine": "not a folder\n"})
check("after_cmd: one that cannot be started is said in the report, which is then not green", s["rc"] == 0 and len(s["msgs"]) == 1 and "[deploy] after_cmd was NOT started" in s["msg"] and not green(s["msg"]), (s["rc"], s["msgs"], s["log"]))

# ---------------------------------------------------------------- --merged
s = fast("repo-merged-open", other=TOML, raw=["--run", "--merged", "23"], merge="ok")
check("--merged: an open PR is never merged", s["rc"] == 1 and not enqueues(s) and not exists(s, "deployed") and "not merged (--merged" in s["log"], (s["rc"], enqueues(s), s["log"]))
s = fast("repo-merged", other=TOML, raw=["--run", "--merged", "23"], viewstate="MERGED")
check("--merged: a merged PR is deployed", s["rc"] == 0 and not enqueues(s) and exists(s, "deployed"), (s["rc"], s["log"]))
s = scenario("repo-merged-start", raw=["--merged", "23"], units="", other=TOML)
check("--merged: its unit is told", s["rc"] == 0 and "--run --merged 23" in read(s, "started-args") and "deploys PR #23, which must be merged already (--merged), picks" in s["out"] and "enqueues" not in s["out"], (s["rc"], s["out"], read(s, "started-args")))
s = scenario("repo-start", raw=["23"], units="", other=TOML)
check("start: the message of a plain release", s["rc"] == 0 and "enqueues PR #23 in the merge queue when its checks pass, deploys what GitHub merges, picks" in s["out"], (s["rc"], s["out"]))

# ---------------------------------------------------------------- [wait] no_checks_grace_s
GRACE = TOML.replace("lock_s = 900", "lock_s = 900\nno_checks_grace_s = 120")
NORUN = dict(viewstate="MERGED", runs="[]", extra={"RELEASE_CAP_MAIN": "600"})
s = fast("repo-grace", other=GRACE, headruns="0", **NORUN)
check("grace: a merge commit with no workflow run is deployed after the grace", s["rc"] == 0 and exists(s, "deployed") and "no workflow run on 0106c0d after 2 min" in s["log"] and "no workflow ran on the merge commit" in s["msg"], (s["rc"], s["log"][-900:]))
check("grace: the report is delivered, not green: nothing tested the commit", len(s["msgs"]) == 1 and not green(s["msg"]), s["msgs"])
check("grace: the report does not say the deploy waited for main's tests", "waited for main's tests" not in s["msg"] and "no test of main was waited for" in s["msg"], s["msg"])
check("grace: it is not recorded as the last good commit", read(s, "releases/last-good").strip() == GOOD, read(s, "releases/last-good"))
for name, toml, runs in (("off by default", TOML, "0"), ("the commit has a workflow run", GRACE, "1"), ("the runs cannot be counted", GRACE, "fail")):
    s = fast("repo-grace-no", other=toml, headruns=runs, **NORUN)
    check(f"grace: nothing is deployed when {name}", s["rc"] == 1 and not exists(s, "deployed"), (s["rc"], s["log"][-900:]))

# ---------------------------------------------------------------- [report] quiet_unchanged
QUIET = TOML.replace('to = "projects/demo-other"', 'to = "projects/demo-other"\nquiet_unchanged = true')
s = fast("repo-quiet", other=QUIET, merge="ok", changed="nothing")
check("quiet: a deploy that changed nothing sends no message", s["rc"] == 0 and exists(s, "deployed") and not s["msgs"] and "no message: the deploy changed nothing" in s["log"], (s["rc"], s["msgs"], s["log"]))
for name, toml, kw in (("something changed", QUIET, dict(changed="web")), ("the deploy does not say", QUIET, {}), ("off by default", TOML, dict(changed="nothing"))):
    s = fast("repo-quiet-no", other=toml, merge="ok", **kw)
    check(f"quiet: the report goes out when {name}", s["rc"] == 0 and len(s["msgs"]) == 1, (s["rc"], s["msgs"]))
s = fast("repo-quiet-failed", other=QUIET, merge="ok", changed="nothing", deploy_fail="1")
check("quiet: a failed deploy is reported whatever it said", s["rc"] == 1 and "FAILED at deploy" in s["msg"], (s["rc"], s["msg"]))
HELD = QUIET.replace('cmd = "./deploy.sh"\n', 'cmd = "./deploy.sh"\nhold_until_resume = true\n', 1)
s = fast("repo-quiet-held", other=HELD, merge="ok", changed="nothing", files={"releases/deploy.paused": "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"})
check("quiet: a release held by a deploy pause is reported", s["rc"] == 1 and not s["deploys"] and "FAILED at deploy paused" in s["msg"], (s["rc"], s["msg"]))

# ---------------------------------------------------------------- the engine's own repository
own =pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-self-")); dirs.append(own)
s = fast("repo-self", raw=["--repo", str(own / "box"), "--run", "23"], reuse={"dir": own})
check("self: --repo naming the engine's own folder releases as without it", s["rc"] == 0 and "(example-owner/stackshot)" in s["log"] and exists(s, "deployed"), (s["rc"], s["out"], s["log"]))
check("self: the engine's own report still says healthz ok, which its deploy.sh waits for", "healthz ok" in s["msg"], s["msg"])
finish()
