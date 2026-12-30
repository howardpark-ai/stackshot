# CI: the `tests` workflow

What `.github/workflows/tests.yml` runs for each event and why: the gate, the suite selection, the merge queue, the shards, the fast lane and where the jobs run.

The scenario suites, on every pull request and on main. They run on fixture data in a temp dir: no store, no
network beyond what uv needs to fetch fastmcp. A PR is merged by the builder (example-engineer) only when this is green, and, unless it is a small change, after a fresh reviewer subagent has read it.

## The gate

The merge queue's run is plain (no tracing) and runs the suites the entry's change reaches plus one slice of the rest; the scheduled refresh runs every suite; main's push only checks that it happened. Per event:
* a ready pull request, on any of its events (`opened`, `reopened`, `ready_for_review`, `synchronize`), runs only the suites its own change reaches by the newest map (tests/suitemap.py select --base HEAD^1; the reasons are in the job summary), and all of them when the map is missing, the selection fails or the pull request changes the harness itself.
    HEAD is refs/pull/N/merge, whose first parent is the tip of the base branch: the files counted are the pull request's alone, each diffed from the map's commit (not what main merged since the map). So a pull request's run can miss
    a suite whose reads changed on main after the map was made; the merge queue's run picks suites by the entry's own change plus one slice of the rest, so it catches that within four days at most, and the scheduled refresh runs every suite. The two jobs that select check out two commits deep (`fetch-depth: 2`) for that parent.
    The selection is made once, by the `shards` job. A small one (fewer than SHARD_MIN = 40 suites, tests/suitemap.py) runs in the `suites` job as it always did; a large one (a harness change, a missing map and a wide change all give about 200 suites, 22 minutes serially)
    runs in the shards a merge-queue entry uses (as many of the six as it needs, ceil(selected / SHARD_BUDGET), see SHARD_BUDGET in tests/suitemap.py), PLAINLY (`suitemap.py run`), and the `suites` job only judges it (step "run the selection, sharded");
