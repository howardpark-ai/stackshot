"""Scenario test for release.sh --run, second half: what comes after the merge (covering runs, the CI-run poller) and the release queue. Same setup as release_scenario.py:
no network, no real gh, git or deploy, release.sh copied into a temp dir beside stubs (tests/_release_harness.py).

Covering runs (section 14: three PRs merged close together; main cancelled two runs and every release waited for the tip's
queued run until it gave up): a release whose merge commit is M is satisfied by a passed main run on any commit that contains M (git merge-base
--is-ancestor), deployed at the newest such passed commit; a cancelled run is skipped; a run still queued or going is waited for; a failed run on a commit
that contains M fails the release, but one that comes after a pass on M or between M and it does not (the oldest failed commit decides, and the log names its
run); WAIT_MAIN counts from when a covering run starts, CAP_MAIN from the merge, and the last log line names both; the same rule for the deploy at the merge's watch
(main_green post): a cancelled run with a later passing one is not unknown, a cancelled run alone is unknown after the cap, a failing later commit with no pass
before it rolls back.

The CI-run poller (section 15): while it waits for the PR's checks and for main's run, release.sh first asks `salamander ci-runs <repo> --sha <sha> --max-age 120` (a fake
`salamander` on PATH here, never the host's). A fresh answer that lists a run of the commit still going (in progress or queued, or one run of several) makes the cycle wait with no
GitHub call at all (no `gh pr checks`, no git fetch, no `gh run list`/`view`); the cap and WAIT_MAIN still end the wait. A run listed as completed (whatever its conclusion), no run of the sha
listed, exit 3, 4 or 5, output that is not JSON, or no salamander on PATH: the GitHub read, which alone passes or fails the release (never the poller). Main's wait counts only push runs.

The release queue (section 16): `release.sh queue N...` starts every waiting PR's release at once (four at a time), so GitHub's merge queue gets them together; the deploy lock
serializes the deploys. A PR that fails before its merge (checks, a conflict, removed from the merge queue) is skipped and the queue goes on; a failed main run for a merged one pauses it.

The two merge queues (section 18): GitHub's merge queue is the default; the salamander merge queue (`salamander mq`) is used when the host file says `mode = "on"` and names the deploy lock.
Mode on: one PR waiting is released alone by run() (no `salamander mq` call, the marker and deploy_lock guards), two or more (at most 4) go to the salamander queue together as a group release
(`--group` / `--run-group`: hand-off, per-PR waits, adopt/eject/fail cases, the deploy at the merge, the failures after it). Off, shadow, absent and bad host files all use GitHub's queue.

    tests/run-suite release_queue        → exit 0 / 1"""
import fcntl, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
import _scratch
from _release_harness import *
def gl(s): return s["gh"].splitlines()
# ---- 14. covering runs: a release is satisfied by a run on any commit that contains its merge commit M. Three PRs (#38, #41 and #42) merge close together
# in a row; main's workflow runs one run at a time and cancels a queued run when a newer push arrives, so the runs on #38's and #42's merges are cancelled, the run on
# #41's own merge passes, and the run on the newest commit is queued behind it. The history is linear, oldest first: A (#38's merge), B (#41's), C (#42's), D (the tip).
SA, SB, SC, SD = "a" * 40, "b" * 40, "c" * 40, "d" * 40
INC_HIST = ",".join([SA, SB, SC, SD])
INC_RUNS = json.dumps([{"databaseId": 14, "headSha": SD}, {"databaseId": 13, "headSha": SC}, {"databaseId": 12, "headSha": SB}, {"databaseId": 11, "headSha": SA}])
def inc(name, oid, **kw):   # the old path (no up-to-date tip is readable), release of the PR whose merge commit is OID, the four runs
    return scenario(name, **{**dict(merge="ok", runs=INC_RUNS, history=INC_HIST, merge_oid=oid), **kw})
s = inc("cover-41", SB, main11="replaced", main12="pass", main13="replaced", main14="queued")
check("#41: three merges, two runs cancelled, the run on its own merge passed, the tip still queued: deploys at once on M's passing run, pinned to M",
      s["rc"] == 0 and s["deployed"] and not s["sleeps"] and s["deploy_to"] == SB and "main's tests pass at bbbbbbb (run 12)" in s["log"] and "which contains" not in s["log"], (s["out"], s["sleeps"], s["deploy_to"]))
check("…a run on a commit before M is not read at all, and the release is green", "run view 11" not in s["gh"] and s["msg"].rstrip("\n").endswith(GREEN_ARGS) and "main at 0106c0d" in s["msg"], (s["gh"], s["msg"]))
s = inc("cover-38", SA, main11="replaced", main12="pass", main13="replaced", main14="queued")
check("#38: its own run was cancelled, the next run, on B which contains A, passed: deploys at B at once, and the log says the run is on a commit that contains the merge",
      s["rc"] == 0 and not s["sleeps"] and s["deploy_to"] == SB and "main's tests pass at bbbbbbb (run 12, on bbbbbbb, which contains aaaaaaa)" in s["log"]
      and "deploying bbbbbbb, the newest commit containing the merge aaaaaaa whose run passed" in s["log"], (s["log"], s["deploy_to"]))
s = inc("cover-42-later", SC, main13="replaced", main14="queued,queued,pending,pass")
check("#42: its run was cancelled and the tip's covering run is still queued, then going, then passes: waited for (polled every 20 s), then deployed at the tip's commit",
      s["rc"] == 0 and s["sleeps"] == ["20"] * 3 and s["deploy_to"] == SD and "main's tests pass at ddddddd (run 14, on ddddddd, which contains ccccccc)" in s["log"], (s["log"], s["sleeps"], s["deploy_to"]))
s = inc("cover-two-passed", SB, main11="replaced", main12="pass", main13="pass", main14="queued")
check("two runs that contain M passed: the deploy goes to the newest passed commit (C), the third still queued",
      s["rc"] == 0 and not s["sleeps"] and s["deploy_to"] == SC and "main's tests pass at ccccccc (run 13, on ccccccc, which contains bbbbbbb)" in s["log"], (s["log"], s["deploy_to"]))

# a cancelled run with no later run covering M: waited for until the cap, then failed (before the deploy) with both limits named; the cancelled run named
s = inc("cover-cancelled-only", SC, runs=json.dumps([{"databaseId": 13, "headSha": SC}]), main13="replaced", extra={"RELEASE_WAIT_MAIN": "60", "RELEASE_CAP_MAIN": "60"})
check("a cancelled run and no later run: not a failure, waited 20 s three times until the cap, then FAILED at main's tests (merged, not deployed) naming both limits and the cancelled run",
      s["rc"] == 1 and not s["deployed"] and s["sleeps"] == ["20"] * 3
      and "FAILED at main's tests: no finished run on main covers ccccccc after 1 min since the merge (the cap is 1 min) and 0 min since a covering run started (the limit is 1 min); the run 13 on ccccccc was cancelled and no later run covers ccccccc: merged, not deployed" in s["msg"],
      (s["msg"], s["sleeps"]))
check("…the lock is free after, and the red report got no fd 9", lock_free(s), s["client_fd9"])
check("…and the log said so once, at the first look (the wait was 1 min): the cancelled run named, a later run that contains the merge waited for, GitHub reads said honestly",
      s["log"].count("main's runs covering ccccccc were canceled (run 13 on ccccccc, the newest one); waiting for a later main run that contains it, reading main's runs from GitHub every 20 s") == 1, s["log"])
# the same state held for 12 min (a release that logged nothing for a long time): one line every 5 min on the test's clock (20 s sleeps), at 0, 5 and 10 min
s = inc("cover-cancelled-only-log", SC, runs=json.dumps([{"databaseId": 13, "headSha": SC}]), main13="replaced", extra={"RELEASE_WAIT_MAIN": "720", "RELEASE_CAP_MAIN": "720"})
check("only cancelled runs cover the merge for 12 min: a line every 5 min (three in all), not one per look and not none; the wait still ends at the cap with the same message",
      s["rc"] == 1 and not s["deployed"] and len(s["sleeps"]) == 36
      and s["log"].count("main's runs covering ccccccc were canceled (run 13 on ccccccc, the newest one); waiting for a later main run that contains it") == 3
      and "FAILED at main's tests: no finished run on main covers ccccccc after 12 min since the merge (the cap is 12 min)" in s["msg"], (s["log"], len(s["sleeps"]), s["msg"]))
s = inc("cover-cancelled-then-pass-log", SC, main13="replaced", main14="queued,pass")
check("a cancelled run with a later covering run (queued, then passing): that is not the canceled-only state, so no canceled line is logged",
      s["rc"] == 0 and "were canceled" not in s["log"], s["log"])
# the next state after a cancelled run: a later covering run going (read from GitHub, the ci-runs file lists nothing). It used to log nothing at all; now one line every 5 min on the test's clock
s = inc("cover-running-log", SC, main13="replaced", main14=",".join(["pending"] * 40 + ["pass"]))
RUNNING_LINE = "main's run 14 is running, on ddddddd, which contains ccccccc ("
check("a cancelled run, then the covering run going for 13 min (40 polls of 20 s): the log says so every 5 min (at 0, 5 and 10 min), with the run, its commit, the minutes so far and that GitHub is read, then it passes",
      s["rc"] == 0 and s["deploy_to"] == SD and len(s["sleeps"]) == 40
      and s["log"].count(RUNNING_LINE) == 3 and s["log"].count("min so far); waiting for it to finish, reading main's runs from GitHub every 20 s") == 3
      and RUNNING_LINE + "0 min so far)" in s["log"] and RUNNING_LINE + "5 min so far)" in s["log"] and RUNNING_LINE + "10 min so far)" in s["log"], (s["log"], len(s["sleeps"])))
s = inc("cover-running-short", SC, main13="replaced", main14="pending,pending,pass")
check("a covering run going for 40 s only: one line (the first look), not one per poll",
      s["rc"] == 0 and s["log"].count("is running, on ddddddd, which contains ccccccc (") == 1, s["log"])

# a failed covering run fails the release as before; the oldest commit that failed decides, and the log names its run
s = inc("cover-fail-own", SC, main13="fail", live=NOTLIVE)
check("a failed run on M itself: fails at once, merged and not deployed, red, no wait",
      s["rc"] == 1 and not s["deployed"] and not s["sleeps"] and "FAILED at main's tests: the run on main for ccccccc failed (run every suite, measured=failure;" in s["msg"]
      and "decided it" not in s["msg"] and "merged, not deployed" in s["msg"] and "--release" not in s["msg"], (s["msg"], s["sleeps"]))
s = inc("cover-fail-later", SB, main12="replaced", main13="fail", main14="pass", live=NOTLIVE)
check("M's own run was cancelled and the next commit's run failed, with no pass on M or between: the release fails, judged by that oldest failed commit, which the message and the log name; the later pass is not waited for",
      s["rc"] == 1 and not s["deployed"] and "run view 14" not in s["gh"]
      and "FAILED at main's tests: the run on main for ccccccc failed (run every suite, measured=failure;" in s["msg"]
      and "ccccccc is the oldest commit after the merge bbbbbbb whose run failed, and no run on bbbbbbb or between them passed, so that run decided it" in s["msg"]
      and "the run 13 on ccccccc decided: the oldest commit that failed after the merge bbbbbbb" in s["log"], (s["msg"], s["log"]))
s = inc("cover-fail-after-pass", SB, main12="pass", main13="fail", main14="fail")
check("M's run passed and a later commit's run failed (and the one after it too): the failure is that later commit's, not this release's: deploys at M, the log names the oldest failed run",
      s["rc"] == 0 and s["deployed"] and s["deploy_to"] == SB and "run view 14" not in s["gh"] and not s["sleeps"]
      and "the run 13 on ccccccc failed after the pass on bbbbbbb: judged by the oldest commit that failed, which is not this release, so the pass on bbbbbbb decides" in s["log"], (s["log"], s["deploy_to"]))
s = inc("cover-fail-between", SA, main11="pass", main12="fail", main13="pass", main14="queued")
check("A passed, B failed, C passed after it: the oldest failure bounds the pass, so the deploy goes to A, never to C",
      s["rc"] == 0 and s["deploy_to"] == SA and "main's tests pass at aaaaaaa (run 11)" in s["log"], (s["log"], s["deploy_to"]))

