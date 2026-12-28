"""release_stage.py: the stage a release is in and when it entered it, read from the end of release.sh's events of it (<state>/releases/pr-<n>.events.jsonl, one JSON object per line: ts, stage, event, sha, detail), or, for a release
that wrote none, from the end of its log (pr-<n>.log); both as files here or as a release box told this one.

In an event, "stage" is the stage it enters, "" when what was known no longer stands, null when the stage does not change. The log stands in when there is no event, and when it has a line of the table below that is more than STALE_S
newer than the last event (an engine without events released the PR since, or the writes fail), or one that clears the stage and is newer at all. In the log, only the line that enters a stage counts, and its own UTC stamp is the stage's start: the lines a wait repeats every few minutes are not in the table, so a log cut off above the entering line gives no stage
rather than a wrong time. A line that ends what was known (a new release of the PR, a removal from the merge queue, a failure, a rollback) clears it. A stage that cannot be told is None, never a guess."""
from __future__ import annotations

import calendar
import json
import re
import time
from typing import NamedTuple

from stackshot.core import config as _cfg
from stackshot.core import release_running as _told

LOG_TAIL_BYTES = 8192      # of a release's log at most this much of its end is read for the stage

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


STALE_S = 60.0      # an event and the log line beside it are written together; a log line this much newer than every event has none


def _epoch(stamp: str) -> "float | None":
    try:
        return float(calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def _log_entries(tail: str) -> "list[tuple[float, str]]":
    out = []
    for line in str(tail or "").splitlines():
        m = _STAMPED.match(line)
        key = next((k for rx, k in _LINES if rx.match(m.group(2))), None) if m else None
        when = _epoch(m.group(1)) if key is not None else None
        if when is not None:
            out.append((when, key))
    return out


def _event_entries(events: str) -> "list[tuple[float, str | None]]":
    """(time, stage) of each line of `events` that reads; a line cut off or of another shape is passed over."""
    out = []
    for line in str(events or "").split("\n"):
        try:
            e = json.loads(line)
            ts, key = e["ts"], e["stage"]
        except (ValueError, TypeError, KeyError, RecursionError):
            continue
        when = _epoch(ts.removesuffix("Z")) if isinstance(ts, str) else None
        if when is not None and (key is None or key == "" or key in STAGES):
            out.append((when, key))
    return out


def _fold(entries: "list[tuple[float, str | None]]", now: float) -> "Stage | None":
    stage = None
    for when, key in entries:
        if key is None:
            continue
        at = stage.key if stage else ""
        if key == "deploying" and at != "deploy_wait":
            continue      # the lock is also taken just after the merge, to look at the live checkout: a deploy only follows a wait for one
        if key == "deploy_wait" and at in ("deployed", "live_check"):
            continue      # after the deploy the lock is taken again to record the commit
        if key == at:
            continue
        stage = Stage(key, float(min(when, now))) if key else None
    return stage


def stage_of_log(tail: str, now: float) -> "Stage | None":
    """The stage the release is in at the end of `tail`, None when the log does not say."""
    return _fold(_log_entries(tail), now)


def stage_of(events: str, tail: str, now: float) -> "Stage | None":
    """The stage by the release's events, else by the end of its log; None when neither says."""
    said, logged = _event_entries(events), _log_entries(tail)
    if said:
        ahead = logged[-1][0] - said[-1][0] if logged else 0.0
        if not (ahead > STALE_S or (ahead > 0 and logged[-1][1] == "")):      # a line that clears the stage is never outvoted: its event, written after it, would not be older
            return _fold(said, now)
    return _fold(logged, now)


def release_log(n: int) -> "tuple[float, str] | None":
    """The log release.sh keeps of the release of PR `n` → (when it was last written, the end of it), None when there is none or it cannot be read. What a release box told this one (release_running.py) comes first: a running release says it
    of itself, while a file of that name here may be an old copy. Else this box's <state>/releases/pr-<n>.log."""
    try:
        told = _told.running().get(int(n))
        if told:
            return told
        return _told.tail_of(_cfg.state("releases", f"pr-{int(n)}.log"), LOG_TAIL_BYTES)
    except Exception:  # noqa: BLE001  — a log that cannot be read is unknown
        return None


def release_events(n: int) -> str:
    """The end of the events release.sh keeps of the release of PR `n` (pr-<n>.events.jsonl), "" when there are none. As release_log: what a release box told this one comes first, and a told release is never given a file here."""
    try:
        told = _told.events(int(n))
        if told is not None:
            return told
        got = _told.tail_of(_cfg.state("releases", f"pr-{int(n)}.events.jsonl"), LOG_TAIL_BYTES)
        return got[1] if got else ""
    except Exception:  # noqa: BLE001  — events that cannot be read: the log is read instead
        return ""
