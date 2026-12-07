#!/usr/bin/env python3
"""tools/sweep_queue_runs.py: cancel the runs of merge-queue entries the queue has replaced.

    python3 tools/sweep_queue_runs.py [--repo OWNER/REPO] [--dry-run]

GitHub's merge queue tests an entry on a branch `gh-readonly-queue/main/pr-<n>-<sha>` and starts the workflows on event `merge_group`. When the queue
rebuilds an entry (a PR ahead of it left), the old branch is deleted but its run keeps going, and on the free plan those dead runs hold the 20-job cap
while live entries wait. A run is dead when its event is merge_group, it is not finished, its head branch starts with `gh-readonly-queue/` and that
branch is no longer a ref under heads/gh-readonly-queue/. This tool cancels exactly those, one line each (`cancel <run id> <branch>`), then a summary.

--repo defaults to the origin remote of this checkout. --dry-run prints what would be cancelled and cancels nothing.
release.sh calls it while a release waits on the merge queue (once at the enqueue, then at most every 3 minutes); it is also safe to run by hand.

Safety. The runs are listed FIRST and the refs AFTER: an entry created in between has its branch in the ref list, so its run is never taken for a dead one
(the other order would call a brand-new entry dead). A ref list that cannot be read, or is not a list, cancels nothing and exits 1: an API
hiccup must never read as "no live entries". Only event merge_group, only unfinished runs, only a head branch under gh-readonly-queue/.

Two guards against a wrong read. A run younger than 10 minutes by its createdAt (a missing or unreadable createdAt counts as young) is never cancelled. An empty live ref
list, with unfinished queue runs about, cancels nothing and says so in one line: a transient empty read must not take live entries, and a queue that really emptied loses at
most one sweep because those runs end by themselves. The cancel is GitHub's force-cancel, which also ends a run whose plain cancel leaves it queued. The run list holds the
newest 100 runs, finished ones included, so an older dead run can be missed.

Exit codes: 0 swept (including nothing to cancel), 1 GitHub could not be read or a cancel failed, 2 usage. Stdlib only, `gh` through subprocess.
"""
import argparse
import datetime
import json
import re
import subprocess
import sys

PREFIX = "gh-readonly-queue/"
GRACE = datetime.timedelta(minutes=10)   # a run younger than this is never cancelled
RUN_LIMIT = 100                          # the run list is capped here, finished runs included (docs/development.md says so)
UNFINISHED = ("queued", "in_progress", "waiting", "pending", "requested")


class Fail(Exception):
    pass


def gh(*args: str):
    try:
        r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise Fail("the gh command is not installed")
    except subprocess.SubprocessError as e:
        raise Fail(f"gh did not finish: {e}")
    if r.returncode != 0:
        raise Fail(f"gh {args[0]} failed: {' '.join((r.stderr or r.stdout).split())[:200]}")
    return r.stdout


def origin_slug() -> str | None:
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else None


def list_runs(repo: str) -> list:
    out = gh("run", "list", "--repo", repo, "--event", "merge_group", "--limit", str(RUN_LIMIT), "--json", "databaseId,headBranch,status,event,createdAt")
    try:
        runs = json.loads(out)
    except ValueError:
        raise Fail("the run list is not JSON")
    if not isinstance(runs, list):
        raise Fail("the run list is not a list")
    return runs


def live_branches(repo: str) -> set:
    out = gh("api", f"repos/{repo}/git/matching-refs/heads/gh-readonly-queue", "--paginate", "--slurp")
    try:
        pages = json.loads(out)
    except ValueError:
        raise Fail("the ref list is not JSON")
    # one list per page; anything else (an error object, a bare string) is not an answer, and an empty list is only believed when gh succeeded
    if not isinstance(pages, list) or not all(isinstance(p, list) for p in pages):
        raise Fail("the ref list is not a list")
    refs = []
    for p in pages:
        for item in p:
            if not isinstance(item, dict) or not isinstance(item.get("ref"), str):
                raise Fail("the ref list holds an entry with no ref")
            refs.append(item["ref"])
    live = set()
    for ref in refs:
        if not ref.startswith("refs/heads/" + PREFIX):
            raise Fail(f"the ref list holds something that is not a queue branch: {ref[:80]}")
        live.add(ref[len("refs/heads/"):])
    return live


def young(created, now: datetime.datetime) -> bool:
    """True when the run was created less than GRACE ago; a createdAt that is missing, not a string, not a date or has no zone counts as young."""
    if not isinstance(created, str):
        return True
    try:
        at = datetime.datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return True
    if at.tzinfo is None:
        return True
    return now - at < GRACE


def queue_runs(runs: list) -> list:
    """The unfinished merge_group runs of a gh-readonly-queue/ branch, as (id, branch, createdAt)."""
    found = []
    for r in runs:
        if not isinstance(r, dict):
            continue
        branch, rid = r.get("headBranch"), r.get("databaseId")
        if r.get("event") != "merge_group" or r.get("status") not in UNFINISHED:
            continue
        if not isinstance(branch, str) or not branch.startswith(PREFIX) or not isinstance(rid, int):
            continue
        found.append((rid, branch, r.get("createdAt")))
    return found


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sweep_queue_runs.py", description="Cancel the runs of merge-queue entries the queue has replaced.")
    ap.add_argument("--repo", help="OWNER/REPO (default: the origin remote of this checkout)")
    ap.add_argument("--dry-run", action="store_true", help="print what would be cancelled and cancel nothing")
    args = ap.parse_args(argv)
    repo = args.repo or origin_slug()
    if not repo:
        print("sweep_queue_runs: no repository: pass --repo OWNER/REPO (the origin remote names none)", file=sys.stderr)
        return 2
    try:
        runs = list_runs(repo)       # first: see the module comment
        live = live_branches(repo)   # after: a branch made since the run list is in it
    except Fail as e:
        print(f"sweep_queue_runs: {e}; nothing cancelled", file=sys.stderr)
        return 1
    queued = queue_runs(runs)
    if queued and not live:
        print(f"sweep_queue_runs: no live queue branch but {len(queued)} unfinished queue runs; an empty read is not believed, nothing cancelled")
        return 0
    now = datetime.datetime.now(datetime.timezone.utc)
    dead = [(rid, branch) for rid, branch, created in queued if branch not in live and not young(created, now)]
    failed = 0
    for rid, branch in dead:
        if args.dry_run:
            print(f"would cancel {rid} {branch}")
            continue
        try:
            gh("api", "-X", "POST", f"repos/{repo}/actions/runs/{rid}/force-cancel")
            print(f"cancel {rid} {branch}")
        except Fail as e:
            failed += 1
            print(f"cancel {rid} {branch} failed: {e}", file=sys.stderr)
    verb = "would cancel" if args.dry_run else "cancelled"
    print(f"sweep_queue_runs: {len(runs)} merge_group runs read, {len(live)} live queue branches, {verb} {len(dead) - failed}" + (f", {failed} failed" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
