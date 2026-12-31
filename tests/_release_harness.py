"""tests/_release_harness.py: what the release suites share (a helper module, not a suite).

release.sh's scenarios are split over two suites to keep each one's measured run short: release_scenario.py (the enqueue and the wait for GitHub's merge, the deploy lock, the deploy gate,
main's tests, the rollback, the session pick) and release_queue_scenario.py (covering runs, the CI-run poller, the release queue). Both copy release.sh into a scenario's own folder beside
stubs, which are here with `scenario()` (one run of release.sh in such a folder, everything it did read back as a dict), `check()`, `fast()` (a deploy gate that is open) and the constants and
small readers the sections of both suites use. A suite imports it whole:

    from _release_harness import *

`scenario()` starts the scenarios that are coming on a few threads while the suite reads the one it is at (tests/_runahead.py; RELEASE_SUITE_PAR=1 runs them one at a time, as before),
the checks and their order unchanged. A suite ends with `finish()`. The lists `fails`, `ran`, `dirs` and `POLLS` are this module's own, one set per suite process. Nothing here runs a check by itself.
"""
import fcntl, json, os, pathlib, re, shlex, shutil, socket, subprocess, sys, tempfile, threading, time
import _scratch, _runahead, _no_units
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
fails = []; ran = []; dirs = []
# Nothing a suite starts reads the host's units or home folder: deploy.sh asks `systemctl --user` which units run and which are on, and looks for unit files under $HOME, so on a host with live units a dry run's plan listed them.
# Set here, in this process's own environment, before anything copies it: every run of release.sh and deploy.sh gets the unit stand-ins (tests/_no_units.py) and an empty home. A scenario's own bin comes first on PATH.
HOST = _no_units.stub()
(HOST / "home").mkdir()
os.environ["HOME"] = str(HOST / "home")
# The environment release.sh and its stubs run in: this process's, without the coverage variables of a measured run (suitemap.py measure sets COVERAGE_PROCESS_START).
# release.sh is a shell script whose stubs (gh, git, salamander, config ...) are many short Python and shell starts outside the checkout, which coverage does not measure
# (include = the checkout); but every Python start would still load coverage and write a data file, so a measured run took three times a plain one and set main's wall time.
# This process itself stays measured (the variables are only left out of what it starts); strace follows the children all the same, so the files release.sh touches are still recorded.
def without_coverage(env): return {k: v for k, v in env.items() if not k.startswith("COVERAGE_")}
# Nor the caller's own settings of what the scenarios decide for themselves (a scenario that wants one passes it through `extra`): SALA_CONFIG, XDG_STATE_HOME and every SALA_CODEX_* variable
# (SALA_CODEX_REVIEW=off in the shell that runs the suite would switch the review off in every scenario; the rest are what the review's unit is handed, and a scenario asserts exactly which).
def without_caller_sala(env): return {k: v for k, v in env.items() if k not in ("SALA_CONFIG", "XDG_STATE_HOME") and not k.startswith("SALA_CODEX_")}
def _env0(): return {**without_caller_sala(without_coverage(os.environ)), "RELEASE_LIVE_CHECK": "off"}   # the live check of the public site (tests/release_livecheck_scenario.py) is off in every other scenario: its stubs know no site, and it would add a report   # a function so a check can take it again with the variables set (a plain run has none at import)
ENV0 = _env0()
NOTLIVE = "ba5e0000000000000000000000000000000000ba"   # RT_LIVE for an old-path release that fails on main: a checkout at a commit older than the merge (the git stub says "in it" for HEAD when RT_LIVE is unset)
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:800]}" if got is not None else ""))

# The world of workflow runs the gh stub and the salamander stub share (text put into both): RT_ORPHAN_RUNS = a JSON list of runs {"id", "age" (seconds queued when the scenario starts; it grows with the fake clock),
# "status" (default queued), "jobs" (default none), "wf" (the workflow's name, default tests), "event" (pull_request | merge_group, default pull_request), "branch" (a merge_group run's head branch), "sha" (the head it
# belongs to, default the PR's head), "view_status" and "view_age" (what `gh run view` says when it differs from the list: the run moved on meanwhile), "view_jobs": "absent" | "null" | "object" (what `gh run view`
# gives for the job list when it is not a list), "new": true (created when the PR was reopened, "after" seconds later; "age" is not read)}. Once the PR was reopened (orphan_replaced holds the
# second it was), RT_ORPHAN_AFTER is the list when it is set; when it is not, GitHub does what it does: the same runs (a replaced run stays listed, queued, as GitHub keeps it) and one new run of each workflow
# (and branch) among them, created at that second, in progress with a job. orphan_list(done=True): those new runs completed (the poller's view once they finished). Every run's creation second is in "_t".
GROUP_HEAD = "7e1a0c9d4b2f6a83c5d7e9f102b4a6c8e0f2a4b6"   # the head commit of the merge group's entry (the entry's headCommit, and the commit whose check runs the stubs list)
ORPHAN_PY = r'''
HEAD0 = "abc1234def5678abc1234def5678abc1234def56"
GROUP_HEAD = "@GROUP_HEAD@"   # the head commit of the merge group's entry
def tclock():   # the clock the release reads (the date stub's): the start plus every sleep and every look's cost
    import time
    base = int(open(f"{d}/clock-base").read()) if os.path.exists(f"{d}/clock-base") else int(time.time()); add = 0.0
    for f in ("sleep.log", "clock-extra"):
        for l in (open(f"{d}/{f}").read().splitlines() if os.path.exists(f"{d}/{f}") else []):
            try: add += float(l.split()[0])
            except (ValueError, IndexError): pass
    return int(base + add)
def iso(t):
    import datetime; return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def orphan_base(): return int(open(f"{d}/clock-base").read()) if os.path.exists(f"{d}/clock-base") else int(__import__("time").time())
def orphan_list(done=False):
    runs = json.loads(os.environ.get("RT_ORPHAN_RUNS") or "[]"); at = None
    if os.path.exists(f"{d}/orphan_replaced"):
        at = int(open(f"{d}/orphan_replaced").read().strip() or orphan_base())
        if os.environ.get("RT_ORPHAN_AFTER"): runs = json.loads(os.environ["RT_ORPHAN_AFTER"])
        else:
            keys = list(dict.fromkeys((r.get("wf", "tests"), r.get("event", "pull_request"), r.get("branch", ""), r.get("sha", "")) for r in runs))
            runs = [*runs, *({"id": 9001 + i, "wf": w, "event": e, "branch": b, **({"sha": s} if s else {}), "new": True, "status": "in_progress", "jobs": [{"name": "suites", "status": "in_progress"}]} for i, (w, e, b, s) in enumerate(keys))]
    out = []
    for r in runs:
        r = {**r, "_t": (orphan_base() if at is None else at) + int(r.get("after", 0)) if r.get("new") else orphan_base() - int(r.get("age", 0))}
        if done and r.get("new") and r.get("status", "queued") != "queued": r["status"] = "completed"
        out.append(r)
    return out
'''.replace("@GROUP_HEAD@", GROUP_HEAD)

GH_SH = r'''#!/bin/bash
[ -z "${RT_ENVDUMP:-}" ] || env > "$RT_ENVDUMP"   # a check reads the environment this stub was started in
# the waits ask `pr checks` once a cycle: answered here, in shell, so a measured run (coverage and strace -f in every Python start) does not pay a Python process for it; everything else goes to gh.py
if [ "${1:-} ${2:-}" = "pr checks" ]; then
    echo "$*" >> "$RT_DIR/gh.log"
    # as GitHub does: while the newest tests run of the head is queued with no jobs (an orphan) it has no check runs, so there is no suites row, only the other checks (passing); such a read is not counted in RT_CHECKS
    if [ -n "${RT_ORPHAN_RUNS:-}" ] && python3 "$RT_DIR/bin/gh.py" --orphan-blocks; then echo '[{"name": "lint", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/lint"}]'; exit 0; fi
    cn=1; [ ! -e "$RT_DIR/checkreads" ] || cn=$(( $(< "$RT_DIR/checkreads") + 1 )); echo "$cn" > "$RT_DIR/checkreads"
    if [ "${RT_MARK_AT_CHECKS:-}" = "$cn" ]; then   # a group release hands this PR to the salamander merge queue while this release waits for its checks: its marker appears at that read
        mkdir -p "$RT_DIR/releases/mq-on"; echo "2026-11-04T00:00:00Z handed to the salamander merge queue by the group release led by PR #26" > "$RT_DIR/releases/mq-on/pr-$3"
    fi
    IFS=, read -ra seq <<< "${RT_CHECKS:-pass}"; i=$((cn - 1)); [ "$i" -lt "${#seq[@]}" ] || i=$((${#seq[@]} - 1)); cv="${seq[$i]}"
    # the rows carry gh's other fields too (state, link), as `--json name,state,bucket,link` returns them. Extra values for `release.sh queue`'s read of the rows: shardfail (a matrix shard row failed, the suites row
    # still pending), timedout (state TIMED_OUT, bucket fail), skipping (a skipped row and a passing one), unreadable (gh fails with an error), nochecks (gh says no checks were reported: exit 1 and the words), matrix (a run cancelled before its matrix expanded left a row named by the template; a later run's
    # shard row and the suites row pass), matrixplus (the same, and one more cancelled row)
    ph='{"name": "main shard ${{ matrix.shard }}", "state": "CANCELLED", "bucket": "cancel", "link": "https://ci.example/placeholder"}'
    ok='{"name": "main shard 0", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/shard0"}, {"name": "suites", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/suites"}, {"name": "lint", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/lint"}'
    case "$cv" in
        matrix) echo "[$ph, $ok]" ;;
        matrixplus) echo "[$ph, $ok, {\"name\": \"tool-text\", \"state\": \"CANCELLED\", \"bucket\": \"cancel\", \"link\": \"https://ci.example/tool-text\"}]" ;;
        lint) echo '[{"name": "lint", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/lint"}]' ;;
        toolfail) echo '[{"name": "suites", "bucket": "pending"}, {"name": "tool-text", "bucket": "fail"}]' ;;
        shardfail) echo '[{"name": "suites (shard 1/4)", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/shard1"}, {"name": "suites (shard 3/4)", "state": "FAILURE", "bucket": "fail", "link": "https://ci.example/shard3"}, {"name": "suites", "state": "PENDING", "bucket": "pending", "link": ""}]' ;;
        timedout) echo '[{"name": "suites", "state": "TIMED_OUT", "bucket": "fail", "link": "https://ci.example/timed-out"}]' ;;
        skipping) echo '[{"name": "docs", "state": "SKIPPED", "bucket": "skipping", "link": ""}, {"name": "suites", "state": "SUCCESS", "bucket": "pass", "link": "https://ci.example/suites"}]' ;;
        unreadable) echo "GraphQL: Could not resolve to a PullRequest with the number of $3. (HTTP 502)" >&2; exit 1 ;;
        nochecks) echo "no checks reported on the 'agent/topic' branch" >&2; exit 1 ;;
        *) case "$cv" in fail) st=FAILURE ;; pass) st=SUCCESS ;; pending) st=PENDING ;; cancel) st=CANCELLED ;; *) st="${cv^^}" ;; esac
           echo "[{\"name\": \"suites\", \"state\": \"$st\", \"bucket\": \"$cv\", \"link\": \"https://ci.example/suites\"}, {\"name\": \"lint\", \"state\": \"SUCCESS\", \"bucket\": \"pass\", \"link\": \"https://ci.example/lint\"}]" ;;
    esac
    exit 0
fi
exec python3 "$RT_DIR/bin/gh.py" "$@"
'''

GH = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["RT_DIR"]; a = sys.argv[1:]
def env(k, v=""): return os.environ.get(k, v)
@ORPHAN_PY@
if a[:1] == ["--orphan-blocks"]:   # the shell part's question, not a gh call: is the newest tests run of the PR's head queued with no jobs (no check runs, so no suites row)? exit 0 when it is
    mine = [r for r in orphan_list() if r.get("event", "pull_request") == "pull_request" and r.get("wf", "tests") == "tests" and r.get("sha", env("RT_HEAD", HEAD0)) == env("RT_HEAD", HEAD0)]
    top = max(mine, key=lambda r: (r["_t"], r["id"]), default=None)
    sys.exit(0 if top and top.get("status", "queued") == "queued" and not top.get("jobs") else 1)
open(f"{d}/gh.log", "a").write(" ".join(a) + "\n")
def kill_release():   # SIGTERM to the release's own shell: the parent, or the shell past a command substitution's subshell (a fork of it: the same program and command line); only a process of this scenario (RT_DIR in its environment)
    import signal, time
    if env("RT_KILLTEE"):   # a stop of the whole unit ends the log's tee too, first: the scenario's own copy of tee (bin/tee, put there for RT_KILLTEE), found by its executable; ended before the shell is signalled
        own = os.path.realpath(f"{d}/bin/tee")
        for t in [x for x in os.listdir("/proc") if x.isdigit()]:
            try:
                if os.readlink(f"/proc/{t}/exe") != own: continue
                os.kill(int(t), signal.SIGTERM); open(f"{d}/tee_killed", "a").write(t + "\n")
            except OSError: continue
            for _ in range(200):   # until it is gone (a zombie, or reaped)
                try:
                    if open(f"/proc/{t}/stat").read().rsplit(")", 1)[1].split()[0] == "Z": break
                except OSError: break
                time.sleep(0.02)
    def same(p): return os.readlink(f"/proc/{p}/exe"), open(f"/proc/{p}/cmdline", "rb").read()
    def up(p): return int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1])
    p = os.getppid()
    while up(p) > 1 and same(up(p)) == same(p): p = up(p)
    if f"RT_DIR={d}".encode() in open(f"/proc/{p}/environ", "rb").read().split(b"\0") and b"release.sh" in open(f"/proc/{p}/cmdline", "rb").read(): os.kill(p, signal.SIGTERM)
if a[:2] == ["pr", "view"] and a[a.index("--json") + 1] == "state,headRefOid":   # orphan_look: the PR now, one answer per read of this kind, the last repeated: RT_PRNOW, comma-separated, of OPEN (default) | CLOSED (closed
    # by someone else) | MERGED | moved (OPEN on another head) | fail (the read errors) | lag (OPEN on the head, whatever happened: GitHub has not shown a close yet) | handed (OPEN on the head, and the PR is found handed
    # to the salamander merge queue meanwhile: its marker is written) | kill (the release ends, SIGTERM to its shell, during this read; then answered as OPEN is). The PR is CLOSED from a close call to a reopen call
    # whatever RT_PRNOW says (but fail and lag): the file pr_closed (a scenario can start with it). Every such read is in orphan_calls
    open(f"{d}/orphan_calls", "a").write(" ".join(a) + "\n")
    pn = int(open(f"{d}/prnow_reads").read()) + 1 if os.path.exists(f"{d}/prnow_reads") else 1
    open(f"{d}/prnow_reads", "w").write(str(pn)); pseq = env("RT_PRNOW", "OPEN").split(","); pv = pseq[min(pn, len(pseq)) - 1]
    if pv == "fail": print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    if pv == "kill":
        import time; kill_release(); time.sleep(0.3); pv = "OPEN"
    head = env("RT_HEAD", HEAD0)
    if pv == "lag": pv = "OPEN"
    elif os.path.exists(f"{d}/pr_closed"): pv = "CLOSED"
    elif pv == "moved": pv, head = "OPEN", "f00d" * 10
    elif pv == "handed":
        pv = "OPEN"; os.makedirs(f"{d}/releases/mq-on", exist_ok=True)
        open(f"{d}/releases/mq-on/pr-23", "w").write("2026-11-04T00:00:00Z handed to the salamander merge queue by the group release led by PR #26\n")
    print(json.dumps({"state": pv, "headRefOid": head})); sys.exit(0)
