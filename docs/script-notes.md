# Script notes: the agents' box and some maintenance tools

What this page covers: the module notes of `stackshot/core/agentbox.py` and of some scripts under `stackshot/tools/`. Back to the [README](../README.md).

## core/agentbox.py

agentbox.py: reaching the box the agents run on, over ssh, when the server runs on another one.

By default the server and the agents' sessions share a box, and everything the server asks of the agents' side (the fleet tool's session list, the model calls, the CLI's
registry of live panes, the fleet tool's stores, the prompt stamps, the transcripts) is a local command or a local file. With `[agents_box] ssh = "<host>"` the server runs on
another box and this module is the one place that reaches the agents' side: no setting (the default) and every function here does what the caller did before, so nothing changes on
a single box.

Two ways in, both over non-interactive ssh (BatchMode, a connect timeout, no pty, every argument shell-quoted, anything with user text on standard input: the box's own script gets its request on standard input too, so a quoted word or a message id never shows in the remote command line), and a failure is a
`BoxError` with a plain reason and a line in the log, never a hang (every call has a time limit and a failed host is not tried again for `retry_seconds`):

```text
  Commands   `argv(cmd)` is the argv to start instead of `cmd` (cmd itself when the setting is off): hand it to `subprocess.Popen` as before. `run(cmd, input=, timeout=)` is
             `subprocess.run` over it (one shared ssh connection, at most `max_parallel` calls at once) and raises `BoxError` when the box does not answer (ssh's own exit 255, a timeout, no ssh program).
  Files      `mirror_dir(path, patterns)` / `mirror_file(path, *beside)` copy the agents' files that match to a local mirror (one ssh call for all of them, repeated at most every
             `cache_seconds`) and return the path to read: the code that read the directory reads the mirror and is otherwise unchanged. When the box stops answering the last copy
             is served; a copy of what reads as unknown when absent (pane liveness, prompt stamps) is dropped after `stale_seconds`, so the caller reads a missing file as before, while
             a copy that must not vanish (`keep`: the session registry and links, the lane-names file) stays served, flagged stale, and `require_copy` is the test of a reader that must refuse
             when that copy is absent or older than `registry_max_age`. `pid_key` drops, on the agents' box, the rows whose process is gone (the registry of live panes). A path under
             the server's home is read under the agents' box's home (`~` means the agents' box there).
  Transcripts `glob(pattern)` and `grep_lines(file, ...)`: a transcript is too big to mirror, so a lookup lists the files on the box and a read brings back only the lines
             that can matter (the caller's own checks run on them unchanged).
```

Never under the item lock. A thread that holds the item lock (`xlock.holds("item")`: a write of an item) never makes an ssh call: a slow or silent box would stall every write of every item for the length of the call. `down()` is true for it (callers that
take a fallback when the box is down take it), a copy of files is served as held and never started, and a lookup of transcripts (`glob`, `grep_lines`) is answered only from the write's own lookaside: the write, before it takes the lock, runs the lookups inside
`lookaside()` (the `said` gate's `said_preread`), which keeps each answer for the write; a lookup the lookaside does not hold is a `BoxError` ("not looked up before the write"), never an ssh call.

Adding a site is one line: `agentbox.mirror_dir(path, ("*.json",))` where a directory was read, `agentbox.argv(cmd)` where a command was started.

Inside a pass (core/passmemo.py: a read of every open item) a copy is made at most once per folder, and inside a round of the minute set (every tick of it) at most once per folder as well, with
`round_seconds` as the most the round spends on copies (past it a folder with a good copy is served as held): the second look reads what the first made, even when `cache_seconds` have gone by
meanwhile (many items or many ticks, each look costing a handshake, would otherwise pay it again and again and hold the runner's one thread for minutes).

The box is the instance owner's machine. A board of the instance whose members do not include him (`members.shares_member` with the instance config: a member's board; a board he shares with
others is not one) is `withheld` from it, and this module is where that holds, for every caller: nothing is started (`argv` and `run` raise `BoxError`), a copied path reads as an empty folder,
a lookup of transcripts finds none, and `down()` is true. Never the fallback to this machine: `host()` stays set, so no caller reads the server's own files instead.
An `ssh` entry of [released.repos] does not come through here (it is plain ssh): service/released_live.py `where` refuses it on a withheld board.
Nor do the server's own panes and the CLI's sign-in there: fleet/push.py (message delivery) and core/cloud.py (a cloud session's title) each ask `withheld()` themselves.
Nor do the server's own transcripts (model/said.py find_transcript) or the owner's sessions manager and its sign-in door ([sessions_proxy], [sala_app]): the relay, the
app's cookie check (web/sala_owner.py) and the sessions page (web/routes/sessions_proxy.py) ask it too.

One down-gate serves the whole mirror: once a call fails to connect (ssh's exit 255, a timeout) every other read and lookup is answered from what is held, at once, until
`retry_seconds` are over, and then one call (the probe) goes through for all of them.

A board may have a machine of its own instead: `[agents_box.boards.<board_name>]` in the instance config (core/config.py puts the entry in the place of the whole table on that board). Such a board
uses that machine and nothing of the owner's: it is `withheld` from the owner's machine and sign-in whoever its members are, while the calls here go to its own machine. An entry that names no usable
machine (none, this one, or one that another entry or the top-level table also names, with the same options that choose the destination) leaves the board `closed`: no call, and never this machine in its place.
The entry's `client` names the token of that machine: on that board `post agent-state` stores that token's push alone, even when it is a member's (service/agent_state.py, web/routes/client_api.py); a `post agent-state`
with no `--board` from another machine is answered "ignored" there instead of replacing the file. Without `client`, a member's token is refused and any other token's push replaces the board's whole snapshot.

The setting belongs to the server's configuration. The agents' box itself ignores it when it names this machine (a configuration shared by both boxes: the machine's own name or
short name, or a loopback address), and the puller sets `LOCAL_ONLY` so that a process that runs on the agents' box never reaches for itself. Standard library, config.py, lines.py, members.py (imported at call time), passmemo.py, proc.py and xlock.py only.

## tools/standby_copy.py

standby_copy.py: `stackshot standby-copy`, one consistent copy of a running server's data, for a standby (docs/standby-copy.md describes it).

```text
    stackshot standby-copy [--out DIR] [--extra DIR]... [--lock-timeout SECONDS] [--max-hold SECONDS] [--output-timeout SECONDS]
    stackshot standby-copy --verify DIR
```

The first form runs on the server box only. It writes a tar stream to standard output, or the same tree into DIR with `--out`: `state/` ([paths] state), `store/` ([paths] store), `settings/` ([paths] secrets),
`extra/<n>/` (the directories of `--extra` and `[standby_copy] extra_dirs`) and, last, `manifest.json`. The second form checks a received copy against its manifest.

How the picture is made, in order:

  1. a first copy of the three folders into a private staging directory under the runtime directory, with no lock held, so that the next step has little left to do;
  2. the locks: the publish lock, the project record's lock, the store locks (LOCKS, in the order of core/xlock.py), the push queue's and the item id counter's. No others: a writer with a lock of its own that is not taken here (the inbox, the client rows, the caller keys, the held list, the GitHub budget file and the like)
     writes each record whole, a temporary file renamed over the old one, so a copy of it is consistent without its lock;
  3. under them, every file that is new, changed or recently written is copied again, pass after pass, until a whole pass finds nothing to do. A `*.log` or `*.jsonl` file is appended to all the time, so it
     is read again under the locks, a git object already copied (GIT_OBJECT) excepted: it is only listed; one written within 2 s before that read, or changing during it, is cut after its last newline, any other is kept whole. When PASSES passes all found something, or the hold reaches its longest, the locks are
     let go and steps 1 to 3 are done again, TRIES times in all: the hosted boards in the settings folder have servers and locks of their own, so they go on writing meanwhile. A file a pass had to touch may be
     written more often than a pass takes, so from then on it is read just before each pass, with the others of its kind, until all of them hold still at one moment, and the pass leaves those that were there as read;
  4. the locks are let go; the extra directories are copied (each until a scan before and a scan after its copy match), the files are hashed and the output is written.

Left out: in the state dir `site/` (the version files the server writes again; a static file put there by hand does not travel), `tmp/` (the scratch of the atomic writes), `search/` (the search index,
built again from the store) and the hand-made `backup-*.tar.gz` files; those three folders in each hosted board's state dir too, and its brain's diagnostic log (`gbrain/.gbrain/audit/`); `.git` and the standby's `.synced-at` marker in the store; this box's own client files in the settings folder (CLIENT_FILES); lock
files and `*.tmp` files everywhere but in an extra directory. A link to a file is copied as that file; a link to a directory, a dangling link and a special
file are not copied and are listed in the manifest under `skipped`.

One run at a time in a runtime directory, and the output has a time limit, so a receiver that stalls never leaves staged copies piling up.

Messages name files and count them; they never hold a file's content. Exit codes: 0 done; 1 failed (no lock in time, a folder that kept changing or holds nothing, an earlier run still live, a write error or one too slow,
a copy that does not match); 2 usage; 3 refused (not the server box, a read-only standby, the cross-process locks off, a terminal or the journal for the stream); 128 + n stopped by signal n.

Stdlib only at import: the config is read only by the form that takes the copy, so `--verify` runs on a box that holds none of the server's settings.

## tools/registry_agents_backfill.py

tools/registry_agents_backfill.py: fill the registry's `agents` (migrations 0005, 0007) and `projects` (0006) tables from each board's project record.

```text
    uv run --extra server python -m stackshot.tools.registry_agents_backfill            DRY RUN (the default): reads the database and the boards' files, writes nothing
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --apply    inserts, updates and deletes rows of `agents` and `projects` in one transaction
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --add NAME --board BOARD [--apply]    writes the row of a project-less agent
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --remove NAME [--apply]               deletes that row
```

A project-less agent has a board and no project, so no record holds it: `--add` is how its row is written and `--remove` how it goes. Both are a dry run without `--apply`. `--add` refuses a name
a record lists on a project, a name that has a row already (in any case of letters) and a board with no `boards` row. The backfill itself never deletes or changes such a row.

Run it under the front door's config, the one with the [frontdoor] table, which reaches every other board under [board_create] boards_dir; any other config is refused. A row is an agent that the record of a board lists on a project
that is not archived: its name, that board (as `boards` names it: [behind_frontdoor] board_name, else `main`, or another board's folder), that project's id and, from migration 0007, the agent's role (front is
one), keeper flag and the sub-pages its `page_keepers` marks name. The table follows the
records, so a row no record gives is deleted. From migration 0006 every project of every record, archived ones too, gets a `projects` row on that record's board; a row of a board whose config was not read is left as it is, and a recorded name that differs only in case from such a row is a refusal.

The dry run also builds each board's roster.json and roles.json twice, in memory, in a process under that board's config: once from the records alone, then with each record's agents cut to
what the planned rows say, facts included. It compares board, project, role, front, keeper and surface of every agent, and prints how many cells differ. This is the proof that the rows hold what the
records say.

`--apply` refuses, and writes nothing, when: a board name has no `boards` row; a name is on two boards; an agent is on two projects (names are compared without case, as the table's index
does); one project id is in two boards' records; a board folder or record is missing or cannot be read; a cell differs; or the database has no `agents` table. Exit: 0 done (dry run, or applied), 1 refused, 2 the database or the config cannot be read.
The database password is never printed.

## tools/unit_freshness.py

unit_freshness.py: `python -m stackshot.tools.unit_freshness [--dry-run]`, the check that no server unit runs older code than the last release.
Run every 10 minutes by units/stackshot-unit-freshness.timer on the server host.

For stackshot.service and every `stackshot-board-*` unit that is active or failed, it reads the unit's age (ActiveEnterTimestampMonotonic) and the commit the
running server reports at /healthz?format=json (`running_commit`, read once when the server started), and compares that with the last-good commit (the file
`<paths.state>/releases/last-good`, the commit release.sh recorded as live). One line a unit, to the journal (stdout):

```text
    unit_stale unit=<name> running=<sha> live=<sha> since=<time>     running code that is not the live commit and is not ahead of it, for over 10 minutes
    unit_unreachable unit=<name> why=<reason> since=<time>           the unit's /healthz did not answer (refused, timed out, redirected, not JSON), for over 10 minutes
    unit_unchecked unit=<name> why=no_running_commit                 the unit answers but runs code from before this check (no running_commit): a journal line, once a day, no alarm, no message
    unit_missing unit=<name> board=<board> why=not_installed        a board's own minute runner or puller (core/boards.py board_units(): one of each per board of [board_create] boards_dir that asks for it) has no unit
    unit_down unit=<name> board=<board> state=<state>               that unit is installed but is not running (failed, inactive)
    unit_stale unit=<name> board=<board> why=older_than_stackshot.service   a board's minute runner entered "active" over 10 minutes before the main server unit did: a deploy restarts it with the server, so it was left behind
    unit_fresh n=<count>                                             every unit runs the live commit; at most once a day, and only then
```

A unit younger than 10 minutes is left alone (a deploy's restart window). A running commit AHEAD of last-good (a deploy whose main run has not passed yet) is
not stale. A running commit BEHIND last-good is stale only if a file that differs between the two (`git diff --name-only <running> <last-good>`) is one deploy.sh restarts
that unit for: `deploy.sh --restarts-for` (read-only; file names on stdin, the restart flags it sets on stdout) runs the deploy's own file rules, so a release of tests or docs, which
deploy.sh deliberately restarts nothing for, leaves the unit fresh. When git or deploy.sh cannot answer, the unit is stale as before. A board's minute runner is expected only where install.sh makes it: the main board's [runner] process is "unit" and the host is not a read-only standby (on any other host a board folder gets no runner unit and none is reported missing). A board's puller has no healthz and reloads its own code, so it is checked for being installed and running only. A stale, unreachable, missing or down unit also sends one message that asks nothing to [release] report_to, the place release.sh reports to, once per unit and
reason, again after 24 hours while it stays so. Exit 0 when every unit is fresh or in its window, 1 when one is stale or unreachable or last-good cannot be read.
`--dry-run` prints the lines and sends and records nothing.

## tools/registry_boards_backfill.py

tools/registry_boards_backfill.py: fill in the kind and role of the registry's board links (stage 8 of the data model: boards are personal or shared, a personal board has one user, a shared board has an owner).

```text
    uv run --extra server python -m stackshot.tools.registry_boards_backfill            DRY RUN (the default): reads the registry database and the boards' configs, writes nothing
    uv run --extra server python -m stackshot.tools.registry_boards_backfill --apply    writes `boards` and the kind and role of every member_boards row, in one transaction
```

It runs between migration 0003 (which adds the `boards` table and the nullable columns) and 0004 (which makes the kind required and adds the foreign keys):

```text
    tools/registry_provision.py --migrate --through 3 ...   then this tool, dry run, then --apply   then   tools/registry_provision.py --migrate ...
```

The dry run also works before 0003 (it then has no `boards` table to read).

For each board name that member_boards or board_addresses holds:

```text
  kind    the registry's own `boards` row when it has one (a second run changes nothing); else the board's own config (`[board] kind` of its folder under [board_create] boards_dir, and the home
          instance's through `config.board_kind`, named as the members file knows it: core/personal_boards.py `kinds_in`); else the board is `unmapped`.
  brain   a name ending in -brain (team-brain) is a board's brain access, not a board of its own: it takes its board's kind and roles, and is never counted as a personal board. A personal board's brain access may be held by that board's one user only; otherwise it counts among the personal boards with other than one user.
  role    a personal board's one user is its owner. On a shared board the user listed first in the registry (the lowest `members.ord`) is the owner and the others are members.
```

The table prints one line per board: board, kind, where the kind came from, the users with their role. A user's name is printed as the registry holds it, except a name that is an address (it is printed
as `member#<position>`): no address is printed, and never the database password. The last line is the summary:

```text
    unmapped N, personal boards with other than one user M, users with other than one personal board K
```

`--apply` refuses unless all three are 0 (the line before it names the boards and users). It also refuses a database below schema 3, and takes the lock of `registry_state` so no writer runs beside it.
Exit: 0 done (dry run, or applied), 1 refused, 2 the database or the config cannot be read.
