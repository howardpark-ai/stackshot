"""release_stage.py: the stage a release is in and when it entered it, read from the end of release.sh's log of it (<state>/releases/pr-<n>.log, or what a release box told this one).

Only the line that enters a stage counts, and its own UTC stamp is the stage's start: the lines a wait repeats every few minutes are not in the table, so a log cut off above the entering line gives no stage
rather than a wrong time. A line that ends what was known (a new release of the PR, a removal from the merge queue, a failure, a rollback) clears it. A stage that cannot be told is None, never a guess."""
from __future__ import annotations

import calendar
import re
import time
from typing import NamedTuple

# in the order a release passes through them; of several releases one item waits for, the earliest here is shown
STAGES = ("pr_tests", "queue", "merged", "main_tests", "deploy_wait", "deploying", "deployed", "live_check")


class Stage(NamedTuple):
    key: str      # one of STAGES, "" when the stage is not known
    since: float  # epoch seconds: when it entered the stage; for "" when the release started (0 when that is not known)


_CARRY_ON = r": carrying on from the merge \(the deploy gate, the deploy, main's run, the report\)$"
# release.sh's words, matched from the start of a line after its stamp (a PR title sits mid-line and matches nothing), first match wins; "" clears the stage
_LINES = tuple((re.compile(rx), key) for rx, key in (
    (r"release of PRs? #.* starts in ", ""),
    (r"removed from the merge queue: |left the merge queue, |[\w ]+: the PR conflicts with main", ""),
    (r"FAILED at |main's run failed on |the run on main for .* failed |rolled back |the deploy failed", ""),
    (r"PR #\d+: .* is merged already, as [0-9a-f]+" + _CARRY_ON, "main_tests"),
    (r"PR #\d+: .* shows merged now, as [0-9a-f]+, after it was read as removed from the merge queue" + _CARRY_ON, "main_tests"),
    (r"PR #\d+: .* \(head [0-9a-f]{7}\)$|mergeable: after the regeneration ", "pr_tests"),
    (r"enqueued: the merge queue accepted |merge queue: PRs .* handed over |the enqueue call errored \(.* but the PR is .*in the merge queue.*; carrying on$", "queue"),
    (r"merged by the merge queue: #", "merged"),      # a group: its own log carries on, a member PR's says no more until "done:"
    (r"merged by the merge queue as |merged as [0-9a-f]+ by the plain merge call|not deployed at the merge: ", "main_tests"),
    (r"main's tests pass at |no workflow run on |another release holds the deploy lock|releases are .*Waiting before the deploy", "deploy_wait"),
    (r"deploy lock taken", "deploying"),
    (r"already live: |done: [0-9a-f]+, |live_check: (?:PASS|HARD|SOFT) |WARNING: live_check: ", "deployed"),
    (r"live_check: \S+ expects ", "live_check"),
))
_STAMPED = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)Z (.*)$")


def stage_of_log(tail: str, now: float) -> "Stage | None":
    """The stage the release is in at the end of `tail`, None when the log does not say."""
    stage = None
    for line in str(tail or "").splitlines():
        m = _STAMPED.match(line)
        key = next((k for rx, k in _LINES if rx.match(m.group(2))), None) if m else None
        if key is None:
            continue
        at = stage.key if stage else ""
        if key == "deploying" and at != "deploy_wait":
            continue      # the lock is also taken just after the merge, to look at the live checkout: a deploy only follows a wait for one
        if key == "deploy_wait" and at in ("deployed", "live_check"):
            continue      # after the deploy the lock is taken again to record the commit
        if key == at:
            continue
        try:
            when = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        stage = Stage(key, float(min(when, now))) if key else None
    return stage
