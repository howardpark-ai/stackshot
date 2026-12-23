"""ghfeed.py: what GitHub's webhook deliveries (web/routes/github_hook.py) have said about workflow jobs and runs, kept in memory for the CI runners page (runners.py, hosted.py).

A job is keyed by its id and only moves forward (queued, in progress, completed), so a delivery that comes late or twice changes nothing. The feed is `healthy` while a delivery
came within the caller's quiet time; after a silence it forgets the jobs it held, because a completion may have been among what was missed, and the page reads GitHub as it did
before there was a webhook. A restart starts empty."""
from __future__ import annotations

import threading
from typing import Any

KEEP_S = 3600.0          # a completed job is forgotten after this long
MAX_KEPT = 500           # jobs, and runs, kept at most: the oldest go first
_RANK = {"in_progress": 1, "completed": 2}       # every other status (queued, waiting, pending, requested) is 0

_L = threading.Lock()
_JOBS: dict[int, dict[str, Any]] = {}            # job id → {repo, full, job, at: when it was delivered (or read)}
_RUNS: dict[int, dict[str, Any]] = {}            # run id → GitHub's run object
_LAST: dict[str, float | None] = {"at": None}    # when the last delivery came


def reset() -> None:
    with _L:
        _JOBS.clear()
        _RUNS.clear()
        _LAST["at"] = None


def healthy(now: float, quiet_s: float) -> bool:
    with _L:
        return _LAST["at"] is not None and now - _LAST["at"] < quiet_s


def heard(now: float, quiet_s: float) -> None:
    """A delivery came."""
    with _L:
        if _LAST["at"] is None or now - _LAST["at"] >= quiet_s:
            _JOBS.clear()
        _LAST["at"] = now


def _trim(d: dict[int, Any]) -> None:
    while len(d) > MAX_KEPT:
        d.pop(next(iter(d)))


def put_job(repo: str, full: str, job: dict[str, Any], now: float) -> bool:
    """Keep a job's newest state. False when the feed already holds a later one (nothing changes)."""
    jid = job.get("id")
    if not isinstance(jid, int):
        return False
    with _L:
        was = _JOBS.get(jid)
        if was and _RANK.get(was["job"].get("status"), 0) > _RANK.get(job.get("status"), 0):
            return False
        _JOBS.pop(jid, None)
        _JOBS[jid] = {"repo": repo, "full": full, "job": job, "at": now}
        for k in [k for k, e in _JOBS.items() if e["job"].get("status") == "completed" and now - e["at"] > KEEP_S]:
            del _JOBS[k]
        _trim(_JOBS)
    return True


def put_run(run: dict[str, Any]) -> None:
    rid = run.get("id")
    if not isinstance(rid, int):
        return
    with _L:
        _RUNS.pop(rid, None)
        _RUNS[rid] = run
        _trim(_RUNS)


def run(rid: Any) -> dict[str, Any] | None:
    with _L:
        return _RUNS.get(rid) if isinstance(rid, int) else None


def jobs(since: float = 0.0) -> list[dict[str, Any]]:
    """The kept entries delivered (or read) at or after `since`."""
    with _L:
        return [e for e in _JOBS.values() if e["at"] >= since]


def latest(runner: str, status: str) -> dict[str, Any] | None:
    """The entry of the job in `status` that `runner` started last, else None."""
    with _L:
        got = [e for e in _JOBS.values() if e["job"].get("runner_name") == runner and e["job"].get("status") == status]
    return max(got, key=lambda e: str(e["job"].get("started_at") or ""), default=None)


def correct(running: dict[str, dict[str, Any]], names: set[str], read_at: float) -> None:
    """A full read of GitHub began at `read_at` and looked at the runners `names`; `running` is what it found, runner → {repo, full, job}. A job the feed still calls running on one of them, delivered
    before the read and not found by it, lost its completion on the way: it is dropped. What was found is kept."""
    found = {e["job"].get("id") for e in running.values()}
    with _L:
        for k in [k for k, e in _JOBS.items() if e["at"] < read_at and e["job"].get("status") == "in_progress" and e["job"].get("runner_name") in names and k not in found]:
            del _JOBS[k]
    for e in running.values():
        put_job(e["repo"], e["full"], e["job"], read_at)
