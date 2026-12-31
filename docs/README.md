# stackshot docs

These pages hold the detail behind the [README](../README.md). Each page starts with one line that says what it covers.

## Start here

- [What stackshot is and how it fits together](overview.md): What stackshot is, how one board write flows through the server, the hooks and the page debt, and what a typical deployment looks like.
- [Scope](scope.md): Which ways of running stackshot are supported (one person, one server) and which are out of scope.
- [Install](install.md): The three install commands in one place, with a pointer to the full walk-through.
- [The Windows client](windows.md): How a Windows machine runs Claude Code as a client: the token, the puller and the hooks.
- [Development](development.md): How a change is made, tested and released, what running sessions need after a release, how to run a local server, and how a machine sends its test runs to another one.
- [The weekly report tools](report-tools.md): What the test-size and release-speed reports measure, their settings and exit statuses.
- [The merge queue replay tool](merge-queue-replay.md): How the replay cases are made from past pull requests and run on practice branches.
- [Releases](release.md): How `release.sh` releases a pull request: its commands and steps, the queues, pauses, checks and the session pick.
- [Branches, reviews and records](branch-model.md): The branch model, builder routing, the second review and where work is recorded.
- [Commit, PR and page text](commit-text.md): What commit messages, branch names, PR text and page strings may carry.
- [Testing](testing.md): What to run before a push, suite cleanup, how CI picks suites and the weekly report.
- [CI operations](ci-operations.md): Where CI runs, the fast lane, GitHub's call budget and the merge queue's replay cases.
- [A builder VM's test runs](vm-test-runs.md): the `vm/<vm>/_test/<slug>` branch and the workflow that runs its changed tests.
- [Tool text](tool-text.md): The gates on the text that tools show to a model.
- [Layout and dependencies](layout.md): Where code goes, the dependencies and the generated files.
- [Operating a live instance](operations.md): When the stall pass misfires, and where the instance's data lives.
- [Shell style](shell-style.md): How new and changed lines of the shell scripts are written.
- [Test baseline before the refactor](test-baseline.md): Each suite's check count and run time before the structural changes started, with the commit and CI run they came from.
- [The deploy unit](deploy-unit.md): The fixed systemd unit that deploys the commit a deploy request ref names (off by default), the request format, its records and the commands a release runs on the server over ssh.
- [The deploy timer](deploy-timer.md): The server host deploys an allowed commit of main by itself (off by default): the root install, the gates, the allow, the check after a deploy, the alarms and the stop switch.
- [CI: the tests workflow](ci.md): What `tests.yml` runs for each event and why: the gate, the suite selection, the merge queue, the shards, the fast lane and where the jobs run.
- [Principles](principles.md): The goals stackshot is built to, each with its why where one is recorded and the test that checks it (or `no test yet`).
- [Which paths run for every board](board-paths.md): The one table of the code paths that run once for every board of a machine and the paths that are the main board's only, each with its reason, and the test that keeps it true.
- [The main-user check](main-user-check.md): The browser check that acts as the board owner on a seeded two-board Korean board and presses every your-move action of the home, what it asserts, its CI job, and how to run or extend it.

## Configuration

- [Configuration](configuration.md): The config file, where it is read from, and the keys for the instance, paths, pages, subjects, descriptions, the page rule, the audit, asks, publishing, the GitHub mirror and the scopes.
- [Configuration: project agents, runners, anchor-hub, router, auth and client](configuration-integrations.md): The config keys for project agents, steps, runners, the item model, the Machines panel, gbrain and second brains, anchor-hub, the pilot and router, the For you list, the portal, sign-in and the client.
- [Personal and shared boards](board-kinds.md): What a personal board and a shared board are, how the kind is set, and what code enforces today and what is only a written rule.
- [Item translation](item-translation.md): The `[translate]` section that has the server translate item text into Korean once per save (off by default), the cache it fills, its spend cap, how a person's name is kept or taken from a names file, and the backfill command.
- [Configuration: keywords for another language](configuration-keywords.md): The `keywords.*` keys that let an instance in another language list its own words, and how a words list is read.

## The board and its tools

- [The front door](front-door.md): One MCP endpoint over several boards and a brain behind a sign-in proxy: the identity header, the members file, the one tool set with its `board` argument, the refusals, the backends' credentials and how to run it.
- [The board, the publisher and the connector](board-and-connector.md): The server and the publisher, the MCP connector, and every tool the connector offers.
- [The board pages](board-ui.md): How the board pages are drawn: search, the item page, the item brief, the home lists, rows, cards, buttons, the side panel and the CI runners page.
- [The color tool](color-tool.md): The Colors button that tries a whole dark color combination, and the saved color combinations.
- [Asks and answers on the board](asks-and-answers.md): The board sign-in, how a wrong ask leaves the owner, how the owner answers from an item page, the answer box and the History after a decision.
- [Canvases](canvas.md): Pages an agent shares with the board's owner: their addresses, the shell and the sandboxed page, the headers that keep a page apart from the board, the store, the `canvas` tool that saves and revises them (off until the import has moved the pages in), and the import that is off by default.
- [The answer frame](answer-frame.md): One item's answer block shown in a frame on another site of yours: the config key, the address, the states, the messages between the frame and its parent page, and what protects it.
- [The For you list and the Closed page](for-you-and-closed.md): The list of notices for the owner, the Slack post for an urgent row, the machine-token route of the web form, and the Landed list that is now the Closed page.
- [Drafts, steps and the Next checklist](next-and-steps.md): The draft of a text the owner will send, the one-line step, the Next checklist and its write checks, step proofs and the hand-over of a finished step.
- [Board data in a database](design/010-board-database.md): The design that moves a board's current state from item files to PostgreSQL, so that no read waits: schema, paths, stages, trial and drawbacks. Not built yet.

## Items, waits and the server passes

- [The item model and the stored state](item-model.md): The alive and waiting model, the stored phase, retired inputs, the state checks, watchers, fleet-event waits, how a close keeps the description, and the mover that holds every power.
- [Doing, waiting and the clock](waiting-and-doing.md): What doing means, a doing item that only waits for a later day, the goal an item opens with, no clock renewal without progress, on agent versus park, and the blocker a self-set wait must name.
- [Hand-offs, the done check and front agents](handoffs.md): What a front agent may watch, the done check that closes an item when its proof is met, the shared PR-state reader, and when a front agent hears of its item.
- [The minute runner and the filing passes](server-passes.md): The minute set runner, the filing and dates pass, the front-step rule and its write check, the four facts the server files itself, and the wait-end rule.
- [The request log](request-log.md): The server's one-line-per-request log, its fields and 90-day retention, what is never written, and `stackshot requests summary`.
- [The render cookie](render-cookie.md): The read-only session cookie a session on the server box uses to look at signed-in pages headlessly: issue, list, revoke, what it can open and what it can never do.
- [The access log](access-log.md): The record of sign-ins, refusals and members-file changes: the monthly file, the journal lines, the fields, and how to read which account signed in to which board and when.
- [The audit lines, the stall pass and the ladder](stall-and-ladder.md): The readings the audit passes share, the hourly audit line and the idle hand-over, the stall pass, the one ladder of nudges, and how the hand-off record follows the mover.
- [The answer's timeline line](answer-timeline.md): The one dated line the server writes on a project page for each decision the person answers on the board: which answers count, the two line styles, once-only keys, the retry queue and the two off switches.
- [Scoped engineer auto-spawn](scoped-engineer-autospawn.md): The server's request to sala for a scoped engineer on an idle item of a busy lead: the trigger, the caps, sala's exit codes, the log and the off switch (stage 1, off by default).

## Hooks and the audit

- [The page rule, the client hooks and the board check](page-rule-and-hooks.md): The page debt a state-changing write records, the four hook verbs on each machine, and the board check at the end of a turn.
- [The board audits](audit.md): The audits in script and agent mode, the three paces they run at, the Audits page, its checks (page agent lines, project registry, off-map sessions, board checks), the weekly refusal count and how findings reach their mover.

## Machines and clients

- [The puller and the inbox](puller-and-inbox.md): How notices and messages reach a session on another machine, how a client box keeps itself current, and how the machine card is judged.
- [Holds on a session's inbox](inbox-holds.md): How a tool on another machine holds and releases a session's inbox, asks whether a line waits for a session, and sends a line to a server that is not on its own box.
- [Session links and the Machines panel](machines-and-sessions.md): How the board links to a session, and what the Machines panel shows for each machine and package.
- [The client contract](client-contract.md): What a machine needs from stackshot, setup-run reports, permanent session ids, filing a question and reading the answer, the client item and For you routes, the open items a session is the contact of or an observer on, the owner's whole Your move group, a caller's own key (enroll, approve, pass), whether an email address may sign in, a pane waiting in its terminal, the agent state the fleet's session manager pushes, the machine list the fleet manager posts, and a gap in a scheduled job.
- [The fleet tool](fleet-tool.md): The points of contact between stackshot and an optional fleet tool: session links, lanes, recycles, spawns, reboots, CLI updates and naming.
- [The agents' box over ssh](agents-box.md): Running the server on another box than the agents: the optional `[agents_box]` setting, what the server then runs and reads on the agents' box over ssh, and what happens when that box does not answer.
- [A virtual machine for one user](user-vm.md): `vm/create.py`: create, rebuild and remove a user's VM on a libvirt host, what its guest may reach, the host's packages and firewall rules, and what needs root.
- [A read-only standby copy](read-only-standby.md): How a warm second instance runs from a copy of the data and never writes, with one switch for takeover.
- [Files on a memo-box note](memo-files.md): the files a person attaches to a note: the upload and download routes, the limits (10 MB a file, 5 MB an image, 4 a note, 100 MB in all), where they are kept, what a session is told and the daily timer that removes them 30 days after the item closes.
- [The standby-copy command](standby-copy.md): `stackshot standby-copy`, one consistent copy of a running server's data for a standby: what it locks, what it copies and leaves out, the manifest, `--verify` on the receiving side, and `stackshot standby-push`, which sends the copy to a standby over ssh every 5 minutes.
- [The pages mirror](pages-mirror.md): `stackshot pages-mirror`, a git mirror of the pages folder kept current every 5 minutes: the `[pages] mirror_*` keys, what a run does, the delete limit, and how to set up the mirror checkout.
- [What a running session reloads](session-reload.md): Which files a release changes reach a running session on its next call, and which only at its start.

## Integrations, projects and brains

- [anchor-hub, the router and the page-debt call](router.md): The receivers that watch external things, the router that rules every notice, the page-debt call, and how a notice is held or answered.
- [The GitHub mirror](github-mirror.md): Mirroring items to GitHub issues, the write and read budgets, temporary ids, the inbound comment reader and anchor-hub conditional reads.
- [Projects: the record first](projects.md): How a project is defined by its record, the project verbs and the table of commands, archived projects, and an item's contact.
- [Project modules](project-modules.md): The module notes of the project record, its verbs and the page move.
- [Second brains](second-brains.md): Projects whose pages live in a second notes brain: routing of new pages, reads and writes, failing open, secrets and thin clients.

## Installing the board alone

- [Installing stackshot as your own board](board-alone-guide.md): A guide for a technical reader who has never seen stackshot.
- [Installing stackshot (board alone), for an AI agent](board-alone-guide-for-ai.md): The same procedure, written for a Claude Code agent on the user's box.

The full install walk-through is [INSTALL.md](../INSTALL.md). How a change is made and released is in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Pages written in parts

Four pages that many changes edit are written in parts, one file per bullet or section, and the page at its own path is generated from them (`python3 tools/docs_parts.py`, listed in `.github/single-writer-files`). A part is `docs/<name>/NN-<slug>.md`, `00-header.md` (`000-header.md` in `front-door/`, whose numbers are in steps of 10) holds the title and the intro, and the page is the parts in file-name order. A new part takes a free number between its two neighbours (`125` between `120` and `130`, or `05a` after `05`), never the next number: two pull requests that both take the next one collide, and `tools/docs_parts.py` refuses two parts of one number. Change a part, run the command, commit both ([CONTRIBUTING.md](../CONTRIBUTING.md#files-one-step-writes)).

- [The front door](front-door.md): the parts are in [`front-door/`](front-door/).
- [The board pages](board-ui.md): the parts are in [`board-ui/`](board-ui/).
- [The item model and the stored state](item-model.md): the parts are in [`item-model/`](item-model/).
- [The audit lines, the stall pass and the ladder](stall-and-ladder.md): the parts are in [`stall-and-ladder/`](stall-and-ladder/).