* a GitHub merge-queue entry (`merge_group`) runs the suites its diff reaches plus the day's rolling slice of the others (What an entry runs, below), plainly, on the entry's head: `shards` (the selection and the plan), up to six `measure` jobs (each runs its list with suitemap's `run --report`, nothing is traced, no map is made),
    then `suites` downloads the reports, has `suitemap.py complete --only <the planned suites>` check that every planned suite ran exactly once and none failed, and says so in its step "run every suite, measured" (the name is kept; on a harness change, a missing map or a failed selection the plan is every suite, as before). The map is not made here: the scheduled
    workflow suitemap-refresh.yml measures every suite twice a day and keeps the map pull requests pick by (see below). A traced run costs about twice a plain one (a queue stage of 18 minutes against 9 to 11);
* a push to main starts with the job `proof`. It finds the merge-queue run of that same commit (a completed, successful `tests` run of event merge_group with this head_sha) and reads from the jobs of that run that the step
    "run every suite, measured" of its `suites` job concluded success: that step is the completeness check above, so every suite the entry planned ran and none failed (the others ran in the scheduled refresh). Accepted ("proven"): the shards and the six measure jobs are skipped and the `suites` job
    runs no suite, saying so in its step "run every suite, measured". Not proven (no merge-queue run, a step that is not green, any error in `proof`): main runs the same plain sharded flow an entry runs;
* a push to a release-queue branch (`queue/**`) and a manual run are as before (see below).
* a plain `suitemap.py run` (the `suites` job's small selection, every shard, a manual run) runs a suite that fails ONCE MORE, so a suite that misses once does not fail the check: a pass on the rerun stays green and is reported (a warning, the
    job summary's "Flaky suites", `flaky: true` in the shard's report); a second failure fails as before, and a timeout is not run again. A suite listed in tests/quarantine.toml (owner, expiry, reason) is run the same way but its failure does not
    fail the run while the entry holds; an expired entry counts as no quarantine. The workflow's steps are unchanged: `complete` reads the same reports (a flaky suite is ok; a quarantined failure is named, not counted), and quarantine-expiry.yml
    is the nightly check for expired entries. The workflow needs no change for it: the retry is inside `suitemap.py run`.
  `run` hands its names to pytest, one item per suite (tests/_pytest_suites.py); each suite is still a script in its own process (tests/run-suite).
  A bare `uv run --locked --only-group tests pytest -k <name>` runs suites the same way (tests/conftest.py).
The map and the audit of the selection ("audit the selection") are made by suitemap-refresh.yml, not by this workflow: a run of `tests.yml` makes no map, saves no cache and publishes no artifact.

## A draft runs a short check

A draft pull request runs no suite, no shard, no browser check and no second-user job. `tests.yml` runs the lint-class steps of its last job (the lock files, the lint and type
ratchets), `tool-text` and `single-writer`; `clean-text.yml` runs as always. That job is named `draft check (suites not run)` on a draft, so the required check `suites` is not
reported for the commit and nothing can merge on it. Marking the pull request ready (`ready_for_review`) runs the full set. A draft's code, a `vm/` branch's included,
is therefore tested in full only once it is marked ready.

## A ready pull request selects its suites, even on its first run

A pull request that is not a draft is no longer run whole when it is opened, reopened or marked ready (`opened`, `reopened`, `ready_for_review`): the `shards` job selects with `tests/suitemap.py select --base HEAD^1`, as it does for a push to a ready pull request, and a failed selection is every suite (step "the suites the change reaches").

Why: every ready pull request ran every suite on its first run and again in the merge queue, so each merged pull request cost about 217 job-minutes (goal: 127), 96% of them in the six shards. A queue entry (`merge_group`, above) runs the suites its change reaches plus one slice of the rest, so every suite runs at least once in four days, and the scheduled refresh runs every suite; a push to main, a pull request and the fast lane are unchanged. The queue's run keeps the plan in shards, the reports, the check that every planned suite ran once and none failed, and the step "run every suite, measured" in the `suites` job, which is the required check and is never skipped.

The reports, the check and that step are therefore the entry's and main's alone: no pull request runs them (they were gated by the draft flag and the event's action, which no `if` reads now but the notice below). The checkout of a pull request is refs/pull/N/merge, GitHub's merge of the head into the tip of the base branch made when the event fired; the step "the merge is on the tip of main" fetches main on a ready pull request's first run and warns when it has moved since, because the suites picked are for the older merge.

What this gives up: a pull request that passes its first run can fail in the merge queue (a suite its selection missed, or one that main changed since the map). That is what the queue is for; count those pull requests when the change is measured (merged pull requests whose first run passed and whose queue run failed). The way back is one line: step "the suites the change reaches" sets `sel=all` for the events of a ready pull request again (the shards then run every suite, which the step "run the selection, sharded" judges).

## What an entry runs

Every entry used to run every suite: 98% of a queue run's 66.8 job-minutes were suite time in the six shards, and a read of 12 entries found 54% of the queue's suite seconds went to suites `suitemap.py select` would not pick for the entry's diff. The entry now runs
  the suites `select` picks (`--base` the queue's base, `github.event.merge_group.base_sha`, `--to` the entry's head; the base is the commit the entry sits on, main's tip or the entry ahead of it when one is still queued, so the diff is that entry's own change, which is safe because an entry ahead ran its own picks) PLUS the day's rolling slice (`--slice <days since 1970-01-01, UTC>`): a suite is in the slice when (its name's hash + the day number) mod 4 is 0
  (tests/suitemap.py, SLICE_EVERY, slice_names), so each suite is in it one day of every four on that rule alone, besides every time it is picked. `all` (a harness file such as .github/, tests/suitemap.py, tests/run-suite, pyproject.toml or uv.lock; no map; a selection or a base that fails; an empty selection) is every suite, as before.
  The plan balances the picked set alone (`plan --only`, ceil(n / SHARD_BUDGET) shards, at most six) and the check is `complete --only` the same list, so a suite the plan named and no shard ran still fails the entry. A fast-lane entry is as before.

What this gives up: a suite that neither the diff nor the slice reaches does not run before the merge, so a change that breaks it merges and is found by the scheduled run of suitemap-refresh.yml, which runs every suite on main (twice a day, when main has moved) and fails, opening the issue "the suite map refresh failed", when one fails. Some entries have failed in the queue alone
  and passed on a re-queue; the slice and the day's picks make a repeat likely to be caught, not certain. The way back is one line: step "the suites the change reaches" gives `sel=all` for `merge_group` again (and the plan and the check then see every suite).

## Deviations

Where this departs from the usual way, each with its reason (CONTRIBUTING.md, "Suite selection", has the same list):
- **D1** A pull request (a draft, a ready one on any event, a push to it) selects its suites by a measured map instead of running them all (usual: the same full CI on the pull request and in the queue). A full run is eight jobs and about 10 minutes, and a pull request is pushed many times and opened ready once;
  the queue's run tests the suites the entry's diff reaches and the day's slice, on the exact tree that lands, and every suite runs in the scheduled refresh (What an entry runs).
- **D2** A push to main does not run the suites again when the merge queue proved the same commit (usual: CI also runs on every push to main). It would test an identical tree twice. Any commit the queue did not test (a plain merge
  with the ruleset off, an admin merge, a `queue/**` landing, an expired run) still gets the whole run.
- **D3** The suite map is made by a scheduled workflow, off the gate, and travels as an artifact and a cache entry (usual: the same CI run that gates a change also measures it). Tracing every suite is what made the queue stage 18 minutes instead of 10,
  and a pick only needs a map that is hours old: `select` diffs each file a pull request changes from the map's commit, and a suite it misses because main changed what it reads since then is run by the queue (D1).
- **D4** release.sh will deploy from a merge-queue run it reads, instead of waiting for a push run (usual: a deploy workflow triggered by the push). Deploy is a script on the server box, not a workflow.
- **D5** The step "run every suite, measured" keeps its name though nothing is measured in `tests.yml` any more (on an entry and on an unproven main it is the completeness check; on a proven main it says which merge-queue run proved the commit). release.sh and the suites read the name.

## The fast lane

The contributor side is in CONTRIBUTING.md, "The fast lane". A change of small copy, colors or docs is ready in minutes, not after the six measure shards. The `changes` job runs tools/fastlane.py, which says fast=true only when EVERY changed file is the copy
  catalog, the theme stylesheet or a docs page whose every reader fast-check can run, added plus deleted lines are at most 40, and nothing is renamed, deleted, binary, a symlink or a mode change. It fails closed: any error is fast=false and the full path below, unchanged. The diff is a pull request's head against its
  merge base; a merge-queue entry's (or a `queue/**` push's) against the current tip of main, so every entry ahead counts; a push to main and a manual run are never fast. With fast=true `shards` is skipped (so are the six `measure` jobs, which need it), the job `fast-check` runs the narrow checks
  that cover those files (the catalog's key suites, the stylesheet's brace balance and colour suites, the docs suites), and `suites`, still the required check and still always reported, judges the lane in its step "the fast lane was kept" (fast-check must have passed and no shard may have run; with
  fast not exactly `true`, fast-check must have been skipped and every other step is judged as before). On a fast entry the step "run every suite, measured" says so and passes, so the `proof` job of main's push finds the entry's run and main runs no suite again.

