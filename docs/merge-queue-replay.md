# The merge queue replay tool

What this page covers: how `tools/mq_replay.py` makes its cases from past pull requests and replays them on practice branches. Back to the [README](../README.md).

## Making the cases: `build-cases`

```text
tools/mq_replay.py — the cases the merge queue (`salamander mq`) is tested on by replaying past pull requests whose outcome is known.

The queue is tried on about twenty PRs the old release path (release.sh) already decided: merged ones must come out of the queue as a passing group
whose tree is the tree of the old merge; refused ones must be refused for the same reason. This file holds the first step, `build-cases`: it reads the release
logs and git history and writes tests/mq_replay/cases.json, which is checked in, so the cases outlive the logs (logs are not kept for ever).

    python3 tools/mq_replay.py build-cases [--repo DIR] [--logdir DIR] [--out FILE] [--main-ref origin/main] [--remote URL] [--repo-owner LOGIN]
                                           [--trigger SHA] [--selection FILE] [--verify fetch|local|none] [--strict]
    python3 tools/mq_replay.py build-cases --check [--repo DIR] [--cases FILE] [--main-ref origin/main] [--remote URL]
                                           [--verify local|fetch|none] [--allow-missing] [--strict]

`--repo-owner LOGIN` is the repository's own owner login (default: read from a github.com remote url); a PR whose head branch is in that namespace records no `owner`,
and the build refuses to write an owner it cannot derive: it stops with exit 2. `--cases FILE` is the
file `--check` verifies (default tests/mq_replay/cases.json).

Stdlib only. The checkout is read with `git -C DIR` and never changed: no checkout, no switch, no push, no fetch into it; only refs it already has are read (the
caller fetches origin first). Scratch (a temp folder, locked with flock while it runs, removed on every way out, a SIGTERM included) holds two bare repositories:
one empty, where each sha that main's history does not hold is fetched from the remote by itself (`git fetch <remote> <sha>`, depth 1), and one that borrows the
checkout's objects (alternates) and receives git's own writes, so `git merge-tree --write-tree` leaves nothing in the checkout.

How a past PR is reproduced (the rules, in this order):

  * Merged PR: base = M^1 for M the merge commit; head = the head the old path merged, with release.sh's own `Merge branch 'main' into ...` commits peeled off
    (M^2, then ^1 while the subject starts that way), so the queue does the merge of main itself. A selection entry may ask for `"head": "queue"`: the head the
    attempt started with (the log's `(head <sha>)`), for a PR whose old path mended a conflict by a merge of its own.
  * Refused attempt: base = main's first-parent tip before the time of the log's `FAILED at ...` line (`git rev-list -1 --first-parent --before=<time>`);
    head = the attempt's `(head <sha>)` (or, when that line is missing, the sha of `merging main into <sha>`; the `(head ...)` line wins when both are there). Only a refusal with a queue equivalent is kept: a check
    failure (`a check failed: X=fail`, expected `refused: a check failed: X=fail`, and the check states are the fixture) or a conflict with main (`refused:
    conflicts with main (<files>)`); `still pending`, `UNKNOWN`, deploy and merge errors have none and are dropped.
  * A group: the PRs were queued within minutes of each other, on one tip. The group base is main's tip named by the earliest `main's tip <sha>` line of the
    group's attempts. Main's tip at the first attempt's start is older than that: a release waits for its PR's checks first (tens of minutes), and only then
    reads main, which has moved on meanwhile. The old path judged the PRs against the tip of that first line and retested on every later tip (each later
    `main's tip` line is such a retest), so the earliest line is the tip the group was first tried against, and the later lines are not the base. Without any
    such line the base is main's first-parent tip before the earliest attempt start; the selection's `group_base` overrides both. Each PR keeps its own base
    (M^1 or the refusal's) beside it.
  * Only a case whose base contains the commit that made `queue/**` run the workflow (--trigger, 0101010) can run CI, so others are dropped.
  * Every sha must exist: one that main's history holds is read there; any other (a refused attempt's head, often not the PR's final one) is fetched by itself from
    the remote. A case with a sha that is not recoverable (the log names none, it is ambiguous or unknown, or the remote does not give it) is dropped, and the drop
    is printed and recorded under "dropped".

Per PR the file records: pr, attempt, known_outcome (merged | refused), head, queue_head, base, branch and owner (from the PR's `Merge pull request #N from owner/branch`
commit, else the log; no `owner` key means the repository's own owner, so the file names no login of the instance), checks (the states the PR showed: pass | fail | pending | cancel, exactly), and for a merged PR the merge commit, its tree and main's run
(result, run id, the covering commit, suites that failed only when measured); for a refused one the stage, the log's words, the expected queue reason, the
conflict files and the time of the refusal. `offline_merge` is what `git merge-tree` says of head into the PR's base (clean, equal to M's tree, conflicted files):
a merged PR that merges clean must have M's tree (unless its head is the queue-time one, `head_mode` "queue", which lacks what the author pushed later). A case has id, kind (merged | refused | group), prs, base and expected_tree (M's tree for a single merged case).