if a[:2] == ["pr", "view"]:
    fields = a[a.index("--json") + 1]
    if (env("RT_PRSTATE") or env("RT_PRSTATE_AFTER")) and fields in ("state,mergeCommit", "state,mergeCommit,headRefOid"):   # the salamander merge queue, mode on: a group release reads each PR's state first: RT_PRSTATE = "<pr>=<OPEN|MERGED|CLOSED>[@<oid>][#<head oid>],..." (a PR not listed is OPEN; MERGED with only #<head> is a fast-forward merge GitHub names no merge commit for);
        # once `mq add` was called (mq.log exists) RT_PRSTATE_AFTER answers instead when it is set (the queue merged the PR meanwhile);
        # RT_PRSTATE_FAILN = n: after `mq add` the first n reads fail (a GitHub outage), counted in prstate_failed
        if env("RT_PRSTATE_FAILN") and os.path.exists(f"{d}/mq.log"):
            nf = int(open(f"{d}/prstate_failed").read()) if os.path.exists(f"{d}/prstate_failed") else 0
            if nf < int(env("RT_PRSTATE_FAILN")): open(f"{d}/prstate_failed", "w").write(str(nf + 1)); sys.stderr.write("gh: HTTP 502\n"); sys.exit(1)
        for kv in (env("RT_PRSTATE_AFTER") if env("RT_PRSTATE_AFTER") and os.path.exists(f"{d}/mq.log") else env("RT_PRSTATE")).split(","):
            if not kv: continue
            k, v = kv.split("=", 1)
            if k == a[2]:
                v, _, head = v.partition("#"); st, _, oid = v.partition("@"); print(json.dumps({"state": st, "mergeCommit": {"oid": oid} if oid else None, "headRefOid": "" if head == "-" else (head or "abc1234def5678abc1234def5678abc1234def56")})); sys.exit(0)
        print(json.dumps({"state": "OPEN", "mergeCommit": None, "headRefOid": "abc1234def5678abc1234def5678abc1234def56"})); sys.exit(0)
    if "mergeable" in fields:
        mn = int(open(f"{d}/mviews").read()) + 1 if os.path.exists(f"{d}/mviews") else 1   # one value per read, the last repeated: RT_MERGEABLE (comma-separated)
        open(f"{d}/mviews", "w").write(str(mn)); mseq = env("RT_MERGEABLE", "MERGEABLE").split(",")
        vst = env("RT_VIEWSTATE", "OPEN").split(",")   # RT_VIEWSTATE: the PR's state per read, the last repeated (OPEN | CLOSED | MERGED)
        print(json.dumps({"state": "CLOSED" if os.path.exists(f"{d}/pr_closed") else vst[min(mn, len(vst)) - 1], "mergeable": mseq[min(mn, len(mseq)) - 1], "title": env("RT_TITLE", "a change"), "headRefName": "agent/topic",
                          "isCrossRepository": env("RT_CROSS") == "1", "headRefOid": (env("RT_PRHEADS") or env("RT_HEAD", "abc1234def5678abc1234def5678abc1234def56")).split(",")[min(mn, len((env("RT_PRHEADS") or "x").split(","))) - 1]})); sys.exit(0)
    if fields in ("state,mergeCommit", "state,mergeCommit,headRefOid"):   # a group release's state read with no RT_PRSTATE: every PR is open (closed between a close and a reopen call: pr_closed)
        print(json.dumps({"state": "CLOSED" if os.path.exists(f"{d}/pr_closed") else "OPEN", "mergeCommit": None, "headRefOid": "abc1234def5678abc1234def5678abc1234def56"})); sys.exit(0)
    if fields == "headRefOid":   # a group release's head reads: RT_GHEADS = "<pr>=<oid>[|<oid>...],..." one per read of that PR, the last repeated
        seq = dict(kv.split("=", 1) for kv in env("RT_GHEADS").split(",") if kv).get(a[2], "abc1234def5678abc1234def5678abc1234def56").split("|")
        hn = int(open(f"{d}/head_reads_{a[2]}").read()) + 1 if os.path.exists(f"{d}/head_reads_{a[2]}") else 1
        open(f"{d}/head_reads_{a[2]}", "w").write(str(hn)); print(json.dumps({"headRefOid": seq[min(hn, len(seq)) - 1]})); sys.exit(0)
    if fields == "isDraft": print(json.dumps({"isDraft": env("RT_DRAFT") == "1"})); sys.exit(0)
    sys.exit(3)
if a[:2] == ["pr", "list"]:   # the open PRs based on the merged head branch (retarget_and_delete_branch): RT_STACKED, comma-separated numbers, none by default; RT_LIST=fail: the call errors
    if env("RT_LIST") == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
    print(json.dumps([{"number": int(x)} for x in env("RT_STACKED").split(",") if x])); sys.exit(0)
if a[:2] == ["pr", "edit"]:   # retarget one: RT_RETARGET=fail makes every retarget error, RT_RETARGET_FAIL a comma-separated list of the numbers that error
    if env("RT_RETARGET") == "fail" or a[2] in env("RT_RETARGET_FAIL").split(","): print("GraphQL: Could not resolve to a PullRequest (updatePullRequest)", file=sys.stderr); sys.exit(1)
    sys.exit(0)
if a[:2] == ["pr", "checks"]:
    cn = int(open(f"{d}/checkreads").read()) + 1 if os.path.exists(f"{d}/checkreads") else 1
    open(f"{d}/checkreads", "w").write(str(cn))
    cseq = env("RT_CHECKS", "pass").split(","); cv = cseq[min(cn, len(cseq)) - 1]
    print(json.dumps([{"name": "lint", "bucket": "pass"}] if cv == "lint" else [{"name": "suites", "bucket": "pending"}, {"name": "tool-text", "bucket": "fail"}] if cv == "toolfail"
                     else [{"name": "suites", "bucket": cv}, {"name": "lint", "bucket": "pass"}])); sys.exit(0)
# Orphaned runs (release.sh orphan_scan): the runs are ORPHAN_PY's (above); RT_ORPHAN_ERR=list|view: that call errors; RT_PRCLOSE=fail | RT_REOPEN=fail: that call errors; RT_PRCLOSE=failclosed: the close errors
# but the PR is closed all the same; killapplied: the close goes through, then the release ends (SIGTERM to its shell) before gh returns, and gh errors; other: someone else closed the PR right before the call (gh then
# says it is already closed). As the real gh does, a close of a PR that is closed already changes nothing, says so on stderr and exits 0. RT_REOPEN=killfirst: the first reopen call ends the release (SIGTERM to its
# shell) and errors, later ones work; killfirst2: the same, and the second reopen errors too; killfail: the same, and every later reopen errors. The PR is closed from a close call to a reopen call (the file
# pr_closed: `gh pr view` says CLOSED; a scenario can start with it). `gh run list --commit` lists only the runs of that head. Every close, reopen and orphan_look read is in orphan_calls, and so is a dequeue call
# (release.sh makes none: it never takes a PR out of the merge queue). kill_release is above.
if a[:2] in (["pr", "close"], ["pr", "reopen"]):
    open(f"{d}/orphan_calls", "a").write(" ".join(a) + "\n")
    if a[1] == "close" and env("RT_PRCLOSE") == "other": open(f"{d}/pr_closed", "w").write(str(tclock()))
    if a[1] == "close" and os.path.exists(f"{d}/pr_closed"): print(f"! Pull request example-owner/stackshot#{a[2]} ({env('RT_TITLE', 'a change')}) is already closed", file=sys.stderr); sys.exit(0)
    if a[1] == "close" and env("RT_PRCLOSE") in ("failclosed", "killapplied"): open(f"{d}/pr_closed", "w").write(str(tclock()))
    nre, rm_ = open(f"{d}/orphan_calls").read().count("pr reopen"), env("RT_REOPEN")
    if (a[1] == "reopen" and rm_ in ("killfirst", "killfirst2", "killfail") and nre == 1) or (a[1] == "close" and env("RT_PRCLOSE") == "killapplied"):
        import time; kill_release(); time.sleep(0.3); print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    if (a[1] == "close" and env("RT_PRCLOSE") in ("fail", "failclosed")) or (a[1] == "reopen" and (rm_ in ("fail", "killfail") or rm_ == "killfirst2" and nre == 2)): print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    if a[1] == "close": open(f"{d}/pr_closed", "w").write(str(tclock()))
    if a[1] == "reopen":
        open(f"{d}/orphan_replaced", "w").write(str(tclock()))
        if os.path.exists(f"{d}/pr_closed"): os.remove(f"{d}/pr_closed")
    sys.exit(0)
# a run's startedAt is its attempt's: "started" (seconds before the scenario's start) for a rerun attempt, else its creation second
def started(r): return iso(orphan_base() - int(r["started"])) if "started" in r else iso(r["_t"])
if a[:2] == ["run", "list"] and "--event" in a and a[a.index("--event") + 1] in ("pull_request", "merge_group"):
    open(f"{d}/orphan_calls", "a").write(" ".join(a) + "\n")
    if env("RT_ORPHAN_ERR") == "list": print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    ev = a[a.index("--event") + 1]
    cm = a[a.index("--commit") + 1] if "--commit" in a else None   # --commit <sha>: only the runs of that head
    print(json.dumps([{"databaseId": r["id"], "status": r.get("status", "queued"), "createdAt": iso(r["_t"]), "startedAt": started(r), "headBranch": r.get("branch", ""), "workflowName": r.get("wf", "tests")} for r in orphan_list()
                      if r.get("event", "pull_request") == ev and (cm is None or r.get("sha", env("RT_HEAD", HEAD0)) == cm)])); sys.exit(0)
if a[:2] == ["run", "view"] and "jobs,status,createdAt,startedAt" in a:
    open(f"{d}/orphan_calls", "a").write(" ".join(a) + "\n")
    if env("RT_ORPHAN_ERR") == "view": print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    r = next((r for r in orphan_list() if str(r["id"]) == a[2]), {"id": a[2], "_t": orphan_base() - 99999})   # a run the list never named reads as an old orphan (a call that should not have been made shows)
    v = {"status": r.get("view_status", r.get("status", "queued")), "createdAt": iso(orphan_base() - int(r["view_age"]) if "view_age" in r else r["_t"]), "jobs": r.get("jobs", [])}
    v["startedAt"] = v["createdAt"] if "view_age" in r else started(r)
    if r.get("view_jobs") == "absent": del v["jobs"]
    if r.get("view_jobs") == "null": v["jobs"] = None
    if r.get("view_jobs") == "object": v["jobs"] = {}   # empty, but not a list
    print(json.dumps(v)); sys.exit(0)
if a[:1] == ["api"] and a[1:2] == ["graphql"] and "dequeuePullRequest" in " ".join(a):
    open(f"{d}/orphan_calls", "a").write("dequeue " + " ".join(x for x in a if x.startswith("id=")) + "\n")   # a call release.sh must never make: recorded for the tests, and answered as GitHub would
    print(json.dumps({"data": {"dequeuePullRequest": {"mergeQueueEntry": {"state": "QUEUED"}}}})); sys.exit(0)
if a[:1] == ["api"] and a[1:2] == ["graphql"]:   # GitHub's merge queue. Which query it is, by its text:
    q = " ".join(a)   # - the timeline (ghq_reason, RemovedFromMergeQueueEvent): RT_GQ_REASON = the reason (GitHub's values: merged, failed_checks, manual, merge_conflict, branch_protection_failure; any other text is passed through), "none" = no event of this enqueue, "fail" = the read errors; RT_GQ_REASON_AGE = how many seconds before "now" the event is dated
                      #   (default 0: after the enqueue); RT_GQ_STALE = the text of an event dated a day before, listed AFTER the other (an earlier enqueue's removal)
                      # - the enqueue mutation (enqueuePullRequest): accepted unless RT_MQ=off (no queue on the branch: GitHub refuses it, and the test sees `wrong_calls`); RT_ENQUEUE=fail (or RT_MERGE=fail) a 504 every time, RT_ENQ_FAILS=n (or all) with RT_ENQ_KIND = text:<any text> | internal:<message of an INTERNAL error> | 504 | 502 | wrong | internal | timeout | reset | 422 | already | conflict | 403 | last504 (numbered) the first n calls failing that way, RT_ENQUEUE=red | ref the refusals GitHub gave
                      # - the read of the repository's queue (ghq_target): RT_MQ = on (default) | off (no mergeQueue: the ruleset is off) | fail | garbage
                      # - the state query (ghq_read): one answer per read, the last repeated: RT_GQ, comma-separated, of
                      #   queued (OPEN, entry QUEUED position 1) | awaiting (OPEN, entry AWAITING_CHECKS position 1, about 12 s after queued) | unmergeable (OPEN, entry UNMERGEABLE: seen on a conflict) | open (OPEN, no entry) | merged (MERGED, the merge commit RT_MERGE_OID) | mergednocommit (MERGED, no merge commit yet)
                      #   | closed | fail (the read errors) | garbage (not JSON). RT_PARK_GQ = n: the n-th read waits until the test touches `unpark` (the test looks at --status meanwhile; `parked` says it waits).
                      #   An entry carries enqueuedAt: the second of the last enqueue the queue accepted, else RT_GQ_SINCE seconds before the start (an entry an earlier release made), else none
    if "workflowRun" in q:   # every check run of the PR's head, not deduplicated by name: RT_ROLLUP = the nodes as JSON, served two a page; unset: the read errors
        if not env("RT_ROLLUP"): print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
        nodes = json.loads(env("RT_ROLLUP")); at = next((int(x[2:]) for x in a if x.startswith("c=")), 0)
        page = {"pageInfo": {"hasNextPage": at + 2 < len(nodes), "endCursor": str(at + 2)}, "nodes": nodes[at:at + 2]}
        print(json.dumps({"data": {"repository": {"pullRequest": {"commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": page}}}]}}}}})); sys.exit(0)
    if "timelineItems" in q:
        open(f"{d}/gq_reason_reads", "a").write("x")
        r = env("RT_GQ_REASON", "")
        if r == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
        nodes = [] if r == "none" else [{"reason": r or "the merge group failed its checks", "createdAt": iso(tclock() - int(env("RT_GQ_REASON_AGE", "0")))}]
        if env("RT_GQ_STALE"): nodes.append({"reason": env("RT_GQ_STALE"), "createdAt": iso(tclock() - 86400)})
        if "beforeCommit" in q:   # the retry's read: the merge group the PR was removed from, and its parents (RT_GROUP_PARENT: the queued head by default)
            nodes = [{**n, "beforeCommit": {"oid": GROUP_HEAD, "parents": {"nodes": [{"oid": env("RT_GROUP_PARENT", HEAD0)}]}}} for n in nodes]
        print(json.dumps({"data": {"repository": {"pullRequest": {"timelineItems": {"nodes": nodes}}}}})); sys.exit(0)
    if "enqueuePullRequest" in q:
        kv = dict(x.split("=", 1) for x in a if "=" in x and not x.startswith("query="))
        open(f"{d}/enqueue_args", "a").write(f"id={kv.get('id')} h={kv.get('h')}\n")
        open(f"{d}/merge_fd9", "w").write("open" if os.path.lexists(f"/proc/{os.getpid()}/fd/9") else "closed")   # the lock must not reach gh
        if env("RT_MQ", "on") == "off":   # a wrong call: with no queue on the branch GitHub refuses the mutation
            open(f"{d}/wrong_calls", "a").write("enqueuePullRequest with no merge queue on the branch\n"); print("GraphQL: Pull request merge queue is not enabled for this branch", file=sys.stderr); sys.exit(1)
        if env("RT_ENQ_FAILS"):   # the first n calls fail the way RT_ENQ_KIND says (default a 504), later ones are accepted (n = "all": every call fails)
            en = len(open(f"{d}/enqueue_args").read().splitlines())   # this call's number: the lines of enqueue_args (its own is written above)
            if env("RT_ENQ_FAILS") == "all" or en <= int(env("RT_ENQ_FAILS")):
                EK = {"504": "HTTP 504: We couldn't respond to your request in time.", "502": "HTTP 502: Bad Gateway", "wrong": "Something went wrong while executing your query. Please include `ABCD:1234` when reporting this issue.",
                      "timeout": 'Post "https://api.github.com/graphql": context deadline exceeded (Client.Timeout exceeded while awaiting headers)', "reset": "read tcp: read: connection reset by peer",
                      "422": "HTTP 422: Pull request is not mergeable", "already": "Pull request is already in the merge queue", "conflict": "Pull request has merge conflicts", "403": "HTTP 403: Resource not accessible by integration",
                      "last504": f"HTTP 504: attempt {en}"}
                if env("RT_ENQ_KIND", "").startswith("text:"):   # a text of the test's own: printed as it is
                    print(env("RT_ENQ_KIND")[5:], file=sys.stderr); sys.exit(1)
                if env("RT_ENQ_KIND", "").startswith("internal:"):   # a GraphQL INTERNAL error with a message of the test's own
                    m = env("RT_ENQ_KIND")[9:]; print(json.dumps({"data": {"enqueuePullRequest": None}, "errors": [{"type": "INTERNAL", "message": m}]})); print("gh: " + m, file=sys.stderr); sys.exit(1)
                if env("RT_ENQ_KIND") == "internal":
                    m = "Something went wrong"; print(json.dumps({"data": {"enqueuePullRequest": None}, "errors": [{"type": "INTERNAL", "message": m}]})); print("gh: " + m, file=sys.stderr); sys.exit(1)
                print(EK[env("RT_ENQ_KIND") or "504"], file=sys.stderr); sys.exit(1)
        if env("RT_ENQUEUE") == "fail" or env("RT_MERGE") == "fail": print("HTTP 504: We couldn't respond to your request in time.", file=sys.stderr); sys.exit(1)
        ENQ_ERR = {"red": 'Pull request has failing required statuses and Pull request Required status check "suites" is failing.',   # GitHub's refusals, as a staged queue gave them: a red required check; a ref rule (nothing on the PR's timeline)
                   "ref": "Pull request Cannot update this protected ref."}
        if env("RT_ENQUEUE") in ENQ_ERR:   # gh api graphql prints the error body on stdout and "gh: <message>" on stderr, and exits 1
            m = ENQ_ERR[env("RT_ENQUEUE")]; print(json.dumps({"data": {"enqueuePullRequest": None}, "errors": [{"message": m}]})); print("gh: " + m, file=sys.stderr); sys.exit(1)
        open(f"{d}/enqueued_at", "w").write(str(tclock()))   # the entry's enqueuedAt, for the state query
        print(json.dumps({"data": {"enqueuePullRequest": {"mergeQueueEntry": {"state": "QUEUED", "position": 1}}}})); sys.exit(0)
    if "mergeQueue(" in q:
        open(f"{d}/mq_reads", "a").write("x")
        mq = env("RT_MQ", "on")
        if mq == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
        if mq == "garbage": print("not json"); sys.exit(0)
        pnum = next(x[2:] for x in a if x.startswith("p="))
        print(json.dumps({"data": {"repository": {"mergeQueue": None if mq == "off" else {"id": f"MQ_main_{len(open(d + '/mq_reads').read())}"}, "pullRequest": {"id": f"PRNODE{pnum}"}}}})); sys.exit(0)
    if "mergeQueueEntry" in q and "mergeCommit" not in q:   # the orphan look's read of the PR's merge queue entry alone (orphan_inq), right before a close: one answer per read, the last repeated: RT_PRQUEUE, comma-separated,
        # of none (default: no entry) | queued (entry QUEUED position 1) | fail (the read errors) | garbage (not JSON). Every such read is in orphan_calls, as "mqentry"
        open(f"{d}/orphan_calls", "a").write("mqentry\n")
        qn = int(open(f"{d}/prqueue_reads").read()) + 1 if os.path.exists(f"{d}/prqueue_reads") else 1
        open(f"{d}/prqueue_reads", "w").write(str(qn)); qseq = env("RT_PRQUEUE", "none").split(","); qv = qseq[min(qn, len(qseq)) - 1]
        if qv == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
        if qv == "garbage": print("not json"); sys.exit(0)
        print(json.dumps({"data": {"repository": {"pullRequest": {"mergeQueueEntry": {"state": "QUEUED", "position": 1} if qv == "queued" else None}}}})); sys.exit(0)
    gn =int(open(f"{d}/gqreads").read()) + 1 if os.path.exists(f"{d}/gqreads") else 1
    open(f"{d}/gqreads", "w").write(str(gn)); gseq = env("RT_GQ", "merged").split(","); gv = gseq[min(gn, len(gseq)) - 1]
    open(f"{d}/gq_args", "a").write(" ".join(x for x in a if not x.startswith("query=")) + "\n")
    if env("RT_PARK_GQ") and gn == int(env("RT_PARK_GQ")):
        import time; open(f"{d}/parked", "w").close()
        for _ in range(600):
            if os.path.exists(f"{d}/unpark"): break
            time.sleep(0.1)
    if gv == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
    if gv == "garbage": print("not json"); sys.exit(0)
    oid = env("RT_MERGE_OID") or "0106c0de0106c0de0106c0de0106c0de0106c0de"
    # an entry's enqueuedAt: the second of the last enqueue call the queue accepted; before any, RT_GQ_SINCE seconds before the scenario's start (an entry an earlier release made); none when neither
    since = int(open(f"{d}/enqueued_at").read()) if os.path.exists(f"{d}/enqueued_at") else orphan_base() - int(env("RT_GQ_SINCE")) if env("RT_GQ_SINCE") else None
    ea = {} if since is None else {"enqueuedAt": iso(since), "headCommit": {"oid": GROUP_HEAD}}   # the entry's head is the merge group's commit (GitHub gives it with the entry)
    pr_ = {"queued": {"state": "OPEN", "mergeCommit": None, "mergeQueueEntry": {"state": "QUEUED", "position": 1, **ea}},
           "awaiting": {"state": "OPEN", "mergeCommit": None, "mergeQueueEntry": {"state": "AWAITING_CHECKS", "position": 1, **ea}},
           "unmergeable": {"state": "OPEN", "mergeCommit": None, "mergeQueueEntry": {"state": "UNMERGEABLE", "position": 1, **ea}},
           "open": {"state": "OPEN", "mergeCommit": None, "mergeQueueEntry": None},
           "merged": {"state": "MERGED", "mergeCommit": {"oid": oid}, "mergeQueueEntry": None},
           "mergednocommit": {"state": "MERGED", "mergeCommit": None, "mergeQueueEntry": None},
           "closed": {"state": "CLOSED", "mergeCommit": None, "mergeQueueEntry": None}}[gv]
    print(json.dumps({"data": {"repository": {"pullRequest": pr_}}})); sys.exit(0)