## The lint check

The `suites` job's step "no new lint finding" runs `tools/lint_ratchet.py`: a file may not have more findings of a ruff rule than it has on a base commit. The rules and the scripts with no `.py` suffix that are linted are `[tool.ruff]` in pyproject.toml. The base depends on the run:

| run | base |
|---|---|
| pull request | `HEAD^1`, the base tip of the merge commit |
| merge-queue entry | `github.event.merge_group.base_sha` |
| push to main | `github.event.before`, main's tip before the push, so every commit of the push counts |
| push to `queue/**`, manual run on a branch | the merge base with origin's main |
| manual run on main | main itself: the run can find nothing new |

A pull request whose selection runs in the shards runs the same lint check once more in the `shards` job, after the plan (step "no new lint finding, before the shards start"): on a new finding that job fails, the shards are skipped and `suites` fails at its lint step. Such a run reports no suite failure; the run of the push that fixes the finding does.

The next step, "no new type error", runs `tools/type_ratchet.py` against the same base commit: a file of `stackshot/model/` may not have more pyright errors of a rule than it has there. The settings are `[tool.pyright]` in pyproject.toml, the version is the one uv.lock pins, and pyright uses the runner's `node`. It counts an error that a change elsewhere causes in `stackshot/model/`. `tools/prepush` runs it only for a change of `stackshot/model/` or of what sets the check up.

## Dependencies and the one test environment

