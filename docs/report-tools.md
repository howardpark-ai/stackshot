# The weekly report tools

What this page covers: what the test-size report and the release-speed report measure, their settings, state and exit statuses. Back to the [README](../README.md).

## Test-size report

```text
tools/test_trim_report.py - the weekly size report of a repository's test suites. Read-only, standard library only.

Run it from a checkout (or pass --root). It prints a short plain-text report, keeps the run as one JSON record in a state file, and
compares it with the previous run's record:

    python3 tools/test_trim_report.py [--root DIR] [--repo NAME] [--map FILE | --fetch [--github OWNER/REPO]]
                                      [--config FILE] [--state-dir DIR] [--dry-run] [--json] [--no-open] [--client PROGRAM]

What it measures, per run:
  * suites       the files tests/<name>_scenario.py (what `tests/suitemap.py list` lists).
  * test lines   the lines of those files that start (after indentation) with `check(`, `ck(`, `assert ` or `self.assert...(`: the
                 suites' own check helper and plain asserts, one count per statement line. A comment, a `def check(` and a call that
                 starts with anything else are not counted. It is a size measure, not a coverage measure: stable between runs, cheap.
  * serial minutes, slowest suites   from the suite map's plain seconds per suite (`suites.<name>.plain_seconds`, the time of a run without
                 strace and coverage; the file tests/suitemap.py writes to .suitemap/map.json on main and CI keeps as the `suitemap`
                 artifact): no second store of durations. A map written before plain times were kept has only `suites.<name>.seconds`
                 (the traced run, two to four times as long), which is used for a suite with no plain time. A suite the map has no time for
                 is counted as untimed, and a time that is negative, not a finite number or above a year (31,622,400 seconds) is
                 ignored with a note naming the suite; a suite whose plain time is ignored takes its `seconds` when that is usable, and
                 is untimed when it is not. Where the map comes from, first that applies:
                   --fetch         the `suitemap` artifact of the newest finished run of suitemap-refresh.yml (the scheduled map refresh) on main
                                   that holds one, red or green, among the newest 20, downloaded with
                                   `gh` into a temporary folder that is removed again (--github names the
                                   repository, default: the origin remote; with no GH_TOKEN or GITHUB_TOKEN set, the token in the
                                   file STACKSHOT_GH_TOKEN_FILE names, default ~/.cache/stackshot/gh-token, is passed to gh as GH_TOKEN). CI keeps that artifact for 14 days, so two weeks of
                                   failed refreshes leave nothing to fetch. It wins over --map;
                   --map FILE      this file;
                   otherwise       <root>/.suitemap/map.json.
                 With no readable map, one that lists no suites, or one with no usable time for any suite of the checkout, the minutes
                 are reported as n/a (or 0.0 with every suite untimed), the report says why, and the status is 4 (one line on stderr; also
                 with --dry-run and --json), so a scheduled run that could not get its data fails instead of looking like a quiet week.
                 The one exception: when --fetch finds that none of those runs holds the artifact, the report says so, the thresholds
                 on times are not checked, everything else is reported and the status is not 4.
  * since the previous run   suites added and deleted by name, test lines added and deleted (per suite, the rise or fall of its
                 count; a new suite adds all its lines, a deleted one deletes all).

Thresholds. Four keys, read from a small TOML file, `--config FILE` or `${XDG_CONFIG_HOME:-~/.config}/stackshot/test-trim.toml`; keys at
the top of the file apply to every repository, and a table named after the repository (`[stackshot]`) overrides them for it:

    max_suites            number of suites
    max_serial_minutes    the suites' times added up
    max_suite_minutes     the slowest single suite
    max_test_line_growth  test lines gained since the previous run, scaled down to a week when the gap is longer than a week

A key the file names that is none of these four (a mistyped `max_suite`) is not used: a `warning: unknown key <name> in <file>` line
goes to stderr for each, and the exit status is unchanged. A value that is not a number from 0 to 10**12 (a boolean, a string, nan, inf, a
negative or a huge one), a file that is not UTF-8 text, a pipe in place of a file (also one with a writer: `--config /dev/stdin` is refused; a config is a file) and one nested too deep are config problems, exit 2.

The defaults are placeholders that never trigger: set the real values from the measured medians. When a value is above its limit the
report ends with `TRIGGER: <which>` lines (one per threshold, in the order above) and the same lines are kept in the state file. This
tool cleans nothing up; a trigger is the cue for a cleanup pass (a deep scan for duplicate or obsolete suites), which is not part of this
report, and the report asks for it by opening ONE builder item for the repository, through the client's `post item-open` route (the mover and
project are the config keys `item_project` and `item_mover` (optional: left out, the board takes the mover from the project's page), strings at the top of the config file or in the repository's table; an optional `item_board`, read the same way, names the board the item is filed on and is passed to the client as `--board`, for a project that is not on the client's default board; the description names the repository, each threshold passed with its value and limit, and the
state file). No trigger, no call. The item's marker is `test_trim:<repo>/<short name of each trigger, in the order above, joined by />`
(`test_trim:stackshot/suites/growth`): the same triggers give the same marker, so a weekly run that finds the item still open files nothing new
(the route answers the open item), and a trigger that was not in the set before gives another marker, so another item. `--no-open` (and
`--dry-run`, which writes nothing) prints what would be sent and calls nothing. The call is made once, never retried: a refusal or a client
that cannot be run prints its text on stderr and the status is 3, after the report was printed. The state file is written after the call; when
the item was not opened it records the triggers as owed (`open_pending`) and the next run asks for them again together with its own, so a growth
trigger does not vanish because its baseline moved on. A debt is cleared by the call that opens (or answers) the item; a `--no-open` run sends nothing, so it records its own triggers as owed together with any earlier debt.
`--client PROGRAM` names the client program (default: stackshot/fleet/client.py of the checkout this tool is in, run with
`uv run --locked --extra server`, or with this Python where there is no uv).

State file: `${XDG_STATE_HOME:-~/.local/state}/stackshot/test-trim/<repo>.json` (--state-dir replaces the folder), written
atomically (a temporary file in the same folder, then a rename). A previous record that cannot be used (not JSON, another format or
repository, a missing or wrong-typed field, a time without a UTC offset, a count that is not a non-negative whole number) is started
over from with a one-line note, and this run's record replaces it. --dry-run prints the report and writes nothing; --json prints the
record instead of the text. `--now ISO` sets the clock, for tests.

Exit status: 0 the report was made (triggers included, and their item opened or answered, or not sent for --no-open), 1 the state folder or
file cannot be written, 2 a usage, config or checkout problem, 3 the report was made but the item was not opened, 4 the report was made
and its state kept, but the suite times could not be fetched or read (3 wins when both happen; both are on stderr). SIGTERM ends the run cleanly (the download folder is removed first; status 143).
```

## Release-speed report

```text
tools/release_speed_report.py - the weekly release-speed report: how long each stage of a pull request's way to live takes. Makes no model call.

It reads the release logs `release.sh` keeps (`<state>/releases/pr-<N>.log`, lines that start with an ISO UTC time) and, from GitHub, the
merged pull requests and the pull-request check runs of the window. Run it weekly from the machine that has the release logs:

    python3 tools/release_speed_report.py [--github OWNER/REPO] [--repo NAME] [--logs DIR] [--days N]
                                          [--config FILE] [--state-dir DIR] [--dry-run] [--json] [--no-open] [--client PROGRAM]

The window is the last 7 days (`--days`), a rolling one: a pull request counts when its release reached `done:` (live) inside it. The stages, in
minutes, each with its count (n), median, p90 and worst (a stage a log or GitHub cannot give for a pull request leaves that pull request out of
that stage only; the worst pull request is named):

  open -> final push       the PR's creation to the final head's push: that commit's committer time, else the first check run start on the
                           head (a PR opened early and pushed to for hours shows here, not as slow CI)
  final push -> checks green  the final head's push to the moment its last required check run turned green: GitHub's runs (one run of each
                           workflow on the head, all green: the latest finish time), else the log's `checks pass`. This is the stage that
                           says how fast CI is. A workflow that GitHub starts again on the same head (the body check runs again on every PR
                           title or body edit) does not move it later: when a workflow's first run on the head was green, its later runs on
                           that head are not read; when it was not, the latest run decides
  open -> checks green     the two above in one: the PR's creation to the moment its last required check run turned green on the final head
  checks green -> queued   to the log's `enqueued` line of the release that went live: the hand-off to the release and any failed earlier
                           attempt of it are in this stage
  queued -> merged         `enqueued` to `merged` (the merge queue's own tests)
  merged -> live           `merged` to `done:` (the deploy and its health check)
  live -> main's check     `done:` to the log's `main's tests passed|pass` line (it does not block the release)
  open -> live             the PR's creation to `done:`: the number the first flag watches

A value below zero (a clock or a log out of order) is dropped from its stage and counted in a note.

Same-commit flakes, counted in the window, once each:
  * merge queue   an entry removed because the merge group failed its checks, whose head was later merged by the queue unchanged (the log);
  * PR runs       a workflow that failed on a head and later succeeded on the same head (GitHub's pull-request runs; a re-run of one run
                  shows only its last attempt there and is not seen);
  * main's run    a release whose log says the main run `failed only when measured, then passed plainly (flaky?)`, once per release.

Flags. Two keys, read from a small TOML file, `--config FILE` or `${XDG_CONFIG_HOME:-~/.config}/stackshot/release-speed.toml`; keys at the top
apply to every repository, a table named after the repository (`[stackshot]`) overrides them for it:

    max_open_to_live_median_minutes   default 60: flagged when the open -> live median is above it
    max_same_commit_flakes            default 4: flagged when the count is above it (5 or more)

plus `item_project` and `item_mover`, strings, where a flag's item goes and, when pinned, who moves it (left out, the board takes the mover from the project's page); an optional `item_board`, read the same way, names the board
the item is filed on and is passed to the client as `--board`; leave it out and the client takes the board from the project (the board roster), so no list of projects and boards is kept here. A mistyped key warns on stderr (`warning: unknown key`);
a limit that is not a number from 0 to 10**12 (a boolean, a string, nan, inf, a negative), a file that is not UTF-8 text, a pipe or a device in place of
a file and one nested too deep are config problems, exit 2. A flag is a `FLAG: <which>` line at the end of the report and in the state file, and it
opens ONE item for the repository through the client's `post item-open` route (the same call, the same debt and the same rules as the test-trim
report's: no flag, no call; the call is made once and never retried; a failed call is owed again to the next weekly run, `open_pending`). The marker
is `release_speed:<repo>/<median|flakes>`: the same flags give the same marker, so an item still open is answered, not filed again. `--no-open` (and
`--dry-run`) prints what would be sent and calls nothing; `--client PROGRAM` names another client program.

After the stages, the report prints the decision-to-live figure per repository (tools/decision_time_report.py, over the server's last 14 days): the item store is on the server's machine, so the
report reads the server's record (`client.py get decision-time`) and computes none of it. The token must be a site admin's or an operations token: where `~/.config/stackshot/jobs/stackshot.toml`
exists, the read runs with it (STACKSHOT_CONFIG), so with that folder's jobs-only sign-in, else with this machine's token. A read that fails is a `note:` line.

State file: `${XDG_STATE_HOME:-~/.local/state}/stackshot/release-speed/<repo>.json` (--state-dir replaces the folder), written atomically; it is
what the next run compares with (the open -> live median and the flake count of the previous run). A previous record that cannot be used is started
over from with a one-line note. A window with no release in it leaves the previous record as it was, with one exception: an owed item that is paid in
such a run is removed from it (`open_pending`). --dry-run prints the report and writes nothing; --json prints the record instead of the text.
`--now ISO` sets the clock, for tests.

GitHub is asked for: the merged pull requests of the window, in day-long slices of 40 a call (GitHub refuses a bigger page with the commits nested in it; a slice
that fills its page is halved) and the pull-request runs of the window in day-long slices of 100 a
page (about 10 to 40 calls for a week; a slice GitHub cuts at 1000 is halved). With no `gh`, no login or an answer that cannot be read, the stages
that need GitHub are left out with a note, the flake count is the log's alone, and the status is 4. A run's stages are only what that run measured.
When the pull request list itself cannot be read, the last measured open -> live median is kept apart in the record, `open_to_live_kept`
({"median", "generated": when it was measured}): only a later "since the previous run" line uses it, saying it is from an earlier run and when; it
raises no flag and goes into no item. When the list is read and only the runs cannot be, the run's own numbers stand and nothing is kept.

Exit status: 0 the report was made (a flag included, and its item opened or answered, or not sent for --no-open), 1 the state folder or file cannot
be written, 2 a usage, config or logs-folder problem, 3 the report was made but the item was not opened, 4 the report was made but there was
nothing to report (no release in the window) or GitHub could not be read (3 wins when both happen, and both are on stderr).
```