# The jobs waiting for a runner (release.sh runner_wait_look): `gh api repos/<repo>/commits/<group head>/check-runs?status=queued`. RT_QJOBS = a JSON list of {"name", "age" (seconds queued when the scenario starts; it grows
# with the fake clock)}; RT_QJOBS_ERR=read | once (the first call only): the call errors, garbage: it answers what is not JSON; every call is a line "queued-check-runs <path>" in orphan_calls. The answer is GitHub's: only the check runs of the group's head, as its `status=queued` filter says.
if a[:1] == ["api"] and "/check-runs" in a[1] and "status=queued" in a[1]:
    open(f"{d}/orphan_calls", "a").write("queued-check-runs " + a[1] + "\n")
    kq = len([l for l in open(f"{d}/orphan_calls").read().splitlines() if l.startswith("queued-check-runs")])   # this call's number
    if env("RT_QJOBS_ERR") == "read" or env("RT_QJOBS_ERR") == "once" and kq == 1: print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    if env("RT_QJOBS_ERR") == "garbage": print("not json"); sys.exit(0)
    if "/commits/" + GROUP_HEAD + "/" not in a[1]: print(json.dumps({"total_count": 0, "check_runs": []})); sys.exit(0)
    jobs = json.loads(env("RT_QJOBS") or "[]")
    print(json.dumps({"total_count": len(jobs), "check_runs": [{"name": j.get("name", "suites"), "status": "queued", "started_at": iso(orphan_base() - int(j.get("age", 0)))} for j in jobs]})); sys.exit(0)
if a[:1] == ["api"] and "/commits/" + GROUP_HEAD + "/check-runs?per_page=100" in a[1]:   # the removed merge group's jobs (the retry): one failed, unless RT_GROUPFAIL=none
    print(json.dumps({"check_runs": [{"name": "suites", "conclusion": "success" if env("RT_GROUPFAIL") == "none" else "failure", "details_url": "https://github.com/example-owner/salamander/actions/runs/4242/job/1"}]})); sys.exit(0)
if a[:1] == ["api"] and "/actions/runs?head_sha=" in a[1]:   # how many workflow runs a commit has (the no-checks grace): RT_HEADRUNS, 1 by default; fail: the read errors
    if env("RT_HEADRUNS") == "fail": print("gh: HTTP 502", file=sys.stderr); sys.exit(1)
    print(json.dumps({"total_count": int(env("RT_HEADRUNS", "1")), "workflow_runs": []})); sys.exit(0)
if a[:1] == ["api"] and "/commits/" in a[1] and "/check-runs" in a[1]:   # the check runs of one commit (the tests job on the updated head); RT_CHECKRUNS: one answer per read, the last repeated: pass | none (not run on this commit)
    kn = int(open(f"{d}/crreads").read()) + 1 if os.path.exists(f"{d}/crreads") else 1
    open(f"{d}/crreads", "w").write(str(kn)); kseq = env("RT_CHECKRUNS", "pass").split(","); kv = kseq[min(kn, len(kseq)) - 1]
    print(json.dumps({"check_runs": [] if kv == "none" else [{"name": "suites", "status": "completed", "conclusion": "success", "head_sha": a[1].split("/commits/")[1].split("/")[0]}]})); sys.exit(0)
if env("RT_BG") and a[:2] in (["pr", "merge"], ["run", "list"]):   # a child that outlives its command: it keeps every descriptor it was given (close_fds=False)
    import subprocess; bgp = subprocess.Popen(["/usr/bin/sleep", "9"], start_new_session=True, close_fds=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    open(f"{d}/bgpids", "a").write(f"{bgp.pid}\n")
if a[:2] == ["pr", "merge"]:   # the plain merge call (the ruleset is off, RT_MQ=off): accepted; RT_MERGE=fail: a 504 after the PR may have been merged
    open(f"{d}/merge_fd9", "w").write("open" if os.path.lexists(f"/proc/{os.getpid()}/fd/9") else "closed")   # the lock must not reach gh
    if env("RT_MQ", "on") != "off":   # a wrong call: with the queue on the CLI asks for auto-merge, which this repository does not allow (cli/cli#13398)
        open(f"{d}/wrong_calls", "a").write("pr merge with the merge queue on\n"); print("GraphQL: Auto merge is not allowed for this repository (enablePullRequestAutoMerge)", file=sys.stderr); sys.exit(1)
    if env("RT_MERGE") == "fail":
        print("Merging pull request...", file=sys.stderr); print("HTTP 504: We couldn't respond to your request in time.", file=sys.stderr); sys.exit(1)
    sys.exit(0)
if a[:1] == ["api"] and "/actions/runs/" in a[1] and "/jobs?" in a[1]:   # a cancelled main run's jobs (release.sh failed_runs): steps when it was cancelled after it started (RT_MAIN<id> or RT_MAIN, as for run view), no job when replaced while queued
    rid = a[1].split("/actions/runs/")[1].split("/")[0]
    v = env(f"RT_MAIN{rid}", env("RT_MAIN", "pass")).split(",")[0]
    print(json.dumps({"jobs": [] if v == "replaced" else [{"id": 900 + int(rid), "steps": [{"name": "the suite map", "conclusion": "success"}]}]})); sys.exit(0)
if a[:1] == ["api"] and "/check-runs/" in a[1]:   # a job's annotations (main_green: a suite that failed only when measured)
    print(env("RT_ANN", "[]")); sys.exit(0)
if a[:1] == ["api"] and "/actions/workflows/" in a[1]:   # main's runs, newest first, 100 a page (the fast path's (b)): RT_RUNS in the shape gh run list uses
    if env("RT_GH_API_FAIL"): sys.exit(1)
    pg = a[1].rsplit("page=", 1)[-1]
    raw = env("RT_RUNS", json.dumps([{"databaseId": 7, "headSha": "0106c0de0106c0de0106c0de0106c0de0106c0de"}])) if pg == "1" else env("RT_RUNS_" + pg, "[]")   # RT_RUNS_2, _3 ...: the further pages
    try: print(json.dumps({"workflow_runs": [{"id": r["databaseId"], "head_sha": r["headSha"], "conclusion": r.get("conclusion")} for r in json.loads(raw)]}))
    except Exception: print(raw)
    sys.exit(0)
if a[:2] == ["pr", "diff"]:   # merge-only, another repository: the PR's diff, RT_PRDIFF; RT_PRDIFF_FAIL: the read ends in an error after part of it. As gh: escape sequences are printed only when asked for
    if "--help" in a: print("      --allow-escape-sequences   Allow printing terminal escape sequences"); sys.exit(0)
    out = env("RT_PRDIFF", "+x = 1")
    if "\x1b" in out and "--allow-escape-sequences" not in a: print("refusing to print terminal escape sequences", file=sys.stderr); sys.exit(1)
    print(out)
    if env("RT_PRDIFF_FAIL"): print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
    sys.exit(0)
if a[:1] == ["api"] and "/pulls/" in a[1] and "/files" in a[1]:   # the files the PR changed (the session pick): RT_PICKFILES, comma-separated (server.py by default); fail: the read errors
    if env("RT_PICKFILES") == "fail": print("HTTP 502: bad gateway", file=sys.stderr); sys.exit(1)
    print("\n".join(x for x in env("RT_PICKFILES", "server.py").split(",") if x)); sys.exit(0)
if a[:1] == ["api"]:
    if a[1:3] == ["-X", "DELETE"]: sys.exit(0 if env("RT_DELETE") != "fail" else 1)
    sys.exit(0 if env("RT_BRANCH") == "present" else 1)
if a[:2] == ["run", "list"]:   # main's push runs (release.sh main_green): RT_RUNS, or one run of the merge commit
    open(f"{d}/clock-extra", "a").write(env("RT_POLL_COST", "0") + "\n")   # what a look costs on the test's clock
    print(env("RT_RUNS", json.dumps([{"databaseId": 7, "headSha": "0106c0de0106c0de0106c0de0106c0de0106c0de"}]))); sys.exit(0)
import fcntl
if a[:2] == ["run", "view"]:   # one state per look at a run, the last repeated: RT_MAIN<id> or RT_MAIN, comma-separated, of
    rid = a[2]                 # pass | pending (in progress) | queued | fail | miss | savefail | replaced (cancelled while queued) | cancelled (after it started) |
                               # late (completed and green, the suites step has no conclusion yet: GitHub fills the step results in later) | lateabsent (completed and green, the job shows no steps at all) |
                               # jobfail (completed, failed, no step at all)
    open(f"{d}/order.log", "a").write("run-view\n")
    if env("RT_PAUSE_AT_RUN"): open(f"{d}/releases/queue.paused", "w").write(env("RT_PAUSE_AT_RUN"))   # a rollback of another release paused the release queue while this one waited for main's tests
    if env("RT_NEWGOOD"): open(f"{d}/releases/last-good", "w").write(env("RT_NEWGOOD") + "\n")   # another release's main run passed meanwhile and recorded a newer commit
    n = int(open(f"{d}/runviews{rid}").read()) + 1 if os.path.exists(f"{d}/runviews{rid}") else 1
    open(f"{d}/runviews{rid}", "w").write(str(n))
    lf = open(env("DEPLOY_LOCK_FILE", f"{d}/releases/deploy.lock"), "a")   # the deploy lock while main is waited for: let go
    try: fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(lf, fcntl.LOCK_UN); open(f"{d}/lock_at_view", "a").write("free\n")
    except OSError: open(f"{d}/lock_at_view", "a").write("held\n")
    pdir = f"{d}/releases/pending-verify"   # the pending-verify records as this look sees them: name, and whether a live process holds its lock
    for nm in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        pf = open(f"{pdir}/{nm}", "a")
        try: fcntl.flock(pf, fcntl.LOCK_EX | fcntl.LOCK_NB); fcntl.flock(pf, fcntl.LOCK_UN); open(f"{d}/pending_at_view", "a").write(nm + ":free\n")
        except OSError: open(f"{d}/pending_at_view", "a").write(nm + ":locked\n")
    if env("RT_VIEWING_MARK"): open(env("RT_VIEWING_MARK"), "w").close()   # this release now waits on main's run (the two-release case)
    seq = env(f"RT_MAIN{rid}", env("RT_MAIN", "pass")).split(","); v = seq[min(n, len(seq)) - 1]
    import time
    for _ in range(600 if env("RT_VIEW_AFTER") else 0):   # main's run finishes only once another release has deployed (the two-release case)
        if os.path.exists(env("RT_VIEW_AFTER")): break
        time.sleep(0.1)
    if env("RT_GRAB") and v == env("RT_GRAB_ON", "pass"):   # the test takes the deploy lock before main's run reads green (or red: the rollback's lock)
        open(f"{d}/grab-request", "w").close()
        for _ in range(200):
            if os.path.exists(f"{d}/grabbed"): break
            time.sleep(0.05)
    suites, save, audit = {"pass": ("success",) * 3, "miss": ("success", "success", "failure"), "fail": ("failure", "success", "success"),
                           "savefail": ("success", "failure", "success"), "cancelled": ("cancelled", "skipped", "skipped")}.get(v, (None, None, None))
    steps = [] if v in ("pending", "queued", "replaced", "lateabsent", "jobfail") else [{"name": "the suite map", "conclusion": "success"}, {"name": "run every suite, measured", "conclusion": suites},
                                                     {"name": "save the map", "conclusion": save}, {"name": "audit the selection", "conclusion": audit}]
    print(json.dumps({"status": {"pending": "in_progress", "queued": "queued"}.get(v, "completed"),
                      "conclusion": {"pass": "success", "late": "success", "lateabsent": "success", "pending": "", "queued": "", "replaced": "cancelled", "cancelled": "cancelled"}.get(v, "failure"),
                      "jobs": [] if v == "replaced" else [{"databaseId": 900 + int(rid), "steps": steps}]})); sys.exit(0)
sys.exit(3)
'''.replace("@ORPHAN_PY@", ORPHAN_PY)
GIT = r'''#!/bin/sh
echo "$*" >> "$RT_DIR/git.log"
if [ -n "${RT_BG:-}" ]; then case "$1" in fetch|merge-base) setsid sh -c 'exec /usr/bin/sleep 9' >/dev/null 2>&1 </dev/null & echo $! >> "$RT_DIR/bgpids" ;; esac; fi   # a child that outlives its command (git gc --auto)
case "$*" in
  "remote get-url origin") cat .remote 2>/dev/null || echo "git@github.com:example-owner/stackshot.git" ;;
  "rev-parse --short HEAD") echo "0106c0d" ;;
  "rev-parse --git-path logs/HEAD") [ -n "${RT_NO_REFLOG:-}" ] || : >> "$RT_DIR/head.log"; echo "$RT_DIR/head.log" ;;   # HEAD's reflog: a deploy that moves HEAD adds to it; RT_NO_REFLOG: there is none to read
  "rev-parse HEAD")   # the deployed checkout's HEAD, one per call, the last repeated: RT_HEADS (comma-separated); once a deploy.sh that fails after moving the checkout (RT_MOVE_ON_FAIL) has run, RT_MOVED_HEAD until a rollback ran; once a rollback went through, the commit it went to
    if [ -f "$RT_DIR/moved" ]; then echo "$RT_MOVED_HEAD"; exit 0; fi
    if [ -f "$RT_DIR/rolled_to" ]; then cat "$RT_DIR/rolled_to"; exit 0; fi
    n=$(( $(cat "$RT_DIR/heads" 2>/dev/null || echo 0) + 1 )); echo $n > "$RT_DIR/heads"
    echo "${RT_HEADS:-}" | tr , '\n' | sed -n "$n{p;q};\${p}" | tail -1 ;;
  "log --first-parent --reverse --format=%H %s "*)   # a rollback asks twice, in this order: the merges the failing run covers (RT_COVERED), then everything between the last good commit and the live HEAD (RT_REMOVED); ;-separated
    n=$(( $(cat "$RT_DIR/logn" 2>/dev/null || echo 0) + 1 )); echo $n > "$RT_DIR/logn"
    if [ $n = 1 ]; then echo "$RT_COVERED"; else echo "$RT_REMOVED"; fi | tr ';' '\n' | sed '/^$/d' ;;
  "rev-parse origin/main") echo "${RT_TIP:-}" ;;   # main's tip after the fetch (the deploy gate reads the failed runs up to it): RT_TIP, empty = the merge commit itself
  "rev-list --first-parent origin/main") echo "${RT_FPLIST:-}" | tr , '\n' | sed '/^$/d' ;;   # origin/main's first-parent line, newest first (RT_FPLIST, comma-separated): a PR head on it was merged by fast-forward
  "rev-list --first-parent --ancestry-path "*"..origin/main")   # RT_LANDING = "<head>=<newest>/<...>/<oldest>,...": the first-parent commits of main that have the head in their ancestry, newest first
    h="${4%%..*}"; for kv in $(echo "${RT_LANDING:-}" | tr , ' '); do [ "${kv%%=*}" = "$h" ] && echo "${kv#*=}" | tr / '\n'; done ;;
  "rev-parse --verify --quiet "*"^{commit}")   # the salamander merge queue named a merge commit by its first 7 characters: the one of RT_FULLSHAS (comma-separated) that starts with it, in full
    p="${4%%^*}"; for f in $(echo "${RT_FULLSHAS:-}" | tr , ' '); do case "$f" in "$p"*) echo "$f"; break ;; esac; done ;;
  "rev-list "*)   # the commits between the last good one and main's tip (the gate's (c)): RT_RANGE, comma-separated; up to the tip RT_TIP (the range ends "..<tip>"): RT_RANGE_TIP when given
    case "$*" in *"..${RT_TIP:-NOTIP}") echo "${RT_RANGE_TIP:-$RT_RANGE}" ;; *) echo "$RT_RANGE" ;; esac | tr , '\n' | sed '/^$/d' ;;
  "diff --diff-filter=A --name-only "*) echo "$RT_NEWUNITS" | tr , '\n' | sed '/^$/d' ;;   # unit files a rollback leaves installed (RT_NEWUNITS)
  "diff --name-only HEAD "*) echo "${RT_LOCALDIFF:-}" | tr , '\n' | sed '/^$/d' ;;   # the files the move of this checkout to the deployed commit changes (deploy_ssh): RT_LOCALDIFF, comma-separated
  "status --porcelain --untracked-files=no") echo "${RT_DIRTY:-}" ;;   # RT_DIRTY: a local change in this checkout
  "-c core.hooksPath=/dev/null worktree add "*) eval "mkdir -p \"\${$(( $# - 1 ))}\"" ;;   # the index build's checkout (release.sh warm_run): a folder, so the command can run in it
  "reset --keep "*) [ -z "${RT_RESET_FAIL:-}" ] || { echo "fatal: could not reset, aborting." >&2; exit 128; }; [ -z "${RT_MOVE_FAIL:-}" ] || { echo "fatal: Not possible to fast-forward, aborting." >&2; exit 128; } ;;   # RT_RESET_FAIL: only the rollback's move fails
  "merge --ff-only "*) [ -z "${RT_MOVE_FAIL:-}" ] || { echo "fatal: Not possible to fast-forward, aborting." >&2; exit 128; } ;;
  "cat-file -e "*":tools/deploy_unit.py") for c in ${RT_UNIT_LACKS:-}; do case "$3" in "$c":*) exit 1 ;; esac; done ;;   # RT_UNIT_LACKS: commits older than the deploy unit's script
  "cat-file -e "*) if [ -n "${RT_REMOTE:-}" ] && [ -n "${RT_REMOTE_LACKS:-}" ]; then case "$*" in *"$RT_REMOTE_LACKS"*) [ -f "$RT_DIR/remote-fetched" ] || exit 1 ;; esac; fi   # RT_REMOTE_LACKS: a commit the other box's checkout has only after a fetch there
    [ -z "${RT_NOHEAD:-}" ] || case "$*" in *"$RT_NOHEAD"*) exit 1 ;; esac ;;
  "merge-base --is-ancestor "*)   # A is an ancestor of B in a linear history, oldest first: RT_HISTORY (comma-separated); B = HEAD is the live checkout, RT_LIVE (unset: A is in it)
    set -- $*; ia=0; ib=0; i=0
    if [ "$4" = HEAD ]; then
      if flock -n "${DEPLOY_LOCK_FILE:-$RT_DIR/releases/deploy.lock}" true; then echo free >> "$RT_DIR/lock_at_live"; else echo held >> "$RT_DIR/lock_at_live"; fi   # the check that a passed merge is still live: under the deploy lock
      lv="${RT_LIVE:-}"; [ ! -f "$RT_DIR/deployed" ] || [ -z "${RT_LIVE_AFTER:-}" ] || lv="$RT_LIVE_AFTER"   # RT_LIVE_AFTER: the live checkout once a deploy ran (a deploy moves the live checkout to a commit it did not have)
      [ -n "$lv" ] || exit 0; set -- "$1" "$2" "$3" "$lv"
    fi
    for c in $(echo "${RT_HISTORY:-0106c0de0106c0de0106c0de0106c0de0106c0de,0107c0de0107c0de0107c0de0107c0de0107c0de}" | tr , ' '); do
      i=$((i+1)); [ "$c" = "$3" ] && ia=$i; [ "$c" = "$4" ] && ib=$i
    done
    [ $ia -gt 0 ] && [ $ib -ge $ia ] ;;
  "fetch --quiet origin main refs/pull/"*)   # fetch_retry with the PR head (regen_snapshot): RT_PRFETCH_FAIL makes it fail every time
    [ -z "${RT_PRFETCH_FAIL:-}" ] || { echo "fatal: couldn't find remote ref refs/pull/23/head" >&2; exit 1; } ;;
  "fetch --quiet origin main")   # RT_FETCH_FAILS: that many fetches fail first, as one racing another release's fetch in the same checkout does
    if [ -n "${RT_REMOTE:-}" ]; then echo fetch >> "$RT_DIR/remote-fetches"; [ -z "${RT_REMOTE_FETCH_FAIL:-}" ] || exit 1; : > "$RT_DIR/remote-fetched"; exit 0; fi   # a fetch on the other box: counted apart; RT_REMOTE_FETCH_FAIL: it brings nothing
    n=$(( $(cat "$RT_DIR/fetches" 2>/dev/null || echo 0) + 1 )); echo $n > "$RT_DIR/fetches"
    [ $n -gt "${RT_FETCH_FAILS:-0}" ] || { echo "error: fetching ref refs/remotes/origin/main failed: incorrect old value provided" >&2; exit 1; } ;;
  *) exit 0 ;;
