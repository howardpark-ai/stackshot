# Which paths run for every board

What this page covers: the one table of the code paths that must run once for every board of a machine and the paths that are the main board's only, each with its reason, and the test that keeps the table true. Back to the [README](../README.md).

A machine can keep more than one board: the main board is the config a process runs with, and every folder of `[board_create] boards_dir` that holds a `stackshot.toml` (or a `puller/stackshot.toml`) is another one, found by `boards.listing()` in `stackshot/core/boards.py`. A path that reads only the main board's store or state skips a board made later, and nothing says so. So each path below has a scope, and a path with no row is a failure of `tests/board_paths_table_scenario.py`.

- `per-board`: the path reads the board list, so a board made later is covered at its next run with no change to any code. The test builds a temporary config with the main board and three more, adds one last, and runs each row's probe, which must name every one of them.
- `main-only`: the path is the main board's by design, with the reason in the last column. A reason that says "open gap" marks a path that should probably cover every board and does not yet.

A code file that calls the board list (`listing`, `readable_in`, `board_units`, `other_roles`, `other_projects`, `live_holder` and the like) and a file of `units/` that is in no row fail the test, so a new path cannot go in without this choice. The verbs of the command-line client have their own table in `tests/all_boards_paths_scenario.py`.

| Id | Path | Scope | Code | Why |
| --- | --- | --- | --- | --- |
| `audit-tick` | the scheduled audit | per-board | `stackshot/audit/all_boards.py`, `units/stackshot-audit.service.in`, `units/stackshot-audit.timer.in` | One registry unit runs `cue scheduled` once for each board under that board's own config. |
| `health-tick` | the board health check | per-board | `stackshot/health/all_boards.py`, `units/stackshot-health.service.in`, `units/stackshot-health.timer.in` | One registry unit runs the health check once for each board under that board's own config, so a board made later is covered at its next run. |
| `stale-waits-tick` | the stale-waits check over waiting items | per-board | `stackshot/audit/stale_waits_boards.py`, `units/stackshot-stale-waits.service.in`, `units/stackshot-stale-waits.timer.in` | One job (the timer, 09:10 and 21:10) runs the check once for each board under that board's own config (its own `[stale_waits]` mode, keeper, cache and log), so a board made later is covered at its next run. |
| `config-drift` | the report of config keys that repeat or differ between a base and the board files | main-only | `stackshot/audit/config_drift.py` | It runs in the main board's audit run and reads every board's own file and the base it includes, read only; it reports and never changes a board. |
| `audit-scans` | the scans after the audit | per-board | `stackshot/audit/all_boards.py` | The rulebook scan and the refusal and catch counts read each board's own record of what it sent. |
| `audit-red-minutes` | the red-minutes numbers on the Audits page and in the audit status | per-board | `stackshot/audit/red_minutes.py` | Each board's own runner samples its own store into its own state file, and the reader names every board of the list with that board's numbers. |
| `minute-runner` | the minute runner unit | per-board | `units/stackshot-minute.service.in`, `install.sh`, `deploy.sh` | `install.sh units` renders one runner per board from `board_units()`, so a new board gets its runner at the next install. |
| `puller-unit` | the puller unit | per-board | `units/stackshot-puller.service.in` | A board with a `puller/stackshot.toml` gets its own puller, from the same list. |
| `unit-freshness` | the check that no unit runs old code | per-board | `stackshot/tools/unit_freshness.py`, `units/stackshot-unit-freshness.service.in`, `units/stackshot-unit-freshness.timer.in` | It looks for exactly the units `board_units()` lists, so a missing one is noticed. |
| `project-verbs` | the project verbs' refusal text and the archived-project read | per-board | `stackshot/tools/project.py`, `stackshot/service/client_reads.py` | A refusal or a missing key names the board it read and every other board of the list whose live record holds the key; the read of an archived project names the other boards that hold a live record of its page (`live_on`) and those it could not read, and writes nothing; `--board` or `STACKSHOT_CONFIG` picks the board a call reads and writes. |
| `reboot-release` | the inbox release after a reboot | per-board | `reboot-hooks/reboot-queue.py` | A line held on any board for a session that reboots is released with that board's state folder. |
| `client-inbox` | inbox, drain, holds, held, ack, wake check | per-board | `stackshot/fleet/client.py` | A line that waits on another board must wake a sleeper and be acknowledged to its own board. |
| `client-released` | the release step of `released` | per-board | `stackshot/fleet/client.py` | An open item on any board may wait for the pull request that was released. |
| `anchors-hub` | the anchor hub's routes | per-board | `stackshot/anchors/anchorhub/core.py`, `units/anchor-hub.service.in` | One hub per machine reads the `anchors.json` of every board and delivers through that board's state. |
| `roles-roster` | the roster and the agents of each board | per-board | `stackshot/projects/project_registry.py`, `stackshot/tools/page_agent_report.py` | The roster names each board's sessions from that board's `roles-own.json`. |
| `projects-other` | projects of the other boards | per-board | `stackshot/anchors/anchors.py`, `stackshot/projects/projects.py`, `stackshot/projects/project_verbs.py`, `stackshot/service/gates.py`, `stackshot/service/projects.py` | A page key or an agent name held on another board is refused here, so each board's own record is read; a name check of a key this board holds only as an archived record is answered from the one other board that holds it live. The agents of a project another board holds live are laid over this board's stub page of it (`anchors._lay_other_boards`), so the router finds them. |
| `autospawn-load` | a lead's open load | per-board | `stackshot/service/autospawn.py` | The count of what a lead moves adds the stores of every board. |
| `job-alert` | the job alert | per-board | `stackshot/service/job_alert.py` | A job's project may sit on another board, so the alert looks at each. |
| `board-check` | the board check | per-board | `stackshot/tools/board_check.py` | It reads every board folder to find a missing unit or an agent listed twice. |
| `board-leftover-report` | the board leftover report | per-board | `stackshot/tools/board_leftover_report.py` | It lists each board's agents, the ones off the board's name or on two boards, and the agent entries a move of the lists into the board's own record would change; read only. |
| `front-door` | the front door, sign-in and splitter | main-only | `units/stackshot-frontdoor.service.in`, `units/stackshot-signin.service.in`, `units/stackshot-splitter.service.in`, `units/stackshot-splitter.Caddyfile.in`, `stackshot/frontdoor/` | One process for the machine, with its boards in its own `[[frontdoor.backends]]` table, which `board-create` writes. |
| `brain-tools` | a board's brain | main-only | `stackshot/frontdoor/` | A brain is its own backend of the front door (kind `brain`), written by `board-create` next to the board. |
| `board-server` | a board's server | main-only | `units/stackshot.service.in` | This is the main board's server; `board-create` writes another board's own server unit. |
| `config-reload` | reload after a config change | main-only | `units/stackshot-reload.path.in`, `units/stackshot-reload.service.in` | It watches the main board's config file only. |
| `portal-sync` | the portal re-sync after a restart | main-only | `units/stackshot-portal-sync.service.in`, `units/stackshot.service.d-portal-sync.conf.in` | It asks the portal to re-read the main instance's tool list. |
| `pages-mirror` | the pages mirror | main-only | `units/stackshot-pages-mirror.service.in`, `units/stackshot-pages-mirror.timer.in` | It copies the pages folder named by the main config's `[pages]`. |
| `standby-push` | the push to a standby | main-only | `units/stackshot-standby-push.service.in`, `units/stackshot-standby-push.timer.in` | It sends the main board's state; another board has no standby copy. |
| `memo-files-clean` | the memo-box clean-up | per-board | `units/stackshot-memo-files-clean.service.in`, `units/stackshot-memo-files-clean.timer.in`, `stackshot/tools/memo_files_clean.py` | One daily unit sweeps each board's memo files under that board's own config, so a closed item on any board loses its files after 30 days. |
| `strip-page-agents` | the hand-run strip of the `agents:` copy from project pages | per-board | `stackshot/tools/strip_page_agents.py` | It lists the boards and runs once for each in a child process under that board's own config, by hand and never at release, so a board added later is covered without a code change. `--drop-unlisted` also reads the other boards' roles files (`other_roles()`), so a name another board holds is never dropped. |
| `slack-channel-dryrun` | the read-only lister of Slack channel anchors | per-board | `stackshot/tools/slack_channel_dryrun.py` | It only reads the board list to count the Slack channel anchors of each board, under that board's own anchors file, and writes nothing, so a board added later is listed at its next run. |
| `board-personal` | the personal board of each member | per-board | `stackshot/core/personal_boards.py`, `stackshot/cli.py` | It reads the board list, and the front door's own board, for each board's `[board] kind` to see which members hold a personal board already, and makes one for each who does not only when an owner runs it with `--yes`, so a board made later is counted at the next run. |
| `release-ci` | the release and the checks of a pull request | main-only | `release.sh`, `release.toml` | One repository and one checkout run every board, so a release is one thing; `deploy.sh` restarts each board's units. |

## The test

`tests/board_paths_table_scenario.py` reads this table and checks it:

- every `per-board` row has a probe, and the probe, run over a temporary main board, `beta`, `gamma` and one board added last, names all of them; run again over a board list cut to the main board, it must not (so a probe that cannot fail is caught);
- every `main-only` row has a reason;
- every file that calls the board list, and every file of `units/`, is named by some row, and every file a row names exists.

The fixture is a scratch folder with no real home, token or board, and it is removed when the run ends.
