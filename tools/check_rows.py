#!/usr/bin/env python3
"""tools/check_rows.py: drop the check rows of a PR that a cancelled, unexpanded job matrix left behind.

    gh pr checks N --json name,bucket,link | python3 tools/check_rows.py OWNER/REPO N

A run cancelled before its job matrix expands leaves a CANCELLED check run named by the template itself (`main shard ${{ matrix.shard }}`). A later run reports `main shard 0`, `main shard 1`, so no
row ever replaces the template by name. Such a row is dropped when, and only when, a later check run of the PR's head, from the same app, workflow and event, is named as an expansion of it.
Everything else is kept, and so is every row when GitHub's answer cannot be read. release.sh calls this only when a row's name holds `${{`.
"""
import json
import re
import subprocess
import sys

EXPR = re.compile(r"\$\{\{.*?\}\}")
QUERY = ("query($o:String!,$n:String!,$p:Int!,$c:String){repository(owner:$o,name:$n){pullRequest(number:$p){commits(last:1){nodes{commit{statusCheckRollup{contexts(first:100,after:$c){"
         "pageInfo{hasNextPage endCursor} nodes{... on CheckRun{name conclusion startedAt completedAt detailsUrl checkSuite{app{databaseId} workflowRun{databaseId event workflow{databaseId}}}}}}}}}}}}}")


def head_check_runs(repo, pr):
    """Every check run of the PR's head. Not deduplicated by name, unlike `gh pr checks`."""
    owner, name = repo.split("/", 1)
    runs, cursor = [], None
    while True:
        cmd = ["gh", "api", "graphql", "-f", "query=" + QUERY, "-f", "o=" + owner, "-f", "n=" + name, "-F", "p=%s" % pr]
        if cursor:
            cmd += ["-f", "c=" + cursor]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True).stdout
        page = json.loads(out)["data"]["repository"]["pullRequest"]["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]
        runs += [r for r in page["nodes"] if r.get("checkSuite")]   # a commit status has no check suite
        if not page["pageInfo"]["hasNextPage"]:
            return runs
        cursor = page["pageInfo"]["endCursor"]


def source(run):
    """(app, workflow, event), or None for a check run no workflow made."""
    suite = run["checkSuite"]
    flow = suite.get("workflowRun")
    return (suite["app"]["databaseId"], flow["workflow"]["databaseId"], flow["event"]) if flow else None


def replaced(old, runs):
    parts = EXPR.split(old["name"])
    if old["conclusion"] != "CANCELLED" or len(parts) == 1 or not "".join(parts).strip() or not source(old):
        return False
    expansion = re.compile(".+".join(map(re.escape, parts)))
    run_id = old["checkSuite"]["workflowRun"]["databaseId"]
    cancelled_at = max(old["startedAt"] or "", old["completedAt"] or "")
    # A job the cancelled run already had by name is its own job, not an expansion: `main shard plan` also fits `main shard ${{ matrix.shard }}`. GitHub stamps the rows of one cancellation up to
    # a second apart, so a cancelled or skipped job of that run counts as one of them whatever its time says.
    siblings = {r["name"] for r in runs if source(r) and r["checkSuite"]["workflowRun"]["databaseId"] == run_id
                and (r["conclusion"] in ("CANCELLED", "SKIPPED") or (r["startedAt"] or "") <= cancelled_at)}
    return any(source(r) == source(old) and (r["startedAt"] or "") > (old["startedAt"] or "") and r["name"] not in siblings
               and not EXPR.search(r["name"]) and expansion.fullmatch(r["name"]) for r in runs)


def live_rows(rows, repo, pr):
    """`rows` (of `gh pr checks`, with name, bucket and link) without the replaced ones."""
    suspects = {c.get("link") for c in rows if c.get("bucket") == "cancel" and EXPR.search(str(c.get("name")))} - {None, ""}
    if not suspects:
        return rows
    try:
        runs = head_check_runs(repo, pr)
        gone = {r["detailsUrl"] for r in runs if r["detailsUrl"] in suspects and replaced(r, runs)}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as e:
        print("check rows: the check runs of PR #%s cannot be read (%s): every row counts" % (pr, type(e).__name__), file=sys.stderr)
        return rows
    return [c for c in rows if not (c.get("bucket") == "cancel" and c.get("link") in gone)]


if __name__ == "__main__":
    print(json.dumps(live_rows(json.load(sys.stdin), sys.argv[1], sys.argv[2])))
