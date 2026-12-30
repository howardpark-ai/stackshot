# Core modules: the module notes

What this page covers: the module notes of 27 modules under `stackshot/core/`. Back to the [README](../README.md).

## autonomy.py

The one reader of the autonomy profile, the table that says per person and per kind of action how far an agent may go alone.

The file is TOML, `autonomy.toml`, at `[paths] autonomy` (default: `autonomy.toml` in the data repo, beside `[paths] repo`):

```text
version = 1
[person.<member name>]
release = "auto"
design-choice = "ask-first"
# one key per kind of KINDS below
```

A level is one of LEVELS, least to most careful: `auto` (acts without asking), `when-told` (acts when the person's words, or a relayed call carrying them, say so), `ask-first` (proposes
it as a board step with options and a recommendation, and waits for the pick), `hand-on` (does not act and does not ask: passes it to the person who must take it).

The fallback is the most careful level: a missing person, kind or level word, a kind this module does not know and a file that is absent, unreadable or not TOML all read `hand-on`.
`level` and `table` never raise. The file is read by its stamp (`core/filecache.py`), not at start: an edit is seen at the next call, with no restart.

The `stackshot autonomy` command, the board's `autonomy` tool and `service/outside_reads.py` read the table. `problems()` lists the gaps (`stackshot doctor` prints them).
Standard library plus core/members.py and core/filecache.py.

## behind_door.py

A board that sits behind a front door: what it reads from its own config and what it does with it.

A front door (`stackshot/frontdoor/`, docs/front-door.md) calls a board with its own credential and adds the caller's identity as a signed header
(`frontdoor_identity.HEADER`). A board that is told so by its config does two things with what the door holds, and nothing when it is not told:

  * it checks the signed identity of every call to its MCP endpoint: `check(value)` says who the call is for, or why it is refused; a call with no identity, or one that
    does not verify under the shared secret inside the replay window, is refused (`web/door_guard.py` is the ASGI wrapper that asks, `web/auth/oauth.py: _who` asks again
    where a tool needs the caller);
  * it reads its members from the front door's members file (one source): `members(cfg)` is the identities the file lists for this board, read at each call,
    which `core/members.py` turns into the board's people (that part is `core/behind_door_members.py`).

The `[behind_frontdoor]` table of the config:

```text
identity_secret_file      the secret the front door signs with. Set: the board takes calls to /mcp through the front door only. Unset: no call is checked (the board as it was)
identity_max_age_seconds  the replay window: how old a signed identity may be (1 to 3600, default 300)
members_file              the front door's members file ({"alice": ["main", "side"]}, member -> the backends the member is on). Set: this file is the board's list of members
brains                    the front door's brain backends (a list of names): a name in the members file listed here is no board of the menu, the / list or the all-boards view (a board has no backend list to say so), and neither is any name ending in `-brain`
board_name                the name this board has in the front door's [[frontdoor.backends]] and in that file (required with members_file; it must pass core/board_names.py: lower-case letters, digits and hyphens, a letter first, not a reserved word)
verify_secret_file        the secret the sign-in service signs a token check with. Set: the board answers `GET /frontdoor/verify` (web/routes/door_verify.py) for a request that carries that signed
                          header and a bearer token: who the board's own sign-in says the token is for. Unset: the route does not exist. Independent of the other keys (a board can offer the check before it
                          takes calls through the door only). Its value must differ from identity_secret_file's: a board whose two files hold the same value answers no check
```

Absent table: `settings()` is all off and every function here answers "not behind a front door". A key that is present but wrong is not read as absent: a board that was told to check
identities and cannot read its secret refuses every call, and a board that was told to read its members and cannot refuses everyone (never the other way: an unreadable file lets nobody in).
`notes` says what is wrong, as every other table's notes do.

The parts: this module is the identity check and its refusal texts; the table read into settings is `core/behind_door_settings.py`, the log line and the serving flag are `core/behind_door_log.py`, the members file is
`core/behind_door_members.py`. The names of the first two are re-exported at the foot, so `behind_door.settings` still answers; code that reads one part names that part.

The module reads files and the config and imports nothing of fastmcp or the web layer (the board server does not import `stackshot/frontdoor/`; the shared code is in core/).

## board_addresses.py

The one name of each board, the name in its web address (`/<name>/items/N`), the label in the my-boards list, the title of the header and the tab, and what a call's `board` argument may say.

A board has one name. Where it is not the board's id (the first board's id is `main`, its name is the first of the owner's two names) it is stored once, here; every place that shows or routes a board reads it from here. A name
the board used to have is not kept: its path is an unknown path. `one_name_problems` is the check that a config or a state holds no second name.

The backend id (`[[frontdoor.backends]] name`, `[behind_frontdoor] board_name`, a tool call's `board` argument, a members file's `boards` list, the board's folder and unit names)
never changes. The address is what a person sees and may change. A board's address is, first that of the small JSON file beside the members file (`board-addresses.json`, written
by `rename`), then the `address` key of its `[[frontdoor.backends]]` table, then its id: with neither set, nothing differs from before.

```text
resolve(...)           the address of one board
Roster                 every board, the backend ids that are not boards, and the addresses as they stand; `refusal` says why a name cannot be an address
default_for(member)    the address a person's board gets by default: their name as a slug, then `-2`, `-3` on a clash
rename(...)            change one board's address under a lock, as one rename of the file; a member only for a board they are on
plan_defaults(...)     the addresses the boards without one would get (a dry run; `apply_defaults` writes them)
```