Dependencies are pinned: the package has one pyproject.toml and one uv.lock, and the suites run with --locked against it (the `tests` dependency group); the first step fails when uv.lock is stale.
No script carries a PEP 723 header or a lock of its own any more (the root forwarders that had them are gone); the second step stays as the guard: a tracked script that grows a header must carry a <script>.lock,
and it fails when that lock no longer matches. The units run the package: `uv run --locked --extra ... stackshot <program>`.
The suites run in ONE environment: tests/run-suite is `uv run --locked --only-group tests python <suite>` with
UV_PROJECT_ENVIRONMENT at ~/.cache/stackshot/test-venv, so a checkout path no longer builds a new
set of environments in uv's cache, and a stale uv.lock fails the suite instead of resolving afresh.
The suites are every tests/*_scenario.py: a new suite is a new file, not an edit of the workflow.

## The full run in shards

The full run was one long job on one runner (and every release waited for it) while the
other runners sat idle. In a full run the `shards` job makes the plan once (tests/suitemap.py plan --of 6: every suite in exactly one of six lists, balanced by
the median of each suite's time over the last 10 merge-queue runs (`--runs 10`, read through the API), else the newest map's measured times, or by a hash of the name without a map) and hands the six lists on as outputs; the `measure` job is a matrix of 6 jobs, each
running the list it is given plainly (so a cache miss in one of them cannot change what it runs) and, on an entry and on main, handing its report on as an
artifact. The `suites` job then has `tests/suitemap.py complete` check the reports: each suite of this commit in exactly one report, none failed. Its step "run every suite, measured" passes only when the plan and every shard passed and that check passed.
release.sh (main_green) reads that step's name, in the `suites` job. A queue branch's push and a manual run do not use the shards (both jobs are
skipped) and run in the `suites` job as before; a pull request uses them only for a large selection (below). `shards` and `measure` need `proof` and carry `!cancelled()`: `proof` is skipped on every event but a push to main, and a skipped need would skip them too.

## A large pull request selection in shards

On a pull request the `shards` job first makes the selection (step "the suites the change reaches": `suitemap.py select`, the failure of which is every suite, as ever) and hands it on as its output `selected`, then plans only those
suites (`suitemap.py plan --of 6 --runs 10 --only <them>`, balanced by the same medians of the last 10 queue runs), which also prints `large=true` when they number SHARD_MIN or more. When `large` is true the `measure` matrix runs, each shard running its list (step "run this shard's suites": `suitemap.py run`, a suite gets SUITE_T),
and the `suites` job skips its own selection and judges the run in the step "run the selection, sharded" (the plan and every shard must each be `success`: a skipped shard counts as passing for GitHub, not for this step).
When `large` is not true the `suites` job runs the selection the plan job handed on (when the plan job failed it selects for itself: the run is then serial, as before the shards). The cost of the sharded way: one more job before the suites (about a minute) and up to six runners
instead of one for the minutes of the run; the serial way stays under SHARD_MIN suites, where it is within a minute or two of the sharded one. A merge-queue entry and main's push use the same shards, whole, and so are a queue branch's push and a manual run unchanged.

## The release queue's branches

A push to a branch named `queue/**` (the queue's stacked group branches: main plus the waiting PRs merged on top) is a `push` event too, but it gets the run a
pull request gets, not the full one: the `proof`, `shards` and `measure` jobs are skipped and the `suites` job runs the selection step ("run the suites the change reaches": `suitemap.py select --map .suitemap/map.json --to HEAD`, with no
`--base` (and no origin/main in its checkout to take one from), so it compares the newest map's commit with the group's head and sees the group's PRs and whatever main did since the map; any failure of the selection runs every suite, as for a PR). Observed, not measured here: a queue branch's full sharded run takes several times as long as a PR's selected run.
The job keeps its name `suites`: it is the check mq reads on the group's head (.github/mergequeue.toml: `required`; `suites = "select"` is the setting that says the workflow does this, and
tests/suitemap_scenario.py fails when the two disagree). Its result is read by the commit (`salamander ci-runs howardpark-ai/stackshot --sha <sha>`; the poller file lists the run with its head_branch and event `push`).
A queue run gives no map, and nothing in it is a proof for main: the proof reads a merge-queue run only. The poller keeps the newest 30 runs of the repository, so a queue branch's run (three or four workflow runs a push) pushes main's older ones out of that window sooner.

## GitHub's merge queue

The event is `merge_group`. The repository has a `merge_queue` ruleset on main (`main merge queue`, ACTIVE; `disabled` is the way back, and then a push to main runs the whole flow, as any unproven one does).
GitHub's queue tests an entry on a branch it makes, `gh-readonly-queue/main/pr-<n>-<sha>`, and starts the workflows that trigger on `merge_group` (types: checks_requested) for it; the required check on main is the job
`suites` (app GitHub Actions). A job that is skipped reports as passing, so `suites` must never be skipped on this event: its `if` is `!cancelled()`, and tests/suitemap_scenario.py evaluates it (and the verdict step's) for a merge_group event.
The entry's run is the sharded flow described under The gate and What an entry runs. The branch is NOT in the workflow's `push` list: the merge_group event is the trigger, and a push trigger as well would run every entry twice.
Differences of the event, all handled in `tests.yml`: it has no pull_request context (so the tool-text job, which reads the PR, skips, as it does on a queue/** push),
`github.sha` is the entry's head (`github.event.merge_group.head_sha`; actions/checkout takes the ref and the SHA from the event's context and fetches by SHA), `github.event.before` is empty, and `github.ref` is the entry's own branch, so the concurrency group is its own and
a newer entry never cancels an older one. The plan reads the newest saved map (the refresh's, from main's cache) for the times it balances by. The ruleset's check_response_timeout_minutes is how long an entry may take: a full run must fit in it. tests/suitemap_scenario.py evaluates the `if:` of every job and every step for each event
and fails when a run differs from what is written here.

## Where the jobs run

A job of `tests.yml` runs on GitHub's hosted runners (`ubuntu-latest`) unless a repository variable says otherwise. Each variable holds a JSON list of runner labels and is set by a timer (once a minute) only while enough of the runners it names are free (online, not busy); unset or empty, the job runs hosted.
- A pull request: the `measure` shards run on HEAVY_RUNNER, and the light jobs (`shards`, `tool-text`, `single-writer`) on LIGHT_RUNNER.
- A merge-queue entry (`merge_group`): `changes`, `fast-check`, `shards`, `measure` and `suites` (every job on the required check's path) run on QUEUE_RUNNER, which names our self-hosted queue runners only while at least 8 of them are free (online, not busy), else it is hosted. While it names them, an entry's jobs do not wait for a GitHub-hosted runner; if the queue runners fill up after the run read the variable, its jobs wait for a free one. (`tool-text` and `single-writer` run on pull requests only; their expression reads QUEUE_RUNNER too, so the three light jobs and the shards read one shape.)
- A push to main: `changes`, `proof` and `suites` run on QUEUE_RUNNER, as an entry's do and under the same rule, so that while it names our runners main's run, which a deploy waits for, does not queue for a GitHub-hosted runner behind pull requests (`fast-check` never runs here: a push to main is never fast). When main is not proven, `shards` runs on LIGHT_RUNNER and the `measure` shards on HEAVY_RUNNER.
- A pull request from a fork never runs on a self-hosted runner, whatever the variables say (a fork's code never runs on our machines).
The gate jobs (`changes`, `fast-check`, `proof`, `suites`) share one `runs-on:` expression: a merge-queue entry and a push to main follow QUEUE_RUNNER, every other event (a pull request, a `queue/**` push, a manual run on any branch) is hosted. While QUEUE_RUNNER names our runners, a job that follows it waits for a free queue runner, not for a GitHub-hosted one. Runners that go offline after the run read the variable leave it waiting, as they do the shards.
A step that makes sense only on a hosted runner (it installs what a machine set up by hand would already have) is gated on `runner.environment == 'github-hosted'`, which is true
exactly where the job runs on one. CONTRIBUTING.md, "Where CI runs", has the whole account.

## VM builders' branches

A builder in a VM makes branches that are pushed as `vm/<vm-name>/<branch>`. Their code never runs on a self-hosted runner: not on the pull request, and not in any merge-queue entry that holds it, its own or a later one stacked on it.

- `.github/workflows/route.yml` decides once a run. It is hosted, checks out nothing and answers `self_hosted`. Every job whose `runs-on:` names a repository variable needs it (`needs: route`) and starts the expression with `needs.route.outputs.self_hosted != 'true' && '["ubuntu-latest"]' ||`. A job added without that fails `tests/vm_runner_scenario.py`.
- A `route` job that fails or times out skips nothing: every job below it has a status function in its `if:`, reads no answer and is hosted.
- A pull request: the head branch's name. A push or a manual run: hosted on `vm/**` and `queue/**`. `vm/` is matched in any letter case.
- A merge-queue entry names no member's branch, so the decision walks the entry's merge commits from its head down to the default branch and reads the head branch of the pull request behind each one's second parent. A failed lookup, a commit that is not such a merge (another merge method), or a comparison longer than one reply is hosted.
- What this rests on, outside these files: the delivery of a VM's branch refuses any change under `.github/` (a pull request runs its own copy of the workflows); every branch that carries a VM's commits is pushed under `vm/`, since the name is all GitHub sees; and no self-hosted runner carries the label `ubuntu-latest` or `windows-latest`.
- So this holds only while the branch's workflows are unedited: a commit that reaches a `vm/` branch by another way and changes them can name any runner, and only a check on the runner itself holds against that.
- Once reviewed and merged, the code is main's, and main's runs use the self-hosted runners as before.
