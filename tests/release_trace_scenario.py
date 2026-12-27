"""The pin of release.sh's release path: what one release does, in order, held against a record in tests/release_trace/<name>.txt.

It is there for changes that move release.sh's code about and must not change what it does (a split into parts). The other release suites check chosen facts of each path; this one
checks the whole sequence, so a step that is added, lost or moved shows. It runs release.sh through the same harness (tests/_release_harness.py): every outside call is a stub.

A record holds the exit status, release.sh's decision trace (RELEASE_TRACE: the outside calls and the release log's lines, numbers and commit ids made one word) without its
`fn <name>` lines, so that moving or renaming a function changes nothing here, and then the commits deployed, the messages sent, and any pending-verify record the release left behind.

Not pinned: deploy_request, a rollback over ssh, the board check beyond one board already down before the deploy, pending-verify recovery, orphan-run replacement, the snapshot mend,
notices, the suitemap warm and the after-deploy command.

A change that is MEANT to alter what a release does rewrites the records, and the diff of the records is part of the review. The run that writes them exits 1, so a
RELEASE_TRACE_WRITE left in the environment cannot pass:

    RELEASE_TRACE_WRITE=1 tests/run-suite release_trace     writes them
    tests/run-suite release_trace                           -> exit 0 / 1"""
import difflib, json, os, pathlib
from _release_harness import BASE, GOOD, MERGE, NEWER, NOTLIVE, SCR, _norm, check, fast, finish, scenario

GOLD = pathlib.Path(SCR) / "release_trace"
WRITE = bool(os.environ.get("RELEASE_TRACE_WRITE"))

def record(s):
    body = [f"exit {s['rc']}", "## steps", *[l for l in s["trace"] if not l.startswith("fn ")], "## deployed", *s["deploys"], "## messages", *s["msgs"],
            *(["## pending-verify records left", *s["pending_files"]] if s["pending_files"] else [])]
    return "".join(_norm(l, s["dir"]) + "\n" for l in body)

BOARD_DOWN = {"box/tools/board_health.py": 'import sys\nprint("FAIL stackshot-board-two.service: /healthz did not answer"); sys.exit(1)\n'}   # the board check's tool: one board, not answering at any look

# a group release through the salamander merge queue (mode on) is the one path that deploys at the merge, so the one where a red run on main finds a pending-verify record to clear
M1, M2 = "a1a1a1a" + "0" * 33, "b2b2b2b" + "0" * 33
GLOG = f"{M2} Merge pull request #25 from agent/two;{M1} Merge pull request #23 from agent/one"
GROUP = dict(merge="ok", raw=["--run-group", "23", "25"], pr="23", mqhost='mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n', mq="off", units="", history=",".join([GOOD, BASE, M1, M2]), live=M2,
             live_after=M2, tip=M2, fullshas=f"{M1},{M2}", files={"releases/queue": "23\n25\n", "releases/queue.started": "23\n"}, runs=json.dumps([{"databaseId": 7, "headSha": M2}]),
             mq_prs=f"23=merged@{M1[:7]},25=merged@{M2[:7]}", heads=f"{BASE},{M2}", main="fail", removed=GLOG, covered=GLOG)

# (record name, how it is run): one per path through a release
PATHS = [
    ("waits-for-checks-and-queue", lambda n: scenario(n, merge="ok", checks="pending,pass", gq="queued,queued,merged")),
    ("merged-with-last-good", lambda n: fast(n, merge="ok")),
    ("merged-without-queue", lambda n: scenario(n, merge="ok", gq="merged", mq="off")),
    ("checks-fail", lambda n: scenario(n, merge="ok", checks="fail")),
    ("removed-from-queue", lambda n: scenario(n, merge="ok", gq="queued,open,open", gq_reason="failed_checks")),
    ("deploy-fails", lambda n: fast(n, merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE)),
    ("main-fails-not-deployed", lambda n: scenario(n, merge="ok", main="fail", live=NOTLIVE)),
    ("deployed-then-main-fails", lambda n: fast(n, merge="ok", main="fail", heads=f"{BASE},{BASE},{MERGE}")),
    ("already-live", lambda n: fast(n, merge="ok", heads=NEWER)),
    ("already-live-main-fails-rollback", lambda n: fast(n, merge="ok", main="fail", heads=NEWER)),
    ("deploy-over-ssh", lambda n: fast(n, merge="ok", deploy_ssh="deploy-host", localdiff="stackshot/fleet/puller.py,docs/x.md")),
    ("merged-with-a-board-down-before", lambda n: fast(n, merge="ok", files=BOARD_DOWN)),
    ("group-deploys-then-main-fails-rollback", lambda n: fast(n, **GROUP)),
    ("queue-two", lambda n: scenario(n, raw=["queue", "25", "35"], units="")),
]

for name, run in PATHS:
    got = record(run(name))
    gold = GOLD / f"{name}.txt"
    if WRITE:
        GOLD.mkdir(exist_ok=True); gold.write_text(got)
    want = gold.read_text() if gold.is_file() else ""
    diff = "".join(difflib.unified_diff(want.splitlines(True), got.splitlines(True), "recorded", "now", n=2))
    check(f"{name}: the release does what tests/release_trace/{name}.txt records, in that order", got == want, "\n" + diff)
check("every record in tests/release_trace/ belongs to a path above", sorted(p.stem for p in GOLD.glob("*.txt")) == sorted(n for n, _ in PATHS), sorted(p.name for p in GOLD.glob("*.txt")))
check("RELEASE_TRACE_WRITE is unset: a run that writes the records never passes (read their diff, then run again without it)", not WRITE)
finish()