esac
'''
UV = ('#!/bin/sh\necho "$*" >> "$RT_DIR/uv.log"\n[ -z "${RT_UV_FAIL:-}" ] || { echo "error: uv failed" >&2; exit 1; }\n'   # uv run --project X --locked --extra server python ARGS: logged, then ARGS run by the system python3 (a scenario has no server extra to sync)
      '[ "$1" = run ] || exit 2\nshift; while [ "$1" != python ]; do shift; done; shift\nexec python3 "$@"\n')
SLEEP = '#!/bin/sh\necho "$*" >> "$RT_DIR/sleep.log"\n'
# the clock the release reads (date +%s): a fixed start plus every sleep it asked for plus what each look at main's runs cost (RT_POLL_COST), so the waits are read off a clock the test controls
DATE = ('#!/bin/sh\nif [ "$1" = "+%s" ]; then\n  [ -f "$RT_DIR/clock-base" ] || /usr/bin/date +%s > "$RT_DIR/clock-base"\n'
        '  add=$(cat "$RT_DIR/sleep.log" "$RT_DIR/clock-extra" 2>/dev/null | awk \'{s+=$1} END{print s+0}\')\n  echo $(( $(cat "$RT_DIR/clock-base") + add ))\nelse exec /usr/bin/date "$@"; fi\n')
CONFIG = ('import os, sys\nif sys.argv[1:] == ["state", "releases"]: print(os.environ.get("RT_ENGINE_STATE") or os.environ["RT_DIR"] +("/remote/releases" if os.environ.get("RT_REMOTE") else "/releases"))\n'
          'def state(*parts): return os.path.join(os.environ["RT_DIR"] + ("/remote" if os.environ.get("RT_REMOTE") else ""), *parts)\n'   # what core/release_running.py asks (put, on "the other box")
          'def recycle_when_idle(): return os.environ.get("RT_IDLE", "").split()\n'   # [fleet] recycle_when_idle: RT_IDLE, unset = none
          'def notice_cmd(): return os.environ.get("RT_NOTICE", "").split()\n'       # [fleet] notice_cmd: RT_NOTICE, unset = none
          'def release_report_to(): return os.environ.get("RT_REPORT_TO", "")\n'     # [release] report_to: RT_REPORT_TO, unset = "" (release.sh then falls back to the stand-in page)
          'if os.environ.get("RT_CODEX_CFG") != "missing":\n'                        # [release] codex_review: RT_CODEX_CFG = off (false) | crash (the call raises) | missing (a config.py that predates the key: no such function); unset = on
          ' def release_codex_review():\n  if os.environ.get("RT_CODEX_CFG") == "crash": raise RuntimeError("config unreadable")\n  return os.environ.get("RT_CODEX_CFG") != "off"\n'
          'if os.environ.get("RT_DEPLOY_SSH_CFG") != "missing":\n'                  # [release] deploy_ssh: RT_DEPLOY_SSH (unset = ""); RT_DEPLOY_SSH_CFG = missing (a config.py that predates the key)
          ' def release_deploy_ssh():\n  return os.environ.get("RT_DEPLOY_SSH", "")\n'
          'def release_review_verdicts():\n if os.environ.get("RT_VERDICTS") == "crash": raise RuntimeError("config unreadable")\n return os.environ.get("RT_VERDICTS") == "on"\n'   # [release] review_verdicts: RT_VERDICTS = on | crash (the call raises); unset = off
          'def release_deploy_request(): return os.environ.get("RT_DEPLOY_REQUEST") == "on"\n'   # [release] deploy_request: RT_DEPLOY_REQUEST = on; unset = off
          'def release_deploy_units(): return (os.environ.get("RT_REQUEST_UNIT", ""), os.environ.get("RT_CHECKOUT_UNIT", ""))\n'   # [release] deploy_request_unit, deploy_checkout_unit; unset = ""
          'if os.environ.get("RT_WARM_CFG") != "missing":\n'                        # [release] suitemap_warm_cmd, as words: RT_WARM (unset = none); RT_WARM_CFG = crash (the call raises) | missing (a config.py that predates the key)
          ' def release_suitemap_warm():\n  if os.environ.get("RT_WARM_CFG") == "crash": raise RuntimeError("config unreadable")\n  return os.environ.get("RT_WARM", "").split()\n')
CLIENT = ('import os, sys\nif sys.argv[1:2] == ["released"]:\n r = os.environ["RT_DIR"] + "/remote/releases/last-good"; open(os.environ["RT_DIR"] + "/remote_at_released", "a").write((open(r).read().strip() if os.path.isfile(r) else "-") + "\\n")\n'   # the server box's record at the moment it is asked
          'if sys.argv[1:2] == ["released"]: open(os.environ["RT_DIR"] + "/released.log", "a").write(" | ".join(sys.argv[1:]) + "\\n"); print("stackshot: closed a1"); sys.exit(1 if os.environ.get("RT_RELEASED") == "fail" else 0)\n'   # the items call is logged apart: the report order below is about deploys and reports
          'open(os.environ["RT_DIR"] + "/messages.log", "a").write(" | ".join(sys.argv[1:]) + "\\n")\n'
          'open(os.environ["RT_DIR"] + "/order.log", "a").write("client:" + sys.argv[1] + "\\n")\n'
          'if os.environ.get("RT_BG"):\n import subprocess; open(os.environ["RT_DIR"] + "/bgpids", "a").write(str(subprocess.Popen(["/usr/bin/sleep", "9"], start_new_session=True, close_fds=False, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid) + "\\n")\n'
          'open(os.environ["RT_DIR"] + "/client_fd5", "a").write(("open" if os.path.lexists("/proc/self/fd/5") else "closed") + "\\n")\n'
          'open(os.environ["RT_DIR"] + "/client_fd9", "a").write(("open" if os.path.lexists("/proc/self/fd/9") else "closed") + "\\n")\n'   # the lock is gone before any report or recycle child starts
          'if sys.argv[1:2] == ["recycle-due"] and os.environ.get("RT_RECYCLE_DUE") == "fail": print("stackshot: no open item is anchored"); sys.exit(1)\n')
SALA = '#!/bin/sh\necho "$*" >> "$RT_DIR/sala.log"\nexit 1\n'     # never the host's sala: a recycle request is a stub that fails
NOTIFY = ('#!/bin/sh\nfor a in "$@"; do printf "%s\\0" "$a"; done >> "$RT_DIR/notice.log"\n'
          '[ -z "${RT_NOTICE_HANG:-}" ] || { echo $$ > "$RT_DIR/notice.pid"; exec /bin/sleep 600; }\n'   # RT_NOTICE_HANG: never finishes (its pid is kept; exec, so the timeout stops this very process)
          '[ -z "${RT_NOTICE_FAIL:-}" ] || exit 1\n')   # [fleet] notice_cmd's stand-in: logs each argument it gets, NUL-ended, so a newline inside one stays visible; the real command takes exactly one text argument
# a stand-in for `salamander ci-runs`, the CI-run poller's reader: never the host's. One answer per call, the last repeated: RT_SALAMANDER, comma-separated, of
# none (exit 3, no file; the default) | stale (4) | unreadable (5) | usage (2) | garbage (exit 0, not JSON) | empty (exit 0, no run of the sha listed) | running | queued | completed | mixed (one completed run of the sha and one running)
# | superseded (an older run of the same workflow in progress, the newer one completed: the newer one alone counts)
# | orphan (the runs of ORPHAN_PY, the gh stub's: what GitHub lists, a replaced orphan still queued) | orphandone (the same once the replacement's new runs completed)
# RT_SALAMANDER_EVENT (push), RT_SALAMANDER_CONCLUSION (success) and RT_SALAMANDER_RUNID (7) shape the run it lists for the sha it was asked about.
# The default answer (none) comes from a shell stub: the measured run on main (coverage in every Python child, under strace -f) made one Python start per wait
# cycle of every scenario cost enough to push the suite past its 1800 s limit (main's run 9000001); the Python one below answers only a scenario that sets RT_SALAMANDER.
# `salamander codex-review <repo> <pr>` (the trial review release.sh starts detached, never waited for): logs one line per start in codex.log, apart from ci-runs' salamander.log, and records how it was started (codex.fds: the descriptors above
# 2 it holds, as n=target, the shell's own directory read showing as an empty target; codex.in: where its standard input points; codex.sid: its pid and session id, equal when it was started by setsid, written whole before anything else it does; codex.env: the SALA_*, XDG_STATE_HOME and PATH variables it was started with). RT_CODEX = ok (exits 0, the default) | fail (prints on both streams, then codex.done appears, last, and it exits 7) | hang (codex.hung appears and it
# waits until the test touches codex.release, the scenario's folder goes, or a minute has passed; codex.done appears when it ends).
SALAMANDER_SH = ('#!/bin/sh\n'
                 'if [ "${1:-}" = codex-review ]; then\n  echo "$*" >> "$RT_DIR/codex.log"\n'
                 '  for f in /proc/$$/fd/*; do n=${f##*/}; [ "$n" -gt 2 ] 2>/dev/null && { printf "%s=" "$n"; readlink "$f"; }; done > "$RT_DIR/codex.fds"; readlink /proc/$$/fd/0 > "$RT_DIR/codex.in"\n'
                 '  env | grep -E "^(SALA_|XDG_STATE_HOME=|PATH=)" > "$RT_DIR/codex.env"; read -r pid _ _ _ _ sid _ < /proc/$$/stat\n'
                 '  echo "$pid $sid" > "$RT_DIR/codex.sid.tmp$$"; mv "$RT_DIR/codex.sid.tmp$$" "$RT_DIR/codex.sid"   # whole or absent: a reader never sees it half written\n'
                 '  case "${RT_CODEX:-ok}" in\n'
                 '    fail) echo "codex-review: cannot start the review"; echo "codex-review: cannot start the review" >&2; : > "$RT_DIR/codex.done"; exit 7 ;;\n'   # codex.done last, after the text: the harness waits for it
                 '    hang) : > "$RT_DIR/codex.hung"; n=0; while [ -d "$RT_DIR" ] && [ ! -e "$RT_DIR/codex.release" ] && [ $n -lt 300 ]; do /usr/bin/sleep 0.2; n=$((n+1)); done; : > "$RT_DIR/codex.done"; exit 0 ;;\n'
                 '  esac\n  exit 0\nfi\n'
                 # `salamander mq` (THE MERGE QUEUE, SHADOW): a stand-in that logs its arguments apart from ci-runs' (mq.log) and answers from RT_MQ_ADD (ok | fail | slow) and RT_MQ_WAIT
                 # (tested = exit 3, the shadow verdict | failed = 1 | ejected-merged = 1 with the queue's own words for a PR the old path merged first | ejected-left = 1, the PR left the group because the old path's merge closed it | ejected-conflict = 1, a real eject reason | gaveup = 2 | error = 7)
                 'if [ "${1:-}" = mq ]; then\n  echo "$*" >> "$RT_DIR/mq.log"\n'
                 # THE MERGE QUEUE, ON: RT_MQ_PRS = "<pr>=<kind>[@<sha7>],..." answers `mq wait <pr>` per PR (kinds: merged | failed | ejected | gaveup | error | notinline | tested), RT_MQ_STATUS = paused | blocked answers `mq status --json`,
                 # RT_MQ_DROP = fail makes `mq drop` exit 1; RT_MQ_ADD = refused is salamander's own refusal while its ON_OPEN switch is false, timeout never answers within the release's cap
                 '  if [ "${2:-}" = wait ] && [ -n "${RT_MQ_PRS:-}" ]; then\n'
                 '    [ -z "${RT_MQ_DRIVERLINE:-}" ] || echo "driver started (mq-example-owner__stackshot)" >&2   # what `mq wait` prints to stderr when it had to start the driver again: the first line of 2>&1\n'
                 '    for kv in $(echo "$RT_MQ_PRS" | tr , " "); do\n      [ "${kv%%=*}" = "$3" ] || continue; v="${kv#*=}"; k="${v%%@*}"; sh="${v#*@}"; [ "$sh" != "$v" ] || sh=a1b2c3d\n'
                 '      case "$k" in\n'
                 '        merged) echo "PR $3 merged: merged in group g1 at $sh [g1]"; exit 0 ;;\n'
                 '        mergednosha) echo "PR $3 merged: merged in group g1 [g1]"; exit 0 ;;\n'
                 '        mergedpause) echo "PR $3 merged: merged in group g1 at $sh [g1]"; echo "PR #22 failed at the main tests after its merge, 2026-11-04T00:00:00Z" > "$RT_DIR/releases/queue.paused"; exit 0 ;;   # merged, and release.sh queue is paused right after (a lone release rolled back)\n'
                 '        failed) echo "PR $3 failed: required check suites failed in group g1 [g1]"; echo "PR $3 failed: required check suites failed in group g1 [g1]" >&2; exit 1 ;;\n'
                 '        ejected) echo "PR $3 ejected: refused: conflicts with main or with PR #1 ahead of it (app.py) [g1]"; echo "PR $3 ejected: refused: conflicts with main or with PR #1 ahead of it (app.py) [g1]" >&2; exit 1 ;;\n'
                 '        gaveup) echo "${RT_MQ_SLICE_COST:-300}" >> "$RT_DIR/clock-extra"; [ -z "${RT_MQ_PAUSEQ:-}" ] || echo "PR #22 failed at the main tests after its merge, 2026-11-04T00:00:00Z" > "$RT_DIR/releases/queue.paused"; echo "PR $3: gave up waiting after 5s (still grouped)" >&2; exit 2 ;;\n'   # a slice that ran out took its time on the test clock
                 '        error) echo "salamander mq: state file unreadable" >&2; exit 1 ;;\n'
                 '        blocked) echo "PR $3 is waiting and the queue is blocked: bad repo config" >&2; exit 2 ;;\n'   # the real line: exit 2 without "gave up"
                 '        skipped) echo "PR $3 built, not tested (replay ci = skip: the group was built, nothing was pushed or tested; this is not a pass) [g1]"; exit 4 ;;\n'
                 '        ejectedmerged) echo "PR $3 ejected: pull request is merged [g1]"; echo "PR $3 ejected: pull request is merged [g1]" >&2; exit 1 ;;\n'
                 '        notinline) echo "PR $3 is not in the line" >&2; exit 2 ;;\n'
                 '        tested) echo "PR $3 tested: group g1 passed in shadow [g1]"; exit 3 ;;\n'
                 '      esac\n    done\n  fi\n'
                 '  if [ "${2:-}" = status ]; then case "${RT_MQ_STATUS:-}" in\n'
                 '    paused) echo \'{"paused": {"reason": "the merge push failed 5 times", "since": 1, "by": "driver"}, "blocked": null, "queue": []}\'; exit 0 ;;\n'
                 '    blocked) echo \'{"paused": null, "blocked": {"reason": "bad repo config", "since": 1}, "queue": []}\'; exit 0 ;;\n'
                 '    error) echo "salamander mq: cannot read the state file" >&2; exit 1 ;;\n'
                 '    active) echo \'{"paused": null, "blocked": null, "queue": [{"pr": 23, "state": "waiting"}, {"pr": 25, "state": "grouped"}, {"pr": 26, "state": "merged"}]}\'; exit 0 ;;\n'
                 '    *) echo \'{"paused": null, "blocked": null, "queue": []}\'; exit 0 ;;\n  esac; fi\n'
                 '  if [ "${2:-}" = drop ]; then\n'
                 '    [ -z "${RT_MQ_DROP:-}" ] || { echo "salamander mq: cannot lock the queue state" >&2; exit 1; }\n'
                 '    case "${RT_MQ_ADD:-ok}" in ok|slow) ;; *) echo "PR $3 is not in the line" >&2; exit 1 ;; esac   # an add that was refused or never answered queued nothing: the real drop says so and exits 1\n'
                 '    case ",${RT_MQ_PRS:-}," in *",$3=merged"*|*",$3=failed"*|*",$3=ejected"*|*",$3=ejectedmerged"*) echo "PR $3 is not in the line" >&2; exit 1 ;; esac   # settled already\n'
                 '    echo "PR $3 dropped"; exit 0\n  fi\n'
                 '  case "${2:-}" in\n'
                 '    add) case "${RT_MQ_ADD:-ok}" in\n'
                 '           refused) echo "salamander mq: mode \\"on\\" is not open yet (the merge step is built, the switch to it is a step of its own: docs/mq.md, Migration); use mode = \\"shadow\\". Nothing was queued." >&2; exit 1 ;;\n'
                 '           timeout) exec /usr/bin/sleep 30 ;;\n'
                 '           ok) for a in "$@"; do case "$a" in [0-9]*) echo "PR $a: queued" ;; esac; done; echo "mode on: tested groups are merged into main; driver started (mq-example-owner__stackshot)"; exit 0 ;;\n'
                 '           fail) echo "salamander mq: mode is off for example-owner/stackshot (host config /nowhere/example-owner__stackshot.toml); nothing was queued." >&2; exit 1 ;;\n'
                 '           slow) echo $$ > "$RT_DIR/mq-add.pid"; exec /usr/bin/sleep 6 ;;\n         esac ;;\n'
                 '    wait) case "${RT_MQ_WAIT:-tested}" in\n'
                 '           tested) echo "PR $3 tested: group g1 passed in shadow [g1]"; exit 3 ;;\n'
                 '           failed) echo "PR $3 failed: required check suites failed in group g1 [g1]"; echo "PR $3 failed: required check suites failed in group g1 [g1]" >&2; exit 1 ;;\n'
                 '           ejected-merged) echo "PR $3 ejected: pull request is merged [g1]"; echo "PR $3 ejected: pull request is merged [g1]" >&2; exit 1 ;;\n'
                 '           ejected-left) echo "PR $3 ejected: left the group before the merge (closed, changed or moved) [g27]"; echo "PR $3 ejected: left the group before the merge (closed, changed or moved) [g27]" >&2; exit 1 ;;\n'
                 '           ejected-conflict) echo "PR $3 ejected: conflict with main in group g27 [g27]"; echo "PR $3 ejected: conflict with main in group g27 [g27]" >&2; exit 1 ;;\n'
                 '           gaveup) echo "PR $3: gave up waiting after 5s (still grouped)" >&2; exit 2 ;;\n'
                 '           error) echo "salamander mq: state file unreadable" >&2; exit 7 ;;\n'
                 '           hosterr) echo "salamander mq: /nowhere/example-owner__stackshot.toml: unknown key \'colour\'" >&2; exit 1 ;;\n'   # host_or_exit: exit 1 like a failed PR, but its own words
                 '           titled) echo "PR $3 failed: a title with FAILED at x and done: y in it [g1]"; echo "PR $3 failed: a title with FAILED at x and done: y in it [g1]" >&2; exit 1 ;;\n         esac ;;\n'
                 '  esac\n  exit 2\nfi\n'
                 'echo "$*" >> "$RT_DIR/salamander.log"\n'
                 'case "${RT_SALAMANDER:-none}" in none) echo "no file" >&2; exit 3;; esac\nexec python3 "$RT_DIR/bin/salamander.py" "$@"\n')
SALAMANDER = r'''import json, os, sys, time
d = os.environ["RT_DIR"]; a = sys.argv[1:]
n = int(open(f"{d}/salcalls").read()) + 1 if os.path.exists(f"{d}/salcalls") else 1
open(f"{d}/salcalls", "w").write(str(n)); seq = os.environ.get("RT_SALAMANDER", "none").split(","); v = seq[min(n, len(seq)) - 1]
codes = {"none": (3, "no file"), "stale": (4, "file is older than --max-age"), "unreadable": (5, "unreadable"), "usage": (2, "usage")}
if v in codes: print(codes[v][1], file=sys.stderr); sys.exit(codes[v][0])
if v == "garbage": print("this is not json"); sys.exit(0)
sha = a[a.index("--sha") + 1] if "--sha" in a else ""
def run(status, rid=None):   # RT_SALAMANDER_AGE = n: the run was created n seconds before now (its created_at; none when unset)
    age = os.environ.get("RT_SALAMANDER_AGE")
    return {"id": int(rid or os.environ.get("RT_SALAMANDER_RUNID", "7")), "name": "tests", "head_sha": sha, "head_branch": "main", "event": os.environ.get("RT_SALAMANDER_EVENT", "push"),
            "status": status, "conclusion": os.environ.get("RT_SALAMANDER_CONCLUSION", "success") if status == "completed" else None, "run_attempt": 1,
            **({"created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - int(age)))} if age else {})}
@ORPHAN_PY@
if v in ("orphan", "orphandone"):   # the gh stub's runs as the poller lists them (job-blind; a replaced orphan stays queued): orphandone = the new runs of the replacement completed, success
    h0 = os.environ.get("RT_HEAD") or HEAD0
    runs = [{"id": r["id"], "name": r.get("wf", "tests"), "head_sha": r.get("sha", h0), "head_branch": r.get("branch") or "agent/topic", "event": r.get("event", "pull_request"), "status": r.get("status", "queued"),
             "conclusion": "success" if r.get("status") == "completed" else None, "created_at": iso(r["_t"]), "run_attempt": 1} for r in orphan_list(done=v == "orphandone") if r.get("sha", h0) == sha]
else: runs = {"empty": [], "running": [run("in_progress")], "queued": [run("queued")], "completed": [run("completed")], "mixed": [run("completed", 3), run("in_progress")], "superseded": [run("in_progress", 3), run("completed")]}[v]
print(json.dumps({"repo": "example-owner/stackshot", "updated": int(time.time()) - 5, "updated_iso": "2026-10-29T00:00:00Z", "runs": runs}, separators=(",", ":"))); sys.exit(0)
'''.replace("@ORPHAN_PY@", ORPHAN_PY)
# PATH without a real salamander (box-a has one in ~/.local/bin): for the scenario that has none on PATH at all
CLEAN_PATH = os.pathsep.join(x for x in os.environ.get("PATH", "").split(os.pathsep) if not os.access(os.path.join(x or ".", "salamander"), os.X_OK))
DEPLOY = ('#!/bin/sh\n[ "${1:-}" != --restarts-for ] || exec bash ' + shlex.quote(os.path.join(STACK, "deploy.sh")) + ' --restarts-for\n'   # follow_local asks which files restart the puller: the real script and map answer
          'touch "$RT_DIR/deployed"\necho "${DEPLOY_TO:-}" > "$RT_DIR/deploy_to"\n'   # the commit release.sh pinned the deploy to
          'echo "${DEPLOY_ROLLBACK:+rollback }${DEPLOY_TO:-}" >> "$RT_DIR/deploys"\necho "deploy:${DEPLOY_TO:-}" >> "$RT_DIR/order.log"\n'   # every deploy, in order (a rollback is marked)
          '[ -z "${DEPLOY_ROLLBACK:-}" ] || { [ -f "$RT_DIR/releases/queue.paused" ] && echo present || echo absent; } > "$RT_DIR/paused_at_rollback"\n'   # the pause must be on disk before the lock is let go
          '[ -z "${RT_CLOBBER:-}" ] || echo \'touch "$RT_DIR/stale-read"\' >> "$(dirname "$0")/release.sh"\n'   # a deploy replaces release.sh itself: what is appended must never be read
          '[ -z "${RT_REWRITE:-}" ] || sh -c "$RT_REWRITE"\n'   # a deploy that replaces the checkout's release code with the release still running (the shell the scenario gives it)
          '[ -z "${RT_DEPLOYED_MARK:-}" ] || touch "$RT_DEPLOYED_MARK"\n'   # what the lock looks like from inside a deploy: held by the release, and not inherited through fd 9
          'if flock -n "${DEPLOY_LOCK_FILE:-$RT_DIR/releases/deploy.lock}" true; then echo free > "$RT_DIR/lock_during"; else echo held > "$RT_DIR/lock_during"; fi\n'
          'cat "$RT_DIR/lock_during" >> "$RT_DIR/locks"\n'
          'for f in "$RT_DIR"/releases/pending-verify/pr-*; do [ -f "$f" ] || continue; if flock -n "$f" true; then echo "$(basename $f):free"; else echo "$(basename $f):locked"; fi; done >> "$RT_DIR/pending_at_deploy"\n'   # the record, as the deploy sees it
          'if [ -L /proc/$$/fd/7 ]; then echo open > "$RT_DIR/fd7"; else echo closed > "$RT_DIR/fd7"; fi\n'   # the lock as every deploy saw it, in order
          'if [ -L /proc/$$/fd/9 ]; then echo open > "$RT_DIR/fd9"; else echo closed > "$RT_DIR/fd9"; fi\n'
          '[ -z "${RT_TRACE:-}" ] || { echo "start $RT_DIR" >> "$RT_TRACE"; python3 -c "import time; time.sleep(1)"; echo "end $RT_DIR" >> "$RT_TRACE"; }\n'
          'echo "${DEPLOY_RESULT_FILE:-none}" >> "$RT_DIR/result_files"\n'
          '[ -z "${RT_RESULT:-}" ] || [ -z "${DEPLOY_RESULT_FILE:-}" ] || { mkdir -p "${DEPLOY_RESULT_FILE%/*}" && printf "%b" "$RT_RESULT" > "$DEPLOY_RESULT_FILE"; }\n'   # RT_RESULT: what deploy.sh puts in the file release.sh names
          'echo "deploy: fast-forward"\necho "  restarted stackshot.service"\n[ -z "${RT_CHANGED:-}" ] || echo "changed: $RT_CHANGED"\n'
          'echo "$*" >> "$RT_DIR/deploy_args"\necho "${SALA_DEPLOY_LOCK_WAIT:-unset} ${SALA_RELEASE_RUN:-unset}" >> "$RT_DIR/deploy_env"\n'   # how each deploy was called, and two of [deploy] env's names as it saw them
          '[ -z "${DEPLOY_ROLLBACK:-}" ] || [ -n "${RT_ROLLBACK_NOOP:-}" ] || { rm -f "$RT_DIR/moved"; [ -n "${RT_ROLLBACK_FAIL:-}" ] || echo "${RT_ROLLED_HEAD:-${DEPLOY_TO:-}}" > "$RT_DIR/rolled_to"; }\n'   # a rollback puts the checkout back, at the commit it was given (RT_ROLLED_HEAD: that commit's full name); RT_ROLLBACK_NOOP: it exits 0 and moves nothing
          '[ -z "${RT_MOVE_ON_FAIL:-}${RT_MOVE_RESTORE:-}" ] || [ -n "${DEPLOY_ROLLBACK:-}" ] || echo moved >> "$RT_DIR/head.log"\n'   # RT_MOVE_RESTORE: deploy.sh fast-forwarded, failed and put HEAD back itself: only the reflog shows it
          '[ -z "${RT_DEPLOY_FAIL:-}" ] || [ -n "${DEPLOY_ROLLBACK:-}" ] || { [ -z "${RT_MOVE_ON_FAIL:-}" ] || touch "$RT_DIR/moved"; echo "${RT_DEPLOY_FAIL_TEXT:-healthz did not answer}"; exit 1; }\n'   # RT_DEPLOY_FAIL_TEXT: what the failing deploy says; RT_MOVE_ON_FAIL: deploy.sh fast-forwarded first and failed later, so the checkout is at RT_MOVED_HEAD
          '[ -z "${RT_ROLLBACK_FAIL:-}" ] || [ -z "${DEPLOY_ROLLBACK:-}" ] || { echo "rollback: healthz did not answer"; exit 1; }\n')

# tools/deploy_unit.py as release.sh uses it with [release] deploy_request: `write` logs the request to unit.log and prints an id (RT_UNIT_NOWRITE: it fails); `result <id>` prints RT_UNIT_OUT (default: a restart) and ends with RT_UNIT_RC
# for a forward request, 0 for one that goes back (target == rollback).
DEPLOY_UNIT = ('import os, sys\nlog = os.environ["RT_DIR"] + "/unit.log"\nopen(log, "a").write(" ".join(sys.argv[1:4]) + "\\n")\n'
               'if sys.argv[1] == "write":\n open(os.environ["RT_DIR"] + "/unit.checkout", "a").write(" ".join(sys.argv[4:]) + "\\n")\n if os.environ.get("RT_UNIT_NOWRITE"): sys.exit("deploy unit: git push failed")\n print("ab" * 20); sys.exit(0)\n'
               'w = [l.split() for l in open(log).read().splitlines() if l.startswith("write ")][-1]\nrc = 0 if w[1] == w[2] else int(os.environ.get("RT_UNIT_RC") or 0)\n'
               'print(os.environ.get("RT_UNIT_OUT") or "  restarted stackshot.service")\nif rc and not os.environ.get("RT_UNIT_OUT"): print("deploy failed: healthz did not answer; rolled back")\nsys.exit(rc)\n')

# `ssh -o BatchMode=yes -o ConnectTimeout=15 <host> '<command>'` (release.sh deploy_run, [release] deploy_ssh): one line per call in ssh.log; RT_SSH_FAIL = the connection fails (255). Otherwise the command runs here, as the host would run it, but in the
# environment a login there has: no DEPLOY_LOCK_FILE, HOME = a folder whose stackshot is the scenario's checkout, and the state folder of "the other box" (config.py's `state releases` under remote/ while RT_REMOTE is set), so a lock the
# release holds on this side is never the one the remote command takes. Never a real ssh.
SSH = ('#!/bin/sh\nprintf "%s\\n" "$*" >> "$RT_DIR/ssh.log"\n[ -z "${RT_SSH_FAIL:-}" ] || { echo "ssh: connect to host failed: Connection timed out" >&2; exit 255; }\n'
       'while [ "${1:-}" = -o ]; do shift 2; done\nhost=$1; cmd=$2\nmkdir -p "$RT_DIR/login"; ln -sfn "$RT_DIR/box" "$RT_DIR/login/stackshot"\n'
       'case "$cmd" in *release_running.py*)\n'   # an entry the release tells the server box (core/release_running.py): which of fds 3 to 9 the ssh holds, and its pid; RT_RUNNING_HANG: it never answers; RT_RUNNING_FAILS: the connection fails
       '  f=; for n in 3 4 5 6 7 8 9; do [ -e /proc/$/fd/$n ] && f="$f open$n"; done; echo "$ none$f" >> "$RT_DIR/running_calls"\n'
       '  [ -z "${RT_RUNNING_HANG:-}" ] || exec /usr/bin/sleep 30\n'
       '  [ -z "${RT_RUNNING_FAILS:-}" ] || { echo "ssh: connect to host failed: Connection timed out" >&2; exit 255; } ;;\n'
       'esac\n'
       'case "$cmd" in *last-good*)\n'   # the copy of the last-good record (record_sync): which of fds 3 to 9 it holds; RT_RECORD_HANG: it never answers; RT_RECORD_FAILS: that many copies fail (255) first
       '  echo record >> "$RT_DIR/order.log"\n'
       '  f=; for n in 3 4 5 6 7 8 9; do [ -e /proc/$$/fd/$n ] && f="$f open$n"; done; echo "none$f" >> "$RT_DIR/record_fds"\n'
       '  [ -z "${RT_RECORD_HANG:-}" ] || exec /usr/bin/sleep 30\n'
       '  n=$(( $(cat "$RT_DIR/record-n" 2>/dev/null || echo 0) + 1 )); echo $n > "$RT_DIR/record-n"\n'
       '  [ $n -gt "${RT_RECORD_FAILS:-0}" ] || { echo "ssh: connect to host failed: Connection timed out" >&2; exit 255; } ;;\n'
       'esac\n'
       'exec env -u DEPLOY_LOCK_FILE HOME="$RT_DIR/login" RT_REMOTE=1 sh -c "$cmd"\n')
REAL_CONFIG_FILES = ("stackshot/paths.py", "stackshot/core/config.py", "stackshot/core/config_notes.py", "stackshot/core/config_audit.py", "stackshot/core/config_health.py", "stackshot/core/agentbox.py", "stackshot/core/passmemo.py", "stackshot/core/xlock.py", "stackshot/core/readonly.py", "stackshot/core/readonly_backstop.py", "stackshot/core/readonly_standby.py", "stackshot/core/lines.py", "stackshot/core/members.py", "stackshot/core/proc.py")   # real_config=True: copied into the scenario's checkout (a scenario's stand-ins replaced)
POLLS = []   # (scenario, sleeps): checked at the end, see MAX_POLLS
MAX_POLLS = 200   # a scenario that waits main's run out to the default RELEASE_CAP_MAIN (3 h) polls 540 times: 40 s plainly, past
                  # its 100 s under coverage (a slow run on a busy box). lock-outside-checks' 150 are its point


# the release queue's scenarios: systemctl answers is-active from RT_ACTIVE (the PRs whose release unit runs), systemd-run starts nothing and writes down the PR it was asked to
# start (and start:<pr> in the order log); RT_START_FAIL: that PR's start fails. Never the host's systemd
SYSTEMCTL = ('#!/bin/sh\necho "$*" >> "$RT_DIR/systemctl.log"\n[ "${3:-}" != stackshot-deploy.service ] || exit 0\ncase "$*" in "--no-ask-password start example-deploy.service") exit 0 ;; "--no-ask-password start example-checkout.service") [ -z "${RT_CHECKOUT_RC:-}" ] || echo "Job for example-checkout.service failed." >&2; exit "${RT_CHECKOUT_RC:-0}" ;; esac\n[ "${1:-} ${2:-}" != "--user restart" ] || exit "${RT_RESTART_RC:-0}"\nfor a; do u=$a; done\nq=0; case " $* " in *" --quiet "*) q=1 ;; esac\n'
             'for p in ${RT_ACTIVE:-}; do [ "$u" = "stackshot-release-$p.service" ] && { [ $q = 1 ] || echo active; exit 0; }; done\n[ $q = 1 ] || echo inactive; exit 3\n')
# The review's own unit (release.sh codex_review_start): `systemd-run --user --quiet --collect --unit salamander-codex-review-<pr>-<epoch> -p StandardOutput=append:<log> ... --setenv=K=V ... <salamander> codex-review <repo> <pr>`.
# Its argument line is written to sysrun.log, one line per call. RT_SYSRUN = ok (the default) | fail (no user manager: exit 1, nothing started) | timeout, kill (below). On ok the stand-in starts the command detached, as a transient unit would: its own session,
# stdin /dev/null, stdout and stderr appended to the StandardOutput file, and an environment of its own, nothing of the caller's but the --setenv ones (and RT_DIR and RT_CODEX, the test's wiring). Never the host's systemd.
SYSRUN_CODEX = r"""case "$*" in *--unit\ salamander-codex-review-*)
  echo "$*" >> "$RT_DIR/sysrun.log"
  [ "${RT_SYSRUN:-ok}" != fail ] || { echo "Failed to connect to user scope bus: No medium found" >&2; exit 1; }
  so=/dev/null; envs=
  while [ $# -gt 0 ]; do case "$1" in
    -p) case "$2" in StandardOutput=append:*) so=${2#StandardOutput=append:} ;; esac; shift 2 ;;
    --unit) shift 2 ;;
    --setenv=*) envs="$envs ${1#--setenv=}"; shift ;;
    -*) shift ;;
    *) break ;;
  esac; done
  (setsid env -i RT_DIR="$RT_DIR" ${RT_CODEX:+RT_CODEX=$RT_CODEX} $envs "$@" </dev/null >>"$so" 2>&1 3>&- 4>&- 5>&- 6>&- 7>&- 8>&- 9>&- &)
  exit 0 ;;
esac
"""
# The index build's unit (release.sh suitemap_warm_start): `systemd-run --user --quiet --collect --unit stackshot-suitemap-warm-<sha12> -p WorkingDirectory=<checkout> -p StandardOutput=append:<log> ... --setenv=PATH=... <release.sh> --warm <sha>`.
# Its argument line is written to sysrun-warm.log. RT_WARM_SYSRUN = ok (the default) | fail (no user manager: exit 1, nothing started) | timeout, kill (cut after the unit started, by the `timeout` stand-in below). On ok the
# stand-in starts the command detached, as a transient unit would: its own session, stdin /dev/null, output appended to the StandardOutput file, the unit's working directory, and the PATH it was given with the scenario's
# own bin first (the stubs stand for the tools the real PATH has). Never the host's systemd.
SYSRUN_WARM = r"""case "$*" in *--unit\ stackshot-suitemap-warm-*)
  echo "$*" >> "$RT_DIR/sysrun-warm.log"
  [ "${RT_WARM_SYSRUN:-ok}" != fail ] || { echo "Failed to connect to user scope bus: No medium found" >&2; exit 1; }
  so=/dev/null; wd=.; pth=
  while [ $# -gt 0 ]; do case "$1" in
    -p) case "$2" in StandardOutput=append:*) so=${2#StandardOutput=append:} ;; WorkingDirectory=*) wd=${2#WorkingDirectory=} ;; esac; shift 2 ;;
    --unit) shift 2 ;;
    --setenv=PATH=*) pth=${1#--setenv=PATH=}; shift ;;
    -*) shift ;;
    *) break ;;
  esac; done
  (cd "$wd" && PATH="$RT_DIR/bin:$pth" setsid "$@" </dev/null >>"$so" 2>&1 3>&- 4>&- 5>&- 6>&- 7>&- 8>&- 9>&- &)
  exit 0 ;;
esac
"""
# The command [release] suitemap_warm_cmd names in the scenarios (RT_WARM="warmcmd ..."): writes down where it ran and what it was given, which of fds 6 to 9 it holds, and then RT_WARMMODE = ok (exit 0, the default) |
# fail (a message on both streams, exit 7) | hang (waits for the file warm.release, 60 s at most) | slow (never ends by itself: the release's own timeout must stop it).
WARMCMD = r"""#!/bin/sh
echo "$$" > "$RT_DIR/warm.pid"
echo "$PWD|$*" >> "$RT_DIR/warm.log"
f=; for n in 6 7 8 9; do [ -e /proc/$$/fd/$n ] && f="$f open$n" || f="$f closed$n"; done; echo "$f" > "$RT_DIR/warm.fds"
echo "$(ls "$PWD" 2>/dev/null | tr '\n' ' ')" > "$RT_DIR/warm.tree"
case "${RT_WARMMODE:-ok}" in
  fail) echo "boom: cannot reach the box" >&2; echo "boom" ; exit 7 ;;
  hang) i=0; while [ ! -e "$RT_DIR/warm.release" ] && [ $i -lt 600 ]; do /usr/bin/sleep 0.1; i=$((i+1)); done ;;
  slow) exec /usr/bin/sleep 120 ;;
esac
exit 0
"""
# RT_SYSRUN = timeout | kill: the call that `timeout -k 2 20` cuts after the unit did start (a bus that answers late). A `timeout` stand-in, in the scenario's own bin and only for these two, runs the call (the stand-in above starts the review)
# and reports the cut at once instead of after 20 s: status 124 (timeout) or 137 (kill: the KILL that follows the grace). Any other `timeout` call goes to the real one. Measured: GNU and uutils timeout both give 124, and 137 when -k had to KILL.
TIMEOUT_CUT = r"""#!/bin/sh
case "$*" in "-k 2 20 systemd-run --user --quiet --collect --unit salamander-codex-review-"*)
  shift 3; "$@"; [ "${RT_SYSRUN:-}" != kill ] || exit 137; exit 124 ;;
esac
case "$*" in "-k 2 10 systemd-run --user --quiet --collect --unit stackshot-suitemap-warm-"*)
  shift 3; "$@"; [ "${RT_WARM_SYSRUN:-}" != kill ] || exit 137; exit 124 ;;
esac
exec /usr/bin/timeout "$@"
"""
# [deploy] after_cmd's unit (release.sh after_deploy_start). Its argument line is written to sysrun-after.log. The stand-in runs the command before it returns, with the --setenv values, the unit's
# working directory and its output file. RT_AFTER_SYSRUN=fail: no user manager (exit 1, nothing started).
SYSRUN_AFTER = r"""case "$*" in *--unit\ after-deploy-*)
  echo "$*" >> "$RT_DIR/sysrun-after.log"
  [ "${RT_AFTER_SYSRUN:-ok}" != fail ] || { echo "Failed to connect to user scope bus: No medium found" >&2; exit 1; }
  so=/dev/null; wd=.
  while [ $# -gt 0 ]; do case "$1" in
    -p) case "$2" in StandardOutput=append:*) so=${2#StandardOutput=append:} ;; WorkingDirectory=*) wd=${2#WorkingDirectory=} ;; esac; shift 2 ;;
    --unit) shift 2 ;;
    --setenv=*=*) export "${1#--setenv=}"; shift ;;
    -*) shift ;;
    *) break ;;
  esac; done
  (cd "$wd" && "$@" </dev/null >>"$so" 2>&1 3>&- 4>&- 5>&- 6>&- 7>&- 8>&- 9>&-)
  exit 0 ;;
esac
"""
SYSTEMD_RUN_DEFAULT = '#!/bin/sh\n' + SYSRUN_CODEX + SYSRUN_WARM + SYSRUN_AFTER + 'echo "systemd-run stand-in: a call no scenario expects: $*" >&2\nexit 1\n'   # a scenario without `units`: only the review's unit is answered
SYSTEMD_RUN = ('#!/bin/sh\n' + SYSRUN_CODEX + SYSRUN_WARM + SYSRUN_AFTER + 'n=$(echo "$*" | sed -E \'s/.*--unit stackshot-release-([0-9]+).*/\\1/\')\n'
               '[ "$n" != "${RT_START_FAIL:-}" ] || { echo "Failed to start transient service unit: Unit stackshot-release-$n.service was already loaded" >&2; exit 1; }\n'
               'echo "$n" >> "$RT_DIR/started"\necho "start:$n" >> "$RT_DIR/order.log"\necho "$*" >> "$RT_DIR/started-args"\n')   # started-args: what each unit was asked to run (a group's PRs follow --run-group)

REVIEW_GATE = """import os, sys
with open(os.environ["RT_DIR"] + "/gate.log", "a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] in os.environ.get("RT_GATE_REFUSE", "").split():
    print(f"PR #{sys.argv[1]} is not released: it changes a sensitive path and no verify comment by an allowed verifier is on the pull request")
    sys.exit(1)
if sys.argv[1] in os.environ.get("RT_GATE_ALARM", "").split() and ("--merged" in sys.argv or not os.environ.get("RT_GATE_MERGED_ONLY")):
    print(f"PR #{sys.argv[1]} is not released: the server holds no PASS for it")
    sys.exit(3)
"""


def _scenario(name, args=(), front=False, hold=None, extra=None, grab=False, secs=None, pr="23", reuse=None, pending=None, kill_at=False, raw=None, units=None, files=None, lockhook=None, side=None, **env):
    """hold: a number of seconds, True (until the run ends) or "until-waiting" (until the release logs that it waits for the lock, then 0.3 s more)
    the lock file is held by this process, as another release's deploy would.
    grab: the lock is taken by this process when main's run is about to read green (after the merge let it go), and held to the end.
    secs: how long release.sh may take before the scenario fails as hung (default 120 s; 360 s in a measured run, where coverage and strace -f
    stretch every process start and a shared runner can stall one scenario past 120 s that takes about a second plainly).
    units: the release queue's scenarios (stub systemctl and systemd-run): the PRs whose release unit is running, space-separated ("" none).
    files: {path under the scenario's folder: text} written before the run (the queue's files, say).
    lockhook: called with the scenario's folder once the release waits for the lock, before the lock is let go (hold="until-waiting").
    side: the number of a second release (`release.sh --run <side>`, the same environment) that is started before this one and waits for the deploy lock the harness holds (needs hold=):
    this release starts only when the second one logs that it waits. Its exit code and log come back as side_rc and side_log."""
    if secs is None: secs = 360 if os.environ.get("COVERAGE_PROCESS_START") else 120   # a measured run (suitemap.py sets COVERAGE_PROCESS_START) gets longer
    d = reuse["dir"] if reuse else pathlib.Path(_scratch.mkdtemp(prefix=f"releasetest-{name}-"))   # reuse: the same state directory again, as a later start of release.sh sees it
    dirs.append(d); box = d / "box"; box.mkdir(exist_ok=True); (d / "bin").mkdir(exist_ok=True)
    if env.get("lastgood"): (d / "releases").mkdir(exist_ok=True); (d / "releases/last-good").write_text(env.pop("lastgood") + "\n")   # the record main's passing runs keep
    if env.get("marker"): (d / "releases").mkdir(exist_ok=True); (d / "releases" / f"pr-{pr}.rolledback").write_text(env.pop("marker") + "\n")   # another release's failure rolled this one back
    if env.get("pre_lockdir"): (d / "releases/last-good.lock").mkdir(parents=True); env.pop("pre_lockdir")                                 # the record's lock file is unusable
    shutil.copy(os.path.join(STACK, "release.sh"), box / "release.sh")
    if env.get("merge_only") is not None:   # root's merge-only file is the scenario's own, owned by this account: the copy is told both (no variable can)
        (d / "marker").write_text(env["merge_only"] + "\n")
        text = (box / "release.sh").read_text()
        line = "MERGE_ONLY_FILE=/etc/vm-bot-box; MERGE_ONLY_OWNER=0\n"
        assert text.count(line) == 1
        (box / "release.sh").write_text(text.replace(line, f"MERGE_ONLY_FILE={shlex.quote(str(d / 'marker'))}; MERGE_ONLY_OWNER={env.pop('merge_only_owner', os.getuid())}\n"))
        env.pop("merge_only")
    (box / "stackshot/core").mkdir(parents=True, exist_ok=True); shutil.copy(os.path.join(STACK, "stackshot/core/release_running.py"), box / "stackshot/core/release_running.py")   # the real one: what a release with deploy_ssh runs on both sides
    (box / "tools").mkdir(exist_ok=True); shutil.copy(os.path.join(STACK, "tools/release_config.py"), box / "tools/release_config.py")   # the real loader and stackshot's own release.toml: release.sh reads [session] enabled through them
    shutil.copy(os.path.join(STACK, "tools/check_rows.py"), box / "tools/check_rows.py")
    (box / "tools/review_gate.py").write_text(REVIEW_GATE)   # a stand-in (review_gate_scenario runs the real one): gate_refuse="23 24" refuses those PRs
    toml = pathlib.Path(STACK, "release.toml").read_text()
    if env.pop("session_off", False): toml = toml.replace("[session]\nenabled = true", "[session]\nenabled = false")   # session_off: the file says enabled = false
    if env.pop("snapshot_off", False): toml = toml.replace("[snapshot_mend]\nenabled = true", "[snapshot_mend]\nenabled = false")   # snapshot_off: the snapshot mend is off
    if env.pop("snapshot_nokey", False): toml = toml.replace("[snapshot_mend]\nenabled = true", "[snapshot_mend]")   # snapshot_nokey: the key is missing from the file
    if env.pop("warm_off", False): toml = re.sub(r'(?m)^(\[warm\]\ncmd = )"[^"]*"', r'\1""', toml)   # warm_off: [warm] cmd is empty, no suitemap warm run
    if env.pop("warm_nokey", False): toml = re.sub(r'(?m)^(\[warm\]\n)cmd = .*\n', r'\1', toml)   # warm_nokey: the key is missing from the file
    if env.pop("ssh_off", False): toml = re.sub(r'(?m)^ssh = "[^"]*"', 'ssh = ""', toml)   # ssh_off: [deploy] ssh is empty, no server box
    if env.pop("record_off", False): toml = toml.replace("\nlast_good_copy = true", "\nlast_good_copy = false")   # record_off: the last-good record is not copied
    if env.pop("running_off", False): toml = toml.replace("\nrunning_notice = true", "\nrunning_notice = false")   # running_off: the server box is not told that the release runs
    if env.pop("deploy_nokeys", False): toml = re.sub(r'(?m)^(ssh|last_good_copy|running_notice) = .*\n', '', toml)   # deploy_nokeys: the three keys are missing from the file
    (box / "release.toml").write_text(toml)
    for rel, text in (files or {}).items(): (d / rel).parent.mkdir(parents=True, exist_ok=True); (d / rel).write_text(text)
    if units is not None:
        for p, body in ((d / "bin/systemctl", SYSTEMCTL), (d / "bin/systemd-run", SYSTEMD_RUN)): p.write_text(body); p.chmod(0o755)
        env["active"] = units
    mqhost = env.pop("mqhost", None)   # the salamander merge queue's host file text (a bare mode word is written as `mode = "<word>"`); None = no file. The folder is the scenario's own either way, never the real ~/.config
    if mqhost is not None:
        (d / "xdg/mergequeue").mkdir(parents=True, exist_ok=True)
        (d / "xdg/mergequeue/example-owner__stackshot.toml").write_text(mqhost.replace("@DIR@", str(d)) if "=" in mqhost else f'mode = "{mqhost}"\n')
    if units is None: (d / "bin/systemd-run").write_text(SYSTEMD_RUN_DEFAULT); (d / "bin/systemd-run").chmod(0o755)   # the review's unit is answered here, whatever a scenario is about (the host's own systemd-run would start a real unit)
    if env.get("sysrun") in ("timeout", "kill") or env.get("warm_sysrun") in ("timeout", "kill"): (d / "bin/timeout").write_text(TIMEOUT_CUT); (d / "bin/timeout").chmod(0o755)
    if units is None and env.get("deploy_ssh"): (d / "bin/systemctl").write_text(SYSTEMCTL); (d / "bin/systemctl").chmod(0o755)   # a release with [release] deploy_ssh restarts the puller here: the stub answers, never the host's systemd (the other scenarios get the stand-in HOST/bin holds)
    if env.get("deploy_request"): (box / "tools").mkdir(exist_ok=True); (box / "tools/deploy_unit.py").write_text(DEPLOY_UNIT)   # a stand-in for both sides (deploy_unit_scenario runs the real one)
    (d / "bin/ssh").write_text(SSH); (d / "bin/ssh").chmod(0o755)   # what [release] deploy_ssh runs (RT_DEPLOY_SSH)
    if env.get("killtee"): shutil.copy(shutil.which("tee"), d / "bin/tee")   # RT_KILLTEE: the log's tee is the scenario's own copy of the real one, so the stub that ends it finds it by its executable, never by name
    (d / "bin/warmcmd").write_text(WARMCMD); (d / "bin/warmcmd").chmod(0o755)   # what [release] suitemap_warm_cmd names (RT_WARM)
    if env.pop("flock_log", False):   # every flock call's arguments go to flock_args and its parent's name to flock_parents (a `timeout` around flock shows only there), then the real flock runs on the same file descriptors
        (d / "bin/flock").write_text(f'#!/bin/sh\necho "$*" >> "$RT_DIR/flock_args"\nread -r parent < /proc/$PPID/comm; echo "$parent" >> "$RT_DIR/flock_parents"\nexec {shutil.which("flock")} "$@"\n'); (d / "bin/flock").chmod(0o755)
    real = env.pop("real_config", False)   # the real core/config.py and what it reads (see REAL_CONFIG_FILES), with a TOML file of this scenario's: [release] deploy_ssh = the deploy_ssh value, [hosts] lookup = where-is (a role's host)
    release_toml = env.pop("release_toml", "")   # real_config only: more lines of that file's [release] table
    no_agentbox = env.pop("no_agentbox", False)   # real_config only: core/agentbox.py is not in the checkout, so `from stackshot.core import agentbox` fails
    remote_hold = env.pop("remote_hold", False)   # the lock on the far side (remote/releases/deploy.lock, the state folder a login there sees) is held by this process, as another deploy's would be, until the run ends
    nosal = env.pop("nosalamander", False)   # no `salamander` on PATH at all (the host's own is taken off it too); else the stub above answers, exit 3 (no file) unless RT_SALAMANDER says otherwise
    for pkg in ("stackshot", "stackshot/core", "stackshot/fleet"):   # release.sh runs the checkout's modules by their package paths: stand-ins for two of them
        (box / pkg).mkdir(parents=True, exist_ok=True); (box / pkg / "__init__.py").write_text("")
    for p, body, x in (*(() if real else ((box / "stackshot/core/config.py", CONFIG, False),)), (box / "stackshot/fleet/client.py", CLIENT, False), (box / "deploy.sh", DEPLOY, True),
                       (d / "bin/gh", GH_SH, True), (d / "bin/gh.py", GH, False), (d / "bin/git", GIT, True), (d / "bin/sleep", SLEEP, True), (d / "bin/uv", UV, True), (d / "bin/sala", SALA, True), (d / "bin/notify", NOTIFY, True), (d / "bin/date", DATE, True), *(() if nosal else ((d / "bin/salamander", SALAMANDER_SH, True), (d / "bin/salamander.py", SALAMANDER, False)))):
        p.write_text(body); x and p.chmod(0o755)
    if real:
        for rel in REAL_CONFIG_FILES: shutil.copy(os.path.join(STACK, rel), box / rel)
        if no_agentbox: (box / "stackshot/core/agentbox.py").unlink()
        (d / "stackshot.toml").write_text(f'[paths]\nstate = "{d}"\n[release]\ndeploy_ssh = "{env.get("deploy_ssh", "")}"\n{release_toml}[hosts]\nlookup = "{d}/bin/where-is {{role}}"\n')
        (d / "bin/where-is").write_text(f'#!/bin/sh\ncase "$1" in box) echo {socket.gethostname()} ;; far) echo deploy-host ;; *) exit 1 ;; esac\n'); (d / "bin/where-is").chmod(0o755)
    other = env.pop("other", None)   # another repository's release.toml (@DIR@ = the scenario's folder; "" = no file): a folder of its own beside the engine, released with --repo
    frozen = env.pop("frozen", None)   # the folder (under the scenario's) of the engine to run instead of box/: the copy a unit was given
    if other is not None:
        o = d / env.pop("other_name", "other"); o.mkdir(exist_ok=True); (d / "home").mkdir(exist_ok=True)
        env["engine_state"] = env.get("engine_state", "@DIR@/engine-state").replace("@DIR@", str(d))   # the state folder of the engine's own releases (what its config answers), apart from the other repository's
        if other: (o / "release.toml").write_text(other.replace("@DIR@", str(d)))
        (o / ".remote").write_text(f"git@github.com:{env.pop('other_slug', 'example-owner/salamander')}.git\n")
        (o / "deploy.sh").write_text(DEPLOY.replace("#!/bin/sh\n", '#!/bin/sh\n[ "${1:-}" != --check ] || { echo "$PWD" >> "$RT_DIR/checks"; exit "${RT_CHECK_RC:-0}"; }\n', 1)); (o / "deploy.sh").chmod(0o755)
        (box / "deploy.sh").write_text('#!/bin/sh\ntouch "$RT_DIR/engine-deployed"\n')
    e = {**ENV0, **({"HOME": str(d / "home")} if other is not None else {}), **({"STACKSHOT_CONFIG": str(d / "stackshot.toml")} if real else {}),"PATH": f"{d}/bin:" + (CLEAN_PATH if nosal else os.environ.get("PATH", "")), "RT_DIR": str(d), "XDG_CONFIG_HOME": str(d / "xdg"), "RELEASE_POLL_MAIN": "20", "RELEASE_POLL_PR": "20", "RELEASE_GH_TTL": "0", "RELEASE_TRACE": str(d / "trace.log"), "RELEASE_SWEEP_QUEUE": "", **{f"RT_{k.upper()}": v for k, v in env.items()}, **(extra or {})}   # the suite's waits are the 20 s ones it was written for, and no read is reused unless a scenario asks
    held = None; timer = None; rheld = None
    if remote_hold:
        (d / "remote/releases").mkdir(parents=True, exist_ok=True); rheld = open(d / "remote/releases/deploy.lock", "w"); fcntl.flock(rheld, fcntl.LOCK_EX)
    if hold is not None:
        (d / "releases").mkdir(exist_ok=True); held = open(d / "releases/deploy.lock", "w"); fcntl.flock(held, fcntl.LOCK_EX)
        if hold == "until-waiting":   # never a fixed time: a slow start (a measured run under strace) would reach the lock after it was let go
            def unhold(logs=(d / "releases" / f"pr-{pr}.log", d / "releases" / f"group-{pr}.log"), end=time.time() + 60):   # a group release writes its wait to the lead's group log
                while time.time() < end and not any("another release holds the deploy lock; waiting" in (l.read_text() if l.exists() else "") for l in logs): time.sleep(0.05)
                time.sleep(0.3)
                if lockhook: lockhook(d)
                fcntl.flock(held, fcntl.LOCK_UN)
            timer = threading.Thread(target=unhold); timer.start()
        elif hold is not True: timer = threading.Timer(hold, lambda: fcntl.flock(held, fcntl.LOCK_UN)); timer.start()
    side_thread = None; side_res = {}
    if side:   # started before the pending record is written: it must not find it. It waits for the lock the harness holds; this release starts once it says so
        def run_side(): side_res["r"] = subprocess.run(["bash", str(box / "release.sh"), "--run", side], env=e, capture_output=True, text=True, timeout=secs)
        side_thread = threading.Thread(target=run_side); side_thread.start()
        slog = d / "releases" / f"pr-{side}.log"; end = time.time() + 60
        while time.time() < end and "another release holds the deploy lock; waiting" not in (slog.read_text() if slog.exists() else ""): time.sleep(0.05)
    pheld = []
    for pend in ([pending] if isinstance(pending, dict) else pending or []):   # records a release left: {"sha":, "pr":, "age": seconds, "held": a live process holds its lock}
        pf = d / "releases/pending-verify" / f"pr-{pend['pr']}"; pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(f"sha={pend['sha']}\npr={pend['pr']}\nepoch={int(time.time()) - pend.get('age', 60)}\ntime=then\n")
        if pend.get("held"): pheld.append(open(pf, "a")); fcntl.flock(pheld[-1], fcntl.LOCK_EX)
    grabber = None; done = threading.Event()
    if grab:
        e["RT_GRAB"] = "1"
        def grabbing():
            while not (d / "grab-request").exists() and not done.is_set(): done.wait(0.02)
            if done.is_set(): return
            lf = open(e.get("DEPLOY_LOCK_FILE", d / "releases/deploy.lock"), "a"); fcntl.flock(lf, fcntl.LOCK_EX); (d / "grabbed").touch()
            done.wait(); lf.close()
        grabber = threading.Thread(target=grabbing); grabber.start()
    argv = ["bash", str((d / frozen if frozen else box) / "release.sh"), *(["--repo", str(o)] if other is not None else []), *(raw if raw is not None else [pr, *args] if front else ["--run", pr, *args])]   # raw: the arguments as given (the dry runs)
    if kill_at:   # SIGKILL the whole release (its process group) while it waits on main's run after the fast deploy: nothing of it runs again
        e["RT_VIEWING_MARK"] = str(d / "parked"); e["RT_VIEW_AFTER"] = str(d / "never")
        proc = subprocess.Popen(argv, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
        for _ in range(1200):
            if (d / "parked").exists() or proc.poll() is not None: break
            time.sleep(0.05)
        try: os.killpg(proc.pid, 9)
        except ProcessLookupError: pass
        o, _ = proc.communicate(); r = subprocess.CompletedProcess(argv, proc.returncode, o, "")
    else:
        t0 = time.monotonic(); r = subprocess.run(argv, env=e, capture_output=True, text=True, timeout=secs); took = time.monotonic() - t0
    # the review stub is started detached and nothing waits for it, so it may write its first lines after release.sh has returned: wait (never longer than 20 s) for it to get that far, when the release log says it was started
    plog = d / "releases" / f"pr-{pr}.log"
    plogt = plog.read_text() if plog.exists() else ""
    said = e.get("SALA_CODEX_REVIEW", "")
    if said == said.strip() and re.search(r"codex review of PR #\d+(: systemd-run did not answer .* may have started| started )", plogt):   # a value with spaces around it never reaches the stub (the unit stand-in splits it): nothing to wait for
        stage = {"hang": "codex.hung", "fail": "codex.done"}.get(e.get("RT_CODEX"), "codex.sid")   # the last file the stub writes before it exits or waits (fail: after its text, which a reader of codex_out needs whole)
        starts = 2 if "the review was also started detached" in plogt else 1   # a systemd-run call that timed out is followed by the detached start: two stubs, each logging its start
        for _ in range(400):
            clog = d / "codex.log"
            if (d / stage).exists() and len((clog.read_text() if clog.exists() else "").splitlines()) >= starts: break
            time.sleep(0.05)
    # the index build is started detached and nothing waits for it either: wait (never longer than 30 s) for its unit's log to end, unless the scenario holds the command (RT_WARMMODE=hang: the scenario ends it with warm_finish())
    warm_logs = sorted((d / "releases").glob("suitemap-warm-*.log")) if (d / "releases").is_dir() else []
    alllogs = "".join(l.read_text() for l in sorted((d / "releases").glob("*.log")) if not l.name.startswith("suitemap-warm-")) if (d / "releases").is_dir() else ""   # a group's lines are in its own log
    if "suitemap warm: started" in alllogs or "suitemap warm: systemd-run" in alllogs:
        for _ in range(600):
            wl = "".join(l.read_text() for l in sorted((d / "releases").glob("suitemap-warm-*.log")))
            if e.get("RT_WARMMODE") == "hang":
                if (d / "warm.pid").exists(): break
            elif re.search(r"suitemap warm \w+: (done|stopped after|the command failed|no |.* not on PATH|that commit|the checkout|another warm)", wl):
                if _warm_gone(d): break
            time.sleep(0.05)
    for ph in pheld: ph.close()
    if grabber: done.set(); grabber.join()
    if timer: timer.join()
    if side_thread: side_thread.join()
    if held: held.close()
    if rheld: rheld.close()
    rd = lambda f: (d / f).read_text() if (d / f).is_file() else ""   # (releases/queue is a folder in one scenario)
    POLLS.append((name, len(rd("sleep.log").split())))
    return {"rc": r.returncode, "out": r.stdout + r.stderr, "gh": rd("gh.log"), "sal": rd("salamander.log").splitlines(), "sleeps": rd("sleep.log").split(),
            "released": rd("released.log").splitlines(), "uv": rd("uv.log").splitlines(), "msg": rd("messages.log"), "deployed": (d / "deployed").exists(), "log": rd(f"releases/pr-{pr}.log"), "dir": d,
            "lock_during": rd("lock_during").strip(), "fd9": rd("fd9").strip(), "merge_fd9": rd("merge_fd9").strip(),
            "client_fd9": rd("client_fd9").split(), 
"deploy_to": rd("deploy_to").strip(), "gq_reads": int(rd("gqreads").strip() or 0), "gq_reason_reads": len(rd("gq_reason_reads")), "gq_args": rd("gq_args").splitlines(), "enqueue_args": rd("enqueue_args").splitlines(), "wrong_calls": rd("wrong_calls").splitlines(), "mq_reads": len(rd("mq_reads")),
            "deploys": rd("deploys").splitlines(), "locks": rd("locks").split(), "order": rd("order.log").split(), "lastgood": rd("releases/last-good").strip(),
            "remote_lastgood": rd("remote/releases/last-good").strip(), "remote_at_released": rd("remote_at_released").split(), "record_fds": rd("record_fds").splitlines(),   # the server box's copy of that record (deploy_ssh)
            "msgs": [l for l in rd("messages.log").splitlines() if l.startswith("message |")],
            "pending_files": sorted(p.name for p in (d / "releases/pending-verify").iterdir()) if (d / "releases/pending-verify").is_dir() else [],
            "pending_at_view": rd("pending_at_view").split(), "pending_at_deploy": rd("pending_at_deploy").split(), "fd7": rd("fd7").strip(),
            "bgpids": [int(x) for x in rd("bgpids").split()], "notice": [a for a in rd("notice.log").split("\0")][:-1], "notice_pid": rd("notice.pid").strip(), "sala": rd("sala.log"), "lock_at_live": rd("lock_at_live").split(),"git": rd("git.log"),
            "lockfile": pathlib.Path(e.get("DEPLOY_LOCK_FILE", d / "releases/deploy.lock")),
            "side_rc": side_res["r"].returncode if side_res.get("r") else None, "side_log": rd(f"releases/pr-{side}.log") if side else "", "paused_at_rollback": rd("paused_at_rollback").strip(),
            "secs": took if not kill_at else 0.0, "codex": rd("codex.log").splitlines(), "sysrun": rd("sysrun.log").splitlines(), "codex_env": rd("codex.env").splitlines(), "codex_fds": rd("codex.fds").split(), "codex_in": rd("codex.in").strip(), "codex_sid": rd("codex.sid").split(), "codex_hung": (d / "codex.hung").exists(), "codex_done": (d / "codex.done").exists(), "codex_out": rd(f"releases/codex-review-{pr}.log"), "mq": rd("mq.log").splitlines(), "started": rd("started").split(), "queue": rd("releases/queue").split(), "started_marks": rd("releases/queue.started").split(), "paused": rd("releases/queue.paused"), "dpaused": rd("releases/deploy.paused"), "qlog": rd("releases/queue.log"),
            "warm_sysrun": rd("sysrun-warm.log").splitlines(), "warm": rd("warm.log").splitlines(), "warm_fds": rd("warm.fds").split(), "warm_tree": rd("warm.tree").split(),
            "warm_log": "".join(l.read_text() for l in sorted((d / "releases").glob("suitemap-warm-*.log"))) if (d / "releases").is_dir() else "",
            "warm_unit_logs": [l.name for l in sorted((d / "releases").glob("suitemap-warm-*.log"))] if (d / "releases").is_dir() else [],
            "warm_dirs": sorted(x.name for x in (d / "releases").glob("suitemap-warm.*") if x.is_dir()) if (d / "releases").is_dir() else [],
            "warm_alive": (lambda pid: bool(pid) and os.path.exists(f"/proc/{pid}"))(rd("warm.pid").strip()),
            "trace": rd("trace.log").splitlines(), "trace_warm": rd("trace.log.warm").splitlines()}   # RELEASE_TRACE: the decision trace of release.sh (see its header), one line a branch or outside call

_ra = []   # [the run-ahead of this process, or None]: made when the first scenario is asked for (tests/_runahead.py; RELEASE_SUITE_PAR=1 turns it off)
def scenario(name, *pos, **kw):
    """one run of release.sh in a folder of its own (see _scenario for the arguments). The suites' scenarios that are coming are started on a few threads while the suite
    reads this one's result (tests/_runahead.py): the same call, the same result, in the order the suite asks for them."""
    if not _ra: _ra.append(_runahead.make(_scenario))
    s = _ra[0].call(name, pos, kw) if _ra[0] else _scenario(name, *pos, **kw)
    if DUMP: _dump(name, s)
    return s

# RELEASE_DUMP=1 writes what every scenario of the suite did to <checkout>/.reldump/<suite>/<scenario>.<n>.txt (the stand-ins' logs, the release's own log, the exit status, every value this module reads back,
# with the scratch folder, the clock and the process ids made words), and the decision trace beside it as .trace. The same suites run on two trees (a change of release.sh and the tree it came from) give two
# folders, and `diff -r` of the .txt files is the proof that the change did not alter what release.sh did; `diff -r` of the .trace files is the proof for the decision trace once both trees write one.
DUMP = os.path.join(STACK, ".reldump", re.sub(r"_scenario$", "", os.path.splitext(os.path.basename(sys.argv[0]))[0])) if os.environ.get("RELEASE_DUMP") else ""
_dumped = {}
_VOLATILE = ("dir", "lockfile", "secs", "bgpids", "notice_pid", "codex_sid", "warm_alive", "trace", "trace_warm")
def _norm(text, d):
    text = text.replace(str(d), "@D@")
    text = re.sub(r"/[^:\s\"']*/tr/[0-9a-f]{8}", "@RUN@", text)   # a test machine's run folder, and the scratch folders of this suite and of the other scenarios (their names end in 8 random characters)
    text = re.sub(r"rs\.[A-Za-z0-9]{6}", "rs.@X@", text)
    text = re.sub(r"releasetest-[A-Za-z0-9_.-]+?-[a-z0-9_]{8}(?![A-Za-z0-9_])", "@SCN@", text)
    text = re.sub(r"suitemap-warm\.[A-Za-z0-9]{6}", "suitemap-warm.@X@", text)
    text = re.sub(r"\(poller file \d+s old\)", "(poller file @N@s old)", text)
    text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "@T@", text)
    return re.sub(r"(?<![0-9])1[5-9][0-9]{8}(?![0-9])", "@E@", text)
def _dump(name, s):
    n = _dumped[name] = _dumped.get(name, 0) + 1
    os.makedirs(DUMP, exist_ok=True)
    body = "".join(f"{k}: {_norm(json.dumps(v, sort_keys=True, default=str), s['dir'])}\n" for k, v in sorted(s.items()) if k not in _VOLATILE)
    stem = os.path.join(DUMP, re.sub(r"[^A-Za-z0-9_.-]", "_", name) + f".{n}")
    with open(stem + ".txt", "w") as f: f.write(body)
    with open(stem + ".trace", "w") as f: f.write("".join(_norm(l, s["dir"]) + "\n" for l in [*s["trace"], *(["warm unit:"] + s["trace_warm"] if s["trace_warm"] else [])]))

def _warm_gone(d):
    """the index build's unit logs how the command ended and only then removes its checkout (an EXIT trap): the checkout is gone, the command's process has ended and the unit let go of its lock (it prunes after the removal), so what a scenario reads is the end state, never a moment before it"""
    pid = (d / "warm.pid").read_text().strip() if (d / "warm.pid").exists() else ""
    return not any(x.is_dir() for x in (d / "releases").glob("suitemap-warm.*")) and file_free(d / "releases/suitemap-warm.lock") and not (pid and os.path.exists(f"/proc/{pid}"))

def warm_finish(s, secs=30):
    """a scenario with RT_WARMMODE=hang: let the command end (warm.release), wait for the unit's log to say how and for its checkout and the command to be gone, and read the build's files again: (the unit's log, the command's lines, the scratch folders left)"""
    d = s["dir"]; (d / "warm.release").write_text("")
    wl = ""
    for _ in range(int(secs * 20)):
        wl = "".join(l.read_text() for l in sorted((d / "releases").glob("suitemap-warm-*.log")))
        if re.search(r"suitemap warm \w+: (done|the command failed)", wl) and _warm_gone(d): break
        time.sleep(0.05)
    return wl, (d / "warm.log").read_text().splitlines() if (d / "warm.log").exists() else [], sorted(x.name for x in (d / "releases").glob("suitemap-warm.*") if x.is_dir())

def lock_free(s):   # nothing the release left behind holds the lock, and no report child got fd 9
    if s["lockfile"].exists():
        lk = open(s["lockfile"], "a")
        try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError: return False
        finally: lk.close()
    return all(c == "closed" for c in s["client_fd9"])

def deletes(s): return [l for l in s["gh"].splitlines() if l.startswith("api -X DELETE")]
def refchecks(s): return [l for l in s["gh"].splitlines() if l.startswith("api repos/") and "/git/ref/" in l]   # the branch lookups, not a job's annotations

GREEN_ARGS = " | --sender | release | --release | green | --pr | https://github.com/example-owner/stackshot/pull/23"
HEADSHA = "abc1234def5678abc1234def5678abc1234def56"
def plain_merges(s): return [l for l in s["gh"].splitlines() if l.startswith("pr merge")]   # the plain merge call (the ruleset off)
def enqueues(s): return s["enqueue_args"]   # the enqueuePullRequest mutations, "id=<node id> h=<the head it is pinned to>" each
def merges(s): return [*plain_merges(s), *enqueues(s)]   # any call that merges or enqueues
def _genv(): return {**ENV0, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull}
genv = _genv()
def g(*a, cwd=None): return subprocess.run(["git", *a], cwd=cwd, env=genv, capture_output=True, text=True, check=True).stdout.strip()
BASE = "ba5e0000000000000000000000000000000000ba"; MERGE = "0106c0de0106c0de0106c0de0106c0de0106c0de"; GOOD = "600d0000000000000000000000000000000000d1"
NEWER = "0107c0de0107c0de0107c0de0107c0de0107c0de"; LATER = "5ec00000000000000000000000000000000000c2"
HIST = ",".join([GOOD, BASE, HEADSHA, MERGE, LATER, NEWER])
GOOD_RUN = {"databaseId": 1, "headSha": GOOD, "conclusion": "success"}   # the run list reaches the last good commit (what (b) needs to call it readable)
def fast(name, **kw):   # an open deploy gate: the live checkout at BASE (an ancestor of the merge MERGE in HIST), GOOD the recorded last good commit in its history, no failed run since
    noreach = kw.pop("noreach", False)   # runs given: newest first; the last good commit's run is added at the end, unless the test is about the list not reaching it
    if "runs" not in kw: kw["runs"] = json.dumps([{"databaseId": 7, "headSha": MERGE}, GOOD_RUN])
    elif kw["runs"] != "not json" and not noreach: kw["runs"] = json.dumps([*json.loads(kw["runs"]), GOOD_RUN])
    return scenario(name, **{**dict(base=BASE, history=HIST, heads=BASE, lastgood=GOOD, good=GOOD), **kw})
def check_run(name, conclusion="SUCCESS", at="13:17:07", run=200, link="", app=15368, workflow=7, event="pull_request"):   # one node of the check runs of a head, as GitHub's GraphQL gives it
    t = f"2026-11-02T{at}Z"
    return {"name": name, "conclusion": conclusion, "startedAt": t, "completedAt": t, "detailsUrl": link or f"https://ci.example/{run}/{name}",
            "checkSuite": {"app": {"databaseId": app}, "workflowRun": {"databaseId": run, "event": event, "workflow": {"databaseId": workflow}}}}
SHARD_TEMPLATE = "main shard ${{ matrix.shard }}"
def matrix_rollup(*later):   # run 100 was cancelled before its matrix expanded; `later` are the check runs that came after it
    return json.dumps([check_run("main shard plan", "CANCELLED", "13:04:19", 100),
                       check_run(SHARD_TEMPLATE, "CANCELLED", "13:04:19", 100, "https://ci.example/placeholder"),
                       check_run("main shard plan", at="13:16:55"), *later])
def red(s): return [m for m in s["msgs"] if "FAILED" in m]
def ssh_all(s): return (s["dir"] / "ssh.log").read_text().splitlines() if (s["dir"] / "ssh.log").exists() else []   # every ssh the release made
def ssh_calls(s): return [re.sub(r'DEPLOY_RESULT_FILE="\$\(python3 stackshot/core/config\.py state releases 2>/dev/null\)/deploy-result\.\d+-\d+" ', "", l) for l in ssh_all(s) if "deploy.sh" in l]   # the deploys and rollbacks, without the random name of the result file
def records(s): return [l for l in ssh_all(s) if "last-good" in l]     # the copies of the last-good record
def written(s): return [m.group(1) for l in records(s) for m in [re.search(r'printf "%s\\n" ([0-9a-f]+) >', l)] if m]   # the commit each copy asked the server box to write
def not_copied(s): return [m for m in s["msgs"] if "was NOT copied" in m]
def lock_views(s): return (s["dir"] / "lock_at_view").read_text().split() if (s["dir"] / "lock_at_view").exists() else []
NEWPR = "b0b0000000000000000000000000000000000b0b"
MD = "diff --git a/docs/x.md b/docs/x.md\n--- a/docs/x.md\n+++ b/docs/x.md\n@@ -1 +1 @@\n-old\n+new"
CODE = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-x = 1\n+x = 2"
PEND = {"sha": BASE, "pr": "26"}
RUNS67 = json.dumps([{"databaseId": 6, "headSha": BASE}, {"databaseId": 7, "headSha": MERGE}])
H1 = "d00d1000000000000000000000000000000000d1"; H2 = "d00d2000000000000000000000000000000000d2"; H3 = "d00d3000000000000000000000000000000000d3"
B2 = "ba5e2000000000000000000000000000000000b2"; B3 = "ba5e3000000000000000000000000000000000b3"; B4 = "ba5e4000000000000000000000000000000000b4"
TAIL = [MERGE, LATER, NEWER]
def file_free(f):   # nobody holds a flock on this file
    if not pathlib.Path(f).exists(): return True
    lk = open(f, "a")
    try: fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB); return True
    except OSError: return False
    finally: lk.close()
def at(log, *parts):   # the parts appear in the log in this order
    i = -1
    for p in parts:
        j = log.find(p, i + 1)
        if j < 0: return False
        i = j
    return True

def polls_over(): return [f"{n} ({k})" for n, k in POLLS if k > MAX_POLLS]

def finish():   # the end of a suite: its scratch folders go, the count is printed, the exit status says whether a check failed
    if _ra and _ra[0]: _ra[0].close()   # runs started ahead and never asked for end before their folders go
    for d in dirs: shutil.rmtree(d, ignore_errors=True)
    print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
    sys.exit(1 if fails else 0)
