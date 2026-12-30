# The agents' box over ssh

What this page covers: running the server on another box than the agents' sessions: the one optional `[agents_box]` setting (one machine for the instance, and one of its own for a board that is given one), what the server then runs and reads on the agents' box over ssh, how a box that does not answer is handled, how the audit learns an agent is busy or idle without reading that box, from one snapshot for each sending machine, and what is not routed.

By default the server and the agents (the Claude Code panes and the fleet tool that runs them) share one box, and everything the server asks of the agents' side is a local command or a local file. With `[agents_box] ssh = "<host>"` the server may run on a different box: the commands it runs on the agents' side and the files it reads there go through one small module, `stackshot/core/agentbox.py`, over ssh. With the setting unset (the default) the module does nothing: every command and file is local and nothing changes on a single box. The agents' own box ignores the setting when it names that machine (a configuration file read by both boxes: its own name or short name, `localhost`, or a name or address that resolves to a loopback one such as `127.0.0.1`), and the puller never uses it.

## Which boards use it

The agents' box is the machine of the instance's owner (the first member of the main board's config). `[agents_box]` is read from the instance config on every board of the instance, so the server decides board by board:

| Board | Agents' box |
|---|---|
| the main board, and a board of its own (no instance config) | used |
| a board of the instance with the owner among its members (a board he shares) | used |
| a board of the instance without him (a member's board) | not used |

The members are compared by sign-in address, in any letter case, as they are when the box is asked, so a members change applies with no restart. A members file that cannot be read, or an owner listed with no sign-in address, leaves every board but the main one without the box.

A board with [a machine of its own](#a-boards-own-machine) does not use the owner's, whichever row it would be in.

For a board that does not use it, `agentbox.withheld()` is true and nothing is sent to the box and nothing is read on the server in its place:

| What | On such a board |
|---|---|
| a command (`argv`, `run`): the session list, `chat delivered`, the spawn request, the model call, the Slack command | not started. The autospawn pass does nothing, a model call reads as "could not start", and an urgent For you row stays on the list with no Slack post |
| a copied folder or file: the session links and registry, the CLI's pane registry, the prompt stamps, the lane files | reads as empty or absent |
| a transcript lookup | finds none, so a `said` entry is stored unchecked |
| a message to a session | goes to the inbox a member's machine asks, and nowhere else from the server: its own session list reads as empty, `claude --cloud` is not started (a `cse_…` target is `not delivered`), and a line that only the server's queue could take is `not delivered` |
| a cloud session's title | not looked up, since the sign-in token is the owner's: the id's Code-session link and the name the session gave |
| an `ssh` entry of `[released.repos]`, one that names the server itself included | not used: no ssh call and no read. A release report for that repository is refused with `the checkout of <owner/repo> cannot be read`, a wait on it stays stored and is not settled from that checkout, the entry admits no repository name to a member who is no admin, and a refusal that lists the `[released.repos]` repositories leaves it out |

This does not close every way to another machine. A `[runners]` table in the board's own config file (or its `include` base) still has the runners page run `ssh` to the boxes it names, and its button run `switch_script`. A `[released.repos]` entry with a local path, the instance config's included, is still read on the server. And with no `[agents_box] ssh` (or one that names the server itself) no board is withheld, so `ssh` entries are used on every board.

The owner's web app and sessions manager (`[sessions_proxy]`, `[sala_app]`) are on his machine too, although they are not reached through `[agents_box]`: a withheld board passes nothing to them (the sessions page and the app's sign-in and update routes answer 404, its socket is refused, and the sign-in check says no without asking) and finds no transcript in the server's own `~/.claude/projects`.

## A board's own machine

A board of the instance can have an agents' machine of its own, so that one server holds several. The entry goes in the instance config (the main board's file), keyed by the board's `[behind_frontdoor] board_name`:

```toml
[agents_box]
ssh = "owner-box"                       # the owner's machine: the main board, and a shared board with no entry

[agents_box.boards.example-board]
ssh = "example-board-box"
ssh_options = ["-i", "~/.ssh/example-board"]

[agents_box.boards.second-board]
ssh = "second-board-box"
```

- The entry is the whole `[agents_box]` on that board. No key of the table above it is inherited, so write any limit or path the board's machine needs in the entry. An entry in a board's own file is not read.
- The board's commands, file copies and transcript reads go to its machine and no other. Each such board has its own copy folder and its own shared ssh connection, and ssh is told not to forward the server's key agent.
- The board uses nothing of the owner's, whoever its members are: `agentbox.withheld()` is true, so the server's own panes, `claude --cloud`, cloud titles, the server's transcripts, `ssh` entries of `[released.repos]`, `[sessions_proxy]` and `[sala_app]` are closed to it, as to a member's board in the table below. A message to one of its sessions waits in that board's inbox for the board's machine to fetch.
- An entry that names no usable machine closes the board: no ssh call, and nothing read or run on the server in its place. That is an entry with no `ssh`, one that names the server itself (a loopback name or address included), or one whose host and destination options another entry or the table above also names (the destination options are those of `ssh_options` that change where ssh goes: `-p`, `-J`, `-F`, and `-o Port`, `HostName`, `ProxyJump`, `ProxyCommand`; a different key alone does not make another machine). Names are compared as written (a host word as resolved): two aliases of one machine are not told apart.
- An entry under a name no board has changes nothing, and that includes the main board's name. A board with no entry is as in the table above, so check the spelling: a shared board with a mistyped entry stays on the owner's machine, and its server logs the unread name. A `boards` that is not a table closes every board but the main one, and an `ssh_options` that is not a list closes every board with a machine of its own; the log names the field.
- The server's log says which machine a board was routed to (`board <name> is routed to its own machine <host>`), or that its entry was refused and why, once per process.
- `board-check` and the other commands read the entry as that board's `[agents_box]`.

## The settings

All keys are in `[agents_box]` of the server's config file. Every one except `ssh` is optional and read at use (a reload applies it).

| Key | Default | Meaning |
|---|---|---|
| `ssh` | unset | The agents' box as ssh takes it: a name, an alias of `~/.ssh/config`, `user@host`, or a host word, `host:<role>`, which the `[hosts]` lookup turns into one of these ([Host words](configuration.md#host-words-naming-a-machine-by-its-role); a word it cannot resolve is tried as written and fails visibly). Unset = one box, and so is a value that names this machine (its own name or short name, a loopback name or address): it is read as local. The server's user needs a key that logs in there with no prompt. |
| `ssh_options` | `[]` | Extra ssh arguments, one word each (`["-i", "~/.ssh/key", "-p", "2222"]`). They come after ours, so none of them can turn BatchMode off. |
| `connect_timeout` | `5` | Seconds ssh waits to connect. |
| `timeout` | `20` | Seconds one call (a copy of files, a lookup, a transcript read) may take. |
| `cache_seconds` | `5` | How long a copy of the box's files, and a lookup of transcripts, is trusted before the box is asked again. |
| `round_seconds` | `20` | The most one round of the minute set spends on copies of the box's files; past it a folder that has a good copy is served as held until the next round (a folder never copied is still copied). |
| `control_persist` | `60` | Seconds the one ssh connection the server shares stays open after its last use. Every call rides that connection (ControlMaster auto, its socket in a private folder, mode 0700) instead of opening a login of its own, which the box's sshd limits and drops past its pending-login limit. The folder is the first of these that can be used: `control_dir`, `$XDG_RUNTIME_DIR/stackshot-agentbox-ssh` (when `XDG_RUNTIME_DIR` is an absolute path), `<mirror_dir>/ssh`. A path must stay short (a unix socket path holds 104 bytes here, and ssh adds 40 characters for the socket's name and 17 while it makes it), so a deep state folder cannot hold it, and the runtime folder usually can. A folder is used only if it is a real folder (a symlink is refused) owned by the server's user; its mode is set to 0700. Servers of two boards on one machine may share one folder, and so one connection (the socket name is per user, host and port). `0` = no reuse. No reuse either, with one line in the log naming why, when no folder fits or can be used. |
| `control_dir` | unset | The folder for that socket, first in the order above (`~` is expanded). |
| `max_parallel` | `6` | The most ssh calls one server process has running at once (the box's sshd allows 10 sessions per connection). A call waits for a slot for at most its own `timeout` and then fails as a call that could not be made; that wait is local queueing and never counts the box as down. Read at use. |
| `retry_seconds` | `15` | After a call failed to connect, the box is not asked again, for any file or lookup, for this long; readers keep the last copy meanwhile. Then one call goes through for everyone. |
| `stale_seconds` | `120` | How long the last copy of the pane registry, the prompt stamps and the lane record stands in for a box that no longer answers; then those files read as absent, as if they were not there (unknown, never "gone"). The session registry, the session links and the lane-names file are not dropped: see below. |
| `registry_max_age` | `86400` | The oldest copy of the session registry and links the `said` check goes by (a day); an older one, or none, and the write is refused with the reason. |
| `max_file_bytes` | `8388608` | A file larger than this is left out of a copy (and logged). |
| `path_prepend` | `"~/.local/bin"` | Added in front of `PATH` for a command run over ssh (a non-interactive shell has no `~/.local/bin`); `~` is the agents' box's home. |
| `prompts_dir` | `"~/.local/state/stackshot/prompts"` | Where the prompt hook on the agents' box writes its stamps. |
| `mirror_dir` | `<paths.state>/agentbox` | Where the copies of the box's files are kept on the server's box (folders mode 0700, files 0600). |

A path the server's configuration names under the server's own home (`[client] session_links = "~/.local/state/…"`) is read under the agents' box's home: `~` there means the agents' box.

## What runs on the agents' box

Every command goes through `agentbox.argv(cmd)`: `ssh -T -o BatchMode=yes -o ConnectTimeout=… -o ControlMaster=auto … -- <host> sh -c '<script>'`, where every word of the command is shell-quoted, and anything with user text (a model call's message, the text of a Slack post) goes on standard input. So does the request of the box's own small program (the paths, the words a transcript line must hold, a message id): the remote command line holds the program's name and nothing of what a user wrote. No pty, never an interactive prompt; the command also runs under `timeout` on the box, so giving up here ends it there. An ssh that cannot connect exits 255, which the callers read as "the box did not answer": a plain reason is logged, the call is treated as a call that could not start, and the box is counted as down for `retry_seconds`.

- The fleet tool's session list (`sessions --json`, which gives the roles their `live` field).
- The router's model calls, which are also the audit's, the page-debt call's and every other thin call (`[router] command`, on `[audit] lane` when one is set): run in an empty temporary directory made on the box and removed there.
- `[for_you] slack_command`: the command runs on the box with the text on its standard input.

Not run by the server, so not routed: `[fleet] recycle_when_idle` and `notice_cmd` are text the sessions are told to run (and what the release script runs), and `[anchor_hub] direct_answer` is a line added to a notice for the session to run. They run on the agents' box because the session that runs them is there.

## What is read on the agents' box

A directory the server read is read from a local copy instead: one ssh call (a small program on the box that globs, reads and returns the files) refreshes everything one reader needs at most every `cache_seconds` (and, inside one round of the minute set or one read of every open item, at most once per folder for the whole round, so a slow handshake is paid once and not once for each item or tick), files whose time and size did not change are not rewritten, and every file is moved into place whole. The reader's code is the code it was. The folder of a copy is shared by every process of the server's box (the server, the process that reads the anchors, the puller, and a push script that starts and ends at every delivery): a process that starts removes nothing from it, and its first good copy replaces the files and removes the ones the box no longer has. What a process removed at its start the others read as absent for as long as its own call took: the session registry read empty, and a notice for a page's keeper was delivered to the session instead of being held for the router. A process that starts while the box does not answer reads a kept copy (the registry, the links, the lane names) as it stands, and removes a copy that reads as unknown when absent (pane liveness, prompt stamps, the lane record) rather than read from a copy of an age nobody knows; `require_copy` counts only a copy this process made.

- The fleet tool's store, `[client] session_links`: `<letter>/sessions.json` (the links) and `<letter>/session-registry.json` (the permanent ids), one call for both.
- The lane record, `[client] lanes_file`, with `lane-default` beside it, and the lane-names file (`STACKSHOT_LANE_NAMES`, else its default path).
- The CLI's own registry of live panes, `~/.claude/sessions/*.json`. The box drops the rows whose process is gone before it sends them, so a copy holds live panes only (as of the last copy). This feeds the pane's status and idle time and the hand-off checks. The audit's reading of an agent as busy or idle is not from it: see *The audit's agent state* below.
- The prompt stamps, `[agents_box] prompts_dir`, which the presence check reads.

Transcripts are too large to copy. The `said` check (`[said] transcripts`, `<root>/*/<session id>.jsonl`) finds the transcript on the agents' box and has the box return only the lines that can matter; the check on those lines is the same. A session that has no transcript on the box is stored unchecked, as a session whose transcript the server cannot see always was. A box that does not answer is not "no transcript": the write is refused with the reason (and the reason is logged), never stored unchecked without a word. The same holds when the session is given by name and the copy of the session registry that resolves it is missing or older than `registry_max_age`: the write is refused, not stored unchecked. The same lookup answers whether a transcript id was ever a session before a message to it is refused.

No ssh call is made while a write of an item holds the item lock: a slow or silent box would otherwise hold up every write of every item for as long as the call takes. The `said` lookups (the copy of the session registry and the transcripts) are made first, before the lock is taken (`update.said_preread`, which runs the gate once without effect and keeps the answers for that write); the gate under the lock reads only those answers and the copy already held, and a lookup the write did not make beforehand is a refusal with the plain reason ("send the call again"), never an ssh call. A box that does not answer therefore costs the one write that needed it, not the board. With no `[agents_box]` the same early run reads the transcripts on this box, and the gate under the lock reads only what was appended to them since (`said.kept_scans`), so a long transcript is not read while the lock is held. A copy of the registry that left a file out for being larger than `max_file_bytes` is no whole registry: the `said` check refuses on it, naming the file, rather than resolve a name from the rest. An empty answer to a transcript lookup (a session the box has no file for) is kept for `cache_seconds` like any other.

## Every command line the server sends there

The list an account or a key that is limited to fixed commands on that box has to allow. `tests/agents_box_commands_scenario.py` fails when the code gains or loses a call site and this table does not. Each arrives as `sh -c '<script>'`: the script sets `PATH` (`[agents_box] path_prepend`), and then runs the command, under `timeout -k 5 <seconds>` when one is given. The table limits no key by itself: [the reader](#the-reader-a-key-that-can-only-read), installed on that box, does.

| Sent from | Command on the box | Standard input |
|---|---|---|
| `stackshot/anchors/anchors.py` | `<sala> sessions --json` | none |
| `stackshot/anchors/anchors.py` | `<sala> chat delivered --session <session> --json <ids>` | none |
| `stackshot/service/autospawn.py` | `<sala> op spawn --auto --item <board>#<n> --project <page> --lead <name> --from stackshot-auto` | none |
| `stackshot/router/router.py` | the `[router] command` model call (on `[audit] lane` when one is set), in `mktemp -d` under `$TMPDIR`, removed when it ends | the prompt |
| `stackshot/service/foryou_slack.py` | the words of `[for_you] slack_command` | the text of the post |
| `stackshot/core/agentbox.py` | `python3 -c 'import sys, json; spec = json.loads(sys.stdin.readline()); exec(sys.stdin.read())'` | the request, then the box's reader program |

The last row runs whatever program arrives on standard input, so a key allowed that command line as it stands is allowed any program. The reader below answers it with code of its own and runs none of what arrives.

## The reader: a key that can only read

`tools/agents_reader.py` is for a server that runs as an account which may look at the agents' box and do nothing else there. It is one file of standard-library Python, installed on the agents' box as the forced command of that account's key, so sshd runs it whatever the client asks. The asked command is only parsed, never given to a shell. Until it is installed nothing changes: the server sends the same command lines either way.

To install it, copy the file and its settings to a folder that neither the server's account nor the agents can write (a later change to the repository's copy changes nothing until it is copied again), and give the key one line in `authorized_keys` of the account whose files are to be read:

```
restrict,command="/usr/bin/python3 -I /usr/local/lib/stackshot/agents_reader.py /usr/local/lib/stackshot/agents-reader.json" ssh-ed25519 AAAA... server-reader
```

The settings file names what may be read. Every key is optional; an unknown key, a wrong type or a file that does not read refuses every command.

| Key | Default | Allows |
|---|---|---|
| `sala` | `"~/.local/bin/sala"` | the fleet tool that is started for `sessions --json` and `chat delivered` (a command that says `sala` or names this path) |
| `sessions_dir` | `"~/.claude/sessions"` | the registry of live panes |
| `prompts_dir` | `"~/.local/state/stackshot/prompts"` | the prompt stamps |
| `lane_names` | `"~/.local/state/salamander/lane-names.json"` | the lane-names file |
| `lanes_file` | `""` | the lane record and `lane-default` beside it; the same path as `[client] lanes_file` |
| `session_links` | `""` | the fleet tool's store; the same path as `[client] session_links` |
| `transcripts` | `["~/.claude/projects"]` | finding and reading the lines of `<folder>/<project>/<session id>.jsonl` under these folders, links followed, and no other file |
| `checkouts` | `[]` | the three git reads of the released-live check in these `[released.repos]` checkouts |
| `runners_state_dir` | `"~/.config/build-pool"` | the runners page's status read; the same path as `[runners] state_dir` |

The released-live check and the runners page start plain `ssh`, not `[agents_box] ssh_options`, so the server account's `~/.ssh/config` has to name this key for that box. The runners page tries its PowerShell form first, is refused, and then asks with the shell form.

The command `stackshot-reader-ping` prints the one line `stackshot-agents-reader 1` and exits 0: what a sign-in check asks to learn that a key reaches the reader and not a shell.

Everything else ends with status 127 and one line on standard error, and runs nothing: a session with no command, a shell, a copy of a file, any other command. That includes three calls of the table above that are not reads: the model call, `op spawn` and the Slack command, and the runners page's Disable and Enable. A server limited to this key makes none of them on that box. The key does read every line of any session's transcript under `transcripts`, stored prompts and tool output included, so it is as private as those files. A subagent's transcript, and any other `.jsonl` there, is refused. Each request and each refusal goes to the box's syslog under `stackshot-agents-reader`.

Two more limits hold inside the reads. A copy of files leaves out a file that a link (the file itself, or a folder on the way to it) takes outside the folder that was asked for; a listed folder that is itself a link is read. The released-live script holds at most four git reads and has 10 seconds for all of them together, the time the server asks for; past it the answer is status 124.

The standby copy's push (`[standby_copy] push_key`) is not a read and not this key: it keeps a key of its own, whose forced command is the receiver. This reader refuses it.

## A box that does not answer

Every call has a time limit. The first call that cannot connect (ssh's exit 255, a timeout) marks the box as down for the whole mirror, not for one folder: for `retry_seconds` every other read and lookup is answered from what is held, at once, without waiting for a timeout of its own, and then one call (the probe) goes through for all of them. The log says it in one line when the box goes down (`agents box: …`) and one when it answers again, not one per folder; a script that failed or a file that was left out is logged separately, at most once a minute for the same text, and does not count as down.

What a reader gets while the box is silent depends on what the copy is for:

- Pane liveness (the CLI's registry of live panes) and the prompt stamps are served from the last copy for `stale_seconds`; after that they are dropped and read as absent. Absent reads as unknown there (no pane row, no stamp: nothing can be told, and the checks that need a pane wait or fall back to the rules that need none), never as a pane that is gone.
- The session registry, the session links and the lane-names file are kept: they are served from the last good copy however long the box is silent (flagged once in the log as served stale), so a session name keeps resolving. A check that must not go by an old one refuses instead: the `said` check refuses a write when the registry copy was never made (the box has not answered since the server started) or is older than `registry_max_age` (24 hours), saying why, and never stores the quote unchecked; a name the copy does not hold, asked while the box does not answer (or while a copy is being made and its outcome is not yet known: the check waits for it), is refused too, with the plain line that the box could not be reached and to send the call again. The lane record is not kept: it is a copy that stands for `stale_seconds` and is then dropped, so the lane check says it cannot be made rather than answer from an old record.
- Commands that cannot start report that: a model call is a call that did not start and is retried by its caller, a Slack post counts as not posted and is tried again.

## The audit's agent state

The hourly audit, the idle hand-over and the guard that refuses a park on an item being moved need to know whether the mover is at work: its pane in a turn, or a subagent running. The server does not read that from its own
box, whichever box the agents are on: no pane registry, no transcript, no ssh and no copy of a transcript. Each machine that runs panes tells it. About every five minutes that machine's session manager pushes its agents in
one body, `POST /client/agent-state` with the machine token of every `/client` write ([the client contract](client-contract.md#the-agent-state-the-fleets-session-manager-pushes)), and the server keeps the last one of each sending
machine in `<paths.state>/agent-state.json`. The sender is the machine of the token, never a field of the body, so a token writes its own machine's snapshot and no other; a push older than that machine's stored one is ignored
(a stored snapshot more than five minutes ahead of the server's clock never makes a push count as older; one 0 to 5 minutes ahead does, until the true time reaches it). A `written` of zero or less is refused with 400. A machine not
heard from for a day (`agent_state.FORGET_S`) is dropped at the next push of another. The audit asks the snapshot of the machine the agent runs on for its state (`stackshot/audit/agent_state.py`): `busy`, `idle` or `unknown`.

**A VM's board token pushes its own sessions alone.** A token the server holds to the board's own sessions (a machine `[vm_github] machine` names, or any call by the board's name) may push, for the sessions this server
records for that machine and would hand it lines for, so the VM's puller has to be polling with the same token. Entries of other names are left out and counted (`dropped` in the answer, one line on stderr), one entry is kept for a
name, under the recorded spelling, and its snapshot is never the one read for an agent nothing places. No text it sends is kept for another reader: `why` only when it is the exact `no live pane of this session on this box`,
`pane` only as `turn`, `idle`, `shell` or `sleeping`, and of a subagent only the item and pull request references its words name. It hides no other sender's outage and drops no other sender's snapshot, and a file that holds such
snapshots alone does not replace a shared one (`[agent_state] shared_path`). A token with no such session is refused (403, logged). On a board whose machine entry names a `client`, nothing changes.

**The other readers of a pane.** Where this box has no pane of a session and a heartbeat row of it is running and awake, the stall pass, the ladder, the hand-off audit and the health check take the pushed state of its machine
(`service/handoff.py` `handoff_status`), and the `live` field of `roles.json` counts an agent its machine's current snapshot shows with a pane, beside sala's own list. A quiet machine changes neither. Two readers still see
this box alone: the owner's presence at a front agent's pane (the time of the last prompt is not pushed) and the notice sent again after a relaunch (no start time is pushed).

**Which machine an agent runs on.** The heartbeats say: the machine of its awake session row, else of its sleeping one. Where rows on two machines are awake, the owner record ([which machine may run a session](client-contract.md#which-machine-may-run-a-session)) decides,
else the one of them that is checking in, else the agent reads unknown. With no row running, the owner record stands, else the machine whose row went last. An agent nothing places is read from the sender when there is only one, and is
unknown when there are several. A token is matched to a row by its machine's letter; a lone sender whose machine has no letter on the server is read for every agent. What any other machine's snapshot says of an agent, "no live pane"
included, is not read. A board with [a machine of its own](#a-boards-own-machine) that names a `client` holds and reads that one's snapshot alone.

It is unknown, never idle, whenever that machine's snapshot cannot say: it never pushed, the file does not read, its newest is older than 15 minutes (`agent_state.MAX_AGE_S`: three pushes missed), the agent is not in it, its entry
was not read (`read` false) or its state is unknown. An unknown mover gets the audit's unknown line (`audit_unknown`): nothing is flagged and nothing is handed on. When every sender that is not board-held is quiet (not one agent, not one machine), the builder
is told once for the outage (below); one machine quiet while another still pushes counts as a fault of its agents. So an agent on another box than the server reads right as soon
as the manager there pushes, and reads unknown, never idle, while it does not. Nothing here is a setting: the server needs no name of the agents' box for it and `[agents_box]` is not read for it. The same snapshot is what lets the audit hand an idle front agent's own open step to a free background agent of its project, and, where none is free, start the front agent's own turn ([the ladder page](stall-and-ladder.md)): only a fresh, read `idle` (for a background agent to take an item, or a front agent to be started) counts, and the prompt stamps it checks for the owner's presence are the ones copied from this box (`prompts_dir` above); a stamp folder it cannot read starts nothing.

**A second board on the same box reads the first one's file.** The client's `post agent-state` with no `--board` sends the snapshot to every board of its machine, so a board on that machine gets its own. A board that still gets no push (it is on another box than the session manager's) has no snapshot of its own and reads every mover unknown. `[agent_state] shared_path` names the other board's `<paths.state>/agent-state.json`; when this board's own snapshot is missing or does not read, the audit reads that file instead, with the same rules (an old, torn or foreign-schema file is unknown, never idle). This board's own snapshot, when it reads, is the one used. Empty (the default) is off; it is read at use. The file is only read, never written, and a push is still judged against this board's own file. The same unknown line twice in a row on an item, or on most of one mover's items in a pass, is told to the project's lead as an audit fault (see [the ladder page](stall-and-ladder.md)), when the cause is one agent's (it is not in a fresh snapshot, or its state was not read).

**A quiet push is told once, to one project's builder.** When the push of every sender that is not board-held goes quiet (no snapshot the server can read, one with no time, one older than 15 minutes, or one dated ahead of the clock), no agent can be read, and a fault per item and per mover would only repeat that. The audit tick then sends ONE message to the builder of the project named in `[audit] stale_feed_project`, who checks that the push reaches this board: how long it has been quiet (or that none was read) and that the per-item "could not be read" lines are held back. The hourly line is still written as an unknown line for each due item, but it counts toward neither the lead's alarm nor the mover's tell. The outage is kept in `<paths.state>/agent-state-stale.json`, written after the message was delivered (a failed delivery is tried again at the next tick) and removed when the snapshot reads fresh again, so the next outage tells again. With `[audit] stale_feed_project` unset (the default), or with no builder found for it, the tick logs a stderr line and tells nobody.

## Not routed

These still read the server's own box and, with the setting on, find nothing there; each treats that as it treats a session it cannot see:

- `service/pane_recovery.py` (a transcript's last error): it reads such a pane as unknown, and the puller on the agents' box already reports `stopped` for its own panes. The audit's subagent reading is no longer one of these: it reads no pane and no transcript of its own, only the snapshot and the sessions index's name of an agent (next section).
- `fleet/push.py` (a pane's socket and the cloud send) and the `stackshot` command line, which keep to the box they run on.
- `tools/rulebook_scan.py` and `fleet/connectors.py`, which read the rule files, skills and the CLI's configuration of the box they run on.
- `projects/pages.py`, whose `session_name` fallback reads the live fleet store under the server's own fleet folder and the CLI's registry (`~/.claude/sessions/*.json`) of the box it runs on: with the setting on and nothing there it gives no name, as for a session it cannot see.
