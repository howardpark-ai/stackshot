"""check_runs.py: which rows of a commit's check runs still count.

GitHub's `filter=latest` is per check suite, so a check run again in a new suite (an edited pull request body, a new event) leaves the old row listed beside the new one. A row is replaced only by a newer run of the same check in another suite: rows within one suite all count (two matrix jobs can share a name).
A check is (app, workflow, event, name), the release feeder's key: two workflows, or two events of one workflow, that share a job name stay two checks. The check run rows name their suite but no workflow, so the
commit's workflow runs are joined on the suite id."""
from __future__ import annotations

from typing import Any, Callable

PASSING = {"success", "skipped", "neutral"}


def newest(runs: list[Any], workflow_runs: Callable[[], list[Any] | None]) -> list[Any]:
    """`runs` (the rows of /commits/<sha>/check-runs) without those a newer run of the same check, in another suite, replaced (ids grow with creation). `workflow_runs` reads the rows of /actions/runs?head_sha=<sha>, None when they
    cannot be read; it is called only when a name has rows in several suites and one of them did not pass. A GitHub Actions row whose workflow is not known is compared within its own suite only: no guess hides a failure."""
    rows = [r for r in runs if isinstance(r, dict)]
    names: dict[tuple, list[dict]] = {}
    for r in rows:
        names.setdefault(((r.get("app") or {}).get("id"), r.get("name")), []).append(r)
    def suite(r: dict) -> Any:
        return (r.get("check_suite") or {}).get("id")

    if not any(len({suite(r) for r in same}) > 1 and any(str(r.get("conclusion") or "").lower() not in PASSING for r in same) for same in names.values()):
        return rows
    flows = {w.get("check_suite_id"): (w.get("workflow_id"), w.get("event")) for w in workflow_runs() or [] if isinstance(w, dict)}
    keys = []
    for r in rows:
        app = r.get("app") or {}
        source = flows.get(suite(r)) or (("suite", suite(r)) if app.get("slug") == "github-actions" else None)
        keys.append((app.get("id"), source, r.get("name")))
    same_check: dict[tuple, list[dict]] = {}
    for k, r in zip(keys, rows):
        same_check.setdefault(k, []).append(r)
    return [r for k, r in zip(keys, rows) if not any((o.get("id") or 0) > (r.get("id") or 0) > 0 and suite(o) != suite(r) for o in same_check[k])]