Every address is one `board_names.valid` accepts and is unique, compared lower-case, among the addresses of all boards and the ids of all backends (a board's own id is free to it).
The file is `{"<board id>": "<address>"}`, read by its stamp (one stat per call), written under a lock as one rename, and never a part of it written. Nothing here runs at start-up:
the file is made by the first `rename` or `apply_defaults`. With a `[registry_database]` table the database holds the addresses and the file is not read: a change writes the database
first and the file is rewritten from it (`_under_database`).

## board_fields.py

The agents a board itself names, stored in its project record and published in its roster.

The settings file used to name them (`[front] agent`, `[audit] agent`, `[audit] builder` and `main`). A board owns them now: the section `board` of `<store>/project-record.json`, written by
`project.py board-set` (projects/project_verbs.py `board_set`), read by the roster (core/roster.py `fields`, published as `fields` in roster.json) and by the readers that used to ask the settings.

```text
front          the board's one front agent: the contact of a project that lists no front, the agent a script's question or item is filed under
back           the front's own back agent: while set, the front takes no background work (fleet/front_door.py). A server from before this field reads a section that holds it as damaged, so take it
               off (`board-set back ""`) before going back to one
audit_agent    the session that runs the board's audit and writes its run record
builder        who the audit's build findings go to, and its unmoved findings for a project with no builder

front_agent    the front's own entry, one object {name, mandate_line, keeper} beside `front` (`name` is the front's name). It stands in for the front's line on the `agents` map of the project the front serves
               (lay_front_agent) when that map does not list it, so the front's mandate text, keeper mark and membership of the project do not depend on a line of the project's entry
```

`front` and `back` each have the session's permanent id kept beside them, in the record's own top-level key `board_ids` ({field: {id, name}}), not in `board`: a server from before it reads `board` as it always did
and carries `board_ids` through a rewrite. An id counts only while its `name` is the one `board` stores, so such a server's rename or board-set wins. A reader gets the name that session has now, never the id (`current`):
the board follows a renamed session with no alias and no write. A name with no id (stored before the ids, or while the registry did not know the session) is looked up in the registry (ID_OF: the one session that goes or went by it, unless retired), so a stored old name reads as the current one. With no registry, a name or id it does not resolve, or an entry marked `unfollowed` (a member's rename that is not theirs to make; setting the field again clears it), the stored name stands. It stands too, with one log line, when following would do what a rename refuses or could not tell the session (`current`): the new name is not that session's alone, another live session holds the
stored name, the new name is the other of front and back (for `back`, also the `[front] agent` setting's), or a project lists it. The registry is above core/: fleet/sessions_registry.py sets NAME_OF and WHY_NOT when imported,
and the modules that answer from these fields import it (projects/project_registry.py and, through it, the server and the page tools); a process that loads core/ alone reads the stored names.

A setting left in the file still wins (`[front] agent`, `[audit] agent`, `[audit] builder`, `[audit] main`) until it is deleted; with none, a reader asks here. Stdlib and core only: nothing here
imports a higher layer, so the settings readers of core/ can ask it. A record that is missing, does not parse or holds no such section answers "" for every field, never an error.

## boards.py

The boards kept on this machine's disk, so a reader of the board store can look at every board and not only the one its config names.

The main board is the config the process already runs with (`MAIN`, its `[paths] store` and state). Every other board is a folder of
`[board_create] boards_dir` (`~/.config/stackshot/boards` by default, the folder `stackshot board-create` makes boards in) that holds a `stackshot.toml`:
its name is the folder's name, its store and state are that file's `[paths] store` and state. A folder that holds no `stackshot.toml` is no board.

`listing()` returns the boards and, beside them, one `(name, why)` for each folder that is a board by its file but cannot be read (an unreadable or broken toml, no
`[paths] store`, a store that is no readable folder): a reader logs the second list and goes on with the first, so one broken board never stops the others.

A box that only pulls a board's notices (the agents box) holds, for that board, a folder with `puller/stackshot.toml` and no `stackshot.toml`: no store or state to read, but the board's server can be asked. `listing(client_only=True)` also returns such a
folder, as a Board whose `store` and `state` are None; only the release lookup (fleet/client.py released) asks for it, since every other reader of `listing()` needs a store.

`client_config` is the file a call made AS A CLIENT of that board reads its address and token from: the board's `puller/stackshot.toml` when it has one (a box that only
pulls the board's notices, its `[client] url` and secrets), else its own `stackshot.toml`. The main board's is "" (the process's own config).
Stdlib and core/config.py only, except `address_of` (the roster's name for a board), which reads core/board_addresses.py and core/frontdoor_config.py at its call.

## brain_spend.py

The daily spend cap of one board's brain (board-create's stage 6; docs/configuration-integrations.md, *Brain spend cap*).

One board's brain spends on two meters, Claude (its model steps) and Voyage (its embeddings). Each spend event is one line in the board's own log,
`<board folder>/brain-spend.log`:

```text
{"t": 1795000000.0, "kind": "claude", "usd": "0.0123"}
```

`status()` sums the lines of today (a day is a calendar day in KST, midnight to midnight) per kind. The brain RUNS its model and embedding steps while the sum of
both kinds is under the cap and STOPS them at the cap (9.99 of 10 runs, 10.00 stops); at midnight KST the new day starts at zero and they run again. Reads and
writes of pages are never stopped: only the brain's autopilot (its model and embedding cycles) is paused, with `gbrain autopilot pause`, and resumed by
`gbrain autopilot resume` only when this module paused it (a hold the owner put there is left alone).

The cap is `[brain_db] spend_cap_usd_per_day` of the board's config. A value that is not a number above zero, or no value, or a config that cannot be read, is
OFF, and off is not unlimited: the model steps are refused. A log that is missing, cannot be read or holds a line this module cannot parse STOPS the brain too,
because the spend is then unknown. What feeds the Voyage meter is the brain's own call ledger: the brain's unit sets `GBRAIN_AI_CALL_LOG=<board folder>/brain-ai-calls.jsonl`, gbrain appends one line per
model call (tokens the provider reported, the outcome, no text), and `feed` turns each new, successful embedding call into dollars (tokens times `VOYAGE_USD_PER_MTOK`)
and records it once (the read position is kept in `brain-ai-calls.offset`). A call that failed, or reported no token count, records nothing. The Claude meter is not fed.
Dormant by itself: nothing here runs until a board's `stackshot-spend-<name>.service` (board-create writes its text, never
installs it) is started.

```text
python -m stackshot.core.brain_spend record --log L claude 0.0123     add one event (a short flock'd append; no database connection)
python -m stackshot.core.brain_spend feed   --log L [--ai-calls A]    read the brain's new embedding calls and record their Voyage cost (the watch loop does this each pass)
python -m stackshot.core.brain_spend status --log L --config C        print "claude $x, voyage $y of $10 today"; exit 0 = run, 3 = stop
python -m stackshot.core.brain_spend watch  --log L --config C --gbrain G --gbrain-home H [--interval 60]   the unit's loop
```

## filecache.py

A file that is read often is read and parsed again only when it changed.

`read_json(path)` gives the parsed JSON of a file. The parse is kept under the file's stamp (`stamp`: modification time in nanoseconds, size and inode), so a second look at a file that was
not written costs one stat, not an open and a parse; a file written in between (an atomic rewrite brings a new inode, an in-place one a new time or size) is read again at once. A read
that fails is never kept: the error is the caller's, as with `json.load`, and the next call tries again.

One case is never kept: a file whose stamp is younger than `FRESH_NS`. A clock that ticks in coarse steps can give two writes of the same size one stamp, so a file written a moment ago may
still change without its stamp moving; it is read again on each call until it has aged past the window, then kept.

The object it returns is shared with every other caller of the same file: a caller that changes it takes a copy first (`copy.deepcopy`).

`derived(name, files, token, build)` keeps what is worked out from several files (and from settings, the `token`) the same way: under the stamps of the files, so it is built again only when one was written. The same
FRESH_NS rule decides what is kept (a coarse clock is the one assumption: a write always moves a file's time by more than FRESH_NS, or its size or inode), and a writer in this process may `drop` it at once.

`read_json_dir(folder)` is for a folder of item files (core/store.py `read_items`), which holds more files than MAX_FILES keeps and whose readers write into what they get. It keeps each file's parse as bytes (`marshal`), so every call hands out a
new object the caller owns, under a stamp that also holds the change time (no program can set it back). It keeps one entry for each file the folder holds now: a removed file leaves at the next call. `read_json_copy(path)` gives one file of such a folder from the same kept entries (service/store.py `_load_open`, the scan of service/wakes.py `wake_rows`, service/member_scope.py `held_names`, service/autospawn.py `started_counts`), and raises as `open` and `json.load` do.
Standard library only: every layer may import it.

## frontdoor_config.py

The `[frontdoor]` table, read and judged in one place.

The front door (`stackshot/frontdoor/`) is a separate program: one MCP endpoint over several boards and a brain, behind a reverse proxy that
tells it who is calling. Its settings live in the instance's config file, in the table `[frontdoor]` and one `[[frontdoor.backends]]` table per
board or brain. Nothing else reads them, and an instance that does not run the front door has no such table and is told nothing.

```text
settings, problems = parse(cfg)
```

`settings` is what the front door runs with (always a value: a key that is missing or wrong reads as its default, or as empty when it has none),
`problems` is one line for each thing a person should fix. The same lines are the front door's config notes (`notes`, which the start and
`doctor` print with every other note) and what it says when it refuses to start (`blocking`): a front door without an identity header, a members
file or a usable backend serves nobody, so it does not start; a backend entry that is wrong is left out and the others are served.

The values are text and numbers only: this module opens no file and no network connection (the files are read by `stackshot/frontdoor/config.py`),
and imports nothing but the config module, so the server and the clients that load the config do not import the front door.

## frontdoor_files.py

What the front door and a board behind it read: a secret file and the members.

```text
read_secret(path, ...)   -> the one value in a secret file, or FileError naming the path and the reason (never the content)
read_members(path)       -> {member: [backend names]}, read at each call
members_file_fault(path) -> why the members' source cannot be used as it should ("" when it can), whatever the last-good copy holds
members_fallback_age(path) -> None when the source is read, else the age of the last-good copy that stands in for it
read_member_records(path) -> {member: Member} the same members with each one's aliases and sign-in addresses, no name or address in two members
```

The members come from the registry database when the config has a `[registry_database]` table, and from the members file `path` when it has none (`registry/connect.py: configured`). With a
database, `path` only names which registry the last-good copy is of: the file is never opened.

A secret file is read through one opened descriptor, as a brain's `secret_file` is (`projects/brains.py: secret`): it must be a regular file, private
to its owner (a file group or others can read is refused, the one wording of `core/config.py: secret_mode_text`), at most MAX_BYTES, text whose first
non-empty line is the value, with no control character and at least `min_len` characters. Nothing it holds is ever put in a message or a log.

The readers are in core/ because both ends use them: the front door (`stackshot/frontdoor/config.py` re-exports them) and a board behind it
(`core/behind_door.py`: the board's copy of the signing secret, and its members read from the front door's members file).

## frontdoor_identity.py

The caller's identity, signed by the front door for a backend and checked by the backend (a board).

The front door learns who is calling from a header its reverse proxy sets after the sign-in check. It then calls a backend with its own credential,
which says nothing about the caller, so it adds the caller's identity as a second header the backend can check: the identity and the time it was
signed, under a keyed hash (HMAC-SHA256) of a secret the front door and the backend share.

```text
value = sign(secret, "alice")           "v1.<identity, base64url>.<seconds since the epoch>.<hex of the hash>"
verify(secret, value)                   "alice", or None when the value is missing, malformed, altered, signed with another secret, older than
                                        `max_age` seconds, or dated more than MAX_FUTURE seconds ahead of the verifier's clock
```

Pure functions of their arguments: no file, no clock but the optional `now`, no import outside the standard library. The secret is bytes the
caller has read from its file (`core/frontdoor_files.py: read_secret`); a value that fails to verify is never explained, so a caller learns nothing
about which part was wrong.

This module is in core/ because both ends use it: the front door signs with it (`stackshot/frontdoor/identity.py` re-exports it under its old name) and a
board verifies with it (`core/behind_door.py`); the board server imports nothing of `stackshot/frontdoor/`.

## frontdoor_signin_config.py

The `[frontdoor_signin]` table, read and judged in one place.

The sign-in service (`stackshot/frontdoor/signin.py`) is a separate program: the target of the reverse proxy's `forward_auth`. It asks a board who a connector's bearer token is
for (the board's `GET /frontdoor/verify`), maps the address the board names to a member of the front door's members file and answers the proxy with the identity the front door
trusts. Its settings live in the instance's config file, in the table `[frontdoor_signin]`. Nothing else reads them, and an instance that does not run the service has no such
table and is told nothing. `board_name` names the first board, so an agent key's answer can be checked against it.

```text
settings, problems = parse(cfg)
```

`settings` is what the service runs with (always a value: a key that is missing or wrong reads as its default, or as empty when it has none), `problems` is one line for each
thing a person should fix. The same lines are the config notes (`notes`, which the start and `doctor` print with every other note) and, for what the service cannot start
without, what it says when it refuses to start (`blocking`).

The values are text and numbers only: this module opens no file and no network connection (the files are read by the service), and imports nothing but the config module.

## frontdoor_splitter_config.py

The `[frontdoor_splitter]` table, read and judged in one place.

The splitter is a Caddy reverse proxy on the board's machine that takes the port the board listened on before it moved behind the front door: a call to
the MCP path is checked by the sign-in service (`forward_auth`) and goes to the front door, everything else goes to the board. `install.sh units`
renders its unit and its Caddyfile (`units/stackshot-splitter.*.in`) from these settings, and `stackshot/frontdoor/splitter.py` holds the unit to
them at every start.

```text
settings, problems = parse(cfg)
why = blocking(settings, cfg)       # why the splitter is neither rendered nor started ([] when it is)
fill = values(settings, cfg)        # what the two templates are filled with; call it only when `why` is empty
```

The one thing these checks protect is the board's port: a splitter whose port is the one `[server] port` gives the board is never rendered and never
started, so a config that was put back after a switch cannot let the splitter take that port again, after a reboot either.

The values are text and numbers only: this module opens no network connection, and imports nothing but the config modules and the board names (core/board_addresses.py reads the one small file of the boards' names, beside the members file).

## ghbudget.py

The one hourly ledger of the GitHub calls this host makes with its token.

One `gh` token on the host serves everything and GitHub gives it 5,000 REST calls an hour. Before this module only the mirror's writes
were counted, in memory (ghsync.GitHub._writes), so a restart forgot them and nothing counted the reads: the runners page, the side
panel, the merged-PR checks, the comment reader, and anchor-hub, which is a service of its own and calls `gh api`. Now every one of
them goes through this ledger:

```text
<state>/github/budget.json   {"w": [epoch, …], "r": [epoch, …], "by": {"w": {caller: [epoch, …]}, "r": {…}}}  the calls of the last hour, one stamp each
<state>/github/budget.lock   flock(2) guards the read-modify-write, so the server and anchor-hub (two processes) share it
```

The shape is a locked state file, not an in-process queue, because anchor-hub cannot reach the server's memory and a socket would be
a second service to keep up; the same file also survives a restart, which the old in-memory deque did not. It is deliberately the
same kind of thing as ratelimit.json: a small file under `<state>/github`, written by temp file and rename.

Two caps, one ledger: writes (`[github] hourly_budget`, 250) and reads (`[github] read_budget`, 1500). A write over its cap sleeps in
ghsync's paced queue until the oldest stamp of the hour expires; a read over its cap is refused at once with the seconds until it
would be allowed (GitHubBudget in ghsync, RunnersError in runners.py, an error in anchor-hub's gh()), because a page or a poll cannot
sleep for minutes: its caller degrades or tries again at its next pass. A 304 (a conditional read answered "unchanged") is never
counted, as GitHub does not count it either; neither is a call that never reached GitHub (no network) nor GET /rate_limit.

Who made a call: every call may carry a caller tag (one of CALLERS: which part of stackshot asked), given as `caller=` to note() and take(), or
for a block of code with `with tag("step_proof"):` (a thread's tag, which the GitHub client reads when its request names none). The tags are
kept beside the stamps, in the optional "by" key, so "w" and "r" mean what they always did and an older reader or writer of the file ignores or drops "by"
without harm. A call with no tag, an unknown tag, or one an older process made is "other": by_caller() counts it as the stamps of the hour that no
tag claims, so the per-caller counts always add up to the totals. Nothing here changes what a cap counts.

Never raises: a ledger that cannot be read or written falls back to the process's own memory for that call (the pre-ledger behaviour).

## interp.py

Start a stackshot script as a child process even when the interpreter this process runs on is gone.

stackshot.service, anchor-hub.service and the audit timer run `uv run --project <checkout> --locked stackshot <program>`, so `sys.executable` is
`<checkout>/.venv/bin/python` (the project environment; a script run on its own, with `uv run --script`, has one in `~/.cache/uv/environments-v2/<name>-<hash>/`).
A clean-up of that environment deletes it under a running
process: the process keeps going (its interpreter is loaded), but every child started as [sys.executable, "push.py", …]
fails with "[Errno 2] No such file or directory: '…/bin/python'", and the notice is not delivered.

`resilient(argv)` takes the argv of such a child, `[interpreter, script, *args]`, and returns it unchanged while the
interpreter exists (the fast path: one os.path.exists, no process). When it is gone it returns the way the unit runs the
script instead, `uv run --quiet --no-project --script <script> *args` (no --locked: push.py has no lock file, and uv warns on stderr then) (uv found on PATH or at ~/.local/bin/uv), or, with no uv, the
system python3 (every script started this way, push.py, is standard-library only). With neither, argv comes back unchanged
and the child fails as before: the callers already turn a failed start into their undelivered / queued record.
`interpreter_status()` is the cheap self-check for /healthz. Standard library only.

## invites.py

Registrations: a Google address an admin lets in to a board behind a front door, kept as an entry of the front door's members file.

Where the board is shared and `[behind_frontdoor] brains` lists `<board>-brain`, the entry gets that name too (`_brain_of`), and removal takes it back.

An entry the board writes carries `invited`:

```text
"new@example.com": {"boards": ["main"], "emails": ["new@example.com"],
                    "invited": {"by": "alice", "at": "2027-01-02T10:00:00+09:00", "google_sub": ""}}
```

The front door, the sign-in service and the board read it as any other member, so removing it refuses the next request. What only an invited entry asks for is
checked by the board, which is the sign-in server: the Google sign-in has to report the address as verified, the first one records the Google account's id
(`sub`), and every later one has to be that account (`admit`; the words for a refusal are `frontdoor_identity.REFUSALS`). Taking an address off its last board writes `cut_off` into `invited`: every web session and
connector sign-in made until then is refused for good (`signed_out`, `session_standing`), and the entry is kept, on no board, so a later registration or removal does not lose it. An address taken off one of
several boards stays signed in for the others; giving it that board again writes the cut-off (`_given_back`), so nothing made before reaches it. A members entry without `invited` is not touched by anything here, and a board with no
`[behind_frontdoor] members_file` is not affected at all.

An invitation nobody has joined ends `DAYS` days after an admin last sent it (`invited.at`, which registering the address again, or adding a board to it, sets anew):
from then on `admit` refuses it as `expired`. One with no recorded time counts from the day this board first ran the rule (`live_since`). Once an account has joined,
the time says nothing.

The check holds for any invited entry of the members file, whether or not this board registers people. Registering is on only with `[invites]`:

```text
admins    the members (their names in the members file) who may register and remove an address. Missing or empty: off, and the board has no `invite` tool
mcp_url   the address an app adds as its MCP server (default: [auth] base_url followed by /mcp)
```

and only on a board that can enforce the above: `[auth] mode = "google"` with an https base_url, and `[behind_frontdoor]` members_file, board_name and
verify_secret_file (the board the sign-in service asks). `notes` says what is missing. Calling `invite` through the front door also needs `[behind_frontdoor]`
identity_secret_file, which is not checked here: without it the board takes the call as the account of the door's own credential. See docs/front-door.md, *Inviting a person*.

Every change of the members file is made under a lock, as one rename, and never one that loses part of the file (a name written twice) or makes it too large to read.
With a `[registry_database]` table the entries are the registry database's, read from it or from its last good copy and never from the file (`_document`); a change is made in the database first
and the file is rewritten from it afterwards (`_change_database`).

## lanes.py

The names of the fleet tool's lanes, read from the tool's own setting and never spelled in stackshot.

The fleet tool (sala) names each lane by a code (`subscription-1`, `api`, `aws-platform`) and shows it by a display name; it renames a lane by
changing the display name or by giving the lane a new code and keeping the old code as an alias. stackshot never writes either the plan name of a
lane or its display name in its own text: it reads them from the tool's lane-names file, so a rename on the tool's side reaches the board with no change here.

The file (written atomically by the tool; the same text comes from `sala lane names --json`, which stackshot never runs on a request path):

```text
~/.local/state/salamander/lane-names.json       (STACKSHOT_LANE_NAMES in the environment names another file)
{"lanes": [{"code": "<code>", "display": "<display name>", "aliases": ["<an old code>"]}, {"code": "api", "display": "<display name>", "aliases": []}, ...]}
```

Every lane is listed, `aliases` is [] for a lane with none. The file is read again when its modification time or size changes, never otherwise (no
read per call). A file that is missing, not JSON or not that shape is no data: a lane word is then taken as the code it is (after the fixed words
below), a display name is the code, and one line on standard error says so, once for each state (a file that becomes readable and breaks again says so again).

`code(word)` is the one comparison: the lane's code for a word that is its code or one of its aliases, else the word as written. Every comparison of
two lane words goes through it, so an old word and the new one are one lane. `display_name(word)` is the name to show. `shown(word)` is the code with
its display name beside it, for a line that names the lane to a reader who may not know the code.

FIXED_ALIASES is a floor of old lane words, and it is read BEFORE the file: each old word with the code it became. So a stored lane check or a lane record written before a rename reads right while the file is missing (the
tool's release and its file arrive separately) or older than the rename, and a file that still lists an old code as a lane does not split one lane in two: that row is
read as the lane the floor names (listed under the new code, its display name kept). The floor holds codes only, never a display name; the file alone says what a lane is
called. A word the floor does not name is the file's to resolve (its codes and aliases), else it is the word as written. FALLBACK_CODES is the floor's codes and the plain
codes the tool has always had, for a message that must name valid lanes while the file is missing. Pure of the server and the store.

## members.py

The one reader of who the members of this board are.

Every other module asks here; none reads `[instance] owner`, `[instance] owner_aliases` or `[auth] allowed_emails` for a person's name, aliases or
sign-in addresses. The list is built from, in this order:

1. `[[members]]` in the config: one table per person, `name`, `aliases` (a list), `emails` (a list of the Google addresses that sign in as that person) and `agents` (a list of the sessions
   that act as that person, one that sends as them for example; every other agent is the board's), `github` (the login that person comments from on GitHub) and `slack_command` (the command
   that posts that person's urgent rows; the shared `[for_you] slack_command` when none) and `admin` (true for a person who runs the board: `admins`; none written = the first member alone) and `personal_board` (the name of the person's own personal board; none written = "");
2. else the old keys, as a list of one person: `[instance] owner`, `[instance] owner_aliases` and `[auth] allowed_emails` (all the addresses are that person's);
3. else the placeholder, one person called `the owner` with no alias and no address (the board says so at its start).

A board behind a front door that sets `[behind_frontdoor] members_file` reads none of the above: its people are the members the front door's file lists for it (`core/behind_door_members.py`),
each named by the identity the file gives it (its key), with the aliases and sign-in addresses the file gives it (a key written like an address is its own address), in the file's order, read at each call; a file that lists nobody for the board, or cannot be read, leaves
the placeholder, which no address matches.

One exception, for what a name means (`naming`, behind `names`, `names_cf`, `person_of` and `opener_person`): on a machine where that members file is not there at all, a line of
text is still read against the configured `[instance] owner` and `owner_aliases`, so the owner's steps are recognized where only the board's text is read. Whatever asks one of
those four reads the owner there, the writers' rules among them (`members.is_member`, `model.norm_who`: whether a mover or a step is the owner's, and the spelling a mover is
stored with). The same holds on a box that does not hold the registry database the config names and lists nobody (`behind_door_members.registry_elsewhere`), where `config.owner`
names that owner in text too (`prose_name`). Who is a member (`members`, `first`) and which address signs in (`person_of_email`) stay with the file: absent means nobody.

The answer is built from the config as it stands: a suite or a reload that changes the inputs is read at the next call. The name is the key a person is
stored under (a mover, a tick, a hand-off): unique without regard to case, and a restart-only setting like the old key it replaces.

What this module answers is who the members are, and nothing about a session, a cookie or a role: the sign-in lives in web/auth and only asks
`person_of_email` whether an address belongs to a person. The source of the list is one function (`build`), so it can move from the config to a
shared directory without a caller changing.

## passmemo.py

What one pass of the minute set works out once.

A pass looks at every open item, and a look at one item asks for things that do not depend on the item: every session's role, the session registry, the fleet's session rows. Asked again
for each item they were recomputed from the files each time, which was most of the minute set's work. Inside `scope()` such a value is computed once and handed to the rest of the pass.

```text
with passmemo.scope():                  # the runner opens one around each tick; a pass called on its own opens its own, and so does a read that looks at every open item (service/client_reads.py)
    ...
    roles = passmemo.once("roles", build, stamp=files_stamp)
```

* The memo belongs to the thread that opened the scope and ends with it, so nothing outlives a pass. Outside a scope `once` just calls `build`, as before.
* `stamp` (a function) is asked at every lookup, before the value is built or reused: a value is reused only while the stamp is the one it was built under. A value that reads files gives the
  files' stamps (`filecache.stamp`), so a file written in the middle of the pass is seen by the next call. A value that reads no file leaves it out and holds for the pass.
* A scope inside a scope is the outer one. A thread started by a pass has no scope and works as it did.
* One update write (service/update.py `update_item`) and the reply of one `get` (web/tools/get.py) open a scope too: the contact and role lookups of the call share one build of the board roster.
* The client API's requests that go over sessions or names and only read (and the checks of `ack`, `drain` and `poll`) open `drawing`, inside which the roster's inputs are looked at once. The roster itself is kept for the process until one of them
  changes (projects/project_registry.py `roster_held`).

Standard library only: every layer may import it.

## personal_boards.py

Which members of the members file still lack a personal board, and the settings of the verb that makes one (`stackshot board-personal`, cli.py).

A person's own board (`[board] kind = "personal"`, the person its only member) is made by the owner running that verb, never on a request path: signing in only notes in the access log that a board is
due (`personal_board_due`, core/invites.py). This module decides who is due and which port a new board takes. It makes nothing: the board itself is made by core/board_create.py, the one creation path.

The choices that are the owner's are settings of `[board_create]`, each with a default that makes nothing appear by itself:

```text
personal_port_base   the port numbers above it are the ones a personal board takes (unset: the verb refuses and says so)
personal_accounts    "signed_in" (the default): a member counts once an account has signed in with their address; "registered": every registered address counts, even before the first sign-in
personal_job         true: the fixed job `stackshot personal-boards` (core/personal_job.py) makes them with no hand step (unset: it makes nothing)
personal_spend_cap_usd_per_day, personal_backup_destination
                     that job's daily spend cap (default 10) and backup destination (a short name, in the board's brain record)
```

`missing` reads the members as the members file holds them (`frontdoor_files.member_pairs`) and the boards as (name, kind) pairs (`kinds_in`): nothing else.

## personal_job.py

What `stackshot personal-boards` does beside making the boards (cli.py cmd_personal_boards), so that a new personal board needs no hand step.

```text
lacks(cfg, settings, mine)                    one line per setting or piece that is missing; the job makes nothing while there is one
pending(boards_dir)                           {member's address: board} of the boards made and not finished: the job resumes these instead of making a second board
no_addresses()                                a context in which nothing written to stdout, stderr or the access log's journal lines holds an email address (the job's unit logs all of it)
shown(member)                                 a member's key as it may be written: an address is cut to the name before its @
finish_all(config, settings, mine, checkout)  finish every board whose folder holds board_create.PENDING -> how many did not finish
```

Finishing a board: link, enable and start its three units; append its two front door entries to the config file; restart the front door (only one that runs); where the config has a
`[frontdoor_signin]`, name the board's token check in `board_verify_urls` and restart the sign-in service (only one that runs); and, where the config has a
`[frontdoor_splitter]`, run `install.sh units` so the splitter serves the board's web address; write the brain record; remove PENDING. Every step can be run again, so a board that failed
part way is finished by the next run.

## readonly.py

The read-only mode of a warm standby copy.

A second stackshot runs warm on another machine. Its board store is a copy of the live one, copied again every few minutes, so it
must never change anything of its own: a write there would fork the board. This module is the one place that knows whether this
process is that copy, and what a copy may not do:

```text
is_read_only()      the one answer, read from the environment once at start (below)
REFUSAL             the one sentence every refusal carries
ReadOnlyError       raised by guard() and by the backstop; a PermissionError, so code that tolerates an unwritable disk tolerates it too
guard(what)         called at the top of a write: raises ReadOnlyError on the standby, does nothing on the live instance
```

The rest of what a copy does lives in two modules of its own, so an edit to one picks only the suites that read it. Both import
this one and this one imports neither, so a caller names the module that holds what it calls:

```text
readonly_backstop.py   install_backstop(): an audit hook that refuses any file write under the instance's own directories
                       (store, repo, brain, state ...) and every git command that writes
readonly_standby.py    data_age(), healthz_line(), healthz_json(), banner(), with_banner(), standby_hook_server(): how old the
                       copy is, what /healthz and every page say on it, and anchor-hub's 503 port
```

Why an environment variable and not a key in stackshot.toml: the store and the config are copies of the live box's, so a key there
would travel with the copy and promote or demote the wrong machine. The switch must belong to the standby machine itself, so it is
set where only that machine's own files reach (a systemd drop-in: `[Service]` / `Environment=STACKSHOT_READ_ONLY=1`). Promotion is
removing the drop-in and restarting. docs/read-only-standby.md has the whole procedure.

## registry_snapshot.py

The last good copy of the board registry, kept so a registry that goes missing or unreadable does not take sign-in down, and what the log says when it is not the source.

```text
serving()                this process serves: only such a process writes snapshots (a tool that only reads the registry never writes into the state directory); is_serving() asks
keep(kind, path, text)   remember `text` as the last good content of the registry at `path`; never raises
last_good(kind, path)    (text, age in seconds) of the snapshot, or None when there is none, it is unreadable or it is older than the maximum age
max_age()                the maximum age in seconds (`[registry_snapshot] max_age_seconds`, default three days; 0 turns the snapshots off)
database_answered(kind, path, text)       the registry database answered: keep its content as the copy
stand_in(kind, path, state, parse, quiet) the database did not: its copy, or None when the read is refused; either is logged when it starts
say_once(level, message) log `message` the first time only
```

There are two sources of a copy, never mixed: with a `[registry_database]` table the copy of the database (kinds "members-db", "addresses-db"), without one the copy of the files
(kinds "members", "addresses").
A snapshot is one JSON file `{"saved_at": <epoch seconds>, "text": <the content>}` under `<paths.state>/registry-last-good/`, named by the kind and a hash of the registry file's real path (two
registries on one machine never share one), written mode 0600 as one atomic rename. It holds the same addresses the registry holds, so it is as private as the registry files are, or more.
`saved_at` is the time of the last good read, so the age says how long the source has been unusable. In a process that serves (`serving()`), a good read rewrites the snapshot when the content changed and re-stamps it at most
once a minute otherwise. The tolerant readers (`frontdoor_files.read_member_records` and `read_members`, `board_addresses.stored`) fall back to `last_good`; the writers' reader
(`board_addresses.read_strict`) never does. No snapshot is ever written or read when the state directory is not configured or `max_age_seconds` is 0.

## release_running.py

A release that runs on one box, told to the box the server runs on (`[release] deploy_ssh`).

The server reads a running release in two places: audit/busy_hold.py (a hold on an item is refused while a release tied to it runs) and web/ui/releasing.py (the board's Queued for release label). release.sh's own signs of
one, its user unit and its log, are on the box release.sh runs on. With `[release] deploy_ssh` set that is not the server's box, so the release says it runs, over the same ssh:

```text
release.sh --run    `beat`, in the background: one entry now and one every --every s, `ssh <host> '... release_running.py put <n>'` with the entry on standard input
release.sh's exit   `end`: the same call once, the entry marked ended
```

An entry (JSON) is `{"stamp": nanoseconds on the sending box, "ended": bool, "age": seconds since the release's log was written, or null when it cannot be read, "tail": the end of that log, "events": the end of the events file beside it (pr-<n>.events.jsonl, "" with none)}`. On the server box it is the file
`<state>/releases/running/pr-<n>`, with one more key the server box adds as it stores it, "first": when this box first saw the release (epoch seconds, its clock; started() lists them):
  - one file a release, so no release writes over another's;
  - it counts for EXPIRE_S after it was written there, by that box's clock, so a release that died without a word holds nothing for long;
  - it replaces an entry that still counts only with a newer stamp: a beat that arrives after the release said it ended (a connection given up and finished late) changes nothing;
  - the log's age travels instead of its time, so the two boxes' clocks are never compared: the log was written `age` before the file was;
  - "first" is kept from entry to entry while the release runs (a file is replaced by each beat, so its own times say only the last one), and starts again for an entry that follows an ended one or an expired one.
A box whose config leaves deploy_ssh unset is sent nothing and has no such folder: its readers see its own units and logs only.

Run by path from release.sh (standard library only):

```text
release_running.py beat <pr> <log> <host> --parent PID --every S --limit S    send for as long as the process PID is this one's parent
release_running.py end <pr> <log> <host> --limit S                            send the ended entry once; exit 1 and one line when it was not stored
release_running.py put <pr>                                                   on the server box: store the entry on standard input
```

An entry also carries release.sh's queue (the numbers running or waiting for a slot), so the server box reads a pull request queued there by hand or by the feeder as queued (`queue_told`).

The release feeder (the job that runs `release.sh queue` for the pull requests that are ready) uses the same channel to say which ones it will queue by itself, so the green pull request pass
(service/green_tick.py) and the hourly audit do not ask a person to. After each run of a repository it pipes `{"<pr number>": "<head sha>"}` into

```text
release_running.py waiting <owner/repo> --limit S                             replace that repository's list (over ssh when [release] deploy_ssh is set, else here)
```

The list holds every pull request the feeder will queue with nobody's help (eligible, or waiting for a scan or a slot) and no other: one it holds, or any while the queue is paused, is left out. It is the
file `<state>/releases/feeder/<owner>__<repo>` on the server box, `{"stamp": nanoseconds, "waiting": {...}}`, and it counts for FEEDER_EXPIRE_S after it was written there, so a feeder that stopped silences nothing for long.

## requestlog.py

The server's request log, one JSON line per HTTP request, kept as rotated files, and the reader the summary command uses.

The files are `<state>/requests/requests-YYYY-MM-DD.jsonl`, one per UTC day. A line is a request, or a server event:

```text
{"ts":"2026-11-22T09:36:53.123Z","method":"POST","route":"tool:update","status":200,"ms":41.7,"bytes":812,"caller":"my-session"}
{"ts":"...","method":"GET","route":"/client/items","status":500,"ms":3.2,"bytes":21,"caller":"anon","err":"KeyError at stackshot.web.routes.x:handler:42"}
{"ts":"...","kind":"start","pid":123,"head":"abc1234","mode":"inline"}              the server came up
{"ts":"...","kind":"stop","pid":123}                                                the server went down cleanly
```

`ts` is when the request finished (UTC, milliseconds); `ms` is its whole time, from the first byte in to the last byte out. Nothing of a request's content is kept: no query string, header, cookie, token, body or address
(web/requestlog.py decides what reaches this file; this module writes what it is given).

Retention: at the first write of a day (and at the start) every finished day's file is gzipped to `.jsonl.gz` and a file more than KEEP_DAYS days old is deleted, in a thread of its own, so a request never waits for it.
A write that fails never fails the request: one line on stderr, at most once in ten minutes.

Stdlib only; the clock and the directory are arguments, so a test runs it with a fake clock.

## retired_inputs.py

The old item-state inputs of the create and update tools and of the client API, and the refusal a caller that still passes one gets.

An item stores alive or waiting directly now (the item model: docs/design), so the inputs that moved an item between the seven old state words no longer exist:

```text
state, clear_state   the word an item stood in, and its removal
party, chase, end    what a state carried: who is waited on, the day to chase, the end day of a check
proof                what proves a checked item works
chase_note           one logged follow-up on a relay or anchor wait
```

They are gone from the tools' signatures, so a client's cached schema could still send one; the server's middleware (web/middleware.py _RetiredInputs) reads the call's arguments before the tool does and refuses
one with a ToolError that names what to pass instead. A call is never silently let through and never reaches the tool's own argument check (which would answer with a bare "unexpected argument").
`step` and `supplies` are not here: they have no home in the new model yet and stay as they were.

Pure: no server import, so the middleware, the client API's route, client.py and the tests share one copy of the words.

## roster.py

The roster of a board's agents, one place that says which agents a board has, which of them are front, and what each does on which project.

Agent membership is the project record's (`projects.<prj_id>.agents` of `<store>/project-record.json`): a page's front matter gives nobody membership or a front flag. There is no per-board list. This module reads the
record, the page registry (page keys, statuses and keeper marks) and the other boards' `roles-own.json` (core/boards.py other_roles) and merges them: where the stores differ the roster says so (a `Drift` line) instead of choosing one silently. It is S1 of the board-roster migration: the read side only. The readers named in the migration plan will move onto it, stage by stage; so far `projects/roster_read.py` (the loader and the
with-fallback calls), the `get roster` client verb, the writer of roles.json (projects/project_registry.py `_roles_sync`) and the front, lead and builder lookups of `anchors/anchors.py` read it. It is published as `<state>/roster.json` (projects/project_registry.py `_roster_sync`) and reported (tools/registry_report.py `--roster-drift`).

The data shape:

```text
Entry       name, board (the one board the agent is on), kind, front, projects (one Membership each), aliases (old names of the agent)
Membership  project (the page key, else the permanent id of a pageless project), id, front (the agent is a front agent of that project), roles (any of lead, builder, keeper)
kind        "surface"  the agent is not a sala session (the record names a surface other than sala: a Slack agent); never a "user" agent, whatever its front flag
            "user"     a front agent on some project: the one a person talks to
            "project"  every other agent: background on every project it is listed on
front       the agent is front on at least one project (front over back, as anchors.session_roles keeps one role per name)
roles       `keeper` is the record's keeper flag or the page's keeper mark. `lead` and `builder` are read ONLY from the stored `role` of the record's agent entry (`front`, `lead` or `builder`, written by the record's own verbs); an agent with no stored role has none and lead_of and builder_of pass over it. `lead_of` answers the stored `lead`, else the stored `builder` (a project's lead is its builder: the old lookups named one agent for both); the entry's roles stay as stored. They are never derived from mandate wording or from the order of the map
```

Drift kinds (each line names the agent, the board and what differs):

```text
keeper-differs    the record flags one agent as the keeper and the page's `keeper:` line marks another of the record's agents
role-missing      the record's entry for the project lists the agent and stores no `role` for it (never guessed: the migration or `agent-role` stores it)
board-conflict    the agent is on this board and on another board (each other board's `roles-own.json`); this board's entry stands, the first other board's otherwise
```

Membership rule (the one project_registry._overlay lays on the page rows, so the old lookup of a project's agents and the roster agree): a record entry's `agents` map gives the project's members alone and each one's front or background flag. A project whose entry has no `agents` map, or that has no entry, has no member.

Project-less rule: an agent with a board and no project is in no list above; the caller hands its name in (`loose`) and it gets an entry on this board: background, on no project.

Board-membership rule: the agent the board's record names as its front (`fields["front"]`, core/board_fields.py) is a member of the board whatever the lists say: with no list naming it anywhere it gets an entry of its own: front, a user agent, on no project. The one it names as that front's back agent (`fields["back"]`) is a member the same way: with no list naming it, background (kind `project`), on no project.

A record entry whose status is archived, and the page of one, is left out.
Page-key rule (`Roster.projects`): the roster lists every non-retired page key of the page registry it is given, sub-pages and agentless pages included, each with exactly one board: the board that holds the live (not retired) record of the key's top-level
project (the first two parts of the key: `projects/alpha` for `projects/alpha/notes`); where no board holds one, the board whose agent names the key or its top-level project in that board's own roles else this board. A key two boards hold live records of goes to this board, else to the first other board by name; a record that is retired is no board's. A key whose top-level project is retired (its record
on any board, or its page's status, with no live record anywhere), or whose own page is retired, is not listed. A caller asking which board holds a page key looks it up exactly and walks no ancestors. The other boards' records come in as `other_records` (core/boards.py `other_records_by_board`).
Pure: the functions here read no file, no clock and no config; the caller hands the data over. Stdlib only.

## runner.py

The minute set's one thread and one lock.

The clocks that end waits and move work along run in one thread, the `Runner`. With `[runner] process = "unit"`, the default, the separate process `stackshot minute` runs it; with `"inline"`, `server._start_background` starts it in the server. They used to run in two
threads of their own, a wake loop (the watchers' pass and the anchor pass, each at its minute) and a 20-second fleet watch; those shared nothing but the board and
ran in no order the code could state: a done check could run before the event wait that would have ended it, and a hand-off tick before the pull-request wait it
depends on. The ticks run in this order, each in its own try so that one that raises never stops the next:

  1. settle   the events that end a wait: the watchers' pass, the anchor pass, the phase sweep (the stored phase and waits_on brought up to the clock), the event waits, the done check, the step proof
  2. handoff  the hand-off tick
  3. answers  a decision answer nobody acted on goes to its keeper
  4. fleet    the fleet's clocks (registry sync, clients, pilot fallback, stall, hand-back), the wait-loop walk (items that wait on each other), then the publish
              when the fleet files changed
  5. tenmin   the ten-minute set, right after the minute set in the same round: the filing pass (is each item filed in the right state?), the dates pass
              (the For you list's due-date look, and items whose wake has passed with no write since), the wake catch-up (the watchers' pass without its due-wake gate) and the audit tick
              (the hourly audit line, then the idle hand-over)

A tick is the existing server function, called as it is; its own interval gate (the done check's minute, the stall pass's `every_seconds`, the for-you
list's five minutes) is still its own, so what a tick does is unchanged. What the runner owns is the order, the one thread, the one lock and the record of
what ran.

The pace is one minute. A tick is either `paced` (the fleet's clocks: one round every `PACE` seconds, the pause measured from the end of the last paced
round) or `event` (the watchers' and the anchor pass: a round when the wake event is set, when the wake wait ended (until the
earliest wake, at most 60 s), or in every paced round). The last part is what keeps the order whole at the minute: a paced round always starts with the
watchers' and anchor passes, so the done check, the step proof and the hand-off tick never look at the board before the passes that end a wait have. A wake
event or a wake that falls due between two minutes runs the two event ticks alone, so a wake still fires at its minute. The loop wakes at the earliest of the two.
`PACE` is the runner's only cadence knob.
The ten-minute set runs in the first paced round after the start (so a restart never delays it), then in the first paced round after each tenth minute (`TEN_PACE`), right after the minute set in that round; a late round runs the set once and the next one is the next tenth minute, so the set never drifts and never runs twice to catch up.

`stalled(now)` says whether the last completed round is older than `STALL_AFTER` (3 minutes): the server's watchdog thread asks it every minute and tells the builder once per stall. `current` names the tick running now.

Two files let a runner in another process work the same way (core/runner_files.py): the wake file (`wake_stamp`: the loop waits in slices of `SIGNAL_POLL` and a change of what the callable returns ends the wait, as the event does) and the status file (`beat`: called with
the runner's record at the top of each loop iteration, at the start of each tick and at the end of each round, so the heartbeat is at most one tick old). Both are optional and injected: a runner built without them is the runner it was.

Pure standard library (and `core/passmemo.py`, which is too: each tick runs inside a pass memo, so what it works out once for all its items is not worked out again per item); the server builds the tick table (it owns the functions) and passes in what the runner must ask it: whether the board is held by the
migration's pass (`holding`) and how long the runner may sleep between event rounds (`wake_wait`).