`--check` reads cases.json and verifies it against git without writing anything: the shape, every sha present (`--verify local`, the default, reads the checkout;
`fetch` also fetches the missing ones by sha; `--allow-missing` turns a missing sha into a warning), and for each PR that the merge-tree of head and base is what
the file says, and for a merged PR that merges clean equal to M's tree. It checks shas and trees, not how a base was derived (the group and refusal base
rules are applied by `build-cases` only). Exit 0 / 1 (a failed check or, with --strict, a drop) / 2 (usage, or the logs cannot be read).
```

## Running them: `run`, `report`, `clean`

```text
tools/mq_replay_run.py — `mq_replay.py run | report | clean`: replays the cases of tests/mq_replay/cases.json through the real merge queue (`salamander mq`) on practice
branches of the same repository, compares each verdict with what the old release path decided, and removes everything it made.

    python3 tools/mq_replay.py run [--run ID] [--profile build|full] [--cases c01,c05] [--concurrency N] [--resume ID] [--keep] [--detach]
    python3 tools/mq_replay.py report [--run ID]
    python3 tools/mq_replay.py clean (--run ID | --older-than 1d) [--dry-run]

Stdlib only. The queue side is salamander's replay support (docs/mq.md "Replay"): a host key `replay = "/abs/path/replay.json"` makes a queue instance take its rules and the facts
of each PR from that file, so a PR that is long merged can join, and mode is shadow only (nothing is merged, no status, no comment). This tool is the driver around it.

Per case (one thread, up to --concurrency at a time):
  1. push the practice base, `git push <remote> <base sha>:refs/heads/practice/<run>/<case>` (the commit is on the remote already; the PR's own changes are not in it)
  2. write replay.json and the host file in a folder of the case (XDG_STATE_HOME and XDG_CONFIG_HOME point there, so the queue's state, locks and clone are the case's own and the real
     queue's folder is never opened), `salamander mq add <PRs>` and `salamander mq wait <PR>` for each
  3. compare the verdict with the known outcome (match rules below)
  4. in a `finally`, whatever happened: cancel its own CI runs if it did not finish, drop the PRs, wait for the case's driver unit to leave, delete
     `queue/practice/<run>/<case>/*` and `practice/<run>/<case>` with `git push --delete` (git only, no REST), remove the case's folder and clone (--keep keeps them)

Profiles: build = `ci = "skip"` for the cases it runs (a group is built and not pushed, no CI: `mq wait` exits 4, and the tree is checked offline at phase `built`), all cases;
full = `ci = "real"` for the cases that need CI (a merged PR or a group: c01 to c13), the refused ones having shown their refusal in the build profile.

Match rules (the report's `match` column):
  merged PR            real CI: `mq wait` exit 3 (its entry passed); build: exit 4. Where the case records M's tree (a single merged PR) the group head's tree, read in the case's clone, equals it.
  refused PR           exit 1, state ejected, with the same words: `refused: a check failed:` with the same check names, or `refused: conflicts with main` with the same files.
  fails-alone expectation (a PR whose case `expect` field starts with `fails alone`: the old path refused it among others and CI decides) real CI: exit 1 and state failed (the chain drops it on its own,
                       and the entries behind it are rebuilt on the one ahead) while the other PRs of the case pass; build: exit 4 like the others (a failure needs CI).
A row that does not match says which side to look at: the queue, the fixture (the case's recorded facts) or the old path.

The idle gate (the box's CI pool is shared with releases): the run starts only when no `stackshot-release-*.service` user unit is active, the release queue file
(`queue` in the release folder, where release.sh keeps it) is empty and no group of the real merge queue is in flight; it asks again before each case and each poll of a wait. When a release appears it stops starting cases, cancels its own
running CI, drops its PRs, cleans up, marks the case `interrupted` and ends with exit 75; `run --resume ID` runs the cases that are not done. No lock is taken, so a release never waits for a replay.

Safety: every ref this tool pushes or deletes must match ^refs/heads/(queue/)?practice/ (checked in one place, `check_ref`, before any git call); it never pushes `main`, a PR
branch or a tag, never uses the REST API for refs, and never opens the real queue's state folder (the real queue is only asked through `salamander mq status`).

State: `${XDG_STATE_HOME:-~/.local/state}/stackshot/mq-replay/<run>/` holds run.json (the cases and their rows), report.md, run.log and run.lock (flock while a run is alive); the case
folders are under cases/ and gone when each case ends. Exit: 0 every row matches, 1 a row does not match or a case failed, 75 interrupted by a release (resume), 2 usage, 143 SIGTERM.
```