# the limit counts from when a covering run starts (in progress), not from the merge
RUN14 = json.dumps([{"databaseId": 14, "headSha": SD}])
s = inc("cover-wait-from-start", SD, runs=RUN14, main14="queued,queued,queued,queued,queued,pending,pending,pass", extra={"RELEASE_WAIT_MAIN": "60"})
check("queued for five polls (100 s, more than the 60 s limit), then 40 s in progress, then passes: deployed; the queue did not use the run's limit up",
      s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20"] * 7 and s["deploy_to"] == SD, (s["out"], s["sleeps"]))
s = inc("cover-wait-limit", SD, runs=RUN14, main14="queued,queued,pending", extra={"RELEASE_WAIT_MAIN": "60"})
check("queued for two polls, then in progress and never done: gives up 60 s after it started (five polls in all, not three), unknown, merged and not deployed, both limits named",
      s["rc"] == 1 and not s["deployed"] and s["sleeps"] == ["20"] * 5
      and "no finished run on main covers ddddddd after 1 min since the merge (the cap is 180 min) and 1 min since a covering run started (the limit is 1 min): merged, not deployed" in s["msg"], (s["msg"], s["sleeps"]))
s = inc("cover-wait-cap", SD, runs=RUN14, main14="queued", extra={"RELEASE_WAIT_MAIN": "60", "RELEASE_CAP_MAIN": "100"})
check("queued and never starting: the cap from the merge ends the wait (five polls), whatever the run's own limit",
      s["rc"] == 1 and not s["deployed"] and s["sleeps"] == ["20"] * 5 and "no finished run on main covers ddddddd after 1 min since the merge (the cap is 1 min) and 0 min since a covering run started" in s["msg"], (s["msg"], s["sleeps"]))
s = inc("cover-wait-restart", SD, runs=json.dumps([{"databaseId": 14, "headSha": SD}, {"databaseId": 15, "headSha": SD}]), main14="pending,pending,replaced", main15="pending,pending,pass", extra={"RELEASE_WAIT_MAIN": "60"})
check("a run going for 40 s is cancelled and another covering run starts: its limit starts again from its own start (not from the first), so it can finish",
      s["rc"] == 0 and s["deployed"] and "main's tests pass at ddddddd (run 15)" in s["log"], (s["out"], s["sleeps"]))

# the waits are read off the clock, not counted in polls: each look at main's runs costs 40 s here besides the 20 s sleep, so a 100 s cap ends after two sleeps, not five
s = inc("cover-clock", SD, runs=RUN14, main14="queued", poll_cost="40", extra={"RELEASE_WAIT_MAIN": "60", "RELEASE_CAP_MAIN": "100"})
check("a look that takes time counts: with 40 s a look and 20 s a sleep the 100 s cap is reached after two sleeps (counting sleeps would have waited five), the line naming the minutes from the clock",
      s["rc"] == 1 and not s["deployed"] and s["sleeps"] == ["20"] * 2 and "after 2 min since the merge (the cap is 1 min)" in s["msg"], (s["msg"], s["sleeps"]))
# a run on a commit this checkout does not have (not fetched yet) is skipped, whatever state GitHub says; a re-run of an older commit, with a later id, keeps its place by commit
s = inc("cover-unfetched", SB, runs=json.dumps([{"databaseId": 99, "headSha": "9" * 40}, *json.loads(INC_RUNS)]), main99="pass", main11="replaced", main12="pass", main13="replaced", main14="queued")
check("a main run on a commit the checkout does not have is no cover (not read at all), whatever its state: the release still deploys on B",
      s["rc"] == 0 and s["deploy_to"] == SB and "run view 99" not in s["gh"], (s["gh"], s["deploy_to"]))
s = inc("cover-rerun-order", SB, runs=json.dumps([{"databaseId": 12, "headSha": SB}, {"databaseId": 20, "headSha": SD}, {"databaseId": 21, "headSha": SC}]), main12="replaced", main20="fail", main21="pass")
check("a re-run of an older commit (C, run 21) created after the tip's run (D, run 20) keeps its place by commit: B cancelled, C passed, D failed after it: deploys at C (ordered by run id the failure on D would have come first and failed the release)",
      s["rc"] == 0 and s["deploy_to"] == SC and "the run 20 on ddddddd failed after the pass on ccccccc" in s["log"], (s["log"], s["deploy_to"]))

# the same rule for the watch after the deploy (main_green post)
s = fast("post-covered-list", merge="ok", runs=json.dumps([{"databaseId": 8, "headSha": NEWER, "status": "completed", "conclusion": "success", "attempt": 1},
                                                            {"databaseId": 7, "headSha": MERGE, "status": "completed", "conclusion": "cancelled", "attempt": 1}]), main7="pass", main8="pass")
check("a run the list says is completed and cancelled is skipped with no run view; the later run decides, and the list asks for status, conclusion and attempt",
      s["rc"] == 0 and "run view 7" not in s["gh"] and "run view 8" in s["gh"] and "--json databaseId,headSha,status,conclusion,attempt" in s["gh"] and not red(s), (s["gh"], s["msgs"]))
s = fast("post-pass-then-fail", merge="ok", runs=json.dumps([{"databaseId": 8, "headSha": NEWER}, {"databaseId": 7, "headSha": MERGE}]), main7="pass", main8="fail", heads=f"{BASE},{MERGE}")
check("after the fast deploy: the run on the merge passed and the next commit's failed: not this release's, no rollback, the log names the failed run",
      s["rc"] == 0 and s["deploys"] == [MERGE] and not red(s) and s["lastgood"] == MERGE and "the run 8 on 0107c0d failed after the pass on 0106c0d" in s["log"], (s["msgs"], s["deploys"], s["log"]))
# the board item on the post-deploy check: a finished green run whose step results are not in yet is waited for, never rolled back
s = fast("post-late-never", merge="ok", main7="late", heads=f"{BASE},{MERGE}", extra={"RELEASE_WAIT_STEPS": "60"})
check("after the fast deploy: the step results never arrive (the run concluded success): given up after RELEASE_WAIT_STEPS, the run counts as green: no rollback, no red report, recorded as the last good commit, a WARNING in the log",
      s["rc"] == 0 and s["deploys"] == [MERGE] and not red(s) and s["sleeps"] == ["20"] * 3 and s["lastgood"] == MERGE
      and "WARNING: main's run 7 on 0106c0d concluded success but GitHub never filled in its step results in 1 min: counted as green (not rolled back)" in s["log"], (s["rc"], s["deploys"], s["sleeps"], s["msgs"], s["log"]))


# ---- 15. the CI-run poller: sala keeps a file of the repo's newest runs; a fresh one that shows the commit's run still going makes a cycle wait with no GitHub call.
# Anything else (completed, not listed, exit 3/4/5, garbage, no salamander) is the GitHub read, which alone decides. salamander's calls are in s["sal"], one line each.
SAL_ARGS = f"ci-runs example-owner/stackshot --sha {HEADSHA} --max-age 120"
def pr_reads(s): return s["gh"].count("pr checks 23")
def run_lists(s): return s["gh"].count("run list --repo")
def fetches(s): return s["git"].splitlines().count("fetch --quiet origin main")
s = scenario("pr-wait-poller", merge="ok", salamander="running,queued,completed")
check("PR checks: the poller shows the head's run going (in progress, then queued): two cycles wait with no `gh pr checks`; it shows completed: the GitHub read, once, passes",
      s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20", "20"] and pr_reads(s) == 1 and "checks pass" in s["log"], (s["rc"], s["sleeps"], s["gh"], s["out"]))
check("PR checks: salamander is asked about the PR head, with the 120 s age, in the repo's own name; the log says the wait is on the ci-runs file (a line at the start)",
      s["sal"][0] == SAL_ARGS and s["log"].count("waiting on the ci-runs file, no GitHub call") == 1 and f"checks on {HEADSHA[:7]}: 1 of 1 run(s) of {HEADSHA[:7]} not completed" in s["log"], (s["sal"][:2], s["log"]))
s = scenario("pr-wait-poller-forever", merge="ok", salamander="running", extra={"RELEASE_WAIT_CHECKS": "300"})
check("PR checks: a run the poller shows going for good never makes a GitHub call, and the cap still ends the wait (5 min here): FAILED at checks, nothing merged",
      s["rc"] == 1 and not s["deployed"] and pr_reads(s) == 0 and len(s["sleeps"]) == 15 and "still pending after 5 min" in s["msg"] and not merges(s), (s["rc"], s["sleeps"][:3], s["gh"], s["msg"]))
s = scenario("pr-wait-poller-mixed", merge="ok", salamander="mixed,completed", checks="pass")
check("PR checks: one run of the commit completed and another still going counts as going (as sala's release.sh does), then the GitHub read",
      s["rc"] == 0 and s["sleeps"] == ["20"] and pr_reads(s) == 1, (s["sleeps"], s["gh"]))
s = scenario("pr-wait-poller-superseded", merge="ok", salamander="superseded", checks="pass", extra={"RELEASE_WAIT_CHECKS": "300"})
check("PR checks: an older run of the workflow still in progress beside its newer run, completed: only the newest of a workflow counts, so nothing is going; the GitHub read at once passes",
      s["rc"] == 0 and s["deployed"] and not s["sleeps"] and pr_reads(s) == 1 and "ci-runs file" not in s["log"], (s["rc"], s["sleeps"], s["gh"], s["log"]))
s = scenario("pr-wait-poller-completed-fail", merge="ok", salamander="completed", checks="fail")
check("PR checks: the poller says completed (success) but the GitHub read says a check failed: the release fails on the GitHub read",
      s["rc"] == 1 and not s["deployed"] and pr_reads(s) == 1 and "FAILED at checks: a check failed" in s["msg"] and not merges(s), (s["rc"], s["msg"], s["gh"]))
s = scenario("pr-wait-poller-completed-pass", merge="ok", salamander="completed", salamander_conclusion="failure", checks="pass")
check("PR checks: the poller says the run completed with a failure but the GitHub read passes: it passes (the poller never fails a release)",
      s["rc"] == 0 and s["deployed"] and pr_reads(s) == 1 and "FAILED" not in s["log"], (s["rc"], s["log"]))
for mode in ("stale", "none", "unreadable", "usage", "garbage", "empty"):
    s = scenario(f"pr-wait-poller-{mode}", merge="ok", salamander=mode, checks="pending,pass")
    check(f"PR checks: salamander answers {mode} (exit 4 stale, 3 no file, 5 unreadable, 2 usage, 0 with no JSON, 0 with no run of the sha listed): every cycle is the GitHub read, a missing sha is no failure",
          s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20"] and pr_reads(s) == 2 and "ci-runs file" not in s["log"] and s["sal"] and s["sal"][0] == SAL_ARGS, (mode, s["rc"], s["sleeps"], s["gh"], s["log"]))
s = scenario("pr-wait-no-salamander", merge="ok", nosalamander=True, checks="pending,pass")
check("PR checks: no salamander on PATH: the GitHub read every cycle, nothing else changes",
      s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20"] and pr_reads(s) == 2 and not s["sal"] and "ci-runs file" not in s["log"], (s["rc"], s["sleeps"], s["gh"], s["sal"]))
s = scenario("pr-wait-poller-off", merge="ok", salamander="running", checks="pending,pass", extra={"RELEASE_CIRUNS_MAX_AGE": "0"})
check("RELEASE_CIRUNS_MAX_AGE=0: the poller is never asked, the GitHub read every cycle", s["rc"] == 0 and pr_reads(s) == 2 and not s["sal"], (s["gh"], s["sal"]))
s = scenario("pr-wait-poller-dated", merge="ok", salamander="running,completed", checks="pending,pass", extra={"RELEASE_CIRUNS_MAX_AGE": "30"})
check("RELEASE_CIRUNS_MAX_AGE is the --max-age handed to salamander", s["sal"] and s["sal"][0] == SAL_ARGS.replace("--max-age 120", "--max-age 30"), s["sal"][:1])

# main's wait, the old path (3b): sequence of the stub's answers is the PR wait's first (one call), then one per look at main's run
s0 = scenario("main-wait-baseline", merge="ok", main="pending,pending,pass")
s = scenario("main-wait-poller", merge="ok", salamander="completed,running,queued,completed", main="pass")
check("main's wait: the poller shows main's push run of the merge going for two looks: no `gh run list`, no `gh run view`, and no git fetch either; the third look (completed) reads GitHub, which passes it",
      s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20", "20"] and run_lists(s) == 1 and s["gh"].count("run view 7") == 1 and "main's tests pass at 0106c0d (run 7)" in s["log"]
      and fetches(s) == fetches(s0) - 2, (s["rc"], s["sleeps"], s["gh"], fetches(s), fetches(s0), s["log"]))
check("main's wait: salamander is asked about the merge commit, and the log names the run that is waited on (a line at the start)",
      s["sal"][1] == "ci-runs example-owner/stackshot --sha 0106c0de0106c0de0106c0de0106c0de0106c0de --max-age 120"
      and s["log"].count("main's run 7 on 0106c0d: 1 of 1 run(s) of 0106c0d not completed") == 1 and "waiting on the ci-runs file, no GitHub call" in s["log"], (s["sal"], s["log"]))
s = scenario("main-wait-poller-old-queued", merge="ok", salamander="completed,queued,completed", salamander_age="99999", main="pass")
check("main's wait: the poller shows main's push run queued for a day: still a run going (the rule for a run queued past the cap is the PR wait's alone; main's run is never replaced), one look with no GitHub call, then the read passes",
      s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20"] and run_lists(s) == 1 and "waiting on the ci-runs file, no GitHub call" in s["log"], (s["rc"], s["sleeps"], s["gh"], s["log"]))
s = scenario("main-wait-poller-completed-fail", merge="ok", salamander="completed", main="fail", live=NOTLIVE)
check("main's wait: the poller says the run completed (success) but the GitHub read says the suites failed: FAILED at main's tests, merged and not deployed",
      s["rc"] == 1 and not s["deployed"] and run_lists(s) == 1 and "FAILED at main's tests" in s["msg"] and "merged, not deployed" in s["msg"], (s["rc"], s["msg"]))
s = scenario("main-wait-poller-limit", merge="ok", salamander="completed,running", extra={"RELEASE_WAIT_MAIN": "60", "RELEASE_CAP_MAIN": "100000"})
check("main's wait: a run the poller shows going counts against WAIT_MAIN as a run from the GitHub read does, with no GitHub call: given up as unknown, merged and not deployed",
      s["rc"] == 1 and not s["deployed"] and run_lists(s) == 0 and "the limit is 1 min" in s["msg"] and "merged, not deployed" in s["msg"] and s["sleeps"] == ["20"] * 3, (s["rc"], s["sleeps"], s["gh"], s["msg"]))
s = scenario("main-wait-poller-pr-event", merge="ok", salamander="completed,running,running", salamander_event="pull_request", main="pass")
check("main's wait keeps main's push runs: a run of the merge commit that is a pull_request run, going, is not waited on; the GitHub read is made at once",
      s["rc"] == 0 and s["deployed"] and not s["sleeps"] and run_lists(s) == 1 and "waiting on the ci-runs file" not in s["log"], (s["sleeps"], s["gh"], s["log"]))
for mode in ("stale", "none", "unreadable", "empty"):
    s = scenario(f"main-wait-poller-{mode}", merge="ok", salamander=f"completed,{mode}", main="pending,pass")
    check(f"main's wait: salamander answers {mode}: the GitHub read (fetch, run list, run view) every look, as before",
          s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["20"] and run_lists(s) == 2 and "ci-runs file" not in s["log"], (mode, s["sleeps"], s["gh"], s["log"]))
s = scenario("main-wait-no-salamander", merge="ok", nosalamander=True, main="pending,pass")
check("main's wait: no salamander on PATH: the GitHub read every look", s["rc"] == 0 and s["sleeps"] == ["20"] and run_lists(s) == 2 and not s["sal"], (s["sleeps"], s["gh"]))

# main's wait, the deploy at the merge: the run of the merge is watched after the deploy
s = fast("fast-poller-stale", merge="ok", salamander="completed,stale", main="pending,pass")
check("gate open: a stale poller file: the GitHub read at every look, polled every 20 s", s["rc"] == 0 and s["deploys"] == [MERGE] and s["sleeps"] == ["20"] and run_lists(s) == 2, (s["sleeps"], s["gh"]))

# the PR-checks wait looks every 60 s by default (RELEASE_POLL_PR; the suite sets 20) and shares its read between releases for RELEASE_GH_TTL s, like main's
s = scenario("pr-wait-default-poll", merge="ok", checks="pending,pending,pass", extra={"RELEASE_POLL_PR": ""})
check("PR checks: the default look is every 60 s", s["rc"] == 0 and s["deployed"] and s["sleeps"] == ["60", "60"] and pr_reads(s) == 3, (s["sleeps"], s["gh"], s["out"]))
s = scenario("pr-wait-default-cap", merge="ok", checks="pending", secs=240, extra={"RELEASE_POLL_PR": ""})
check("PR checks: the 50 min cap is the same at 60 s: 50 sleeps of 60 s, 51 looks, then FAILED at checks, nothing merged",
      s["rc"] == 1 and not s["deployed"] and s["sleeps"] == ["60"] * 50 and pr_reads(s) == 51 and "still pending after 50 min" in s["msg"] and not merges(s), (s["rc"], len(s["sleeps"]), pr_reads(s), s["msg"]))
s = scenario("pr-wait-cached", merge="ok", checks="pending,pass", extra={"RELEASE_GH_TTL": "300", "RELEASE_WAIT_CHECKS": "300"})
check("PR checks: a read is reused inside RELEASE_GH_TTL (fake sleeps move no clock): one `gh pr checks`, the pending answer reused until the cap",
      s["rc"] == 1 and pr_reads(s) == 1 and "still pending after 5 min" in s["msg"] and (s["dir"] / "releases/gh-cache").is_dir(), (s["rc"], pr_reads(s), s["msg"]))
s1 = scenario("pr-wait-shared-1", merge="ok", checks="pass", extra={"RELEASE_GH_TTL": "300"})
s2 = scenario("pr-wait-shared-2", merge="ok", checks="fail", reuse=s1, extra={"RELEASE_GH_TTL": "300"})
check("PR checks: a second release on the same box for the same head reads what the first read: no new `gh pr checks`, so it agrees with it",
      s1["rc"] == 0 and pr_reads(s1) == 1 and s2["rc"] == 0 and pr_reads(s2) == 1, (pr_reads(s1), s2["rc"], pr_reads(s2)))
s = scenario("pr-wait-cache-head", merge="ok", checks="pass", extra={"RELEASE_GH_TTL": "300"})
s_other = scenario("pr-wait-cache-other-head", merge="ok", checks="fail", reuse=s, prheads="1111111def5678abc1234def5678abc1234def56", head="1111111def5678abc1234def5678abc1234def56", extra={"RELEASE_GH_TTL": "300"})
check("PR checks: the cache key holds the PR head: another head asks GitHub again (a fresh answer, here a failure) and does not take the first head's pass",
      s["rc"] == 0 and s_other["rc"] == 1 and pr_reads(s_other) == 2 and "FAILED at checks" in s_other["msg"], (s_other["rc"], s_other["gh"], s_other["msg"]))
s = scenario("pr-wait-cache-private", merge="ok", checks="pass", extra={"RELEASE_GH_TTL": "300"})
check("PR checks: the cache folder is private to the user (mode 700)", oct((s["dir"] / "releases/gh-cache").stat().st_mode & 0o777) == "0o700", oct((s["dir"] / "releases/gh-cache").stat().st_mode & 0o777))

# ---- 16. the release queue. GitHub's merge queue tests PRs together only when they reach it together, so `release.sh queue N [N...]` records PR numbers in order and starts the plain release of EVERY waiting one at once
# (4 running at a time, release.sh's own number); each release enqueues its PR, waits for GitHub's merge, takes the deploy lock for its deploy (which serializes them), and when it is deployed leaves the queue and lets the next
# waiting PRs start. One that fails before its merge (checks, a conflict, removed from the merge queue) is skipped and the queue goes on; a failed main run for a merged one pauses it.
def q(name, *args, **kw):   # the front door: release.sh queue ...
    return scenario(name, args=args, front=True, pr="queue", **{"units": "", **kw})
QF = lambda queue, started=(): {"releases/queue": "".join(f"{n}\n" for n in queue), **({"releases/queue.started": "".join(f"{n}\n" for n in started)} if started else {})}   # a started PR stays in the queue file until it is deployed
PAUSED = "PR #22 failed at main's tests after its merge, 2026-11-02T00:00:00Z\n"
s = q("q-add", "25", "35", "25")
check("queue: PRs are recorded in order (one queued twice stays where it is) and EVERY waiting one starts at once, as release.sh N, marked as started by the queue and still in the queue file until it is deployed",
      s["rc"] == 0 and s["started"] == ["25", "35"] and s["queue"] == ["25", "35"] and s["started_marks"] == ["25", "35"] and "queued PR #25" in s["out"] and "PR #25 is queued already" in s["out"]
      and "release queue, in order: 25 35" in s["out"] and s["order"] == ["start:25", "start:35"] and [l.split()[:3] for l in s["gh"].splitlines()] == [["pr", "checks", "25"], ["pr", "checks", "35"]], (s["rc"], s["started"], s["queue"], s["out"], s["gh"]))
check("queue: each PR it queues prints one `log <path>` line right after `queued PR #n`, the path the release writes (not for a PR queued already)",
      s["out"].splitlines()[:5] == ["queued PR #25", f"log {s['dir']}/releases/pr-25.log", "queued PR #35", f"log {s['dir']}/releases/pr-35.log", "PR #25 is queued already"], s["out"])
s2 = q("q-add-more", "37", reuse=s, units="25 35")
check("queue: a PR added while others run starts at once too (the cap is four)", s2["rc"] == 0 and s2["started"] == ["25", "35", "37"] and s2["queue"] == ["25", "35", "37"] and s2["started_marks"] == ["25", "35", "37"], (s2["started"], s2["queue"], s2["out"]))
s3 = q("q-list", "--list", reuse=s2, units="25 35 37")
check("queue --list: the queued PRs in order, each running", s3["rc"] == 0 and "release queue, in order: 25 35 37" in s3["out"] and s3["out"].count("running (its release starts the next waiting one when it is deployed)") == 3, s3["out"])
s3 = q("q-drop", "--drop", "35", reuse=s2, units="25 35 37")
check("queue --drop N: takes it out (and its started mark), the rest keep their order", s3["rc"] == 0 and s3["queue"] == ["25", "37"] and s3["started_marks"] == ["25", "37"] and "dropped PR #35" in s3["out"] and "dropped PR #35" in s3["qlog"], (s3["queue"], s3["out"]))
s3 = q("q-drop-absent", "--drop", "999", reuse=s2, units="25 35 37")
check("queue --drop of a PR that is not queued: exit 1, the queue unchanged", s3["rc"] == 1 and s3["queue"] == ["25", "37"] and "not in the release queue" in s3["out"], (s3["rc"], s3["out"]))
for nm, a in (("q-bad-number", ("abc",)), ("q-bad-empty", ()), ("q-bad-drop", ("--drop",)), ("q-bad-option", ("--fast",))):
    s3 = q(nm, *a)
    check(f"{nm}: refused with exit 2 and the usage, nothing queued or started", s3["rc"] == 2 and ("usage: release.sh queue" in s3["out"] or "is not a PR number" in s3["out"]) and not s3["queue"] and not s3["started"], (s3["rc"], s3["out"]))
s3 = q("q-start-fail", "25", "35", start_fail="25")
check("queue: a PR whose release cannot be started is logged and skipped (out of the queue), and the next one starts", s3["rc"] == 0 and s3["started"] == ["35"] and s3["queue"] == ["35"] and s3["started_marks"] == ["35"]
      and "could not start the release of PR #25" in s3["out"], (s3["started"], s3["out"]))
# the cap: four releases run at once, the others wait; a release that is deployed lets the next waiting one start
s = q("q-cap", "41", "42", "43", "44", "45", "46")
check("queue: at most four releases run at once: the first four start, the others wait in the queue", s["rc"] == 0 and s["started"] == ["41", "42", "43", "44"] and s["queue"] == ["41", "42", "43", "44", "45", "46"]
      and s["started_marks"] == ["41", "42", "43", "44"] and "4 of at most 4 running" in s["out"] or "release queue, in order: 41 42 43 44 45 46" in s["out"], (s["started"], s["queue"], s["out"]))
s2 = q("q-cap-more", "47", reuse=s, units="41 42 43 44")
check("queue: with four running a PR added waits (nothing more starts)", s2["rc"] == 0 and s2["started"] == ["41", "42", "43", "44"] and s2["queue"][-1] == "47" and "nothing to start (4 of at most 4 running" in s2["out"], (s2["started"], s2["out"]))
s2 = q("q-cap-list", "--list", reuse=s, units="41 42 43 44")
check("queue --list: the running ones and the waiting ones are told apart", "PR #41: running" in s2["out"] and "PR #45: waiting" in s2["out"] and "PR #46: waiting" in s2["out"], s2["out"])
s = fast("q-cap-handoff", merge="ok", files=QF(["23", "25", "26", "27", "28", "29"], started=["23", "25", "26", "27"]), units="25 26 27")
check("queue: when a release is deployed it leaves the queue and the next waiting PR starts, up to four running (25, 26 and 27 still run: only 28 starts)",
      s["rc"] == 0 and s["started"] == ["28"] and s["queue"] == ["25", "26", "27", "28", "29"] and s["started_marks"] == ["25", "26", "27", "28"] and "release queue: started the release of PR #28 (4 of at most 4 running" in s["log"], (s["started"], s["queue"], s["log"][-400:]))
# queue refuses a PR with a failing check row (the releaser read `gh pr checks N` by hand before; now the command does): one read of the rows per PR not queued yet, refused with the failing rows printed, nothing queued, no bypass
def gh_checks(s): return [l.split()[2] for l in s["gh"].splitlines() if l.startswith("pr checks")]
s3 = q("q-check-fail", "25", "35", checks="fail")
check("queue: a PR with a failing check row is refused: exit 1, `refused: PR N has failing check rows:` and the row's name, state and link; nothing queued or started",
      s3["rc"] == 1 and "refused: PR 25 has failing check rows:\n  suites  FAILURE  https://ci.example/suites\n" in s3["out"] and "lint" not in s3["out"] and not s3["queue"] and not s3["started"]
      and "queued PR" not in s3["out"] and "refused PR #25: refused: PR 25 has failing check rows:" in s3["qlog"], (s3["rc"], s3["out"], s3["queue"], s3["started"], s3["qlog"]))
check("queue: every PR named is read and each failing one printed; one refusal queues none of them", "refused: PR 35 has failing check rows:" in s3["out"] and gh_checks(s3) == ["25", "35"], (s3["out"], s3["gh"]))
s3 = q("q-check-one-fails", "25", "35", checks="pass,fail")
check("queue: the PR with all rows passing is not refused, but the command queues nothing while another PR it names is (35 here fails)",
      s3["rc"] == 1 and "refused: PR 35 has failing check rows:" in s3["out"] and "refused: PR 25" not in s3["out"] and not s3["queue"] and not s3["started"], (s3["rc"], s3["out"], s3["queue"]))
s3 = q("q-check-shard", "25", checks="shardfail")
check("queue: a matrix shard row counts like any row (the shard's own line, the pending suites row and the passing shard are not printed)",
      s3["rc"] == 1 and "refused: PR 25 has failing check rows:\n  suites (shard 3/4)  FAILURE  https://ci.example/shard3\n" in s3["out"] and "shard 1/4" not in s3["out"] and "PENDING" not in s3["out"] and not s3["queue"],
      (s3["rc"], s3["out"], s3["queue"]))
for nm, cv, row in (("timedout", "timedout", "suites  TIMED_OUT  https://ci.example/timed-out"), ("cancel", "cancel", "suites  CANCELLED  https://ci.example/suites")):
    s3 = q(f"q-check-{nm}", "25", checks=cv)
    check(f"queue: a {nm} row refuses too", s3["rc"] == 1 and row in s3["out"] and not s3["queue"] and not s3["started"], (s3["rc"], s3["out"], s3["queue"]))
s3 = q("q-check-pending", "25", "35", checks="pending")
check("queue: a pending row does not refuse: both PRs are queued and both start, as without the gate",
      s3["rc"] == 0 and s3["queue"] == ["25", "35"] and s3["started"] == ["25", "35"] and "refused" not in s3["out"] and gh_checks(s3) == ["25", "35"], (s3["rc"], s3["out"], s3["queue"], s3["started"]))
s3 = q("q-check-skipping", "25", checks="skipping")
check("queue: skipped and passing rows queue the PR", s3["rc"] == 0 and s3["queue"] == ["25"] and s3["started"] == ["25"] and "refused" not in s3["out"], (s3["rc"], s3["out"], s3["queue"]))
s3 = q("q-check-pass", "25", "35", checks="pass")
check("queue: all rows passing queues the PRs (the read asks for the name, state, bucket and link of the rows)",
      s3["rc"] == 0 and s3["queue"] == ["25", "35"] and "queued PR #25" in s3["out"] and "pr checks 25 --repo example-owner/stackshot --json name,state,bucket,link" in s3["gh"], (s3["rc"], s3["out"], s3["queue"], s3["gh"]))
# a run cancelled before its matrix expanded leaves a row named by the template, which no later run's row replaces by name: it is ignored only when a later check run of the same app, workflow and event is an expansion of it
s3 = q("q-matrix", "25", checks="matrix", rollup=matrix_rollup(check_run("main shard 0")))
check("queue: a cancelled unexpanded matrix row that a later run's shard replaced does not refuse", s3["rc"] == 0 and s3["queue"] == ["25"] and "refused" not in s3["out"], (s3["rc"], s3["out"]))
s3 = q("q-matrix-rerun", "25", checks="matrix", rollup=matrix_rollup(check_run("main shard 0", run=100)))
check("queue: ...nor one that a re-run of the same workflow run replaced", s3["rc"] == 0 and s3["queue"] == ["25"], (s3["rc"], s3["out"]))
PH = "main shard ${{ matrix.shard }}  CANCELLED  https://ci.example/placeholder"
for nm, why, rollup in (
        ("none", "no later shard (`main shard plan` is a job of the cancelled run, not an expansion)", matrix_rollup()),
        ("plan-late", "a later `main shard plan` row is all there is, the cancelled one stamped a second after the placeholder",
         matrix_rollup().replace('"2026-11-02T13:04:19Z"', '"2026-11-02T13:04:20Z"', 2)),
        ("older", "the shard is from before the cancelled run", matrix_rollup(check_run("main shard 0", at="13:00:00", run=50))),
        ("app", "the shard is another app's", matrix_rollup(check_run("main shard 0", app=99))),
        ("workflow", "the shard is another workflow's", matrix_rollup(check_run("main shard 0", workflow=8))),
        ("event", "the shard is another event's", matrix_rollup(check_run("main shard 0", event="push"))),
        ("name", "the later name is not an expansion of the template", matrix_rollup(check_run("browser shard 0"))),
        ("unread", "the check runs cannot be read", "")):
    s3 = q(f"q-matrix-{nm}", "25", checks="matrix", rollup=rollup)
    check(f"queue: the unexpanded matrix row still refuses when {why}", s3["rc"] == 1 and PH in s3["out"] and not s3["queue"], (s3["rc"], s3["out"]))
s3 = q("q-matrix-other", "25", checks="matrixplus", rollup=matrix_rollup(check_run("main shard 0")))
check("queue: another cancelled row beside a replaced one still refuses, and only it is printed", s3["rc"] == 1 and "tool-text  CANCELLED" in s3["out"] and "matrix.shard" not in s3["out"] and not s3["queue"], (s3["rc"], s3["out"]))
s3 = fast("matrix-wait", merge="ok", checks="matrix", rollup=matrix_rollup(check_run("main shard 0")))
check("release: the wait for the PR's checks ignores a replaced unexpanded matrix row", s3["rc"] == 0 and "checks pass" in s3["log"], (s3["rc"], s3["log"][-900:]))
s3 = fast("matrix-wait-none", merge="ok", checks="matrix", rollup=matrix_rollup())
check("release: ...and fails on one nothing replaced, naming it", s3["rc"] == 1 and "a check failed: main shard ${{ matrix.shard }}=cancel" in s3["msg"], (s3["rc"], s3["msg"]))
s3 = q("q-check-unreadable", "25", "35", checks="unreadable")
check("queue: a PR whose rows cannot be read (gh fails) is refused with gh's error, never queued blindly: exit 1, nothing queued or started",
      s3["rc"] == 1 and "refused: PR 25: its check rows could not be read, so it is not queued: GraphQL: Could not resolve to a PullRequest with the number of 25. (HTTP 502)" in s3["out"]
      and not s3["queue"] and not s3["started"], (s3["rc"], s3["out"], s3["queue"], s3["started"]))
s3 = q("q-check-nochecks", "25", checks="nochecks")
check("queue: gh saying no checks were reported on the PR yet is a read of no rows: queued", s3["rc"] == 0 and s3["queue"] == ["25"] and "refused" not in s3["out"], (s3["rc"], s3["out"], s3["queue"]))
s2 = q("q-add-more2", "37", reuse=s, units="")
s3 = q("q-check-already", "37", reuse=s2, units="", checks="fail")
check("queue: a PR queued already is not read again and keeps its place (its rows may fail now: the command adds nothing and refuses nothing)",
      s3["rc"] == 0 and "PR #37 is queued already" in s3["out"] and "refused" not in s3["out"] and gh_checks(s3).count("37") == 1, (s3["rc"], s3["out"], s3["queue"], s3["gh"]))  # the one read is the earlier command's that queued it
s3 = q("q-check-has-no-bypass", "25", "--force", checks="fail")
check("queue: there is no bypass option: an option is only the usage error, and release.sh's text names none", s3["rc"] == 2 and not s3["queue"] and not re.search(r"RELEASE_[A-Z_]*(FORCE|SKIP_CHECK|BYPASS)", pathlib.Path(STACK, "release.sh").read_text()), (s3["rc"], s3["out"]))
home = subprocess.run(["bash", os.path.join(STACK, "release.sh"), "--help"], capture_output=True, text=True)
check("--help: names the queue's four forms and its rules", all(t in home.stdout for t in ("./release.sh queue N [N...]", "queue --list", "queue --drop N", "queue --resume", "pauses the queue", "skipped")), home.stdout[:200])

# the queue's release reaches "deployed": it leaves the queue and starts the next waiting PRs then, before it waits on main's run
s = fast("q-deploy-last", merge="ok", files=QF(["23"], started=["23"]), units="")
check("queue: the last queued release finds nothing more to start and lets go of the queue", s["rc"] == 0 and not s["started"] and not s["queue"] and not s["started_marks"] and "the release queue is empty" in s["log"], (s["started"], s["queue"]))
s = fast("q-deploy-by-hand", merge="ok", files=QF(["25"], started=["25"]), units="25")
check("queue: a release started by hand (not in the queue file) starts nothing from the queue when it is deployed", s["rc"] == 0 and not s["started"] and s["queue"] == ["25"] and s["started_marks"] == ["25"], (s["started"], s["queue"]))
s = fast("q-none", merge="ok", units="")
check("no queue: a release starts nothing and its report says nothing of a queue", s["rc"] == 0 and not s["started"] and "queue" not in s["msg"].replace("merge queue", "") and not s["queue"], (s["started"], s["msg"]))

# a queued PR whose checks fail, that conflicts or that GitHub removes from its merge queue is reported as ever and skipped: the queue goes on and the others start
s = scenario("q-skip-checks", merge="ok", checks="fail", files=QF(["23", "25"], started=["23"]), units="")
check("queue: a queued PR whose checks fail is FAILED at checks as ever, never enqueued, and skipped: the next queued PR starts",
      s["rc"] == 1 and not s["deployed"] and not enqueues(s) and "FAILED at checks: a check failed: suites=fail" in s["log"] and "FAILED at checks: a check failed: suites=fail" in s["msg"]
      and "skipped in the release queue" in s["msg"] and s["started"] == ["25"] and s["queue"] == ["25"] and s["started_marks"] == ["25"] and not s["paused"]
      and "skipped PR #23: failed at checks before its merge" in s["qlog"], (s["rc"], s["started"], s["msg"], s["qlog"]))
s = scenario("q-skip-conflict", merge="ok", mergeable="CONFLICTING", files=QF(["23", "25"], started=["23"]), units="")
check("queue: a queued PR that conflicts is FAILED at mergeable as ever and skipped: the next one starts", s["rc"] == 1 and "FAILED at mergeable: GitHub says CONFLICTING" in s["msg"] and s["started"] == ["25"] and not s["paused"], (s["started"], s["msg"]))
s = scenario("q-skip-removed", merge="ok", gq="queued,open,open", gq_reason="The merge group failed its required checks", files=QF(["23", "25", "35"], started=["23", "25"]), units="25")
check("queue: a queued PR GitHub removes from its merge queue is FAILED at merge queue with GitHub's reason before any deploy, skipped, and the queue goes on (35 starts), not paused",
      s["rc"] == 1 and not s["deployed"] and not s["deploys"] and "FAILED at merge queue: removed from the merge queue: The merge group failed its required checks" in s["msg"] and "skipped in the release queue" in s["msg"]
      and s["started"] == ["35"] and s["queue"] == ["25", "35"] and not s["paused"] and "skipped PR #23: failed at merge queue before its merge" in s["qlog"], (s["rc"], s["started"], s["queue"], s["msg"], s["qlog"]))
s = scenario("q-skip-by-hand", merge="ok", checks="fail", files=QF(["25"], started=["25"]), units="25")
check("queue: a failure of a release that is not in the queue starts nothing from it, and its report says nothing of a queue", s["rc"] == 1 and not s["started"] and "queue" not in s["msg"].replace("merge queue", "") and s["queue"] == ["25"], (s["started"], s["msg"]))

# main's run fails for a merged release (before its deploy: the deploy waits for main's tests): the queue pauses, the red report runs as ever; the merge already ended the release's turn in the queue, so the waiting PRs had started
s = scenario("q-main-fail", merge="ok", main="fail", files=QF(["23", "25", "35"], started=["23"]), units="")
check("(g) queue: main's run fails after the merge: FAILED at main's tests, nothing deployed, the queue is paused (queue.paused, never deploy.paused), and the PRs behind it had started at the merge",
      s["rc"] == 1 and not s["deployed"] and "FAILED at main's tests" in s["msg"] and "PR #23 failed at main's tests after its merge" in s["paused"] and s["dpaused"] == ""
      and s["started"] == ["25", "35"] and s["queue"] == ["25", "35"], (s["rc"], s["paused"], s["dpaused"], s["started"], s["queue"], s["msg"]))
sp = scenario("q-paused-next", reuse=s, pr="25", merge="ok", units="")
check("queue: a pause stops a release the queue had started before it (25, started at 23's deploy) before it enqueues: FAILED at queue paused, nothing enqueued, no hand-off, still first in the queue and no longer marked as running",
      sp["rc"] == 1 and "pr merge 25" not in sp["gh"] and sp["deploys"] == s["deploys"] and "FAILED at queue paused: the release queue is paused (PR #23 failed at main's tests after its merge" in sp["msg"]
      and "stopped before its merge, still first in the release queue" in sp["msg"] and sp["started"] == ["25", "35"] and sp["queue"] == ["25", "35"] and sp["started_marks"] == ["35"]
      and "PR #25 stopped by the pause before its merge: first in the queue" in sp["qlog"] and "PR #23 failed" in sp["paused"], (sp["rc"], sp["started"], sp["queue"], sp["started_marks"], sp["msg"], sp["log"][-400:]))
sp = scenario("q-paused-hand", merge="ok", files={**QF(["25"], started=["25"]), "releases/queue.paused": PAUSED}, units="25")
check("queue: a release started by hand while the queue is paused is not the queue's: it deploys as ever and starts nothing; the pause and the queue stay",
      sp["rc"] == 0 and sp["deployed"] and not sp["started"] and sp["queue"] == ["25"] and sp["paused"] == PAUSED, (sp["rc"], sp["started"], sp["queue"], sp["paused"]))
sp = q("q-add-paused", "37", reuse=s)
check("queue: a PR added while it is paused waits; nothing starts", sp["rc"] == 0 and sp["started"] == ["25", "35"] and sp["queue"] == ["25", "35", "37"] and "is paused" in sp["out"], (sp["started"], sp["out"]))
sp = q("q-list-paused", "--list", reuse=s)
check("queue --list says it is paused and why", "paused: PR #23 failed at main's tests after its merge" in sp["out"] and "release queue, in order: 25 35 37" in sp["out"], sp["out"])
sp = q("q-resume", "--resume", reuse=s)
check("queue --resume: the pause ends, and the queued releases that are not running (killed, or stopped by the pause) start again, then the waiting ones",
      sp["rc"] == 0 and not sp["paused"] and sp["started"][-3:] == ["25", "35", "37"] and sp["queue"] == ["25", "35", "37"] and "resumed" in sp["qlog"] and "PR #35 was started but its release is not running: it starts again" in sp["out"], (sp["started"], sp["queue"], sp["out"]))
s = scenario("q-old-path-main-unknown", merge="ok", runs="[]", files=QF(["23", "25", "35"], started=["23"]), units="", extra={"RELEASE_WAIT_MAIN": "60", "RELEASE_CAP_MAIN": "60"})
check("queue: with the gate closed a main run that cannot be read in time (merged, not deployed) is no failure: FAILED as ever, but the queue is NOT paused, the merged PR leaves it, and the waiting ones start",
      s["rc"] == 1 and not s["deployed"] and "no finished run on main covers 0106c0d" in s["msg"] and "merged, not deployed" in s["msg"] and not s["paused"]
      and "the release queue goes on" in s["msg"] and s["started"] == ["25", "35"] and s["queue"] == ["25", "35"], (s["paused"], s["started"], s["queue"], s["msg"]))

# the rollback takes out riders (releases deployed on top): they are merged and stay on main, so they are not queued again; the report and the log name them
s = fast("q-riders", merge="ok", main="fail", heads=f"{BASE},{BASE},{LATER}", removed="5ec0000 Merge pull request #35 from agent/other;0107c0d Merge pull request #37 from agent/more", files=QF(["23", "44"], started=["23"]), units="")
RIDER_NOTE = "rolled back with it, merged and not live: #35 #37; they go live with the next release once main is fixed, or ./deploy.sh once main's tip run is green"
s2 = q("q-riders-resume", "--resume", reuse=s)
check("queue --resume after that: the one that was waiting (44, started at the deploy and not running now) is released again, the riders are not started", s2["rc"] == 0 and not s2["paused"] and s2["started"] == ["44", "44"] and s2["queue"] == ["44"] and s2["started_marks"] == ["44"], (s2["started"], s2["queue"], s2["out"]))
s = fast("q-no-riders", merge="ok", main="fail", heads=f"{BASE},{BASE},{MERGE}", files=QF(["23", "25"], started=["23"]), units="")
check("queue: a rollback that took nothing else out says nothing of riders", s["rc"] == 1 and "rolled back with it" not in red(s)[0], red(s)[0])

# the pause is on disk while the rollback holds the deploy lock, so a release that gets the lock after it finds it

# a release the queue started, whose deploy over ssh (deploy_ssh) succeeded but whose checkout here cannot follow: the server is live, the release is red and the queue is paused, as for a failed deploy

# a recovery rollback (a release process ended before main's run was read) of a PR the queue started pauses the queue before it takes the deploy lock
QLOG_a = "2026-11-02T00:00:00Z started PR #26 (release.sh queue); 2 in the queue\n"
seen = []
s = fast("q-lock-wait-rollback", merge="ok", runs=RUNS67, pending=PEND, main6="fail", heads=BASE, hold="until-waiting", lockhook=lambda d: seen.append((d / "releases/queue.paused").exists()),
         files={**QF([]), "releases/queue.log": QLOG_a}, units="")
check("queue: a rollback of a PR the queue started pauses it before it takes the deploy lock: the pause is on disk when the lock held by another release is let go",
      s["rc"] == 0 and seen == [True] and s["deploys"][0] == f"rollback {GOOD}" and "PR #26 failed at main's tests after its merge" in s["paused"], (seen, s["deploys"], s["paused"], s["log"][-500:]))
s = fast("q-recover-plain", merge="ok", runs=RUNS67, pending=PEND, main6="fail", heads=BASE, files=QF(["25"], started=["25"]), units="25")
check("queue: a release that recovers a PR 26 the queue did not start (the queue runs another PR, its log has no start of 26) rolls it back as ever and pauses nothing",
      s["rc"] == 0 and s["deploys"][0] == f"rollback {GOOD}" and not s["paused"] and s["queue"] == ["25"] and s["started_marks"] == ["25"] and s["paused_at_rollback"] == "absent", (s["paused"], s["queue"], s["msgs"]))
s = fast("q-recover-started", merge="ok", runs=RUNS67, pending=PEND, main6="fail", heads=BASE, files=QF(["26"], started=["26"]), units="26")
check("queue: …and one the started file names (26, started by the queue and not yet deployed) pauses it",
      s["rc"] == 0 and s["deploys"][0] == f"rollback {GOOD}" and "PR #26 failed at main's tests after its merge" in s["paused"] and s["paused_at_rollback"] == "present", (s["paused"], s["deploys"], s["msgs"]))

# a failure of a release the queue did not start pauses nothing
s = scenario("q-plain-old-path-fail", merge="ok", main="fail", live=NOTLIVE)
check("no queue: a plain release.sh N whose main run fails with the gate closed leaves no paused file", s["rc"] == 1 and "merged, not deployed" in s["msg"] and not (s["dir"] / "releases/queue.paused").exists(), s["msg"])

# a queued release that is killed (its unit gone) is still in the queue file: listed, and --resume starts it again
s = q("q-killed-list", "--list", files=QF(["23", "25"], started=["23"]), units="")
check("queue --list: a killed queued release is still listed (first), and the output says its release is not running and that --resume starts it again; the waiting one is told apart",
      s["rc"] == 0 and "release queue, in order: 23 25" in s["out"] and "PR #23: started by the queue but its release is not running" in s["out"] and "release.sh queue --resume starts it again" in s["out"] and "PR #25: waiting" in s["out"], s["out"])
s2 = q("q-killed-resume", "--resume", reuse=s)
check("queue --resume: the killed release is started again, and the waiting one starts with it", s2["rc"] == 0 and s2["started"] == ["23", "25"] and s2["queue"] == ["23", "25"] and s2["started_marks"] == ["23", "25"], (s2["started"], s2["queue"], s2["out"]))

# a queued release picks what the sessions need from its PR's files, as any release does (the queue passes no flag)
s = fast("q-pick-recycle", merge="ok", pickfiles="docs/a.md,client/hooks/session-start.sh", files=QF(["23"], started=["23"]), units="")
check("queue: a queued PR that changes the start-loaded hook gets a recycle (recycle-due on the PR), reported green, with no warning",
      s["rc"] == 0 and "recycle-due" in s["msg"] and "session pick: recycle (from client/hooks/session-start.sh)" in s["log"] and "WARNING" not in s["log"] + s["msg"] and "--release" in s["msg"], (s["log"][-500:], s["msg"]))
s = fast("q-pick-per-call", merge="ok", pickfiles="docs/a.md,stackshot/fleet/client.py,stackshot/projects/pages.py", files=QF(["23"], started=["23"]), units="")
check("queue: a queued PR that changes only files run fresh at each call picks nothing: no recycle, green", s["rc"] == 0 and "recycle-due" not in s["msg"] and "session pick: nothing" in s["log"] and "--release" in s["msg"], (s["log"][-300:], s["msg"]))

# ---- 17. the review of the first version: a late member of a merge group, after a rollback paused the queue, does not deploy onto a main that is red
def pause_while_waiting(d): (d / "releases/queue.paused").write_text(PAUSED)   # a rollback of another release wrote the pause while this one waited for the deploy lock
s = fast("q-late-member", hold="until-waiting", lockhook=pause_while_waiting, files=QF(["25"], started=["25"]), units="25", pr="25")
check("queue: …before it waits for main's tests (the pause is read as soon as the lock is had, not only at the end of that wait)", "run-view" not in s["order"], s["order"])
check("queue: …and the lock is let go and no report child inherited it", lock_free(s), s["client_fd9"])
s = fast("q-late-member-main-wait", files=QF(["25"], started=["25"]), units="25", pr="25", pause_at_run=PAUSED, main="pass", lastgood=LATER)
check("queue: a release the queue started whose pause comes while it waits for main's tests (the gate was closed for another reason) does not deploy either: FAILED at queue paused, merged and not deployed",
      s["rc"] == 1 and not s["deploys"] and "run-view" in s["order"] and "FAILED at queue paused" in s["msg"] and "merged and not deployed" in s["msg"] and s["queue"] == [] and s["paused"] == PAUSED, (s["rc"], s["order"], s["msg"], s["queue"], s["paused"], s["deploys"]))
s = fast("q-late-live", hold="until-waiting", lockhook=pause_while_waiting, files=QF(["25"], started=["25"]), units="25", pr="25", heads=f"{NEWER},{NEWER}")
check("queue: a release whose merge is live already (4a) has nothing to deploy, so the pause does not stop it: it reports as ever", s["rc"] == 0 and "already live" in s["log"] and "queue paused" not in s["msg"], (s["rc"], s["log"], s["msg"]))
# ---- 17b. the deploy lane has its own pause. A merged release leaves the queue at the merge (its slot frees then); a deploy that fails after the merge is rolled back to the last good commit and pauses DEPLOYS (deploy.paused), never the release queue
DPAUSED = "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"
def d(name, *args, **kw): return scenario(name, args=args, front=True, pr="deploy", **{"units": "", **kw})
s = fast("dp-a", merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE, files=QF(["23", "25"], started=["23"]), units="")
check("(a) a deploy that fails after the merge: FAILED at deploy, deploy.paused written with the step, queue.paused never written, and the PR behind it started at the merge",
      s["rc"] == 1 and "FAILED at deploy" in s["msg"] and "PR #23 failed at deploy after its merge" in s["dpaused"] and s["paused"] == "" and s["started"] == ["25"] and s["queue"] == ["25"]
      and "deploys paused" in s["qlog"] and "paused: PR #23" not in s["qlog"].replace("deploys paused", ""), (s["rc"], s["dpaused"], s["paused"], s["started"], s["queue"], s["qlog"], s["msg"]))
check("(c) a deploy.sh that moved the checkout and failed: the release takes the deploy lock again and rolls back to the last good commit before it reports; the report says rolled back to the sha",
      s["deploys"] == [MERGE, f"rollback {GOOD}"] and s["locks"] == ["held", "held"] and lock_free(s) and "rolled back to 600d000" in s["msg"], (s["deploys"], s["locks"], s["msg"]))
s = fast("dp-d", merge="ok", deploy_fail="1", files=QF(["23", "25"], started=["23"]), units="")
check("(d) a deploy that was refused with the checkout unchanged: no reset, no rollback deploy, the report says nothing was rolled back; deploys are paused all the same",
      s["rc"] == 1 and s["deploys"] == [MERGE] and "nothing was rolled back" in s["msg"] and "rolled back to" not in s["msg"] and "PR #23 failed at deploy" in s["dpaused"] and s["paused"] == "" and lock_free(s), (s["deploys"], s["msg"], s["dpaused"]))
sa = fast("dp-a2", merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE, files=QF(["23", "25"], started=["23"]), units="")
sb = fast("dp-b", merge="ok", reuse=sa, pr="25", units="")   # the PR behind it, which the queue started at the merge, runs on while deploy.paused stands
check("(b) the next queued PR starts at the failed one's merge and goes on while deploy.paused stands: merged by the queue, not stopped before its merge, not stopped at the deploy lock (the pause was there when it merged)",
      sb["rc"] == 0 and sb["deployed"] and "PR #25 FAILED" not in sb["msg"] and "PR #25 merged and deployed" in sb["msg"] and sb["started"] == ["25"], (sb["rc"], sb["msg"], sb["started"], sb["log"][-500:]))
check("(f) ...and its green deploy (main's run passed) clears deploy.paused by itself, the log says so", sb["dpaused"] == "" and "the deploy pause is cleared" in sb["log"], (sb["dpaused"], sb["log"][-500:]))
def dpause_while_waiting(d): (d / "releases/deploy.paused").write_text(DPAUSED)   # a deploy of another release failed while this one waited for the deploy lock
s = fast("dp-e", hold="until-waiting", lockhook=dpause_while_waiting, files=QF(["25"], started=["25"]), units="25", pr="25")
check("(e) a release that waits for the deploy lock while deploy.paused appears fails \"deploy paused\": merged, not deployed, it left the queue, queue.paused untouched; the lock is let go",
      s["rc"] == 1 and not s["deploys"] and "FAILED at deploy paused" in s["msg"] and "merged and not deployed" in s["msg"] and s["queue"] == [] and s["paused"] == "" and s["dpaused"] == DPAUSED and lock_free(s), (s["rc"], s["msg"], s["queue"], s["paused"], s["deploys"]))
sa3 = fast("dp-a3", merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE, units="")
sr = d("dp-resume", "--resume", reuse=sa3)
check("(f) release.sh deploy --resume: deploys go on (deploy.paused gone), the queue's own pause is not touched", sr["rc"] == 0 and sr["dpaused"] == "" and "deploys resumed" in sr["out"], (sr["rc"], sr["out"], sr["dpaused"]))
sr = d("dp-resume-both", "--resume", files={"releases/deploy.paused": DPAUSED, "releases/queue.paused": PAUSED})
check("(f) ...with both pauses standing it clears only deploy.paused and says queue --resume is the other", sr["dpaused"] == "" and sr["paused"] == PAUSED and "release.sh queue --resume resumes it" in sr["out"], (sr["out"], sr["paused"]))
sq = q("dp-qresume", "--resume", files={"releases/deploy.paused": DPAUSED, "releases/queue.paused": PAUSED})
check("(f) queue --resume resumes queue.paused only and says deploys are still paused", sq["paused"] == "" and sq["dpaused"] == DPAUSED and "deploys are still paused" in sq["out"] and "deploy --resume" in sq["out"], (sq["out"], sq["paused"], sq["dpaused"]))
sl = q("dp-list", "--list", files={"releases/deploy.paused": DPAUSED, "releases/queue.paused": PAUSED})
check("queue --list shows both pauses, each with its own resume", "paused: PR #22 failed at main's tests" in sl["out"] and "deploys paused: PR #22 failed at deploy" in sl["out"] and "deploy --resume" in sl["out"], sl["out"])

# ---- 18. the two merge queues. GitHub's merge queue is the default (no host file, mode off, shadow, a file that does not read); the host file's `mode = "on"` hands the PRs to salamander's own merge queue (`salamander mq`) instead.
# The release queue then routes by COUNT and starts ONE thing at a time: one PR waiting is a lone release (run(), no call to `salamander mq`), two or more go as ONE group (`salamander mq add N1 N2...`, `mq wait` for each, one deploy of
# the merge through the same deploy gate as a GitHub-queue release, `done:` for each PR). The host file also names the deploy lock this script takes (`deploy_lock`). The fake `salamander mq` answers `mq wait <pr>` per PR from RT_MQ_PRS (mq_prs=).
ON = 'mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n'
M1 = "a1a1a1a" + "0" * 33; M2 = "b2b2b2b" + "0" * 33; M3 = "c3c3c3c" + "0" * 33
HIST_G = ",".join([GOOD, BASE, M1, M2, M3])
STRAY = "5757000000000000000000000000000000000057"   # a live checkout that is not in the history: the deploy gate's (a) is closed
MQ_ADD2 = "mq add 23 25 --repo example-owner/stackshot"
def wait_(n, slice_=300): return f"mq wait {n} --repo example-owner/stackshot --timeout {slice_}"
def prlog(s, n): p = s["dir"] / f"releases/pr-{n}.log"; return p.read_text() if p.exists() else ""
def glog(s): p = s["dir"] / "releases/group-23.log"; return p.read_text() if p.exists() else ""
def handed(s): d = s["dir"] / "releases/mq-on"; return sorted(p.name for p in d.iterdir()) if d.is_dir() else []
def started_args(s): p = s["dir"] / "started-args"; return p.read_text().splitlines() if p.exists() else []
GLOG = f"{M2} Merge pull request #25 from agent/two;{M1} Merge pull request #23 from agent/one"
QS = QF(["23", "25"], started=["23"])   # a group of 23 and 25 the release queue started: the lead is marked
def grp(name, prs=("23", "25"), tip=M2, **kw):   # a group release of the PRs, as its unit runs it: the live checkout at BASE (main's tip before the group), the queue merged up to `tip`
    full = [m for m in (M1, M2, M3) if HIST_G.index(m) <= HIST_G.index(tip)]
    opts = dict(raw=["--run-group", *prs], pr=prs[0], mqhost=ON, mq="off", units="", history=HIST_G, live=BASE, live_after=tip, tip=tip, fullshas=",".join(full), files=QF(list(prs), started=[prs[0]]),
                runs=json.dumps([{"databaseId": 7, "headSha": tip}]), mq_prs=",".join(f"{n}=merged@{m[:7]}" for m, n in zip(full, prs)))
    return fast(name, **{**opts, **kw})
def gq_calls(s): return [l for l in s["gh"].splitlines() if "enqueuePullRequest" in l or l.startswith("pr merge")]

# -- a lone PR under mode on: run(), no call to the salamander merge queue; with the GitHub queue off (as mode on assumes) it is merged at once by the plain merge call
s = scenario("on-lone", merge="ok", mqhost=ON, mq="off")
check("mode on, one PR: released alone by run(): merged by the plain merge call (the GitHub ruleset's queue is off), deployed, no `salamander mq` call of any kind, the log says it is released alone",
      s["rc"] == 0 and s["deployed"] and not s["mq"] and plain_merges(s) and not enqueues(s) and "salamander merge queue (mode on): PR #23 is released alone" in s["log"], (s["rc"], s["mq"], s["log"][-500:]))
s = scenario("on-lone-nolock", merge="ok", mqhost='mode = "on"\n', mq="off")
check("mode on without deploy_lock in the host file: refused before anything is touched (FAILED at mq mode, with the line to add), one red report, nothing merged or deployed, no call to the queue",
      s["rc"] == 1 and "FAILED at mq mode" in s["log"] and "deploy_lock" in s["log"] and s["lockfile"].name in s["log"] and not merges(s) and not s["deployed"] and len(red(s)) == 1 and not s["mq"], (s["rc"], s["log"][-500:], s["gh"]))
s = scenario("on-lone-otherlock", merge="ok", mqhost='mode = "on"\ndeploy_lock = "/somewhere/else.lock"\n', mq="off")
check("mode on with a deploy_lock that is not the lock this script takes: refused the same way (the queue's push would not wait for a release), naming both files", s["rc"] == 1 and "FAILED at mq mode" in s["log"] and "/somewhere/else.lock" in s["log"] and not s["deployed"] and not merges(s), (s["rc"], s["log"][-500:]))
s = scenario("on-lone-marker", merge="ok", mqhost=ON, mq="off", files={"releases/mq-on/pr-23": "2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #26\n"})
check("mode on: a PR a group release handed to the salamander merge queue (its marker) is never merged by run(): FAILED at mq line, naming `salamander mq drop`, nothing merged or deployed, no call to the queue, the marker stays",
      s["rc"] == 1 and "FAILED at mq line" in s["log"] and "salamander mq drop 23" in s["log"] and not merges(s) and not s["deployed"] and not s["mq"] and handed(s) == ["pr-23"], (s["rc"], s["log"][-500:], s["gh"]))
s = scenario("on-lone-marker-late", merge="ok", mqhost=ON, mq="off", checks="pending,pass", mark_at_checks="1")
check("mode on: a lone release that was clear at its start and waits for its checks while a group takes its PR: the marker is read again just before the merge: FAILED at mq line, nothing merged, nothing deployed, no call to the queue",
      s["rc"] == 1 and "FAILED at mq line" in s["log"] and not merges(s) and not s["deployed"] and not s["mq"] and handed(s) == ["pr-23"], (s["rc"], s["log"][-500:], s["gh"]))
# GitHub's queue is the default: no host file, mode off, shadow, a file that does not read all take the enqueue path and never call `salamander mq`
for nm, host in (("nofile", None), ("off", "off"), ("shadow", "shadow"), ("badmode", 'mode = "sideways"\n'), ("badtoml", "mode = = on\n")):
    s = scenario(f"gh-default-{nm}", merge="ok", gq="queued,merged", mqhost=host)
    check(f"host file {nm}: GitHub's merge queue (the enqueue mutation, then the wait), no plain merge call, no `salamander mq` call",
          s["rc"] == 0 and s["deployed"] and len(enqueues(s)) == 1 and not plain_merges(s) and not s["mq"] and "mq line" not in s["log"] and "mq mode" not in s["log"], (s["rc"], s["log"][-500:], s["mq"]))
    if nm == "shadow": check("host file shadow: the log says the mode is no longer run and GitHub's queue is used", "the host file says shadow" in s["log"], s["log"][:600])
    if nm in ("badmode", "badtoml"): check(f"host file {nm}: the log says the mode does not read and GitHub's queue is used", "does not read" in s["log"], s["log"][:600])
# a marker (a group release handed the PR to the salamander queue) refuses the lone release in EVERY mode: a host file changed mid-group does not take the PR out of that queue
MARK = "2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #26\n"
for nm, host in (("nofile", None), ("off", "off"), ("shadow", "shadow"), ("badmode", 'mode = "sideways"\n'), ("on", ON)):
    s = scenario(f"marker-{nm}-dead", merge="ok", gq="queued,merged", mqhost=host, mq="off", files={"releases/mq-on/pr-23": MARK})
    check(f"host file {nm}, the marker's group release not running: FAILED at mq line, nothing merged or enqueued or deployed, no call to the queue, the marker stays, the log says how to clear it (queue --drop 23)",
          s["rc"] == 1 and "FAILED at mq line" in s["log"] and "is not running" in s["log"] and "release.sh queue --drop 23" in s["log"] and not merges(s) and not enqueues(s) and not s["deployed"] and not s["mq"] and handed(s) == ["pr-23"], (s["rc"], s["log"][-600:], s["gh"]))
s = scenario("marker-off-alive", merge="ok", gq="queued,merged", mqhost="off", mq="off", units="26", files={"releases/mq-on/pr-23": MARK})
check("host file off, the marker's group release (PR 26) still running: FAILED at mq line saying to wait for it, nothing merged",
      s["rc"] == 1 and "FAILED at mq line" in s["log"] and "stackshot-release-26) is still running" in s["log"] and not merges(s) and not enqueues(s) and not s["deployed"], (s["rc"], s["log"][-600:]))
s = scenario("marker-off-late", merge="ok", gq="queued,merged", mqhost="off", checks="pending,pass", mark_at_checks="1")
check("host file off: a marker that appears while the release waits for its checks is read again just before the enqueue: FAILED at mq line, nothing enqueued",
      s["rc"] == 1 and "FAILED at mq line" in s["log"] and not enqueues(s) and not merges(s) and not s["deployed"], (s["rc"], s["log"][-500:], s["gh"]))
# GitHub's own queue on as well as mode on: refused (two queues would merge into main)
s = scenario("on-github-queue-also", merge="ok", gq="queued,merged", mqhost=ON)
check("mode on with the GitHub ruleset's queue also on (a lone PR): FAILED at mq mode naming both queues, nothing enqueued, merged or deployed, no call to the salamander queue, one red report",
      s["rc"] == 1 and "FAILED at mq mode" in s["log"] and "GitHub's merge queue is on for main" in s["log"] and not enqueues(s) and not merges(s) and not s["deployed"] and not s["mq"] and len(red(s)) == 1, (s["rc"], s["log"][-500:], s["gh"]))
s = scenario("on-github-queue-unreadable", merge="ok", mqhost=ON, mq="fail")
check("mode on with GitHub's answer about its merge queue unreadable (three reads): refused as well, nothing merged",
      s["rc"] == 1 and "FAILED at mq mode" in s["log"] and "cannot be read" in s["log"] and not merges(s) and not s["deployed"], (s["rc"], s["log"][-500:]))
s = grp("on-group-github-queue-also", mq="on", mq_prs="")
check("mode on, a group release with GitHub's queue also on: FAILED at mq mode before anything is handed over (no `mq add`), nothing merged or deployed",
      s["rc"] == 1 and "FAILED at mq mode" in s["log"] + glog(s) and "GitHub's merge queue is on for main" in s["log"] + glog(s) and not any("mq add" in l for l in s["mq"]) and not s["deployed"] and handed(s) == [], (s["rc"], glog(s)[-500:], s["mq"]))

# -- the release queue routes by count
s = q("on-q-three", "23", "25", "35", mqhost=ON)
check("release queue, mode on, three waiting: ONE group release for all three, led by the first (marked started, the others are not), started as release.sh --run-group; no PR started alone, no `salamander mq` call from the queue itself",
      s["rc"] == 0 and s["started"] == ["23"] and s["started_marks"] == ["23"] and s["queue"] == ["23", "25", "35"] and len(started_args(s)) == 1 and started_args(s)[0].endswith("/release.sh --run-group 23 25 35")
      and "one group through the salamander merge queue" in s["qlog"] and not s["mq"], (s["rc"], s["started"], s["started_marks"], s["queue"], started_args(s), s["qlog"], s["out"]))
s = q("on-q-two", "23", "25", mqhost=ON)
check("release queue, mode on, two waiting: a group of two", s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25"), (s["started"], started_args(s)))
s = q("on-q-five", "23", "25", "35", "36", "37", mqhost=ON)
check("release queue, mode on, five waiting: a group of four (release.sh's own cap), the fifth waits for the next hand-off", s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25 35 36") and s["queue"] == ["23", "25", "35", "36", "37"] and "the others (37) wait for the next hand-off" in s["out"], (s["started"], started_args(s), s["out"]))
s = q("on-q-one", "23", mqhost=ON)
check("release queue, mode on, one waiting: a lone release (release.sh --run 23), not a group",
      s["started"] == ["23"] and s["started_marks"] == ["23"] and len(started_args(s)) == 1 and started_args(s)[0].endswith("/release.sh --run 23") and "--run-group" not in started_args(s)[0] and not s["mq"], (s["started"], started_args(s)))
for nm, host in (("shadow", "shadow"), ("off", "off"), ("nofile", None)):
    s = q(f"on-q-three-{nm}", "23", "25", "35", mqhost=host)
    check(f"release queue, host file {nm}, three waiting: GitHub's queue, every PR's release at once (up to four), no group", s["started"] == ["23", "25", "35"] and "--run-group" not in "".join(started_args(s)) and s["started_marks"] == ["23", "25", "35"], (s["started"], started_args(s)))
s = q("on-q-startfail", "23", "25", "35", mqhost=ON, start_fail="23")
check("release queue, mode on: a group whose unit cannot start skips its lead, the count is taken again, and the other two go as a group", s["started"] == ["25"] and started_args(s)[0].endswith("/release.sh --run-group 25 35") and s["queue"] == ["25", "35"] and s["started_marks"] == ["25"]
      and "could not start the release led by PR #23" in s["out"], (s["started"], started_args(s), s["queue"], s["started_marks"], s["out"]))
s = q("on-q-paused", "23", "25", mqhost=ON, files={"releases/queue.paused": PAUSED})
check("release queue, mode on, paused: nothing starts, group or not", s["started"] == [] and "paused" in s["out"], (s["started"], s["out"]))
s = q("on-q-busy", "27", mqhost=ON, units="23", files=QF(["23", "25"], started=["23"]))
check("release queue, mode on, a release the queue started is running: nothing else starts (one at a time), the queued PR waits", s["started"] == [] and s["queue"] == ["23", "25", "27"] and "is running; it starts the next one when it is deployed" in s["out"], (s["started"], s["out"]))
s = q("on-q-killed", "27", mqhost=ON, units="", files=QF(["23", "25"], started=["23"]))
check("release queue, mode on, the started release is not running (killed): nothing else starts, the output says --resume starts it again", s["started"] == [] and "not running (killed?)" in s["out"] and "queue --resume" in s["out"], (s["started"], s["out"]))
s2 = q("on-q-resume", "--resume", mqhost=ON, reuse=s, units="")
check("…and queue --resume then starts the waiting PRs again, the dead lead's mark cleared (a group of the three)", s2["started"] == ["23"] and started_args(s2)[0].endswith("/release.sh --run-group 23 25 27"), (s2["started"], started_args(s2), s2["out"]))
s = q("on-q-list", "--list", mqhost=ON, units="23", files=QF(["23", "25"], started=["23"]))
check("queue --list in mode on shows the lead running and the other waiting", "PR #23: running" in s["out"] and "PR #25: waiting" in s["out"], s["out"])
s = scenario("on-group-door-one", raw=["--group", "23"], mqhost=ON, units="")
check("release.sh --group with one PR: usage, exit 2, nothing started", s["rc"] == 2 and "usage: release.sh --group" in s["out"] and not s["started"], (s["rc"], s["out"]))
s = scenario("on-group-door-five", raw=["--group", "1", "2", "3", "4", "5"], mqhost=ON, units="")
check("release.sh --group with five PRs: refused (four at most), exit 2, nothing started", s["rc"] == 2 and "more than one hand-off" in s["out"] and not s["started"], (s["rc"], s["out"]))
s = scenario("on-rungroup-bad", raw=["--run-group", "23", "x"], mqhost=ON, units="")
check("release.sh --run-group with a word that is not a PR number: usage, exit 2, no queue call", s["rc"] == 2 and "usage: release.sh --run-group" in s["out"] and not s["mq"], (s["rc"], s["out"]))
s = scenario("on-group-door-running", raw=["--group", "23", "25"], mqhost=ON, units="23")
check("release.sh --group while the lead's unit runs: says so, exit 1, nothing started", s["rc"] == 1 and "already running" in s["out"] and not s["started"], (s["rc"], s["out"]))
s = scenario("on-group-door", raw=["--group", "23", "25"], mqhost=ON, units="")
check("release.sh --group 23 25: starts the unit stackshot-release-23 running --run-group 23 25", s["rc"] == 0 and s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25"), (s["rc"], s["out"], started_args(s)))

# -- a group: one `mq add`, a wait for each, one deploy through the deploy gate, a `done:` line per PR
s = grp("on-group-fast")
check("group of two (fast path): ONE `mq add 23 25`, then `mq wait` for each PR in turn, nothing else asked of the queue, no plain merge call and no enqueue",
      s["rc"] == 0 and s["mq"] == [MQ_ADD2, wait_(23), wait_(25)] and not merges(s) and "update-branch" not in s["gh"], (s["rc"], s["mq"], s["gh"], glog(s)[-600:]))
# a guard, not a test that fails first: run_group has no call to codex_review_start, so this passes today; it fails the day someone adds one there (the review is for the single-PR release, whose checks wait it runs beside)
check("group of two: no Codex review is started (the trial is for the one-PR release, whose checks it runs beside)", s["codex"] == [] and "codex review" not in glog(s), (s["codex"], glog(s)[-400:]))
check("group of two (fast path): deployed ONCE, at the later merge commit, pinned (DEPLOY_TO), before main's run is read; the gate says why it deployed at once",
      s["deploys"] == [M2] and s["order"][:2] == [f"deploy:{M2}", "client:message"] and "deploying b2b2b2b at once" in glog(s) and "main's full run follows" in glog(s), (s["deploys"], s["order"], glog(s)[-900:]))
check("group of two: a `done:` line in EACH PR's own log (what a waiter and the board hooks read), the same sha; no FAILED in either",
      all(re.search(r"^.*done: [0-9a-f]{7}, restarted ", prlog(s, n), re.M) for n in (23, 25)) and all("FAILED" not in prlog(s, n) for n in (23, 25)), (prlog(s, 23), prlog(s, 25)))
check("group of two: ONE report per PR, each green on its own (--release green --pr <that PR>), each naming the other, with the fast deploy's note; the deploy ran under the deploy lock, not through fd 9 of its children",
      len(s["msgs"]) == 2 and s["msgs"][0].endswith("--release | green | --pr | https://github.com/example-owner/stackshot/pull/23") and s["msgs"][1].endswith("--pr | https://github.com/example-owner/stackshot/pull/25")
      and "merged by the merge queue in one group with #23 #25" in s["msgs"][0] and "main's full run follows" in s["msgs"][0] and s["locks"] == ["held"] and s["fd9"] == "closed", (s["msgs"], s["locks"], s["fd9"]))
check("group of two: main's run for the merge is read after the deploy and recorded (last good = the merge); the PRs are marked released; the markers are gone, the locks free",
      s["lastgood"] == M2 and len(s["released"]) == 2 and handed(s) == [] and lock_free(s), (s["lastgood"], s["released"], handed(s)))
check("group of two, started by the release queue: both PRs leave the queue file and the lead's mark goes (nothing else waits), nothing is started", s["queue"] == [] and s["started_marks"] == [] and s["started"] == [], (s["queue"], s["started_marks"], s["started"]))
s = grp("on-group-queue", files=QF(["23", "25", "35"], started=["23"]))
check("group started by the release queue with a third PR waiting: both PRs of the group leave the queue, the third starts alone (the count is one) after the deploy", s["rc"] == 0 and s["queue"] == ["35"] and s["started"] == ["35"] and s["started_marks"] == ["35"], (s["queue"], s["started"], s["started_marks"], s["qlog"]))
BLIND = {"box/tools/board_health.py": 'print("FAIL stackshot-board-two.service: NameError: the config module broke"); raise SystemExit(1)\n'}   # a board that cannot be checked, whenever it is asked
s = grp("on-group-blind", files={**QF(["23", "25", "35"], started=["23"]), **BLIND})
check("group with a board that cannot be checked: the queue is paused before the group hands it on, so the third PR does not start; no report is green; not recorded as last-good",
      s["deploys"] == [M2] and s["started"] == [] and s["queue"] == ["35"] and "the config module broke" in s["paused"] and s["msgs"] and not [m for m in s["msgs"] if "| --release | green |" in m] and s["lastgood"] != M2,
      (s["deploys"], s["started"], s["queue"], s["paused"], s["lastgood"], s["msgs"], glog(s)[-900:]))
s = grp("on-group-live-blind", heads=M2, live=M2, files={**QS, **BLIND})
check("group already live with a board that cannot be checked: nothing deploys, the queue is paused, no report is green, not recorded as last-good",
      s["deploys"] == [] and "already live" in glog(s) and "the config module broke" in s["paused"] and s["msgs"] and not [m for m in s["msgs"] if "| --release | green |" in m] and s["lastgood"] != M2,
      (s["deploys"], s["paused"], s["lastgood"], s["msgs"], glog(s)[-900:]))
s = grp("on-group-byhand", files={})
check("a group release run by hand (nothing marked started): the same deploy, it touches nothing in the release queue", s["rc"] == 0 and s["deploys"] == [M2] and not s["started"] and not s["queue"], (s["rc"], s["queue"], s["started"]))
s = grp("on-group-three", prs=("23", "25", "35"), tip=M3)
check("group of three: one `mq add 23 25 35`, three waits, one deploy at the last merge commit, three `done:` lines and three reports",
      s["rc"] == 0 and s["mq"][0] == "mq add 23 25 35 --repo example-owner/stackshot" and len(s["mq"]) == 4 and s["deploys"] == [M3] and all("done: " in prlog(s, n) for n in (23, 25, 35)) and len(s["msgs"]) == 3, (s["mq"], s["deploys"], s["msgs"]))
s = grp("on-group-closed-gate", heads=STRAY, live=STRAY)
check("group of two when the live checkout is not behind the merge in the history (the deploy gate's (a) is closed): not the fast path; main's run for the merge is read BEFORE the single deploy, the reason is in the log",
      s["rc"] == 0 and s["deployed"] and s["order"][0] == "run-view" and "not deployed at the merge yet" in glog(s) and "(a) the live checkout" in glog(s) and all("done: " in prlog(s, n) for n in (23, 25)) and len(s["msgs"]) == 2, (s["order"], s["deploys"], glog(s)[-900:]))
s = grp("on-group-paused-gate", files={**QS, "releases/queue.paused": PAUSED})
check("a pause that is on disk before the group starts: it stops (queue paused) before anything is handed over", s["rc"] == 1 and "FAILED at queue paused" in glog(s) and not s["mq"] and not s["deployed"] and s["queue"] == ["23", "25"], (s["rc"], glog(s)[-400:], s["mq"], s["queue"]))
s = grp("on-group-live", heads=M2, live=M2)
check("group whose merge is live already (a later release deployed past it): nothing is deployed, `done:` says already live in each PR's log, main's full run is still waited for and recorded",
      s["rc"] == 0 and not s["deployed"] and all("already live" in prlog(s, n) and "done: " in prlog(s, n) for n in (23, 25)) and "already live" in s["msgs"][0] and s["lastgood"] == M2, (s["rc"], s["deploys"], glog(s)[-600:], s["msgs"], s["lastgood"]))
s = grp("on-group-pick", pickfiles="docs/a.md,client/hooks/session-start.sh")
check("group of two: ONE session pick from the files of both PRs (the start-loaded hook asks for a recycle), the recycle flagged per PR", s["rc"] == 0 and "session pick: recycle" in glog(s) and s["msg"].count("recycle-due") == 2, (glog(s)[-600:], s["msg"]))
s = grp("on-group-pick-off", pickfiles="docs/a.md,stackshot/model/next_rules.py", notice="notify", session_off=True)
check("group of two with [session] enabled = false: no pick, no notice, no recycle (the group's report says nothing of sessions); both PRs are still deployed once and reported", s["rc"] == 0 and s["deployed"] and "session pick" not in glog(s) and not s["notice"] and s["msg"].count("recycle-due") == 0 and len(s["msgs"]) == 2 and all("--release | green | --pr" in m for m in s["msgs"]), (glog(s)[-500:], s["msg"], s["notice"]))

# -- the queue ejects or fails one PR: the rest still go out
s = grp("on-group-eject-second", prs=("23", "25"), tip=M1, mq_prs=f"23=merged@{M1[:7]},25=ejected", files=QF(["23", "25"], started=["23"]))
check("group where the queue ejects the second PR: the first is deployed ONCE at its merge, with its `done:` line; the second is reported as a failed release of its own, with the queue's reason; the exit status is 1 (a PR failed)",
      s["rc"] == 1 and s["deploys"] == [M1] and "done: " in prlog(s, 23) and "FAILED at merge queue" in prlog(s, 25) and "conflicts with main or with PR #1 ahead of it" in prlog(s, 25) and "done: " not in prlog(s, 25)
      and "FAILED" not in prlog(s, 23), (s["rc"], s["deploys"], prlog(s, 23), prlog(s, 25), glog(s)[-600:]))
check("ejected second PR: one red report for it ([release] PR #25 FAILED at merge queue, naming the reason) and one green for the first; the group's failure pauses nothing and the queue goes on (both leave the queue file)",
      len(s["msgs"]) == 2 and sum("FAILED at merge queue" in m and "PR #25" in m for m in s["msgs"]) == 1 and sum("PR #23 merged and deployed" in m for m in s["msgs"]) == 1 and not s["paused"] and s["queue"] == [], (s["msgs"], s["paused"], s["queue"]))
check("ejected PR: its marker is gone (the queue no longer holds it) and it is not merged by a lone release's path; no `mq drop` was needed", handed(s) == [] and not merges(s) and not any(l.startswith("mq drop") for l in s["mq"]), (handed(s), s["mq"]))
s = grp("on-group-eject-notice", prs=("23", "25"), tip=M1, mq_prs=f"23=merged@{M1[:7]},25=ejected", files=QF(["23", "25"], started=["23"]), pickfiles="stackshot/model/next_rules.py", notice="notify")
check("group where the queue ejects the second PR: the live notice names only the merged PR (#23), never the ejected one",
      len(s["notice"]) == 1 and s["notice"][0].startswith("release: stackshot PR #23 \u2014 stackshot PR #23 is live at ") and "#25" not in s["notice"][0], (s["notice"], s["msgs"]))
s = grp("on-group-eject-deploy-fails", prs=("23", "25"), tip=M1, mq_prs=f"23=merged@{M1[:7]},25=ejected", files=QF(["23", "25"], started=["23"]), deploy_fail="1")
check("group where the queue ejects the second PR and the deploy of the first fails: the group's red report names only the merged PR (#23), never the ejected one",
      (lambda d: s["rc"] == 1 and len(d) == 1 and "[release] PR #23 FAILED at deploy" in d[0] and "#25" not in d[0])([m for m in s["msgs"] if "FAILED at deploy" in m]), (s["rc"], s["msgs"]))
# plural-wording guard only: it passes on the code before the merged-names fix too
s = grp("on-group-notice-both", prs=("23", "25"), tip=M2, pickfiles="stackshot/model/next_rules.py", notice="notify")
check("group where both PRs merge: the live notice names both, in the plural",
      len(s["notice"]) == 1 and s["notice"][0].startswith("release: stackshot PRs #23 #25 \u2014 stackshot PRs #23 #25 are live at "), s["notice"])
s = grp("on-group-eject-first", tip=M2, prs=("23", "25"), mq_prs=f"23=failed,25=merged@{M2[:7]}", fullshas=M2)
check("group where the queue fails the FIRST PR (its checks failed in the group): the second still goes out, once, with its `done:` line; the first reports the queue's reason", s["rc"] == 1 and s["deploys"] == [M2] and "done: " in prlog(s, 25) and "FAILED at merge queue" in prlog(s, 23) and "required check suites failed" in prlog(s, 23), (s["rc"], s["deploys"], prlog(s, 23), glog(s)[-500:]))
s = grp("on-group-none", mq_prs="23=failed,25=ejected", files=QF(["23", "25", "35"], started=["23"]))
check("group where the queue merges none of them: nothing deployed, both reported failed with their reasons, no pause (they were the PRs' own failures), the queue goes on with the next PR",
      s["rc"] == 1 and not s["deployed"] and "FAILED at merge queue" in prlog(s, 23) and "FAILED at merge queue" in prlog(s, 25) and len(red(s)) == 2 and not s["paused"] and s["queue"] == ["35"] and s["started"] == ["35"], (s["rc"], s["msgs"], s["queue"], s["started"], s["paused"]))

# -- any failure of the queue itself ends in a clear line and a pause of the release queue, never a silent drop and never a merge by a lone release's path
def paused_group(s, step):   # the failure is in the log, each PR's log, one red report, the release queue paused with the PRs still first in it, nothing deployed, and a lone release's path merged nothing
    return (s["rc"] == 1 and f"FAILED at {step}" in glog(s) and all(f"FAILED at {step}" in prlog(s, n) for n in (23, 25)) and len(red(s)) == 1 and s["paused"] and not merges(s) and not s["deployed"])
s = grp("on-group-add-refused", mq_add="refused", files=QF(["23", "25", "35"], started=["23"]))
check("mq add refused by salamander (its own `salamander mq:` message, exit 1): FAILED at mq add with the message, the queue paused with all three PRs still queued (first), nothing merged, no unit started for the next, the markers gone",
      paused_group(s, "mq add") and "is not open yet" in glog(s) and s["queue"] == ["23", "25", "35"] and not s["started"] and handed(s) == [], (s["rc"], glog(s)[-600:], s["queue"], s["paused"], handed(s)))
check("mq add refused: the PRs are let go of in the queue (a best-effort `mq drop` each) and told in the red report that `release.sh queue --resume` tries them again", s["mq"][1:] == ["mq drop 23 --repo example-owner/stackshot", "mq drop 25 --repo example-owner/stackshot"] and "queue --resume" in s["msgs"][0], (s["mq"], s["msgs"]))
s = scenario("on-group-after-refused", merge="ok", mqhost=ON, mq="off", reuse=s)
check("…and the same PR released alone afterwards goes through run() (no `mq line` refusal: the markers were cleared although the real `mq drop` of a PR never added exits 1 with `is not in the line`)",
      s["rc"] == 0 and s["deployed"] and "mq line" not in s["log"] and plain_merges(s), (s["rc"], s["log"][-400:]))
s = grp("on-group-add-timeout", mq_add="timeout", extra={"RELEASE_MQ_ON_ADD_TIMEOUT": "1"}, files=QF(["23", "25"], started=["23"]), secs=60)
check("mq add that never answers (cut at RELEASE_MQ_ON_ADD_TIMEOUT): FAILED at mq add, saying it took more than the cap; the release queue paused; nothing merged", paused_group(s, "mq add") and "took more than 1s" in glog(s), (s["rc"], glog(s)[-500:], s["paused"]))
s = grp("on-group-nosal", nosalamander=True, files=QF(["23", "25"], started=["23"]))
check("no salamander on PATH: FAILED at mq, nothing merged, the release queue paused, no marker left", paused_group(s, "mq") and handed(s) == [], (s["rc"], glog(s)[-400:], handed(s)))
s = grp("on-group-wait-error", tip=M1, mq_prs=f"23=merged@{M1[:7]},25=error", files=QF(["23", "25", "35"], started=["23"]))
check("mq wait fails with salamander's own error AFTER the first PR merged: the merged PR is DEPLOYED all the same (once, at its merge, with its `done:` line and its green report) and never logged FAILED; only the unresolved PR is: FAILED at mq wait with the message, dropped from the merge queue (the merged one is not), one red report for it",
      s["rc"] == 1 and s["deploys"] == [M1] and "done: " in prlog(s, 23) and "FAILED" not in prlog(s, 23) and "FAILED at mq wait" in prlog(s, 25) and "state file unreadable" in prlog(s, 25) and "done: " not in prlog(s, 25)
      and "mq drop 25 --repo example-owner/stackshot" in s["mq"] and "mq drop 23 --repo example-owner/stackshot" not in s["mq"] and not merges(s)
      and sum("FAILED at mq wait" in m and "PRs #25" in m for m in s["msgs"]) == 1 and sum("PR #23 merged and deployed" in m for m in s["msgs"]) == 1 and len(red(s)) == 1 and handed(s) == [], (s["rc"], glog(s)[-900:], s["mq"], s["msgs"]))
check("…and the release queue is paused (written before the deploy's lock was let go), the merged PR leaves the queue file, the unresolved one stays first with the one behind it, nothing is started",
      s["paused"] and s["queue"] == ["25", "35"] and s["started"] == [] and "mq wait" in s["paused"], (s["paused"], s["queue"], s["started"]))
s = grp("on-group-notinline", mq_prs="23=notinline,25=notinline", files=QF(["23", "25"], started=["23"]))
check("mq wait says the PR is not in the line (exit 2, not a give-up): FAILED at mq wait, the release queue paused, nothing merged", paused_group(s, "mq wait") and "is not in the line" in glog(s), (s["rc"], glog(s)[-500:]))
s = grp("on-group-tested", mq_prs="23=tested,25=tested", files=QF(["23", "25"], started=["23"]))
check("mq wait answers the shadow verdict (exit 3: the queue is not in mode on): not a verdict a group can use, FAILED at mq wait, paused, nothing merged", paused_group(s, "mq wait") and "exited 3" in glog(s), (s["rc"], glog(s)[-500:]))
s = grp("on-group-gaveup-paused", mq_prs="23=gaveup,25=gaveup", mq_status="paused", files=QF(["23", "25"], started=["23"]))
check("a wait slice ran out and the queue says it is paused (mq status): FAILED at mq, with the queue's reason, the PRs dropped, the release queue paused, nothing merged, the markers gone",
      paused_group(s, "mq") and "the merge queue is paused: the merge push failed 5 times" in glog(s) and "mq drop 23 --repo example-owner/stackshot" in s["mq"] and any(l.startswith("mq status --json") for l in s["mq"]) and handed(s) == [], (s["rc"], glog(s)[-600:], s["mq"]))
s = grp("on-group-gaveup-blocked", mq_prs="23=gaveup,25=gaveup", mq_status="blocked", files=QF(["23", "25"], started=["23"]))
check("the same for a queue that is blocked (a bad repo config): FAILED at mq with `blocked: bad repo config`", paused_group(s, "mq") and "blocked: bad repo config" in glog(s), (s["rc"], glog(s)[-500:]))
s = grp("on-group-gaveup-cap", mq_prs="23=gaveup,25=gaveup", extra={"RELEASE_MQ_WAIT_CAP": "700"}, files=QF(["23", "25"], started=["23"]))
check("a queue that stays healthy but gives no verdict: the wait goes on in slices (each followed by one look at the queue) until RELEASE_MQ_WAIT_CAP, then FAILED at mq wait naming the cap, the PRs dropped, the release queue paused",
      paused_group(s, "mq wait") and "gave no verdict on PR #23 within 700s" in glog(s) and s["mq"].count(wait_(23)) + s["mq"].count(wait_(23, 100)) >= 2 and sum(l.startswith("mq status --json") for l in s["mq"]) >= 2 and "mq drop 25 --repo example-owner/stackshot" in s["mq"], (s["rc"], glog(s)[-600:], s["mq"]))
s = grp("on-group-drop-fails", tip=M1, mq_prs=f"23=merged@{M1[:7]},25=error", mq_drop="fail", mq_status="active", files=QF(["23", "25"], started=["23"]))
check("a drop that fails for another reason (the queue state cannot be locked) while `mq status` still lists the PR as active: its marker stays (a lone release's path refuses it) and the log says so, with the command",
      "could not be dropped from the merge queue (salamander mq drop 25: salamander mq: cannot lock the queue state)" in glog(s) and handed(s) == ["pr-25"] and s["paused"], (glog(s)[-600:], handed(s)))
s = scenario("on-group-after-drop-fails", merge="ok", mqhost=ON, mq="off", reuse=s, raw=["--run", "25"], pr="25")
check("... and run() then refuses PR 25 on its marker: nothing merged", s["rc"] == 1 and "FAILED at mq line" in prlog(s, 25) and not merges(s), (s["rc"], s["out"][-300:]))
s = grp("on-group-drop-fails-gone", tip=M1, mq_prs=f"23=merged@{M1[:7]},25=error", mq_drop="fail", files=QF(["23", "25"], started=["23"]))
check("a drop that fails but `mq status` lists no active entry for the PR: the queue does not hold it, so the marker goes", handed(s) == [] and s["paused"], (glog(s)[-400:], handed(s)))
s = grp("on-group-mode-changed", mqhost="shadow", files=QF(["23", "25"], started=["23"]))
check("the host file went from on to shadow before the group started: FAILED at mq mode, nothing handed to the queue (no `mq` call), the release queue paused with the PRs still first", paused_group(s, "mq mode") and not s["mq"] and "now \"shadow\"" in glog(s), (s["rc"], glog(s)[-400:], s["mq"]))
s = grp("on-group-nolock", mqhost='mode = "on"\n', files=QF(["23", "25"], started=["23"]))
check("the host file lost its deploy_lock: FAILED at mq mode, nothing handed over, the release queue paused", paused_group(s, "mq mode") and not s["mq"] and "deploy_lock" in glog(s), (s["rc"], glog(s)[-400:]))
s = grp("on-group-qpaused", files={**QF(["23", "25"], started=["23"]), "releases/queue.paused": "PR #22 failed at main's tests after its merge\n"})
check("a group the release queue started and a pause that came before it ran: nothing handed to the queue, nothing merged; the PRs stay first in the release queue", s["rc"] == 1 and "FAILED at queue paused" in glog(s) and not s["mq"] and not s["deployed"] and s["queue"] == ["23", "25"], (s["rc"], glog(s)[-400:], s["mq"], s["queue"]))
s = grp("on-group-byhand", mq_add="refused", files={})
check("a group release run by hand (not started by the release queue): the same failure, but it pauses nothing in the release queue", s["rc"] == 1 and "FAILED at mq add" in glog(s) and not s["paused"], (s["rc"], glog(s)[-300:], s["paused"]))

# -- the real wording of salamander's answers (lib/mq/mq_cli.py): the blocked line (exit 2, no "gave up"), exit 4, a driver line on stderr before the verdict, a PR the queue ejects because it is merged already
s = grp("on-group-driverline", mq_driverline="1")
check("a line on stderr before the verdict (`driver started`, printed when `mq wait` had to start the driver again): the verdict is the line that starts with `PR n`, so the merge commit is found and the group deploys",
      s["rc"] == 0 and s["deploys"] == [M2] and "merge queue: PR 23 merged: merged in group g1 at a1a1a1a" in glog(s) and all("done: " in prlog(s, n) for n in (23, 25)), (s["rc"], s["deploys"], glog(s)[-600:]))
check("the real `mq add` answer (`PR n: queued` for each PR, then the `mode on: ...` line) is read: the log names the last line", "handed over in one call (mode on: tested groups are merged into main; driver started" in glog(s), glog(s)[:700])
s = grp("on-group-blocked", mq_prs="23=blocked,25=blocked", files=QF(["23", "25"], started=["23"]))
check("the real blocked answer (`PR n is waiting and the queue is blocked: ...`, exit 2 with no `gave up`): FAILED at mq with the queue's reason, the PRs dropped, the release queue paused, nothing merged",
      paused_group(s, "mq") and "the merge queue is blocked" in glog(s) and "bad repo config" in glog(s) and "mq drop 23 --repo example-owner/stackshot" in s["mq"], (s["rc"], glog(s)[-500:]))
s = grp("on-group-skipped", mq_prs="23=skipped,25=skipped", files=QF(["23", "25"], started=["23"]))
check("exit 4 (a replay that built the group and tested nothing): not a verdict a group can use, FAILED at mq wait naming the exit status, paused, nothing merged", paused_group(s, "mq wait") and "exited 4" in glog(s), (s["rc"], glog(s)[-500:]))
s = grp("on-group-ejected-merged", mq_prs=f"23=ejectedmerged,25=merged@{M2[:7]}", prstate_after=f"23=MERGED@{M1}")
check("the queue ejects a PR with `pull request is merged` and GitHub says it is merged (the queue merged it in an earlier push of the group): it is on main, so it is deployed with the group, `done:` in both logs, never logged FAILED, not dropped from the queue, no red report",
      s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "mq drop 23" not in "\n".join(s["mq"]) and red(s) == [] and handed(s) == [],
      (s["rc"], prlog(s, 23), s["deploys"], s["mq"], s["msgs"]))
s = grp("on-group-ejected-open", mq_prs=f"23=ejectedmerged,25=merged@{M2[:7]}", files=QF(["23", "25"], started=["23"]))
check("…and the same ejection of a PR GitHub still shows open is that PR's failure with the queue's words (as before), the other goes out",
      s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at merge queue" in prlog(s, 23) and "pull request is merged" in prlog(s, 23) and "done: " in prlog(s, 25), (s["rc"], prlog(s, 23), s["deploys"]))

# -- a merge happened, then the queue could not go on: the merged PRs are deployed, only the unresolved ones fail
s = grp("on-group-cap-merged", prs=("23", "25", "35"), tip=M2, mq_prs=f"23=merged@{M1[:7]},25=merged@{M2[:7]},35=gaveup", extra={"RELEASE_MQ_WAIT_CAP": "400"}, files=QF(["23", "25", "35"], started=["23"]))
check("two PRs merged and the third gets no verdict within the cap: the two are deployed once (`done:` in both logs, no FAILED in either), the third alone is reported FAILED at mq wait (dropped from the queue), the release queue is paused with only the third left in it",
      s["rc"] == 1 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "FAILED at mq wait" in prlog(s, 35) and "gave no verdict on PR #35 within 400s" in prlog(s, 35)
      and "mq drop 35 --repo example-owner/stackshot" in s["mq"] and s["paused"] and s["queue"] == ["35"] and s["started"] == [] and len(s["msgs"]) == 3, (s["rc"], s["deploys"], glog(s)[-900:], s["queue"], s["msgs"]))
check("…the reports: green for each merged PR, one red for the third naming the step and that the merged ones were deployed", sum("merged and deployed" in m for m in s["msgs"]) == 2 and sum("PRs #35 FAILED at mq wait" in m and "#23 #25, merged by the same group, are deployed next" in m for m in s["msgs"]) == 1, s["msgs"])
s = grp("on-group-paused-merged", tip=M1, mq_prs=f"23=merged@{M1[:7]},25=gaveup", mq_pauseq="1", files=QF(["23", "25"], started=["23"]))
check("a pause of release.sh's own queue (a lone release rolled back) while the group waits for its second PR, after the first merged: the first is deployed, the second is dropped from the merge queue and reported FAILED at queue paused, stays first in the release queue; the original pause text stands",
      s["rc"] == 1 and s["deploys"] == [M1] and "done: " in prlog(s, 23) and "FAILED" not in prlog(s, 23) and "FAILED at queue paused" in prlog(s, 25) and "mq drop 25 --repo example-owner/stackshot" in s["mq"]
      and s["queue"] == ["25"] and s["started"] == [] and s["paused"].startswith("PR #22 failed at the main tests"), (s["rc"], s["deploys"], glog(s)[-700:], s["queue"], s["paused"]))
s = grp("on-group-paused-none", mq_prs="23=gaveup,25=gaveup", mq_pauseq="1", files=QF(["23", "25"], started=["23"]))
check("the same pause with nothing merged yet: FAILED at queue paused, both PRs dropped from the merge queue, nothing merged or deployed, both stay first in the release queue, the lead's mark goes, the pause is the one that was there",
      s["rc"] == 1 and "FAILED at queue paused" in glog(s) and all("FAILED at queue paused" in prlog(s, n) for n in (23, 25)) and not s["deployed"] and not merges(s) and s["queue"] == ["23", "25"] and s["started_marks"] == []
      and s["paused"].startswith("PR #22 failed at the main tests") and handed(s) == [] and "mq drop 23 --repo example-owner/stackshot" in s["mq"], (s["rc"], glog(s)[-600:], s["queue"], s["started_marks"], s["paused"]))
s = grp("on-group-nosha", mq_prs=f"23=mergednosha,25=merged@{M2[:7]}", prstate_after=f"23=MERGED@{M1}", files=QF(["23", "25"], started=["23"]))
check("an answer that names no merge commit: GitHub is asked for it (state, mergeCommit), and the group deploys at the later one", s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) for n in (23, 25)), (s["rc"], s["deploys"], glog(s)[-600:]))
s = grp("on-group-nosha-lost", tip=M2, mq_prs=f"23=mergednosha,25=merged@{M2[:7]}", fullshas=M2, files=QF(["23", "25"], started=["23"]))
check("…and when GitHub cannot name it either: that PR alone is reported merged, not live (FAILED at merge commit, never `done:`), the other is deployed", s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at merge commit" in prlog(s, 23) and "merged, not live" in prlog(s, 23) and "done: " not in prlog(s, 23) and "done: " in prlog(s, 25), (s["rc"], prlog(s, 23), s["deploys"]))

# -- a PR merged on GitHub already (an earlier run of the group was killed after the queue merged it): deployed with the group, never handed to the queue again
s = grp("on-group-premerged", tip=M2, prstate=f"23=MERGED@{M1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", files=QF(["23", "25"], started=["23"]))
check("one PR of the group is merged on GitHub already: only the other is handed to the queue (`mq add 25`, one wait), both are deployed once at the later merge commit, both get `done:`, neither is logged FAILED, and the report says the first had been merged by an earlier run",
      s["rc"] == 0 and s["mq"] == ["mq add 25 --repo example-owner/stackshot", wait_(25)] and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "#23 had been merged by an earlier run of this group" in s["msgs"][0] and handed(s) == [], (s["rc"], s["mq"], s["deploys"], s["msgs"]))
s = grp("on-group-premerged-all", tip=M2, prstate=f"23=MERGED@{M1},25=MERGED@{M2}", mq_prs="", files=QF(["23", "25"], started=["23"]))
check("every PR of the group is merged on GitHub already: no call to the queue at all, one deploy of the later merge commit, `done:` for both", s["rc"] == 0 and not s["mq"] and s["deploys"] == [M2] and all("done: " in prlog(s, n) for n in (23, 25)), (s["rc"], s["mq"], s["deploys"], glog(s)[-500:]))
s = grp("on-group-closed", tip=M1, prstate="25=CLOSED", mq_prs=f"23=merged@{M1[:7]}", files=QF(["23", "25"], started=["23"]))
check("a PR of the group that was closed meanwhile: reported FAILED at pr state on its own, never handed to the queue; the other goes through (`mq add 23`) and is deployed", s["rc"] == 1 and s["mq"][0] == "mq add 23 --repo example-owner/stackshot" and "FAILED at pr state" in prlog(s, 25) and s["deploys"] == [M1] and "done: " in prlog(s, 23), (s["rc"], s["mq"], prlog(s, 25)))

# -- the queue merges a group in one push: a PR whose wait is not reached (a pause, the cap, a queue error) may be on main already
s = grp("on-group-pause-then-merged", mq_prs=f"23=mergedpause@{M1[:7]}", prstate_after=f"25=MERGED@{M2}", files=QF(["23", "25"], started=["23"]))
check("the first PR merged and release.sh's queue was paused right after, the second was merged by the same push: it is read from GitHub before it is dropped, so both are deployed once, `done:` in both logs, none FAILED, no drop of the second, no wait for it, no red report",
      s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and not any("mq drop" in l or "mq wait 25" in l for l in s["mq"]) and red(s) == [] and handed(s) == [],
      (s["rc"], s["deploys"], glog(s)[-800:], s["mq"], s["msgs"]))
check("…and the pause that was there stands; nothing is started behind the group; both leave the release queue", s["paused"].startswith("PR #22 failed at the main tests") and s["started"] == [] and s["queue"] == [], (s["paused"], s["started"], s["queue"]))
s = grp("on-group-error-then-merged", mq_prs=f"23=merged@{M1[:7]},25=error", prstate_after=f"25=MERGED@{M2}", files=QF(["23", "25"], started=["23"]))
check("a `salamander mq:` error on the second wait while GitHub shows it merged: deployed with the first, none FAILED, the unit ends 0",
      s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "mq drop 25" not in "\n".join(s["mq"]), (s["rc"], s["deploys"], glog(s)[-600:], s["mq"]))
s = grp("on-group-pause-one-merged", prs=("23", "25", "35"), tip=M2, mq_prs=f"23=mergedpause@{M1[:7]}", prstate_after=f"25=MERGED@{M2}", files=QF(["23", "25", "35"], started=["23"]))
check("of the two PRs behind the first, one is merged on GitHub and one is not: the merged one is deployed, the other alone is FAILED (dropped from the queue, still first in the release queue), the release queue is paused",
      s["rc"] == 1 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "FAILED at queue paused" in prlog(s, 35) and "mq drop 35 --repo example-owner/stackshot" in s["mq"] and "mq drop 25" not in "\n".join(s["mq"])
      and s["queue"] == ["35"] and s["paused"], (s["rc"], s["deploys"], glog(s)[-700:], s["queue"]))

s = grp("on-group-lost-and-unresolved", mq_prs="23=gaveup", mq_pauseq="1", prstate_after="23=MERGED#-", files=QF(["23", "25"], started=["23"]))
check("the first PR is merged on GitHub with no commit to name (merged, not live), the release queue was paused while the group waited and the second is unresolved: the second is dropped from the merge queue and FAILED, the first is not called unmerged (`nothing was merged` is not said), nothing is deployed",
      s["rc"] == 1 and not s["deploys"] and "merged, not live" in prlog(s, 23) and "FAILED at queue paused" in prlog(s, 25) and "mq drop 25 --repo example-owner/stackshot" in s["mq"] and "nothing was merged" not in glog(s) and "mq drop 23" not in "\n".join(s["mq"]), (s["rc"], glog(s)[-900:], s["mq"]))
check("…the lost PR leaves the release queue file, the unresolved one stays first, the pause that was there stands, nothing is started",
      s["queue"] == ["25"] and s["paused"].startswith("PR #22 failed at the main tests") and s["started"] == [], (s["queue"], s["paused"], s["started"]))

# -- GitHub cannot be read when the group looks at a PR it has no answer for
s = grp("on-group-state-unreadable", tip=M1, mq_prs=f"23=mergedpause@{M1[:7]}", prstate_after=f"25=MERGED@{M2}", prstate_failn="99", files=QF(["23", "25"], started=["23"]))
check("the first PR merged, the release queue was paused, and GitHub's state of the second cannot be read (twice, with a pause between): the second is NOT dropped from the merge queue and not called FAILED or not merged, its marker stays, it is reported unresolved with the reason, and the merged first is deployed",
      s["rc"] == 1 and s["deploys"] == [M1] and "done: " in prlog(s, 23) and "mq drop" not in "\n".join(s["mq"]) and handed(s) == ["pr-25"] and "pr state unreadable" in prlog(s, 25) and "FAILED" not in prlog(s, 25) and "3" in s["sleeps"], (s["rc"], s["deploys"], glog(s)[-900:], s["mq"], handed(s), s["sleeps"]))
check("…and it stays first in the release queue, which is paused", s["queue"] == ["25"] and s["paused"], (s["queue"], s["paused"]))
s = grp("on-group-state-flaky", mq_prs=f"23=mergedpause@{M1[:7]}", prstate_after=f"25=MERGED@{M2}", prstate_failn="1", files=QF(["23", "25"], started=["23"]))
check("…one failed read is tried again: the second is then found merged and deployed with the first, none FAILED", s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "mq drop" not in "\n".join(s["mq"]), (s["rc"], s["deploys"], glog(s)[-600:]))

# -- a PR whose state is unknown is unresolved, never FAILED
s = grp("on-group-unknown-nothing", mq_prs="23=gaveup,25=gaveup", mq_pauseq="1", prstate_failn="99", prstate_after="999=OPEN", files=QF(["23", "25"], started=["23"]))
check("the release queue was paused while the group waited, nothing is known to be merged and GitHub cannot be read: neither PR is logged FAILED (each gets the `unresolved ... pr state unreadable` line), neither is dropped from the merge queue, both markers stay, 'nothing was merged' is not claimed, both stay in the release queue",
      s["rc"] == 1 and all("unresolved at queue paused" in prlog(s, n) and "pr state unreadable" in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and "mq drop" not in "\n".join(s["mq"]) and handed(s) == ["pr-23", "pr-25"]
      and "nothing was merged" not in glog(s) and "no PR is known to be merged" in glog(s) and s["queue"] == ["23", "25"] and not s["deploys"], (s["rc"], glog(s)[-900:], s["mq"], handed(s), s["queue"]))
s = grp("on-group-unknown-ejected", mq_prs=f"23=ejectedmerged,25=merged@{M2[:7]}", prstate_failn="99", prstate_after="999=OPEN", files=QF(["23", "25"], started=["23"]))
check("the queue ejects a PR as merged and GitHub's state of it cannot be read: it is NOT reported FAILED, not dropped, its marker stays, it is logged unresolved (pr state unreadable) and stays first in the release queue (paused); the PR that merged is deployed",
      s["rc"] == 1 and s["deploys"] == [M2] and "done: " in prlog(s, 25) and "unresolved" in prlog(s, 23) and "pr state unreadable" in prlog(s, 23) and "FAILED" not in prlog(s, 23) and "mq drop 23" not in "\n".join(s["mq"]) and handed(s) == ["pr-23"]
      and s["queue"] == ["23"] and s["paused"], (s["rc"], s["deploys"], prlog(s, 23), glog(s)[-700:], s["mq"], handed(s), s["queue"]))
s = grp("on-group-premerged-marker", tip=M2, prstate=f"23=MERGED@{M1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-23": "2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #23\n"})
check("a PR merged by an earlier run of the group that left its marker: the marker is removed when the PR joins the deploy", s["rc"] == 0 and handed(s) == [] and all("done: " in prlog(s, n) for n in (23, 25)), (s["rc"], handed(s)))


# mq_landing on a real repository: the queue's --no-ff merges of three PR branches into a group branch, main moved to the group head by fast-forward
ml = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-landing-")); dirs.append(ml)
mp = ml / "r"; g("init", "-q", "-b", "main", str(mp))
def mcommit(name, text, msg):
    (mp / name).write_text(text); g("add", "-A", cwd=mp); g("commit", "-qm", msg, cwd=mp); return g("rev-parse", "HEAD", cwd=mp)
c0 = mcommit("README.md", "0\n", "live")
heads = {}
for n in ("a", "b", "c"):
    g("checkout", "-q", "-b", "pr-" + n, c0, cwd=mp); heads[n] = mcommit(n + ".py", n + " = 1\n", "work " + n)
g("checkout", "-q", "-b", "group", c0, cwd=mp)
mrg = {}
for n in ("a", "b", "c"):
    g("merge", "-q", "--no-ff", "-m", "Merge pull request #%d from agent/%s" % (ord(n) - 96, n), "pr-" + n, cwd=mp); mrg[n] = g("rev-parse", "HEAD", cwd=mp)
g("update-ref", "refs/remotes/origin/main", mrg["c"], cwd=mp)   # main is fast-forwarded to the group head
(ml / "h.sh").write_text('set -u\neval "$(sed -n \'/^mq_landing() {/,/^}/p\' "$1")"\ncd "$2"\nmq_landing "$3"\n')
def landing(h): return subprocess.run(["bash", str(ml / "h.sh"), os.path.join(STACK, "release.sh"), str(mp), h], env=genv, capture_output=True, text=True, timeout=60).stdout.strip()
check("real git: each PR head of a --no-ff group pushed by fast-forward lands on its own merge commit on main's first-parent line (the earliest one that has the head in its ancestry)", [landing(heads[n]) for n in "abc"] == [mrg[n] for n in "abc"], ([landing(heads[n]) for n in "abc"], mrg))
check("real git: a commit on the first-parent line itself is its own landing commit; a commit that is not in main prints nothing", landing(c0) == c0 and landing("0" * 40) == "", (landing(c0), landing("0" * 40)))

# -- the queue merges by fast-forward push: GitHub may name no merge commit for a PR, its head is on main then
H1 = "d1d1d1d" + "0" * 33; H2 = "d2d2d2d" + "0" * 33; H3 = "d3d3d3d" + "0" * 33   # PR heads: the second parent of the queue's --no-ff merge commits
HIST_H = ",".join([GOOD, BASE, M1, M2, M3, H1, H2, H3])
s = grp("on-group-ff-one", prstate=f"23=MERGED#{H1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", landing=f"{H1}={M2}/{M1}", fullshas=f"{M1},{M2},{H1}", files=QF(["23", "25"], started=["23"]))
check("one PR merged already for which GitHub names no merge commit (the queue pushes the group head by fast-forward): its HEAD is not taken as the sha, the commit of main's first-parent line that brought it in is (the earliest: M1, not the later M2), so both are deployed once at M2, `done:` for both, none FAILED",
      s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25)) and f"rev-list --first-parent --ancestry-path {H1}..origin/main" in s["git"] and "landed on main as a1a1a1a" in glog(s), (s["rc"], s["deploys"], glog(s)[-700:], s["git"][-500:]))
s = grp("on-group-ff-two", prs=("23", "25", "35"), tip=M3, mq_prs=f"23=mergedpause@{M1[:7]}", prstate_after=f"25=MERGED#{H2},35=MERGED#{H3}", landing=f"{H2}={M3}/{M2},{H3}={M3}", fullshas=f"{M1},{M2},{M3},{H2},{H3}", files=QF(["23", "25", "35"], started=["23"]))
check("two PRs adopted after the first merged, each with a head and no merge commit: each is resolved to its own landing commit (M2 and M3, one line), the deploy is pinned to M3 (not to a head), all three get `done:`, none FAILED, no drop",
      s["rc"] == 0 and s["deploys"] == [M3] and all("done: " in prlog(s, n) and "FAILED" not in prlog(s, n) for n in (23, 25, 35)) and "mq drop" not in "\n".join(s["mq"]), (s["rc"], s["deploys"], glog(s)[-900:], s["mq"]))
s = grp("on-group-ff-ontheline", tip=M2, history=",".join([GOOD, BASE, H1, M2]), prstate=f"23=MERGED#{H1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", fplist=f"{M2},{H1}", fullshas=f"{H1},{M2}", files=QF(["23", "25"], started=["23"]))
check("a head that is itself on main's first-parent line (merged by fast-forward) is its own landing commit",
      s["rc"] == 0 and s["deploys"] == [M2] and all("done: " in prlog(s, n) for n in (23, 25)) and "landed on main as d1d1d1d" in glog(s), (s["rc"], s["deploys"], glog(s)[-700:]))
s = grp("on-group-ff-nolanding", prstate=f"23=MERGED#{H1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", fullshas=f"{M1},{M2},{H1}", files=QF(["23", "25"], started=["23"]))
check("…and a head that is not found on main's first-parent line is that PR alone reported merged, not live (FAILED at merge commit), the other is deployed, the lost one leaves the release queue",
      s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at merge commit" in prlog(s, 23) and "merged, not live" in prlog(s, 23) and "done: " in prlog(s, 25) and "23" not in s["queue"], (s["rc"], prlog(s, 23), s["deploys"], s["queue"]))
s = grp("on-group-ff-nolanding-all", prstate=f"23=MERGED#{H1},25=MERGED#{H2}", mq_prs="", fullshas=f"{M1},{M2},{H1},{H2}", files=QF(["23", "25"], started=["23"]))
check("every PR merged but none can be placed on main: nothing is deployed, both are merged, not live, the release queue is paused and both leave its file",
      s["rc"] == 1 and not s["deploys"] and all("merged, not live" in prlog(s, n) for n in (23, 25)) and s["paused"] and s["queue"] == [] and s["started"] == [], (s["rc"], s["deploys"], s["paused"], s["queue"]))
s = grp("on-group-premerged-nothing", tip=M2, prstate="23=MERGED#-,25=OPEN", mq_prs=f"25=merged@{M2[:7]}", fullshas=M2, files=QF(["23", "25"], started=["23"]))
check("…and when GitHub names neither a merge commit nor a head: that PR alone is FAILED at pr state as merged, not live; the other is deployed",
      s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at pr state" in prlog(s, 23) and "merged, not live" in prlog(s, 23) and "done: " in prlog(s, 25), (s["rc"], prlog(s, 23), s["deploys"]))
s = grp("on-group-nosha-lost-only", tip=M2, mq_prs="23=mergednosha,25=mergednosha", fullshas=M2, files=QF(["23", "25"], started=["23"]))
check("every PR of the group merged but no commit can be named for either: nothing is deployed, both are reported merged, not live, and the release queue is PAUSED (not handed on), the merged PRs out of its file",
      s["rc"] == 1 and not s["deploys"] and all("merged, not live" in prlog(s, n) and "FAILED at merge commit" in prlog(s, n) for n in (23, 25)) and s["paused"] and s["queue"] == [] and s["started"] == [], (s["rc"], s["deploys"], s["paused"], s["queue"], s["started"]))

# -- the hand-off is release.sh's own 4 PRs; no key of the rules file changes it (the queue is a chain, an entry is one PR)
s = q("on-q-chain-nokey", "23", "25", "35", "37", "44", mqhost=ON, files={"box/.github/mergequeue.toml": 'queue_mode = "chain"\n'})
check("chain rules, no other key: five waiting go as a hand-off of the first four, the fifth waits for the next", s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25 35 37"), (started_args(s), s["out"]))
s = q("on-q-stale-one", "23", "25", "35", mqhost=ON, files={"box/.github/mergequeue.toml": 'queue_mode = "chain"\ngroup_max = 1\n'})
check("a retired `group_max = 1` left in the rules file is not read: still a hand-off, not the one-at-a-time old path", s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25 35"), (started_args(s), s["out"]))
s = q("on-q-stale-fifty", "23", "25", "35", "37", "44", "45", mqhost=ON, files={"box/.github/mergequeue.toml": 'queue_mode = "chain"\ngroup_max = 50\ninflight_max = 3\n'})
check("a retired `group_max = 50` is not read either: six waiting go as a hand-off of the first four", s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25 35 37"), (started_args(s), s["out"]))
s = scenario("on-group-door-stale", raw=["--group", "23", "25", "35"], mqhost=ON, units="", files={"box/.github/mergequeue.toml": 'queue_mode = "chain"\ngroup_max = 1\n'})
check("release.sh --group with a retired `group_max = 1` in the rules file: not refused (the file is not read for the hand-off size)", "group_max" not in s["out"] and s["rc"] != 2, (s["rc"], s["out"]))

# -- queue --drop of a PR with a stale marker
STALE = "2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #23\n"
s = q("on-q-drop-stale", "--drop", "25", mqhost=ON, files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": STALE})
check("queue --drop of a PR whose marker is stale (its group release is gone and `mq status` no longer lists the PR): the marker is removed, named, and the PR is dropped as usual",
      s["rc"] == 0 and "stale marker" in s["out"] and "releases/mq-on/pr-25" in s["out"] and "dropped PR #25" in s["out"] and handed(s) == [] and s["queue"] == ["23"], (s["rc"], s["out"], handed(s), s["queue"]))
s = q("on-q-drop-stale-off", "--drop", "25", mqhost='mode = "off"\n', files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": STALE})
check("…the host file no longer on: the marker means nothing, it goes and the PR is dropped", s["rc"] == 0 and "dropped PR #25" in s["out"] and handed(s) == [], (s["rc"], s["out"], handed(s)))
s = q("on-q-drop-live", "--drop", "25", mqhost=ON, units="23", files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": STALE})
check("…but while its group release is running the marker is that release's own: refused, the marker path named, nothing changed",
      s["rc"] == 1 and "releases/mq-on/pr-25" in s["out"] and "dropped PR #25" not in s["out"] and handed(s) == ["pr-25"] and s["queue"] == ["23", "25"], (s["rc"], s["out"], handed(s), s["queue"]))

s = q("on-q-drop-bad-host", "--drop", "25", mqhost='mode = "bogus"\n', mq_status="error", files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": STALE})
check("queue --drop while the host file does not read (a file mid-edit) and `mq status` cannot be read either: the marker is NOT taken for stale, refused, the marker stays",
      s["rc"] == 1 and handed(s) == ["pr-25"] and "dropped PR #25" not in s["out"] and s["queue"] == ["23", "25"], (s["rc"], s["out"], handed(s), s["queue"]))
s = q("on-q-drop-bad-host-gone", "--drop", "25", mqhost='mode = "bogus"\n', files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": STALE})
check("…with a host file that does not read but `mq status` answering that the PR is not held: mq status decides, the marker goes", s["rc"] == 0 and handed(s) == [] and "dropped PR #25" in s["out"], (s["rc"], s["out"], handed(s)))


# -- both paths never handle one PR
s = grp("on-group-unit-running", units="25", files=QF(["23", "25"], started=["23"]))
check("a PR of the group has its own release unit running (a lone release by hand): the group is refused before anything is handed over (FAILED at release running), no call to the queue, nothing merged, the release queue paused",
      paused_group(s, "release running") and not s["mq"] and "stackshot-release-25" in glog(s), (s["rc"], glog(s)[-400:], s["mq"]))
for flag in ("--group", "--run-group"):
    s = scenario("on-dup" + flag, raw=[flag, "23", "23"], mqhost=ON, units="")
    check(f"release.sh {flag} 23 23: the same PR twice is refused (usage, exit 2), nothing started, no call to the queue", s["rc"] == 2 and "different PR numbers" in s["out"] and not s["started"] and not s["mq"], (s["rc"], s["out"]))
s = scenario("on-group-door-toomany", raw=["--group", "23", "25", "35", "37", "44"], mqhost=ON, units="")
check("release.sh --group with more PRs than one hand-off (4, release.sh's own number): refused with the number, nothing started", s["rc"] == 2 and "4 at most" in s["out"] and not s["started"], (s["rc"], s["out"]))
s = q("on-q-five", "23", "25", "35", "37", "44", mqhost=ON)
check("release queue, mode on, five waiting: one hand-off of the first four (release.sh's own 4); the fifth stays queued for the next hand-off",
      s["started"] == ["23"] and started_args(s)[0].endswith("/release.sh --run-group 23 25 35 37") and s["queue"] == ["23", "25", "35", "37", "44"] and "44" in s["out"] and "next hand-off" in s["out"], (s["started"], started_args(s), s["queue"], s["out"]))
s = q("on-q-drop-handed", "--drop", "25", mqhost=ON, mq_status="active", files={**QF(["23", "25"], started=["23"]), "releases/mq-on/pr-25": "2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #23\n"})
check("queue --drop of a PR a group release handed to the merge queue: says so and what to run (salamander mq drop), is not reported as dropped, exit 1, the release queue unchanged",
      s["rc"] == 1 and "handed to the merge queue" in s["out"] and "salamander mq drop 25" in s["out"] and "dropped PR #25" not in s["out"] and "releases/mq-on/pr-25" in s["out"] and handed(s) == ["pr-25"] and s["queue"] == ["23", "25"], (s["rc"], s["out"], s["queue"]))
s = q("on-q-drop-plain", "--drop", "25", mqhost=ON, files=QF(["23", "25"], started=["23"]))
check("queue --drop of a PR that is not with the merge queue: as before", s["rc"] == 0 and "dropped PR #25" in s["out"] and s["queue"] == ["23"], (s["rc"], s["out"], s["queue"]))

# -- after the merge: what a lone release's path does for its own deploy and its own failures
s = grp("on-group-unknown-sha", fullshas="", files=QF(["23", "25"], started=["23"]))
check("a merge commit the checkout cannot name after the fetch: FAILED at merge commit with `merged, not live (./deploy.sh by hand)`, the release queue paused (a merge happened: the merged PRs are out of its file), nothing deployed",
      s["rc"] == 1 and "FAILED at merge commit" in glog(s) and "merged, not live" in glog(s) and s["paused"] and not s["deployed"] and not merges(s), (s["rc"], glog(s)[-500:]))
s = grp("on-group-fetch-fails", fetch_fails="9", files=QF(["23", "25"], started=["23"]))
check("main cannot be fetched after the merge: FAILED at merge commit, merged and not deployed, the release queue paused", s["rc"] == 1 and "FAILED at merge commit" in glog(s) and s["paused"] and not s["deployed"], (s["rc"], glog(s)[-400:]))
s = grp("on-group-deploy-fails", deploy_fail="1", files=QF(["23", "25", "35"], started=["23"]))
check("the deploy of the merge fails (healthz): FAILED at deploy, one red report for the group, the release queue paused before the lock is let go, the third PR not started; no `done:` line in either PR's log",
      s["rc"] == 1 and "FAILED at deploy" in glog(s) and s["paused"] and not s["started"] and len(red(s)) == 1 and all("done: " not in prlog(s, n) for n in (23, 25)) and all("FAILED at deploy" in prlog(s, n) for n in (23, 25)), (s["rc"], glog(s)[-500:], s["paused"], s["started"]))
s = grp("on-group-ssh-follow-skipped", deploy_ssh="deploy-host", localdiff="stackshot/fleet/puller.py", dirty=" M release.sh", files=QF(["23", "25", "35"], started=["23"]))
check("a group release deployed over ssh whose checkout here cannot follow: FAILED at deploy, one red report that says the server is live and this checkout could not follow, the release queue paused, the third PR not started, no `done:` line",
      s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at deploy" in glog(s) and "could not follow" in glog(s) and s["paused"] and not s["started"] and len(red(s)) == 1 and all("done: " not in prlog(s, n) for n in (23, 25)), (s["rc"], s["deploys"], glog(s)[-500:], s["paused"], s["started"]))
REC_STALE = "57a1e000000000000000000000000000000057a1"; REC_SEED = {"remote/releases/last-good": REC_STALE + "\n"}
s = grp("on-group-record", deploy_ssh="deploy-host", files={**QF(["23", "25"], started=["23"]), **REC_SEED})
check("a group release with the server on another box: its record there is the group's merge, there before each PR's items are asked about, and copied again when the release ends",
      s["rc"] == 0 and s["lastgood"] == M2 and s["remote_lastgood"] == M2 and len(s["released"]) == 2 and s["remote_at_released"] == [M2, M2] and written(s) == [M2, M2, M2] and set(s["record_fds"]) == {"none"} and not_copied(s) == [],
      (s["rc"], s["lastgood"], s["remote_lastgood"], s["remote_at_released"], written(s), s["msgs"]))
check("…and that box is told the group runs under its first pull request only, as its unit is named: one entry, marked ended once the release ended",
      sorted(p.name for p in (s["dir"] / "remote/releases/running").glob("pr-*")) == ["pr-23"] and json.loads((s["dir"] / "remote/releases/running/pr-23").read_text())["ended"] is True
      and {l.split()[-1] for l in (s["dir"] / "ssh.log").read_text().splitlines() if "release_running.py" in l} == {"23"}, (s["dir"] / "ssh.log").read_text())
s = grp("on-group-record-fail",deploy_ssh="deploy-host", record_fails="99", files={**QF(["23", "25"], started=["23"]), **REC_SEED})
check("…and when the copy fails, one message for the whole group names its PRs, the release stays green",
      s["rc"] == 0 and len(records(s)) == 3 and s["remote_lastgood"] == REC_STALE and len(not_copied(s)) == 1 and "[release] the group release of PRs #23 #25:" in not_copied(s)[0] and red(s) == [], (s["rc"], records(s), s["msgs"]))
s = grp("on-group-record-deploy-fails", deploy_ssh="deploy-host", deploy_fail="1", files={**QF(["23", "25"], started=["23"]), **REC_SEED})
check("…a group release that fails at its deploy still copies the record as it stands when it ends, never the merge whose run was not read",
      s["rc"] == 1 and "FAILED at deploy" in glog(s) and s["released"] == [] and s["remote_lastgood"] == s["lastgood"] != M2 and written(s) == [s["lastgood"]], (s["rc"], s["lastgood"], s["remote_lastgood"], written(s)))

s = grp("on-group-closed-deploy-fails", deploy_fail="1", lastgood=STRAY, files=QF(["23", "25"], started=["23"]))   # STRAY closes the gate, so main's tests are waited for first
check("a group release that waited for main's tests and failed at its deploy records nothing: the merge never ran",
      s["rc"] == 1 and s["deploys"] == [M2] and "FAILED at deploy" in glog(s) and s["lastgood"] == STRAY, (s["rc"], s["deploys"], s["lastgood"], glog(s)[-400:]))
s = grp("on-group-closed-deploys", lastgood=STRAY, files=QF(["23", "25"], started=["23"]))
check("…and the same group, deployed, records its merge as the last good commit", s["rc"] == 0 and s["deploys"] == [M2] and s["lastgood"] == M2, (s["rc"], s["deploys"], s["lastgood"], glog(s)[-400:]))

s = grp("on-group-main-fails", main="fail", heads=f"{BASE},{M2}", live=M2, removed=GLOG, covered=GLOG, files=QF(["23", "25"], started=["23"]))
check("main's run fails on the group's merge after the fast deploy: rolled back to the last good commit, FAILED at main's tests, the release queue paused (pause on disk before the lock is let go), the PRs not marked released",
      s["rc"] == 1 and "FAILED at main's tests" in glog(s) and s["deploys"][-1].startswith("rollback") and s["paused"] and s["paused_at_rollback"] == "present" and not s["released"], (s["rc"], s["deploys"], glog(s)[-700:], s["paused"], s["paused_at_rollback"]))
check("…and the rollback names none of the group's own members as a rider (no `PR #23 was rolled back with #23`): no PR is told it was rolled back with itself, and no member gets a rolled-back marker",
      not any("was rolled back with" in m for m in s["msgs"]) and not (s["dir"] / "releases/pr-23.rolledback").exists() and not (s["dir"] / "releases/pr-25.rolledback").exists(), (s["msgs"],))
s = grp("on-group-lock-held", hold="until-waiting", flock_log=True, extra={"DEPLOY_LOCK_WAIT": "77"}, files=QF(["23", "25"], started=["23"]))   # never a fixed second: a measured start can reach the lock after it was let go
check("the deploy lock is held by a lone release (its merge or deploy under way): the group waits for it before its deploy, and the lock is the one the host file names (the queue's push takes the same file)",
      s["rc"] == 0 and "another release holds the deploy lock; waiting" in glog(s) and s["deploys"] == [M2], (s["rc"], glog(s)[-500:]))
flocks = {n: (s["dir"] / n).read_text().splitlines() if (s["dir"] / n).exists() else [] for n in ("flock_args", "flock_parents")}
waits = [l for l in flocks["flock_args"] if l.split()[-1:] == ["9"] and l != "-n 9"]   # every other call on the deploy lock's fd; the arguments are checked because the lock here is let go long before any wait ends
check("…and that lock is waited for twice (before the deploy, then to record the last good commit), each time for the configured DEPLOY_LOCK_WAIT and by no other form of flock",
      waits == ["-w 77 9"] * 2, (waits,))
check("…and no flock call is cut short by a `timeout` around it",
      flocks["flock_parents"] and "timeout" not in flocks["flock_parents"], (flocks["flock_parents"],))
src = pathlib.Path(STACK, "release.sh").read_text()
check("the code comment says how the two paths exclude each other (the host file's deploy_lock is the lock this script takes; one thing started at a time; the marker per handed PR)",
      "HOW THE TWO PATHS EXCLUDE EACH OTHER" in src and "deploy_lock" in src.split("HOW THE TWO PATHS EXCLUDE EACH OTHER", 1)[1][:900] and "MQ_HANDED" in src.split("HOW THE TWO PATHS EXCLUDE EACH OTHER", 1)[1][:1800])

# WAIT_MAIN's default and the workflow step that publishes the map
src = pathlib.Path(STACK, "release.sh").read_text(); WF0 = pathlib.Path(STACK, ".github/workflows/tests.yml").read_text()
check("WAIT_MAIN defaults to 5400 s (90 min: main's full run can be slow on a loaded host), with the reason given", 'WAIT_MAIN="${RELEASE_WAIT_MAIN:-5400}"' in src and "90 min" in src.split("WAIT_MAIN=")[1].split("\n")[0])
RF = pathlib.Path(STACK, ".github/workflows/suitemap-refresh.yml").read_text()
check("the map is published by the scheduled refresh workflow alone (artifact `suitemap`), and tests.yml, the gate, publishes and saves no map on any event", "name: suitemap\n" in RF and "actions/upload-artifact@v4" in RF and "name: suitemap\n" not in WF0 and "name: publish the map" not in WF0 and "actions/cache/save" not in WF0, "workflow")
STEP = RF.split("name: publish the map\n")[1].split("- name:")[0]
check("suitemap-refresh.yml: the publishing step never turns the run red (continue-on-error), a repeated upload of the same name replaces it (overwrite), and the map under the hidden folder .suitemap is uploaded (include-hidden-files)",
      "continue-on-error: true" in STEP and "overwrite: true" in STEP and "include-hidden-files: true" in STEP and "path: .suitemap/map.json" in STEP, STEP)



# -- review of PR 52: a group of the salamander queue and the release queue's two start paths
MK = lambda lead: f"2026-11-04T00:00:00Z handed to the merge queue by the group release led by PR #{lead}\n"
# mode on, the queue ejected the lead (its started mark and queue entry went) while the group release is still running: the members' markers say it is alive, nothing else starts
s = q("on-q-lead-ejected", "40", mqhost=ON, units="23", files={**QF(["25", "35"]), "releases/mq-on/pr-25": MK(23), "releases/mq-on/pr-35": MK(23)})
check("release queue, mode on, the group's lead was ejected (no started mark, not in the queue file) but its unit stackshot-release-23 still runs and the members' markers name it: nothing starts, no second group",
      s["started"] == [] and not started_args(s) and "the group release led by PR #23 is running" in s["out"], (s["started"], started_args(s), s["out"]))
s = q("on-q-lead-dead", "40", mqhost=ON, units="", files={**QF(["25", "35"]), "releases/mq-on/pr-25": MK(23), "releases/mq-on/pr-35": MK(23)})
check("…and with the lead's unit gone the markers do not hold the queue back: the waiting PRs start (as before)", s["started"] != [] and "is running" not in s["out"], (s["started"], s["out"]))
# the host file stops saying on mid-group: the plain path must not start lone releases of the PRs the salamander queue holds
s = q("off-q-marked", "40", mqhost="off", units="23", files={**QF(["23", "25", "35"], started=["23"]), "releases/mq-on/pr-25": MK(23), "releases/mq-on/pr-35": MK(23)})
check("release queue, host file switched to off mid-group: the PRs the salamander queue holds (markers) are NOT started alone; the new PR 40 starts; the log says why",
      s["started"] == ["40"] and "PR #25 is held by the salamander merge queue" in s["out"] and "PR #35 is held by the salamander merge queue" in s["out"] and not any(a.endswith(("--run 25", "--run 35")) for a in started_args(s)), (s["started"], started_args(s), s["out"]))



# the picker's index after the group's one deploy (release_scenario.py section 17 holds the single-PR cases): started once, on the deployed commit, and not when the group's merge was live already
WARM_G = "warmcmd --git history"
def wout(s): return str((s["rc"], s["msgs"], s["deploys"], s["order"], s["released"], s["lastgood"], s["mq"])).replace(str(s["dir"]), "@DIR")
gbase = grp("on-group-warm-base")
s = grp("on-group-warm", warm=WARM_G)
mw = re.search(r"--unit stackshot-suitemap-warm-([0-9a-f]{12}) .* --warm ([0-9a-f]{40})$", s["warm_sysrun"][0]) if len(s["warm_sysrun"]) == 1 else None
check("group of two that deployed: the picker's index is started once, in a unit named for the deployed commit, on that commit; the group's log says so (one line, after the group's `done:`), the command ran once and its checkout is gone, and the release is the same as without it",
      s["rc"] == 0 and s["deploys"] == [M2] and mw is not None and mw.group(2) == M2 and len(s["warm"]) == 1 and s["warm_dirs"] == [] and "suitemap warm: started stackshot-suitemap-warm-" in glog(s)
      and re.search(r"done: \w+, restarted[^\n]*\n[^\n]*suitemap warm: started", glog(s)) and s["warm_log"].rstrip().endswith(": done") and wout(s) == wout(gbase), (s["rc"], s["deploys"], s["warm_sysrun"], s["warm"], glog(s)[-500:]))
s = grp("on-group-warm-live", heads=M2, live=M2, warm=WARM_G)
check("group whose merge is live already: nothing was deployed, so no index is started", s["rc"] == 0 and not s["deployed"] and s["warm_sysrun"] == [] and s["warm"] == [] and "suitemap warm" not in glog(s), (s["warm_sysrun"], glog(s)[-300:]))
s = grp("on-group-warm-fail", warm=WARM_G, warmmode="fail")
check("group, a command that fails: the group is green and deployed as without it; the failure is a line in the unit's log", s["rc"] == 0 and s["deploys"] == [M2] and "the command failed (status 7)" in s["warm_log"] and len(s["msgs"]) == 2, (s["rc"], s["deploys"], s["warm_log"], len(s["msgs"])))


# ---- 19. a workflow run GitHub leaves `queued` with no jobs never starts and cannot be cancelled or rerun (RELEASE_ORPHAN_QUEUED, 30 min by default): the PR wait replaces it, once; the merge queue wait fails on it
# The stubs are GitHub as it is: such a run has no check runs, so while the newest tests run of the head is one, `pr checks` lists no suites row, only the other checks (passing), and the wait never passes on its own;
# the PR's reopen gives each workflow a new run (in progress) and the replaced run stays listed, queued (see ORPHAN_PY in _release_harness.py). A scenario that replaces nothing ends at its RELEASE_WAIT_CHECKS.
def orph(*runs): return json.dumps(list(runs))
def oc(s): return (s["dir"] / "orphan_calls").read_text().splitlines() if (s["dir"] / "orphan_calls").exists() else []
def closes(s): return [l for l in oc(s) if l.startswith("pr close") or l.startswith("pr reopen") or l.startswith("dequeue")]
def reopens(s): return [l for l in oc(s) if l.startswith("pr reopen")]
PRRUN = {"id": 4001, "age": 100}
JOB = [{"name": "suites", "status": "queued"}]
CAP60 = {"RELEASE_ORPHAN_QUEUED": "60"}
NOREPL = {**CAP60, "RELEASE_WAIT_CHECKS": "200"}   # nothing is replaced: the wait ends at its cap (3 min), before the second look at 5 min
STILL = "FAILED at checks: still pending after 3 min"
s = scenario("orphan-pr-replaced", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), extra=CAP60)
check("an orphaned PR check run (queued 100 s with no jobs, cap 60 s): the PR is closed and reopened exactly once, the log names the run, and the release goes on to merge and deploy",
      s["rc"] == 0 and s["deployed"] and closes(s) == ["pr close 23 --repo example-owner/stackshot", "pr reopen 23 --repo example-owner/stackshot"] and "run 4001 has been queued for more than 1 min with no jobs" in s["log"]
      and "closing and reopening PR #23 on the same head" in s["log"] and s["log"].count("replacing it with a new run") == 1 and len(enqueues(s)) == 1, (s["rc"], oc(s), s["log"]))
check("...while the orphan holds the tests job the other checks pass, and that is no pass: the wait says the suites check is not reported, and the replacement comes before the one enqueue",
      "no suites check reported yet" in s["log"] and at(s["log"], "no suites check reported yet", "replacing it with a new run", "enqueued: the merge queue accepted"), s["log"])
check("...the PR's state and head are read once (OPEN, on the head waited on), then its merge queue entry (none), right before the close", [l for l in oc(s) if l.startswith("pr view")] == ["pr view 23 --repo example-owner/stackshot --json state,headRefOid"]
      and oc(s).count("mqentry") == 1 and oc(s).index("pr view 23 --repo example-owner/stackshot --json state,headRefOid") == oc(s).index("mqentry") - 1 == oc(s).index("pr close 23 --repo example-owner/stackshot") - 2, oc(s))
s = scenario("orphan-pr-ghost", merge="ok", checks=",".join(["pending"] * 20 + ["pass"]), orphan_runs=orph(PRRUN), extra=CAP60)
check("the replaced run stays listed as queued beside the new one (GitHub keeps it): it is not replaced again, the PR is closed and reopened once over the whole wait",
      s["rc"] == 0 and s["deployed"] and len([l for l in closes(s) if l.startswith("pr close")]) == 1 and "again" not in s["log"], (s["rc"], oc(s)))
# salamander's poller file lists the runs as GitHub does, the orphan queued for ever (it cannot show jobs)
s = scenario("orphan-pr-poller", merge="ok", salamander="orphan,orphan,orphandone", checks="pass", orphan_runs=orph(PRRUN), extra=CAP60)
check("the poller file lists the orphan, queued longer than the cap: that is not a run going, so GitHub is read and the run replaced; the reopen's newer run is then going in the file (no GitHub read) until it completes, and the release merges",
      s["rc"] == 0 and s["deployed"] and closes(s) == ["pr close 23 --repo example-owner/stackshot", "pr reopen 23 --repo example-owner/stackshot"] and s["gh"].count("pr checks") == 2
      and "waiting on the ci-runs file, no GitHub call" in s["log"] and at(s["log"], "replacing it with a new run", "waiting on the ci-runs file", "checks pass"), (s["rc"], s["gh"].count("pr checks"), oc(s), s["log"]))
s = scenario("orphan-pr-poller-going", merge="ok", salamander="running,running,completed", checks="pass", extra=CAP60)
check("while the poller file shows a run of the head going, the orphan look makes no GitHub call either (no run list)", s["rc"] == 0 and s["deployed"] and not any(l.startswith("run list") for l in oc(s)), (oc(s), s["log"]))
s = scenario("orphan-pr-job", merge="ok", checks="pending,pending,pass", orphan_runs=orph({**PRRUN, "jobs": JOB}), extra=CAP60)
check("a queued run with one job (even a queued one) is not an orphan: nothing is closed or reopened", s["rc"] == 0 and s["deployed"] and closes(s) == [] and any(l.startswith("run view") for l in oc(s)) and "replacing" not in s["log"], (oc(s), s["log"]))
s = scenario("orphan-pr-young", merge="ok", checks="pass", orphan_runs=orph({"id": 4001, "age": 30}), extra=NOREPL)
check("a run queued 30 s with the cap at 60 s is not replaced at the first look, and its job list is not even read", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "replacing" not in s["log"] and not any(l.startswith("run view") for l in oc(s)), (s["msg"], oc(s), s["log"]))
check("...the wait says the suites check is not reported once in its 3 min (every 5 min, not every cycle)", s["log"].count("no suites check reported yet") == 1, (s["log"].count("no suites check reported yet"), s["sleeps"]))
s = scenario("orphan-pr-rerun-attempt", merge="ok", checks="pass", orphan_runs=orph({**PRRUN, "age": 99999, "started": 30}), extra=NOREPL)
check("a run created long ago whose attempt (a rerun of it) started 30 s ago, the cap at 60 s: its age is the attempt's, it is not replaced at the first look and its job list is not read",
      s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "replacing" not in s["log"] and not any(l.startswith("run view") for l in oc(s)) and any("startedAt" in l for l in oc(s) if l.startswith("run list")), (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-beside-completed", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN, {"id": 4002, "age": 50, "wf": "clean-text", "status": "completed"}), extra=CAP60)
check("an orphan beside another workflow's newest run that has completed: the completed run holds nothing, the orphan is replaced (one close, one reopen) and the release merges",
      s["rc"] == 0 and s["deployed"] and closes(s) == ["pr close 23 --repo example-owner/stackshot", "pr reopen 23 --repo example-owner/stackshot"] and "run 4001 has been queued" in s["log"] and "4002" not in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-pr-running", merge="ok", checks="pending,pending,pass", orphan_runs=orph({**PRRUN, "status": "in_progress"}), extra=CAP60)
check("a run that is not queued (in progress, no jobs listed) is not replaced", s["rc"] == 0 and closes(s) == [] and not any(l.startswith("run view") for l in oc(s)), oc(s))
s = scenario("orphan-pr-list-error", merge="ok", checks="pass", orphan_runs=orph(PRRUN), orphan_err="list", extra=NOREPL)
check("gh errors on the run list: nothing is replaced", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "replacing" not in s["log"], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-view-error", merge="ok", checks="pass", orphan_runs=orph(PRRUN), orphan_err="view", extra=NOREPL)
check("gh errors on the run view: nothing is replaced", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "replacing" not in s["log"], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-twice", merge="ok", checks="pending", orphan_runs=orph(PRRUN), orphan_after=orph(PRRUN, {"id": 4002, "new": True}), extra=CAP60)
check("a second orphan (run 4002, after the PR was closed and reopened once) fails the release at checks naming the run id; one close and one reopen only, nothing merged",
      s["rc"] == 1 and not s["deployed"] and "FAILED at checks: run 4002 is queued with no jobs again" in s["msg"] and len(closes(s)) == 2 and not merges(s), (s["rc"], s["msg"], oc(s)))
check("...the failure says how to try again by hand", "close and reopen the PR by hand (gh pr close 23, then gh pr reopen 23) or push a new commit to it, then run release.sh 23 again" in s["msg"], s["msg"])
s = scenario("orphan-pr-clock", merge="ok", checks="pending", orphan_runs=orph({"id": 4001, "age": 0}), orphan_after=orph({"id": 4001, "age": 0}), extra={"RELEASE_ORPHAN_QUEUED": "100", "RELEASE_WAIT_CHECKS": "600"})
check("the wait clock restarts once with the replacement (found at 300 s, a 600 s cap): the give-up keeps its message and its cap, counted again from the reopen: 15 sleeps before, one after the reopen, 30 more (46), not 31",
      s["rc"] == 1 and "FAILED at checks: still pending after 10 min" in s["msg"] and len(s["sleeps"]) == 46 and len(closes(s)) == 2, (s["rc"], s["msg"], len(s["sleeps"])))
s = scenario("orphan-pr-view-moved", merge="ok", checks="pass", orphan_runs=orph({**PRRUN, "view_status": "in_progress"}), extra=NOREPL)
check("the list says queued but the run view says the run has started meanwhile: not replaced", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-view-young", merge="ok", checks="pass", orphan_runs=orph({**PRRUN, "view_age": 10}), extra=NOREPL)
check("the run view dates the run younger than the cap (a re-created run): not replaced", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-close-error", merge="ok", checks="pass", orphan_runs=orph(PRRUN), prclose="fail", extra=NOREPL)
check("the close call errors and GitHub shows the PR open: no reopen, the PR is not touched, the wait goes on", s["rc"] == 1 and STILL in s["msg"] and len([l for l in oc(s) if l.startswith("pr close")]) == 1 and reopens(s) == []
      and "closing the PR to replace it failed" in s["log"], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-reopen-error", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), reopen="fail", extra=CAP60)
check("the reopen call errors four times: the release fails at checks saying the PR is CLOSED and how to reopen it", s["rc"] == 1 and "FAILED at checks: run 4001" in s["msg"] and "is CLOSED (reopen it by hand: gh pr reopen 23, then run release.sh 23 again)" in s["msg"] and len([l for l in oc(s) if l.startswith("pr reopen")]) == 4, (s["msg"], oc(s)))
# the default: 30 min exactly, pinned on both sides (the look is every 5 min: a run 1500 s old at the start is 1800 s old at the look 300 s later; 1499 s is 1799 s)
s = scenario("orphan-default-1800", merge="ok", checks=",".join(["pending"] * 17 + ["pass"]), orphan_runs=orph({"id": 4001, "age": 1500}))
check("the default RELEASE_ORPHAN_QUEUED is 1800 s: a run 1800 s old at the look is replaced, and the log says 30 min", s["rc"] == 0 and len(closes(s)) == 2 and "queued for more than 30 min with no jobs" in s["log"], (oc(s), s["log"]))
s = scenario("orphan-default-1799", merge="ok", checks="pass", orphan_runs=orph({"id": 4001, "age": 1499}), extra={"RELEASE_WAIT_CHECKS": "500"})
check("...and a run 1799 s old at the look (the look at 300 s) is not (the wait ends at 500 s, before the next look)", s["rc"] == 1 and closes(s) == [] and "replacing" not in s["log"], (s["msg"], oc(s), s["log"]))
# the merge queue: merge_group runs of this PR. The release never takes the PR out of the queue (it could not prove a removal was its own: GitHub cannot tell it whose call removed a PR, and a PR someone else took
# out would be put back, merged and deployed): an orphan of the current group fails the release at once, the PR left in the queue, the message saying what to do by hand
MQRUN = {"id": 5001, "age": 0, "event": "merge_group", "branch": "gh-readonly-queue/main/pr-23-0123abc"}
CAP120 = {"RELEASE_ORPHAN_QUEUED": "120"}
QUEUED5 = "queued,queued,queued,queued,merged"
MQFAIL = "FAILED at merge queue: run 5001 of PR #23's merge group has been queued for more than 2 min with no jobs"
def dequeues(s): return [l for l in oc(s) if l.startswith("dequeue")] + [l for l in s["gh"].splitlines() if "dequeuePullRequest" in l]
s = scenario("orphan-mq-fails", merge="ok", gq=QUEUED5, orphan_runs=orph(MQRUN), extra=CAP120)
check("an orphaned merge_group run of the PR (queued 120 s, no jobs): no dequeue call and no second enqueue; the release fails at merge queue naming the run, nothing merged or deployed",
      s["rc"] == 1 and not s["deployed"] and dequeues(s) == [] and closes(s) == [] and len(enqueues(s)) == 1 and MQFAIL in s["msg"] and not plain_merges(s), (s["rc"], s["msg"], oc(s), enqueues(s), s["log"][-800:]))
check("...the message says the PR is still in the merge queue and what to run: remove it from the queue on GitHub, then release.sh 23 again",
      "This release does not take the PR out of the merge queue" in s["msg"] and "the PR is still in the merge queue (" in s["msg"]
      and "remove PR #23 from the merge queue on GitHub, then run release.sh 23 again" in s["msg"], s["msg"])
check("...and no more than it knows: the PR may not merge from this group (GitHub can still build a new one), and a merge from the queue is not deployed by this release but by release.sh 23 again",
      "so the PR may not merge from this group (GitHub can still build a new one)" in s["msg"] and "if it merges from there this release does not deploy it" in s["msg"]
      and "if the PR merges from the queue meanwhile, run release.sh 23 again (it deploys a merged PR)" in s["msg"] and "cannot merge from" not in s["msg"], s["msg"])
# a state read that fails says nothing about now: the runs are looked at only on a cycle whose read showed the PR in the queue (an entry read earlier, the PR out of the queue since, is not looked at on old state)
s = scenario("orphan-mq-unread", merge="ok", gq="queued," + ",".join(["fail"] * 30) + ",merged", orphan_runs=orph(MQRUN), extra=CAP120)
check("the queue entry read once, then every read fails while the entry's orphan ages past the cap: no look at the runs on those cycles, no dequeue, no failure for it; the release merges once the read shows it",
      s["rc"] == 0 and s["deployed"] and not any(l.startswith("run list") and "merge_group" in l for l in oc(s)) and dequeues(s) == [] and len(enqueues(s)) == 1 and "5001" not in s["log"],
      (s["rc"], s["msg"], oc(s), s["log"][-800:]))
s = scenario("orphan-mq-other-pr", merge="ok", gq="queued,queued,queued,merged", orphan_runs=orph({**MQRUN, "branch": "gh-readonly-queue/main/pr-230-0123abc"}), extra=CAP120)
check("a merge_group run of another PR (pr-230) is not this PR's: nothing fails, the release merges", s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1, (oc(s), s["log"]))
s = scenario("orphan-mq-job", merge="ok", gq="queued,queued,queued,merged", orphan_runs=orph({**MQRUN, "jobs": [{"name": "suites", "status": "queued"}]}), extra=CAP120)
check("a merge_group run with a job is not an orphan", s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1, (oc(s), s["log"]))
s = scenario("orphan-mq-young", merge="ok", gq="queued,queued,merged", orphan_runs=orph(MQRUN), extra={"RELEASE_ORPHAN_QUEUED": "600"})
check("a merge_group run younger than the cap is not an orphan", s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1, (oc(s), s["log"]))
s = scenario("orphan-mq-error", merge="ok", gq="queued,queued,queued,merged", orphan_runs=orph(MQRUN), orphan_err="list", extra=CAP120)
check("gh errors on the run list in the merge queue wait: nothing fails for it, the release merges", s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1, (oc(s), s["log"]))

# ---- 19b. the runs of THIS enqueue only; every orphan at once; the PR left closed
GHOST = {"id": 5900, "age": 99999, "event": "merge_group", "branch": "gh-readonly-queue/main/pr-23-deadbee"}   # a group of an earlier enqueue of the same PR number: stays queued for ever
HEALTHY = {**MQRUN, "branch": "gh-readonly-queue/main/pr-23-0123abc", "jobs": JOB}
def views(s): return [l for l in oc(s) if l.startswith("run view")]
s = scenario("orphan-mq-ghost", merge="ok", gq=QUEUED5, orphan_runs=orph(GHOST, HEALTHY), extra=CAP120)
check("a ghost of an earlier enqueue of the same PR number (99999 s old, no jobs) beside the healthy new group (it has a job): nothing is dequeued, the ghost's job list is not even read, the release merges",
      s["rc"] == 0 and s["deployed"] and closes(s) == [] and len(enqueues(s)) == 1 and not any(" 5900 " in l for l in views(s)) and "replacing" not in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-mq-ghost-real", merge="ok", gq=QUEUED5, orphan_runs=orph(GHOST, MQRUN), extra=CAP120)
check("the ghost beside a real orphan of the current enqueue: the release fails naming the real one and not the ghost, no dequeue",
      s["rc"] == 1 and not s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1 and MQFAIL in s["msg"] and "5900" not in s["log"], (s["rc"], s["msg"], oc(s), s["log"][-800:]))
s = scenario("orphan-mq-since", merge="ok", gq=QUEUED5, orphan_runs=orph({**MQRUN, "id": 5101, "age": 60}, {**MQRUN, "id": 5102, "age": 400, "branch": "gh-readonly-queue/main/pr-23-aaaaaaa"}), extra=CAP120)
check("a run created 60 s before the enqueue call counts (the clocks differ a little); one created 400 s before it does not: only 5101 is named",
      s["rc"] == 1 and len(enqueues(s)) == 1 and "FAILED at merge queue: run 5101 of PR #23's merge group" in s["msg"] and "5102" not in s["log"], (s["rc"], s["msg"], oc(s), s["log"][-800:]))
s = scenario("orphan-mq-since-other-wf", merge="ok", gq=QUEUED5, orphan_runs=orph({**MQRUN, "id": 5101, "age": 60}, {**MQRUN, "id": 5102, "age": 400, "wf": "answer-frame", "branch": "gh-readonly-queue/main/pr-23-aaaaaaa"}), extra=CAP120)
check("...and the same when the run from before the entry is the only one of its workflow (answer-frame), so nothing newer supersedes it: only 5101 is named, 5102's job list is not read",
      s["rc"] == 1 and len(enqueues(s)) == 1 and "FAILED at merge queue: run 5101 of PR #23's merge group" in s["msg"] and "5102" not in s["log"] and not any(" 5102 " in l for l in views(s)), (s["rc"], s["msg"], oc(s), s["log"][-800:]))
# the PR case: only the runs of this head (gh run list --commit), the fake lists no other head's run
s = scenario("orphan-pr-otherhead", merge="ok", checks="pending,pending,pass", orphan_runs=orph({**PRRUN, "sha": "f" * 40}), extra=CAP60)
check("an orphaned run of ANOTHER head is not listed (the run list is asked for this head's commit): nothing is closed", s["rc"] == 0 and closes(s) == [] and any("--commit abc1234def5678abc1234def5678abc1234def56" in l for l in oc(s)), (oc(s), s["log"]))
s = scenario("orphan-pr-oldghost", merge="ok", checks="pending,pending,pass", orphan_runs=orph({**PRRUN, "age": 99999}), extra=CAP60)
check("a run of this head that is 99999 s old (left by an earlier release of it) and still the newest tests run is replaced once: it holds the wait (no suites check)", s["rc"] == 0 and len(closes(s)) == 2, (oc(s), s["log"]))
# only the newest run of each workflow is judged: an old orphan beside a newer run of its workflow that is going replaces nothing (the close would cancel that run)
s = scenario("orphan-pr-oldghost-newer", merge="ok", checks="pending,pending,pass", orphan_runs=orph({**PRRUN, "age": 99999}, {"id": 4002, "age": 50, "status": "in_progress", "jobs": JOB}), extra=CAP60)
check("an old orphan (99999 s) beside a newer tests run of the head in progress: nothing is closed, the orphan's job list is not even read, the release merges on the newer run's checks",
      s["rc"] == 0 and s["deployed"] and closes(s) == [] and views(s) == [] and "replacing" not in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-pr-other-going", merge="ok", checks=",".join(["pending"] * 20 + ["pass"]), orphan_runs=orph({**PRRUN, "wf": "answer-frame"}, {"id": 4002, "age": 50, "status": "in_progress", "jobs": JOB}), extra=CAP60)
check("an orphan of another workflow (answer-frame) while the tests run is in progress: nothing is closed at any look (the close would cancel the tests run)",
      s["rc"] == 0 and s["deployed"] and closes(s) == [] and "replacing" not in s["log"], (s["rc"], oc(s), s["log"]))
# several orphans at once
TWO = (PRRUN, {"id": 4002, "age": 100, "wf": "answer-frame"})
s = scenario("orphan-pr-two", merge="ok", checks=",".join(["pending"] * 20 + ["pass"]), orphan_runs=orph(*TWO), extra=CAP60)
check("two orphans of one head (tests and answer-frame), both listed after the reopen beside their new runs: one close and one reopen cover both, the log names both, the release is not failed 5 min later",
      s["rc"] == 0 and s["deployed"] and len(closes(s)) == 2 and "runs 4001, 4002 have been queued" in s["log"] and s["log"].count("replacing it with a new run") == 1 and "again" not in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-pr-two-third", merge="ok", checks="pending", orphan_runs=orph(*TWO), orphan_after=orph(*TWO, {"id": 4003, "new": True}), extra=CAP60)
check("the reopen's new tests run is queued with no jobs too: the release fails naming that run alone",
      s["rc"] == 1 and "FAILED at checks: run 4003 is queued with no jobs again" in s["msg"] and "4001" not in s["msg"] and len(closes(s)) == 2, (s["rc"], s["msg"], oc(s)))
# the same outage leaves the reopen's clean-text run queued with no jobs while its tests run goes: no second failure (the tests run would be cancelled; the checks pass without clean-text's)
s = scenario("orphan-pr-outage-second", merge="ok", checks=",".join(["pending"] * 20 + ["pass"]), orphan_runs=orph(PRRUN, {"id": 4002, "age": 100, "wf": "clean-text"}),
             orphan_after=orph(PRRUN, {"id": 4002, "age": 100, "wf": "clean-text"}, {"id": 9001, "new": True, "status": "in_progress", "jobs": JOB}, {"id": 9002, "new": True, "wf": "clean-text"}), extra=CAP60)
check("an orphan of clean-text after the reopen beside its tests run in progress: no failure 5 min later, one close and one reopen, the release merges",
      s["rc"] == 0 and s["deployed"] and len(closes(s)) == 2 and "again" not in s["log"] and "9002" not in s["log"], (s["rc"], s["msg"], oc(s), s["log"]))
MQ2 = (MQRUN, {**MQRUN, "id": 5002, "branch": "gh-readonly-queue/main/pr-23-0123abd"})
s = scenario("orphan-mq-two", merge="ok", gq=QUEUED5, orphan_runs=orph(*MQ2), extra=CAP120)
check("two merge_group orphans of the PR (an older group's and the current one's): only the current group's (the newest, 5002) is named in the failure, no dequeue",
      s["rc"] == 1 and not s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1 and "FAILED at merge queue: run 5002 of PR #23's merge group" in s["msg"] and "5001" not in s["log"], (s["rc"], s["msg"], oc(s), s["log"][-800:]))
# the current group: a group rebuilt after the orphan's (a failure ahead of it) has a newer run, going: the old group's orphan holds nothing
s = scenario("orphan-mq-rebuilt", merge="ok", gq=QUEUED5, orphan_runs=orph(MQRUN, {**MQRUN, "id": 5002, "branch": "gh-readonly-queue/main/pr-23-0123abd", "new": True, "after": 30, "status": "in_progress", "jobs": JOB}), extra=CAP120)
check("an orphan of the PR's first group beside the rebuilt group's newer run in progress: nothing fails, one enqueue, the release merges",
      s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1 and views(s) == [], (s["rc"], oc(s), s["log"]))
# the job list of the view must be a list
for how in ("absent", "null", "object"):
    s = scenario(f"orphan-pr-jobs-{how}", merge="ok", checks="pass", orphan_runs=orph({**PRRUN, "view_jobs": how}), extra=NOREPL)
    check(f"a run view whose job list is {dict(absent='missing', null='null', object='an object, not a list')[how]} is not an empty job list: nothing is replaced", s["rc"] == 1 and closes(s) == [] and views(s) != [], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-mq-jobs-absent", merge="ok", gq="queued,queued,queued,merged", orphan_runs=orph({**MQRUN, "view_jobs": "absent"}), extra=CAP120)
check("...and the same in the merge queue wait", s["rc"] == 0 and dequeues(s) == [] and views(s) != [] and len(enqueues(s)) == 1, (oc(s), s["log"]))
# the look in the merge queue wait is every 5 min, never once per poll
s = scenario("orphan-mq-cadence", merge="ok", gq="queued", orphan_runs=orph({**MQRUN, "jobs": JOB}), extra={"RELEASE_ORPHAN_QUEUED": "120", "RELEASE_QUEUE_WAIT": "600", "RELEASE_POLL_QUEUE": "10"})
mql = [l for l in oc(s) if l.startswith("run list") and "merge_group" in l]
check("the merge queue wait polls every 10 s up to its 600 s cap, and the runs are listed only every 5 min once the entry is 120 s old (120 and 420 s: 2 or 3 looks, never one per poll); nothing fails for a run with a job",
      s["rc"] == 1 and "FAILED at merge queue: still in the merge queue" in s["msg"] and len(s["sleeps"]) >= 55 and 2 <= len(mql) <= 3 and len(enqueues(s)) == 1 and dequeues(s) == [], (s["rc"], s["msg"], len(s["sleeps"]), len(mql)))

# the PR left closed
MK = "releases/orphan-reopen-23"
def marker(s): return (s["dir"] / MK).exists()
def is_closed(s): return (s["dir"] / "pr_closed").exists()
s = scenario("orphan-pr-closed-ok", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), extra=CAP60)
check("a replacement that went through leaves no marker and the PR open", s["rc"] == 0 and not marker(s) and not is_closed(s), (oc(s),))
s = scenario("orphan-pr-close-error2", merge="ok", checks="pass", orphan_runs=orph(PRRUN), prclose="fail", extra=NOREPL)
check("a close that errors and left the PR open: no reopen call, no marker, nothing closed", s["rc"] == 1 and not marker(s) and not is_closed(s) and reopens(s) == [], (oc(s), s["log"]))
# the PR as GitHub has it right before the close: closed or merged by someone else, or on another head, is not this release's to close
s = scenario("orphan-pr-closed-by-other", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prnow="CLOSED", extra=CAP60)
check("the PR was closed by someone else while the release waited (GitHub reads CLOSED before the close): no close and no reopen call, the release fails at pr state saying it does not reopen it",
      s["rc"] == 1 and closes(s) == [] and "FAILED at pr state: the PR is CLOSED: it was closed or merged while this release waited for its checks; this release did not close it and does not reopen it" in s["msg"] and not marker(s), (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-merged-meanwhile", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prnow="MERGED", extra=CAP60)
check("...and the same for a PR merged meanwhile", s["rc"] == 1 and closes(s) == [] and "FAILED at pr state: the PR is MERGED" in s["msg"], (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-head-moved", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prnow="moved", extra=CAP60)
check("the PR's head moved while the release waited: nothing is closed (its runs would be cancelled), the release fails at checks naming the new head and saying to run it again",
      s["rc"] == 1 and closes(s) == [] and "FAILED at checks: the PR's head moved to f00df00" in s["msg"] and "run release.sh 23 again" in s["msg"] and not marker(s), (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-state-unread", merge="ok", checks="pass", orphan_runs=orph(PRRUN), prnow="fail", extra=NOREPL)
check("GitHub's answer about the PR's state cannot be read before the close: nothing is closed, the wait goes on", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "nothing is closed, looked at again in 5 min" in s["log"], (s["msg"], oc(s), s["log"]))
# a PR in GitHub's merge queue (a rerun finds it there: an earlier release enqueued it) is never closed: closing would take it out of the queue
s = scenario("orphan-pr-in-queue", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prqueue="queued", extra=CAP60)
check("the PR is in GitHub's merge queue when its run is found queued with no jobs: no close and no reopen call, no marker; the release fails at checks naming the run and the entry, and saying what to do by hand",
      s["rc"] == 1 and not s["deployed"] and closes(s) == [] and not marker(s) and "mqentry" in oc(s) and not merges(s)
      and "FAILED at checks: run 4001 is queued with no jobs, and PR #23 is in the merge queue (QUEUED position 1)" in s["msg"] and "so nothing was closed" in s["msg"]
      and "remove PR #23 from the merge queue on GitHub, then run release.sh 23 again" in s["msg"] and "If the PR merges from the queue, run release.sh 23 again" in s["msg"], (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-queue-unread", merge="ok", checks="pass", orphan_runs=orph(PRRUN), prqueue="fail", extra=NOREPL)
check("GitHub's answer about the PR's merge queue entry cannot be read before the close: nothing is closed, no marker, the wait goes on", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and not marker(s)
      and "merge queue entry cannot be read; nothing is closed, looked at again in 5 min" in s["log"], (s["msg"], oc(s), s["log"]))
s = scenario("orphan-pr-queue-garbage", merge="ok", checks="pass", orphan_runs=orph(PRRUN), prqueue="garbage", extra=NOREPL)
check("...and the same for an answer that is not JSON", s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "merge queue entry cannot be read" in s["log"], (s["msg"], oc(s), s["log"]))
# a failed `gh pr checks` read is no answer: no look comes of it (it would take any failure for "no check reported" and close on it). gh's "no checks reported" (exit 1) is an answer: no check yet.
# The orphan is clean-text's, so the tests run is not held and the checks answer as RT_CHECKS says
CTRUN = {"id": 4001, "age": 100, "wf": "clean-text"}
s = scenario("orphan-pr-checks-unread", merge="ok", checks="unreadable,unreadable,pass", orphan_runs=orph(CTRUN), extra=CAP60)
check("the checks read fails (a 502) while a run of the head is queued with no jobs past the cap: no orphan look on those cycles (no run list, nothing closed), the wait goes on and the release merges once the read passes",
      s["rc"] == 0 and s["deployed"] and closes(s) == [] and not any(l.startswith("run list") for l in oc(s)) and "cannot be read this cycle (gh pr checks failed)" in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-pr-nochecks", merge="ok", checks="nochecks,pass", orphan_runs=orph(CTRUN), extra=CAP60)
check("...but gh's \"no checks reported\" (exit 1) is an answer: the look finds the run queued with no jobs and replaces it (one close, one reopen), and the release merges",
      s["rc"] == 0 and s["deployed"] and closes(s) == ["pr close 23 --repo example-owner/stackshot", "pr reopen 23 --repo example-owner/stackshot"] and "run 4001 has been queued for more than 1 min" in s["log"], (s["rc"], oc(s), s["log"]))
s = scenario("orphan-pr-handed", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prnow="handed", extra=CAP60)
check("a PR handed to the salamander merge queue while the release waited (found right before the close): that queue's PR is not this release's to close; nothing is closed, no marker, FAILED at mq line",
      s["rc"] == 1 and not s["deployed"] and closes(s) == [] and not marker(s) and "FAILED at mq line" in s["msg"] and not merges(s), (s["rc"], s["msg"], oc(s)))
# a close call that errored: GitHub can show the PR CLOSED after it, but not whose call closed it (every gh write is the same account), so the release never reopens it; the marker stays and the message says how
s = scenario("orphan-pr-close-error-other", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="fail", prnow="OPEN,CLOSED", extra=CAP60)
check("the close call errors and GitHub then shows the PR CLOSED: whose call closed it cannot be told, so it is not reopened (not even by the exit trap); the marker stays, the release fails at pr state saying how to reopen it by hand",
      s["rc"] == 1 and not s["deployed"] and reopens(s) == [] and marker(s) and "FAILED at pr state: closing PR #23 to replace run 4001 errored, and the PR is CLOSED: whether this release's call closed it cannot be told" in s["msg"]
      and "gh pr reopen 23" in s["msg"], (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-failclosed", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), prclose="failclosed", extra=CAP60)
check("a close call that errors although it closed the PR: GitHub shows it CLOSED, and it is not reopened (one close, no reopen call, not even by the exit trap); the release fails at pr state, nothing merged, the PR left closed with the marker",
      s["rc"] == 1 and not s["deployed"] and [l.split()[1] for l in closes(s)] == ["close"] and is_closed(s) and marker(s) and "whether this release's call closed it cannot be told" in s["msg"] and "gh pr reopen 23" in s["msg"]
      and not merges(s), (s["rc"], s["msg"], oc(s), s["log"][-800:]))
s = scenario("orphan-pr-close-late", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), prclose="failclosed", prnow="OPEN,lag,OPEN", extra=CAP60)
check("...and the same when GitHub shows that close only on the second read after the error, 10 s later (three reads of the PR in all): not reopened, the release fails at pr state",
      s["rc"] == 1 and not s["deployed"] and reopens(s) == [] and is_closed(s) and "whether this release's call closed it cannot be told" in s["msg"] and len([l for l in oc(s) if l.startswith("pr view")]) == 3, (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-close-unread", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="failclosed", prnow="OPEN,fail", extra=CAP60)
check("the close call errors (it closed the PR) and GitHub's answer about the state cannot be read on three reads: no reopen call, not even by the exit trap; the PR is left closed, the marker stays, the release fails saying how to go on",
      s["rc"] == 1 and reopens(s) == [] and is_closed(s) and marker(s) and "GitHub's answer about its state cannot be read: it is not reopened" in s["msg"] and "gh pr reopen 23" in s["msg"]
      and len([l for l in oc(s) if l.startswith("pr view")]) == 4, (s["rc"], s["msg"], oc(s)))
s2 = scenario("orphan-pr-close-unread-rerun", merge="ok", checks="pass", reuse=s)
check("...a rerun finds the PR CLOSED and the marker: it does not reopen it either, it fails at pr state naming the earlier release's close and how to reopen the PR by hand, and the marker stays",
      s2["rc"] == 1 and not s2["deployed"] and reopens(s2) == [] and is_closed(s2) and marker(s2) and "FAILED at pr state: the PR is CLOSED. An earlier release of it called to close it" in s2["msg"] and "gh pr reopen 23" in s2["msg"],
      (s2["rc"], s2["msg"], oc(s2), s2["log"][-600:]))
s = scenario("orphan-pr-closed-just-before", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="other", extra=CAP60)
check("someone else closed the PR after the look and before the close call (gh exits 0 saying it is already closed): not this release's close, no reopen call (the exit trap included), the PR stays closed, no marker, FAILED at pr state",
      s["rc"] == 1 and not s["deployed"] and reopens(s) == [] and is_closed(s) and not marker(s) and "FAILED at pr state: the PR was closed by someone else right before this release's close call" in s["msg"] and not merges(s), (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-pr-closed-after-reopen", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), gq="closed", extra=CAP60)
check("the exit trap never reopens someone else's close: the release replaced the run (one close, one reopen), then someone closed the PR while it waited for the merge queue; the release fails at pr state with no other reopen call",
      s["rc"] == 1 and not s["deployed"] and [l.split()[1] for l in closes(s)] == ["close", "reopen"] and "FAILED at pr state" in s["msg"] and not marker(s), (s["rc"], s["msg"], oc(s), s["log"][-600:]))
s = scenario("orphan-pr-reopen-error2", merge="ok", checks="pending,pending,pass", orphan_runs=orph(PRRUN), reopen="fail", extra=CAP60)
check("the four reopens failed: the PR stays closed, the marker stays, and the exit trap does not call reopen a fifth time",
      s["rc"] == 1 and is_closed(s) and marker(s) and len([l for l in oc(s) if l.startswith("pr reopen")]) == 4, (oc(s), s["msg"]))
# the exit trap: a close this release knows it made (its call answered) is reopened with no read first, three tries, and the log says what it did; a close call that never answered is not reopened
s = scenario("orphan-pr-killed", merge="ok", checks="pending", orphan_runs=orph(PRRUN), reopen="killfirst", extra=CAP60)
check("a release ended by a signal during the reopen: the exit trap reopens the PR (a second reopen call) without reading GitHub first (one read of the PR, before the close), the PR is open and no marker is left; the release did not deploy",
      s["rc"] != 0 and not s["deployed"] and len(reopens(s)) == 2 and not is_closed(s) and not marker(s) and len([l for l in oc(s) if l.startswith("pr view")]) == 1, (s["rc"], oc(s), s["log"][-800:]))
s = scenario("orphan-pr-killed-unread", merge="ok", checks="pending", orphan_runs=orph(PRRUN), reopen="killfirst", prnow="OPEN,fail", extra=CAP60)
check("...and the same when GitHub's answer about the PR's state cannot be read after the close: the close is this release's (its call was answered), so the exit trap reopens it all the same, and the log says so",
      s["rc"] != 0 and len(reopens(s)) == 2 and not is_closed(s) and not marker(s) and "is reopened on the way out" in s["log"], (s["rc"], oc(s), s["log"][-800:]))
s = scenario("orphan-pr-killed-twice", merge="ok", checks="pending", orphan_runs=orph(PRRUN), reopen="killfirst2", extra=CAP60)
check("a release ended by a signal during the reopen, and the exit trap's first reopen errors too: its second try reopens the PR (three reopen calls), no marker left, and the log says so",
      s["rc"] != 0 and not s["deployed"] and len(reopens(s)) == 3 and not is_closed(s) and not marker(s) and "is reopened on the way out" in s["log"], (s["rc"], oc(s), s["log"][-800:]))
s = scenario("orphan-pr-killed-unreopened", merge="ok", checks="pending", orphan_runs=orph(PRRUN), reopen="killfail", extra=CAP60)
check("...and when all three of the exit trap's reopens fail: the PR stays closed, the marker stays, and the log says it could not be reopened and how to reopen it",
      s["rc"] != 0 and len(reopens(s)) == 4 and is_closed(s) and marker(s) and "could not be reopened on the way out (3 tries)" in s["log"] and "gh pr reopen 23" in s["log"], (s["rc"], oc(s), s["log"][-800:]))
s = scenario("orphan-pr-killed-in-close", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="killapplied", extra=CAP60)
check("a signal that lands after GitHub took the close and before gh answered: the release cannot tell whether its call closed the PR, so the exit trap does not reopen it (no reopen call); the PR stays closed, the marker stays, the log says how to reopen it by hand",
      s["rc"] != 0 and not s["deployed"] and reopens(s) == [] and is_closed(s) and marker(s) and "this release ended during its call to close PR #23" in s["log"] and "gh pr reopen 23" in s["log"], (s["rc"], oc(s), s["log"][-800:]))
KILLED_READS = "this release ended during its call to close PR #23 (to replace a run queued with no jobs), before it could tell what that call did"
s = scenario("orphan-pr-killed-in-reads", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="failclosed", prnow="OPEN,kill", extra=CAP60)
check("a close call that errored (it closed the PR), and a signal during the reads that follow it: the release still cannot tell what its call did, so the exit trap does not reopen the PR and the log says how to do it by hand; the marker stays",
      s["rc"] != 0 and not s["deployed"] and reopens(s) == [] and is_closed(s) and marker(s) and KILLED_READS in s["log"] and "gh pr reopen 23" in s["log"], (s["rc"], oc(s), s["log"][-800:]))
# a close that GitHub shows only after the three reads that follow the error: at the next look the PR is CLOSED, and that close may be this release's own
s = scenario("orphan-pr-close-shown-later", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="failclosed", prnow="OPEN,lag,lag,lag,CLOSED", extra={**CAP60, "RELEASE_WAIT_CHECKS": "600"})
check("a close call errored and the three reads after it showed the PR open; the next look, 5 min later, finds it CLOSED: not called someone else's close, the release fails at pr state saying how to reopen it by hand, with no reopen call",
      s["rc"] == 1 and not s["deployed"] and reopens(s) == [] and is_closed(s) and [l.split()[1] for l in closes(s)] == ["close"]
      and "FAILED at pr state: the PR is CLOSED. This release's call to close it at an earlier look errored" in s["msg"] and "gh pr reopen 23" in s["msg"] and "this release did not close it" not in s["msg"], (s["rc"], s["msg"], oc(s)))
# a stop of the release's whole unit ends the log's tee too: the exit trap's lines go to the log file itself (a write to the dead tee's pipe would end the shell before the line). The signal lands while
# the shell's own stdout is the tee's pipe (during a read in a command substitution), not during a call that points it elsewhere
s = scenario("orphan-pr-killed-tee", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="failclosed", prnow="OPEN,kill", killtee="1", extra=CAP60)
check("the log's tee ends, then the signal that ends the release during the reads after its close call errored: the exit trap's line still reaches the log; no reopen call, the marker stays",
      s["rc"] != 0 and not s["deployed"] and (s["dir"] / "tee_killed").exists() and reopens(s) == [] and marker(s) and KILLED_READS in s["log"], (s["rc"], oc(s), s["log"][-800:]))
# a rerun: the marker holds "<second of the close call> <head> <run ids>". A rerun never reopens the PR (GitHub does not say whose call closed it)
T0 = int(time.time()) - 3600
OURS = {MK: f"{T0} {HEADSHA}\n", "pr_closed": str(T0 + 2)}
s = scenario("orphan-rerun-closed", merge="ok", checks="pass", files=OURS)
check("a rerun that finds the marker and the PR CLOSED does not reopen it (no reopen call): it fails at pr state naming the earlier release's close and how to reopen the PR by hand; the marker stays",
      s["rc"] == 1 and not s["deployed"] and reopens(s) == [] and marker(s) and is_closed(s) and "FAILED at pr state: the PR is CLOSED. An earlier release of it called to close it" in s["msg"] and "gh pr reopen 23" in s["msg"],
      (s["rc"], s["msg"], oc(s), s["log"][-600:]))
s = scenario("orphan-rerun-closed-nomark", merge="ok", checks="pass", files={"pr_closed": ""})
check("a PR that is CLOSED without the marker (someone else closed it) is not reopened: the release fails as before, with no reopen call",
      s["rc"] == 1 and not s["deployed"] and "FAILED at pr state: the PR is CLOSED" in s["msg"] and reopens(s) == [], (s["rc"], s["msg"], oc(s)))
s = scenario("orphan-rerun-stale-mark", merge="ok", checks="pass", files={MK: ""})
check("a marker left from earlier and the PR open: no reopen call, the marker is removed, the release merges", s["rc"] == 0 and s["deployed"] and not marker(s) and reopens(s) == [], (oc(s),))
# the marker names the runs that close was to replace: once the PR is open again (reopened by hand), a rerun passes over them at its FIRST look (GitHub can list one as the newest a moment after a reopen,
# its new run not shown yet); the close may never have taken effect, so from the next look on such a run is judged as any run
OLD = {**PRRUN, "age": 99999}
s = scenario("orphan-rerun-replaced-runs", merge="ok", checks="pass", files={MK: f"{T0} {HEADSHA} 4001\n"}, orphan_runs=orph(OLD), extra=NOREPL)
check("a rerun after the PR was reopened by hand (the marker names run 4001, the run its earlier release closed it to replace) does not close it again for 4001 at its first look (the wait ends before the next); the marker is removed",
      s["rc"] == 1 and STILL in s["msg"] and closes(s) == [] and "replacing" not in s["log"] and views(s) == [] and not marker(s), (s["rc"], s["msg"], oc(s), s["log"][-600:]))
# a run queued past the limit that an earlier release's close never replaced (the close call errored and left the PR open, and the reads after it failed, so that release ended with the marker):
# the rerun passes over it at its first look only, and replaces it itself at the next one
s = scenario("orphan-rerun-unreplaced", merge="ok", checks="pending", orphan_runs=orph(PRRUN), prclose="fail", prnow="OPEN,fail", extra=CAP60)
check("an earlier release's close call errors without closing the PR, and GitHub's answer about the state cannot be read after it: that release fails, the marker naming 4001 stays, the PR open",
      s["rc"] == 1 and marker(s) and "4001" in (s["dir"] / MK).read_text() and not is_closed(s) and reopens(s) == [] and "GitHub's answer about its state cannot be read" in s["msg"], (s["rc"], s["msg"], oc(s)))
n_calls, n_log = len(oc(s)), len(s["log"])
s2 = scenario("orphan-rerun-unreplaced-rerun", merge="ok", checks="pass", reuse=s, orphan_runs=orph(PRRUN), extra={**CAP60, "RELEASE_WAIT_CHECKS": "600"})
log2 = s2["log"][n_log:]
check("...the rerun passes over 4001 at its first look, and at the next, 5 min later, finds it still the newest tests run queued with no jobs: it replaces it itself (one close, one reopen), and merges and deploys",
      s2["rc"] == 0 and s2["deployed"] and [l for l in oc(s2)[n_calls:] if l.startswith("pr close") or l.startswith("pr reopen")] == ["pr close 23 --repo example-owner/stackshot", "pr reopen 23 --repo example-owner/stackshot"]
      and "run 4001 has been queued for more than 1 min with no jobs" in log2 and log2.count("replacing it with a new run") == 1 and not marker(s2) and not is_closed(s2), (s2["rc"], s2["msg"][-600:], oc(s2)[n_calls:], log2[-1200:]))
seq2 = [" ".join(l.split()[:2]) for l in oc(s2)[n_calls:] if l.startswith("run list") or l.startswith("pr close")]
check("...and the replacement comes at the second look (after 5 min of the wait), not the first", "pr close" in seq2 and seq2.index("pr close") >= 2, oc(s2)[n_calls:])
# the merge queue on a rerun: the PR is in the queue already (GitHub refuses the enqueue as already queued), with an entry an earlier release made 70 min ago and a group run of it queued with no jobs for 66 min
s = scenario("orphan-mq-rerun-queued", merge="ok", gq=QUEUED5, enq_fails="1", enq_kind="already", gq_since="4200", orphan_runs=orph({**MQRUN, "age": 4000}))
check("a rerun on a PR in the merge queue already: the orphaned run of its entry (older than this release's enqueue call, younger than the entry, GitHub's enqueuedAt) fails the release at once naming it; no dequeue, no second enqueue call",
      s["rc"] == 1 and not s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1 and "FAILED at merge queue: run 5001 of PR #23's merge group has been queued for more than 30 min with no jobs" in s["msg"]
      and "already in the merge queue" in s["log"], (s["rc"], s["msg"], oc(s), enqueues(s), s["log"][-1200:]))
s = scenario("orphan-mq-rerun-ghost", merge="ok", gq=QUEUED5, enq_fails="1", enq_kind="already", gq_since="4200", orphan_runs=orph({**GHOST, "age": 5000, "wf": "answer-frame"}, {**MQRUN, "age": 4000, "jobs": JOB}))
check("...and a group run older than that entry (an earlier entry's) is still not this entry's: nothing fails for it, its job list is not read",
      s["rc"] == 0 and s["deployed"] and dequeues(s) == [] and len(enqueues(s)) == 1 and not any(" 5900 " in l for l in views(s)), (s["rc"], oc(s), s["log"][-800:]))

# ---- 20. jobs of the merge group waiting for a runner (RELEASE_RUNNER_WAIT, 20 min by default): said once, in the log, and nothing else
# GitHub's Free plan runs 20 jobs at once, so a group's jobs can sit `queued` for most of an hour while the entry looks like a slow test run. The look is one read of the check runs of the group's head (status=queued), made
# only on a cycle that read the PR in the queue, once the entry is RELEASE_RUNNER_WAIT s old and then every 5 min until it is told; a job's wait is its started_at. A failed read says nothing and stops nothing.
def qreads(s): return [l for l in oc(s) if l.startswith("queued-check-runs")]
def runner_lines(s): return [l for l in s["log"].splitlines() if "waiting for a runner" in l]
RW = {"RELEASE_RUNNER_WAIT": "300"}
QJ = [{"name": "suites (shard 1/4)", "age": 0}, {"name": "suites (shard 2/4)", "age": 0}, {"name": "lint", "age": 0}]
GQ10 = ",".join(["queued"] * 10) + ",merged"
s = scenario("runner-wait-told", merge="ok", gq=GQ10, qjobs=json.dumps(QJ), extra=RW)
check("3 jobs queued for a runner past the 300 s cap: one line in the PR's log, saying 3 jobs wait for a runner, since when, and that it is not a test failure; the release goes on to merge and deploy",
      s["rc"] == 0 and s["deployed"] and len(runner_lines(s)) == 1 and "3 job(s)" in runner_lines(s)[0] and "not a test failure" in runner_lines(s)[0] and "since " in runner_lines(s)[0], (s["rc"], runner_lines(s), s["log"][-800:]))
check("...it is the only change: no message, no notice, one enqueue", len(s["msgs"]) == 1 and len(enqueues(s)) == 1, (s["msgs"], enqueues(s)))
check("...said once, never twice: the jobs still wait on every later cycle and the check runs are not read again after the line", len(qreads(s)) == 1, qreads(s))
check("...the read is the group head's queued check runs, one call", qreads(s) == [f"queued-check-runs repos/example-owner/stackshot/commits/{GROUP_HEAD}/check-runs?status=queued&per_page=100"], qreads(s))
s = scenario("runner-wait-young", merge="ok", gq=GQ10, qjobs=json.dumps(QJ), extra={"RELEASE_RUNNER_WAIT": "1200"})
check("jobs queued and the entry is younger than a 1200 s cap (10 polls of 60 s): no line, and no extra read of GitHub at all", s["rc"] == 0 and s["deployed"] and runner_lines(s) == [] and qreads(s) == [], (runner_lines(s), qreads(s)))
GQ25 = ",".join(["queued"] * 25) + ",merged"
s = scenario("runner-wait-default", merge="ok", gq=GQ25, qjobs=json.dumps([{"name": "suites", "age": 0}]))
check("the default cap is 20 min: the entry is read for 25 polls of 60 s, nothing is read before it is 1200 s old, and the line says 20 min", s["rc"] == 0 and len(runner_lines(s)) == 1 and "20 min" in runner_lines(s)[0] and len(qreads(s)) == 1, (runner_lines(s), qreads(s)))
s = scenario("runner-wait-running", merge="ok", gq=GQ10, qjobs="[]", extra=RW)
check("no job waits (they run): no line; the check runs are read every 5 min, not at every 60 s poll, until the merge", s["rc"] == 0 and s["deployed"] and runner_lines(s) == [] and 1 <= len(qreads(s)) <= 2, (runner_lines(s), len(qreads(s))))
s = scenario("runner-wait-readfail", merge="ok", gq=GQ10, qjobs=json.dumps(QJ), qjobs_err="read", extra=RW)
check("the read of the check runs fails every time: no line, nothing fails, the release merges and deploys", s["rc"] == 0 and s["deployed"] and runner_lines(s) == [] and len(qreads(s)) >= 1 and len(enqueues(s)) == 1, (s["rc"], s["msg"], s["log"][-800:]))
s = scenario("runner-wait-nonjson", merge="ok", gq=GQ10, qjobs=json.dumps(QJ), qjobs_err="garbage", extra=RW)
check("an answer that is not what GitHub gives: no line, nothing fails, the release merges and deploys", s["rc"] == 0 and s["deployed"] and runner_lines(s) == [], (s["rc"], s["msg"], s["log"][-800:]))
s = scenario("runner-wait-readfail-then-ok", merge="ok", gq=GQ25, qjobs=json.dumps(QJ), qjobs_err="once", extra=RW)
check("the first read fails, the next one, 5 min later, works: the line comes then, once", s["rc"] == 0 and len(runner_lines(s)) == 1 and len(qreads(s)) == 2, (runner_lines(s), qreads(s)))


# ---- the second review holds for a queued PR and for a group (the harness's stand-in of tools/review_gate.py)
s = fast("gate-queued", merge="ok", files=QF(["23"], started=["23"]), units="", gate_refuse="23")
check("second review: a PR started by the queue and refused is not merged, leaves the queue, and the queue log says why", s["rc"] != 0 and not merges(s) and "23" not in s["queue"] and "second review" in s["qlog"]
      and "FAILED at second review" in s["log"], (s["rc"], s["queue"], s["qlog"], s["log"][-600:]))
s = grp("gate-group", tip=M1, gate_refuse="25", mq_prs=f"23=merged@{M1[:7]}")
glog = (s["dir"] / "releases/pr-25.log").read_text() if (s["dir"] / "releases/pr-25.log").exists() else ""
check("second review: a refused PR of a group is never handed to the merge queue, and its log says why; the other goes on", [c for c in s["mq"] if c.startswith("mq add")] == ["mq add 23 --repo example-owner/stackshot"]
      and "FAILED at second review: PR #25 is not released" in glog and s["deploys"] == [M1] and "25" not in s["queue"], (s["rc"], s["mq"], glog, s["deploys"], s["queue"], s["log"][-600:]))

s = grp("gate-group-moved", tip=M1, gheads="25=" + "1" * 40 + "|" + "2" * 40, mq_prs=f"23=merged@{M1[:7]}")
glog = (s["dir"] / "releases/pr-25.log").read_text() if (s["dir"] / "releases/pr-25.log").exists() else ""
check("second review: a group PR whose head moved after its check is not handed to the merge queue; the other goes on", [c for c in s["mq"] if c.startswith("mq add")] == ["mq add 23 --repo example-owner/stackshot"]
      and "is not the one that was checked (1111111, now 2222222)" in glog and s["deploys"] == [M1] and "25" not in s["queue"], (s["rc"], s["mq"], glog, s["deploys"], s["queue"], s["log"][-600:]))

def gate_lines(s): return [l.split() for l in (s["dir"] / "gate.log").read_text().splitlines()] if (s["dir"] / "gate.log").exists() else []
# [release] review_verdicts on, a group: `salamander mq add` takes no head and nothing gates again, so every merged commit is judged before the deploy
s = grp("on-group-review-on", verdicts="on", fplist=f"{M2},{M1}")
check("second review, group: each PR is judged before the hand-over and again with its own merge commit before the one deploy", s["rc"] == 0 and s["deploys"] == [M2]
      and {(l[0], l[4]) for l in gate_lines(s) if "--merged" in l} == {("23", M1), ("25", M2)}, (s["rc"], gate_lines(s), s["log"][-900:]))
s = grp("on-group-review-fail-queued", verdicts="on", fplist=f"{M2},{M1}", gate_alarm="25", gate_merged_only="1")
check("second review, group: a FAIL that came while queued stops the deploy of the whole tree and pauses the release queue", s["rc"] != 0 and not s["deploys"] and s["paused"] and "FAILED at second review" in prlog(s, 25), (s["rc"], s["deploys"], s["paused"], s["log"][-900:]))
s = grp("on-group-review-ff-head", verdicts="on", prstate=f"23=MERGED#{H1},25=OPEN", mq_prs=f"25=merged@{M2[:7]}", landing=f"{H1}={M2}/{M1}", fullshas=f"{M1},{M2},{H1}", fplist=f"{M2},{M1}", files=QF(["23", "25"], started=["23"]))
check("second review, group: a PR merged already that reads head:<oid> is judged on the commit that brought it in", s["rc"] == 0 and s["deploys"] == [M2]
      and ["--merged", M1] in [l[3:5] for l in gate_lines(s) if l[0] == "23"], (s["rc"], gate_lines(s), s["log"][-900:]))
s = grp("on-group-review-off", gate_alarm="25", gate_merged_only="1")
check("second review, group, switch off: two calls of three words, nothing judged after the merge", s["rc"] == 0 and s["deploys"] == [M2] and [len(l) for l in gate_lines(s)] == [3, 3], (s["rc"], gate_lines(s)))

# ---- the merge-only mode (release.sh, root's merge-only file): a release on a machine that cannot deploy ends at its merge
s = scenario("merge-only", merge="ok", merge_only="on", files=QF(["23", "25"], started=["23"]), units="")
check("merge-only: the release ends at the confirmed merge: no deploy, no look at main's run, one done line that says who deploys",
      s["rc"] == 0 and not s["deployed"] and "run list" not in s["gh"] and "done: merged, not deployed from here: the server's deploy timer deploys" in s["log"] and "not deployed and not live" in s["msg"], (s["rc"], s["log"][-900:], s["msg"]))
check("merge-only: the queue goes on and is not paused, and nothing is claimed live", not s["paused"] and s["queue"] == ["25"] and s["started"] == ["25"] and not s["released"] and "--release green" not in s["msg"], (s["queue"], s["started"], s["released"], s["msg"]))
done_line = next((l.split("Z ", 1)[1] for l in s["log"].splitlines() if "Z done: " in l), "")
sys.path[:0] = [STACK, os.path.join(STACK, "tools")]
import deploy_timer, release_speed_report
from stackshot.core import release_stage
check("merge-only: neither the speed report nor the stage reader takes its done line as live", bool(done_line) and not release_speed_report.DONE.match(done_line) and release_speed_report.DONE.match("done: abc1234, restarted nothing")
      and not any(rx.match(done_line) and key == "deployed" for rx, key in release_stage._LINES), done_line)
for name, kw in (("the file says off", {"merge_only": "off"}), ("the file is not root's", {"merge_only": "on", "merge_only_owner": os.getuid() + 1}), ("only a variable says so", {"extra": {"MERGE_ONLY_FILE": "/dev/null", "MERGE_ONLY_OWNER": str(os.getuid())}})):
    s = scenario("merge-only-not-" + name.split()[-1].replace("'", ""), merge="ok", pickfiles="stackshot/registry/db.py", **kw)
    check(f"merge-only is off when {name}: a PR that changes a database is merged and deployed as before", s["rc"] == 0 and s["deployed"], (s["rc"], s["log"][-900:]))
for path in deploy_timer.DB_PATHS:
    path = path.replace("*", "0001.sql")
    s = scenario("merge-only-db-" + path.rsplit("/", 1)[1].split(".")[0], merge="ok", merge_only="on", pickfiles="README.md," + path)
    check(f"merge-only: a PR that changes {path} is refused before the merge", s["rc"] != 0 and "FAILED at database" in s["log"] and "enqueued" not in s["log"] and "pr merge" not in s["gh"] and not s["deployed"], (s["rc"], s["log"][-900:]))

finish()
