"""check_runs.py: which rows of a commit's check runs still count.

GitHub's `filter=latest` is per check suite, so a check run again in a new suite (an edited pull request body, a new event) leaves the old row listed beside the new one. Only the newest run of a check decides.
A check is (app, workflow, event, name), the release feeder's key: two workflows, or two events of one workflow, that share a job name stay two checks. The check run rows name their suite but no workflow, so the
commit's workflow runs are joined on the suite id."""
from __future__ import annotations

from typing import Any, Callable

PASSING = {"success", "skipped", "neutral"}


def newest(runs: list[Any], workflow_runs: Callable[[], list[Any] | None]) -> list[Any]:
    """`runs` (the rows of /commits/<sha>/check-runs) without those a newer run of the same check replaced (ids grow with creation). `workflow_runs` reads the rows of /actions/runs?head_sha=<sha>, None when they
    cannot be read; it is called only when a name has several rows and one of them did not pass. A GitHub Actions row whose workflow is not known is compared within its own suite only: no guess hides a failure."""
    rows = [r for r in runs if isinstance(r, dict)]
    names: dict[tuple, list[dict]] = {}
    for r in rows:
        names.setdefault(((r.get("app") or {}).get("id"), r.get("name")), []).append(r)
    if not any(len(same) > 1 and any(str(r.get("conclusion") or "").lower() not in PASSING for r in same) for same in names.values()):
        return rows
    flows = {w.get("check_suite_id"): (w.get("workflow_id"), w.get("event")) for w in workflow_runs() or [] if isinstance(w, dict)}
    latest: dict[tuple, dict] = {}
    for i, r in enumerate(rows):
        app = r.get("app") or {}
        suite = (r.get("check_suite") or {}).get("id")
        source = flows.get(suite) or (("suite", suite) if app.get("slug") == "github-actions" else None)
        key = (app.get("id"), source, r.get("name")) if r.get("id") else ("row", i)
        if key not in latest or r["id"] >= latest[key]["id"]:
            latest[key] = r
    return list(latest.values())
