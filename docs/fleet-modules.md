# Fleet modules: the module notes under `stackshot/fleet/`

What this page covers: the module notes of the modules under `stackshot/fleet/` that deal with machines, sessions and inboxes. Back to the [README](../README.md).

## fleet/clients.py

What the server knows of machines and sessions from its own clients (the
design doc).

A session registers itself (its SessionStart hook → POST /client/register) and each machine's puller reports, with every
poll, the sessions that are live on that machine (POST /client/poll): that poll is also the machine's sign of life. The
server keeps both as its own state (`<state>/clients/state.json`) and materialises them in the shape every reader already
knows — `<letter>/{machine,sessions}.json` under `<state>/clients/fleet/`, the shape the fleet state had before it. `config.fleet_dir()`
points the readers there, so the server, the hub, the renderer, the version tracker and the pane gate read one view. The
view holds the server's own clients alone: the fleet-state store and the merge with it were removed in an earlier change (a session's
link excepted: it is the fleet tool's, see "Session links" below).

machine.json   {letter, fleet, claude, checked, master, `master_session`, online: {ok, since}, source[, setup, updates, stackshot]}   (below)
sessions.json  {uuid: {name, url, seen, machine[, `previous_name`, `renamed_at`, status, gone, sleeping]}}   (url: the fleet tool's link, below; sleeping: the mark of a sleeper, below)
The files are rewritten only when a fact changes (the times alone never do it), because a new mtime republishes the board.

Identity apart from presence (without it a pane relaunch would leave the board drawing owners as raw
transcript ids or the CLI's placeholder name, without their link). A session's
identity — name, machine, `previous_name` — stays on record and in the view with no time limit; only its presence
expires: a session its puller stopped reporting (or, on a machine with no puller checking in, one with no sign of life
for `session_ttl_hours`) is marked `gone` and stays as it was last seen. Readers tell the two apart through fleet.py
(running / present / `by_name`): for GRACE = `online_minutes` a gone session is still expected back under the same id (a pane
between its /exit and its resume); past that it is an identity record, never mistaken for a live one, and a live session
reusing its name wins. A record gone longer than `session_horizon_days` is forgotten, unless an open board item still
names it as owner (its uuid or its name), so the store cannot grow without bound while the board never loses an owner.
A sleeper is neither: the fleet tool puts a session that has been idle for a while to sleep (its process ends, its pane stays, a line addressed
to it wakes it) and marks its row in the links store below with `sleeping`, the ISO time it went to sleep. Such a session is in no puller's poll,
so a row with a non-empty `sleeping` is kept from `gone`, from the hook TTL and from the horizon for as long as the mark is there, and the view's row
carries `sleeping`; stackshot only reads the mark, never writes it and never wakes anyone. A machine whose store the server does not read says the same of its own sessions in its poll
(`sleeping`, puller 16): that mark is kept on the row of this state, for rows that machine holds alone, and also for a session released to it. A sleeper has no puller to report a rename either: the fleet tool's rename of a sleeping
session republishes its link row under the new name, so the view's row takes its name from that row (`sleeper_names`; the name it held before becomes `previous_name`). When the mark goes the normal rules start from that moment.
A sleeper last reported from a box that was later retired (`[fleet] retired_letters`) would keep that box's letter for ever, since no puller reports a sleeper: where the
agents' box (`[agents_box] ssh`) names a machine of the view that is not retired, such a row is read as that machine's (`sleeper_homes`: in the view, so in every reader, and in
`sessions_on`); the stored record keeps its letter, so a later report from a puller or a hook still moves it for good.
The CLI's own placeholder names (nameSource auto or collision, or a name of its shape "`<os user>-<2 hex>`" whatever nameSource
came with it, before a /rename) never displace a name on record.

Session links come from the fleet tool. A pane's `url` in the
view is the url the fleet tool writes for that transcript id in its own live store, `[client] session_links` (default "": no
links; `<letter>/sessions.json` for every letter there, the shape the stackshot–sala contracts fix): whatever link the tool
gives a pane, or nothing. stackshot builds no session link itself: a session with no row there, or a row with an empty url,
has no link and is named plainly, whatever its bridge does. This brings back a read of the fleet tool's store, the one an earlier change
removed with the fleet-state merge, for the links alone: names, machines and presence still come from the server's own
clients. A missing or unreadable store is logged once and gives no links.
Cloud and Cowork sessions (cse_…) are not in this view: cloud.py keeps their claude.ai links.

## fleet/liveness.py

One clock and one answer for "is this session or machine up, unreachable, or idle-live".

Before this module the question was answered in several places, each with its own copy of the clock: clients.py (is a puller online, is a hook-registered session past its
TTL, is a gone record past the horizon), fleet.py (running, gone for how long, present within the grace, dead after how long), server.py (`_idle_live`,
`_machine_unreachable`, `_session_down`, `_pane_dead`) and `mover_state.py` (what a pane's registry row says, and for how long it has been idle). They now live here and the old
names are the same functions (fleet.running, clients.online, `mover_state.is_idle` … are aliases, kept so a reader and a test that name them still resolve), so there is one definition of
each answer and one place its threshold is read.

The windows, each read at call time so a config reload is live at once, and each its own named function because the callers need different ones (none is unified with another):

```text
    online_window()   [client] online_minutes (10): a machine is online while its puller checked in within this. Also what clients.py calls its grace
    grace()           the same number, named for the callers that mean "a gone session is still expected back": present(), machine_unreachable()
    dead_after()      [client] dead_after_minutes (60), never less than grace(): a session gone this long takes no message (pane_dead); panes come back slowly after a reboot
    session_ttl()     [client] session_ttl_hours (12): a hook-registered session with no puller behind it, quiet this long, is marked gone
    horizon()         [client] session_horizon_days (30): a gone record is forgotten after this, unless an open item names it
```

The answers:

```text
    running(row) / gone_for(row, now) / present(row, now)        presence of one session row (fleet.py's view)
    sleeping(row)                                                 the time a session went to sleep, "" when it is not asleep: a sleeper (its process ended, its pane stays, a line
                                                                  addressed to it wakes it) is never gone, present, never dead for a send (pane_dead) or down (session_down), and
                                                                  not live for idle time (idle_live); only a non-empty string in the row's `sleeping` counts
    puller_online(m, now)                                         a machine's own record (clients state): its puller checked in within online_window()
    machine_online_ok(machine_json)                               the view's `online.ok` as a bool
    machine_unreachable(letter, now, started)                     why a machine cannot be reached now, "" when it can or nothing is known
    idle_live(row)                                                the session is running now (a cse_ session has no row: never)
    session_down(row, stuck, started, now)                        why a session cannot move an item now, "" when it can or nothing is known
    pane_dead(row, now)                                           why a session's row is no pane to send to, "" when it may be one
    pane_row / status / is_idle / idle_since / idle_seconds / idle_for   what the CLI's registry says of an interactive pane on this box
```

Two readers that give different answers on the same row are kept apart on purpose, by the name of the window each reads (see the Disagreements in the pull request that
added this module): a session gone 30 minutes is not `present()` (grace, 10), is "not running" to `session_down()`, and is still a pane to `pane_dead()` (`dead_after`, 60).

Reads files only through fleet.py (imported inside the function that needs it: fleet.py imports this module). No server import, no clock but `time.time()` when a caller passes no `now`.

## fleet/sessions_registry.py

The permanent session id (the design doc).

The fleet tool gives every Claude session one id that never changes (a UUID, the "permanent id"), whatever its name or transcript is, and publishes a
registry of them beside the heartbeat files stackshot already reads (clients.py `session_links`):

```text
  <session_links>/<letter>/session-registry.json
      {"schema": 1, "machine": "a", "written": <ISO Z>, "sessions": {<permanent id>: {id, name, aliases: [...], project, project_key, role,
       lane, model, effort, pane, cwd, state: "live" | "retired", created, retired_at, transcripts: [{id, machine, at, why}]}}}
  Retired rows stay for good. A fresh start of a session adds a transcript to its row; a rename changes `name` (the old one may stay as an alias).
```

Until now stackshot keyed sessions by pane name or by Claude transcript id (item owner, needs, keepers, inbox holds), and a fresh start left
an owner pointing at a finished transcript. This module is the one lookup that turns any of those into the permanent id:

```text
  resolve(x)         a permanent id, a name, an alias or a transcript id → ONE permanent id, or None ("cannot tell"). Never a pick between rows:
                     zero rows, or more than one, is None. For a name or alias, a string that rows both live and retired carry belongs to the
                     live row when exactly one row is live; of several live rows the one whose CURRENT name it is, if only one, else None.
  retired(x)         True when x is a name the registry holds only on retired rows (nobody reads what is sent to it); False on any doubt
  display_name(x)    the current name of the session x resolves to, or None
  delivery(x)        the address the delivery code understands: a permanent id → the session's current name when that name is this live session's alone,
                     else its latest transcript id; anything else as it came
  same(a, b)         True/False when both sides resolve (compared as permanent ids), None when either cannot be told (the caller uses its old rule)
  expand(keys)       the keys plus the permanent id each resolves to (a set; for the keys of a line: it may be addressed by any of its names)
  expand_flag(keys)  the keys of a flag file (a hold or a release list) plus the permanent id of each entry that names its session as it is now: its
                     current name, its permanent id or a transcript id. An old name (an alias, a retired row's) stays just that name, so a hold on it
                     never reaches the session that carries the id under another name
```

A permanent id's last known name is kept in memory (`_NAMES`) across all of that, and `display_name` falls back to it.
The file is read again only when it changes (inode, mtime, size). A file that stops reading (torn, mid-rewrite) is served from its last good
read for up to STALE seconds (30 minutes, counted from the first failed read), then dropped; a file that is missing, or reads but is another schema, is not stood in for. With no
registry every lookup is None, so nothing downstream changes from what it did before the registry existed. Never raises.
The helpers at the end tell a session's name for a reference (`_session_label`), the name a project page lists it under (`_role_name`), the form an item stores it in (`_store_ref`) and whether two stored references name one session (`_same_sess`), and read the heartbeat index by transcript id or by permanent id (`_sessions_index`, `_Index`).
Stdlib only; config.py, fleet.py and liveness.py (and clients.py for the directory) are its imports, the same as anchors.py.

## fleet/session_ids.py

The one-shot migration to permanent session ids.

```text
  stackshot session-ids migrate --dry-run     read-only: say what would change and what would stay, change nothing
  stackshot session-ids migrate --request     ask the server to apply it at its next start (writes the request file, nothing else)
  stackshot session-ids rollback <undo file>  ask the server to put an applied migration back at its next start (same request file)
```

What it rewrites, where the fleet tool's registry (`sessions_registry.py`) resolves the stored value to ONE session: on the OPEN items in the store,
the fields of the FIELDS table below (metadata.owner, mover, then, the session entries of needs, observers, handoff from and to, steps by, and the name that opens a line of next) → the permanent id. decision and external stay as words; a needs
entry that becomes a second spelling of a session already listed is dropped (the first stays). A closed item is the record of its time and is
never touched. `owner_name`, the clocks and every other field stay as they are (a next line is re-keyed in `next_by`, its writer pair kept). roles.json is not part of it: the server's own roles sync writes
its `ids` map. The inbox hold lists (`held-*.txt`, `release-*.txt`) are the fleet tool's files and are not touched either: stackshot reads them in either
form (inbox.py, push.py) and never writes a permanent id into them.

Who writes: never this CLI. The apply runs INSIDE the server, at its start and before it serves a request (`migrations._session_ids_pass` in service/migrations.py), when
`<state>/session-ids-migrate.request` exists. The server consumes the file (also when the registry cannot be read at that start: nothing is done,
and the request is made again once it reads), applies before it starts any writer thread or serves a request, so nothing else writes an item
meanwhile (not every writer takes the item lock, so the lock is not what makes it safe), saves each item through its usual save, and writes
`<state>/session-ids-undo-<UTC time>.json` (gid, field, old, new) BEFORE the first item is touched. A failure is logged and the start goes on.
A rollback is a request too (its file names the undo file): the server puts each field back to its old value where the field still holds the
new one (an item changed since is left, and said so). Doing both through the server keeps one writer of the store and no cross-process race.

A value the registry cannot resolve (a cloud session, a name two sessions carry, a person, an id it does not list) is kept as it is, and the
summary says why. Running it again changes nothing.

Stdlib only; it reads the same configuration as the server and is refused outside the production checkout without `$STACKSHOT_CONFIG`,
as the server is, so a stray run never touches the live store.

## fleet/caller_keys.py

The public keys a caller (the fleet tool) registers for itself, and the list the owner approves.

A caller that holds an Ed25519 key of its own sends the public half to the server (`POST /keys/enroll`, no token). It is kept as a PENDING key and is trusted for nothing. The owner
approves it (by his answer on the board item the server raises for it, or with `stackshot client keys approve <fingerprint>` on the server box); the key then stands in `keys.json`
beside `clients.json`, and the caller may trade a signed claim for a short pass (`POST /keys/pass`, `service/caller_pass.py`). Revoking deletes the entry.

A key that a member's own machine holds is approved with `keys approve <fingerprint> --member <member>`: its entry records the member, and the server holds its passes to what a machine token of
that member may do (`service/member_scope.py`). The board item records the member too on a board of several members, where it asks whose machine holds the key. A revoked key's member is kept by its fingerprint and written back on the entry when that key
enrolls again, so approving it again, on the item too, keeps it that member's. A revoke does not wait on that: with a members file that cannot be read or written the key is revoked all the same,
and the revoke says the member was not kept.

Three files in the secrets directory, both written whole to a temporary file and swapped in with `os.replace` (0600), under one lock file (`keys.lock`, 0600, an exclusive `flock`) so the server and the
command line never write over each other:

```text
  keys.json          {<fingerprint>: {"public_key", "label", "sender", "enrolled", "approved", "item", "item_id", "source", "member"?}}   the approved keys
  keys-pending.json  {<fingerprint>: {"public_key", "label", "sender", "enrolled", "item", "item_id", "card", "source", "member"?}}    the keys waiting for the owner (at most MAX_PENDING, each kept PENDING_TTL); card = the seal of the item as filed (model/key_card.py)
  keys-members.json  {<fingerprint>: {"member"}}                                                                                 the member of each revoked key that recorded one
```

The fingerprint is the SHA-256 of the key's 32 raw bytes in hex (64 characters, stored whole); it is shown as its first 16 (`short`). `public_key` is those 32 bytes in base64url without padding (43
characters). `sender` is the label family the key speaks as: a call's own label is that, or that and a `-` and more (`sala` covers `sala-web`). `item` is the board item raised for the key ("" when none), as
shown to a person, and `item_id` the same item's id in the store, which is how the server finds it without a scan. `source` is a short keyed hash (HMAC-SHA-256 under a secret the server keeps in `keys-source.key`, 0600) of the address the key was enrolled from (never the address, and not
a hash anyone can compute from an address), which counts the keys one address has waiting.

This module reads and writes files and knows nothing of signatures (`service/caller_pass.py` verifies them, with the one library that can) or of the board. Standard library only: the command line of a client box runs it.

## fleet/inbox_holds.py

Holds on a session's inbox, kept through the client API as well as through the files.

A fleet tool that relaunches a pane holds that pane's inbox first, so a line the puller hands out in that moment is not accepted by a process that is going away
(inbox.take skips a held key). A tool on the server's own box writes `held-<source>.txt` in the state's anchor-hub folder (one file for each of the two sources, `hub` and `msg`);
inbox.py and push.py read it. A tool on ANOTHER box cannot, so the same hold is a call to the server:

```text
    POST /client/inbox-hold     {"keys": ["<uuid>", "<name>"], "kinds": ["msg", "hub"], "minutes": 10}
    POST /client/inbox-release  {"keys": [...], "kinds": [...]}
    GET  /client/inbox-holds    [?key=<key>]        what is held, one row for each (kind, key, file family)
    GET  /client/inbox-waiting  ?key=<name>[,<uuid>] does a line wait for that session, by kind
```

The calls write their OWN file, `held-api-<source>.txt`, under their own lock, and never read-modify-write a file another tool writes: the server's readers (inbox.py, push.py) count a key
as held when it is in the API's file or in `held-<source>.txt` or in a reboot's resume's `held-resume-<source>.txt`. Each hold made through the call carries a time, kept in `<state>/anchor-hub/holds-api.json`,
and expires: after `minutes` (1 to 1440, else `[client] inbox_hold_minutes`, 10; that setting 0 = never) the key is taken out of the API's file by `sweep()` (the server's minute tick), so a relaunch that
died and never released leaves nothing held for good. Holding again is a refresh. A key in the other tool's file or the resume's is listed with `origin` file or resume; it is never expired
or touched here, and a release that names it says so (`held_elsewhere`):
that tool lifts its own holds.
The one exception is the resume's file, and only by age: a key that has stayed in `held-resume-<source>.txt` longer than `[client] resume_hold_max_hours` (default 6; 0 = never) is taken out of it
by `sweep_resume()` (the same minute tick), so a hold of a resume cannot outlast its purpose when no later resume verifies the key. The age is the time the key was first seen in the file, kept in
holds-resume.json beside it (written by the sweep, and by the resume when it re-holds a key, which restarts that key's age). Only the hold is lifted: the queued lines stay in the inbox.
Stdlib only, as inbox.py.

## fleet/inbox.py

The server-side inbox: where a notice or a message waits until the session's own machine fetches it (the design doc).

The server box reaches into no other machine (since an earlier change this is the one path there; the ssh delivery is gone): push.py puts
the line here, and the machine's puller (puller.py) asks for what is waiting for the sessions live on it, hands each line to
the CLI's own inbox, and confirms. One file per item, `<state>/inbox/<source>/<id>.json`:

```text
    {id, ts, src: hub|msg, to: <as addressed: a transcript uuid or a pane name>, uuid, name, pid, text[, from][, kind][, vm][, cross]}
```

`pid` is the PERMANENT session id the line is for (`sessions_registry.py`), resolved when the line is put (code finds a
session by its permanent id, names are for people): from a name, an alias, a transcript id or the permanent id itself, of a live registry session. A poll offers
the line to whichever live transcript carries that id (`_carriers`), so a relaunch with a new transcript, a rename or the CLI's placeholder name cannot strand it;
`name` keeps the session's name for display. A line with no `pid` (a name the registry does not know, a registry that was down, a line stored before an earlier change)
is matched as before: by the id and the name it carried when it was put (`uuid`, `name`). `uuid` and `name` are what `to` meant when the line was put,
so a line addressed to a pane that was since retired and spawned again under the same name finds the new pane instead of stranding under the old id.

A line with `vm` (a session on a board's agents VM, `fleet/vm_sessions.py`) is handed to that machine alone, whatever another machine's rows say; with `cross` it came from another board of the host, whose items this board cannot read, so the stale-notice screen passes it.

A line handed to a puller is leased, not removed: it goes when the puller confirms it (ack), and is offered again when
the lease runs out. The pause flags and held lists of the reboot hooks apply here too: a paused source hands nothing out,
except to the keys a resume released. Cloud sessions are not served from here: the server box delivers to them itself.
Stdlib only: push.py, the server and the reboot hooks import it.

## fleet/stale_notice.py

The screen a queued notice passes before it is delivered.

A notice about an item (a stall reminder, a wake, "a wait ended", a hand-off that was not taken) is true when it is sent and may not be any more when it is
delivered: a session that was away, or a box that was moved, takes it hours or weeks later, and by then the item may be closed, parked again, or someone
else's. Two queues hold such notices until their session can take them, and both call `screen` right before they hand lines out:
the per-session push queue (`push.flush`, `<hub state dir>/queue-msg/<session>.jsonl`) and the server's inbox (`inbox.take`).

A line the screen recognizes as one of those automatic notices (`classify`: it opens with the server's own `[stackshot]` mark and has one of the known shapes,
so a message another session wrote is never touched) is dropped when

```text
  * it is older than `[client] stale_notice_hours` (default 6; 0 turns the expiry off);
  * every item it names is closed;
  * every item it names has been parked again since (a stall, wake or hand-off notice says the item is the recipient's to move now);
  * every item it names has another session as its mover since (the recipient is neither the mover, nor its `then`, nor named in its needs);
  * a newer line of the same kind names the same items: the older ones collapse into it.
```

Whatever the screen cannot read (an item that is missing, a store that does not open, a recipient it cannot tell from the mover, an item the owner or no one moves, a time that is no number) is kept: a notice is delivered
unless the screen can say it is no longer true. Lines of no known shape pass through unchanged.

Standard library plus the package's own config; the item store and the registry are read lazily and a failure of either keeps the line.

## fleet/renamed_agents.py

A session sala renamed keeps its old name as an alias, and nothing in stackshot may treat that old name as an agent.

sala lists a renamed session under its new name with the old one in `aliases`. Two things in stackshot read an alias as a live session: the roles file's `live` flag
(`anchors.sala_live` counts names and aliases, because a roles key is often an alias of a live session), and the project record's pending agents (an agent registered through the
New session form, its page line still owed). A pending agent registered under the old name therefore stayed in its project's record, owing a page line for a name that
names nobody, and the Projects page drew it as a running agent. Three small pieces close that:

```text
  renames_of(rows)   {old name: new name} from the rows of `sala sessions --json`: an alias that is no session's current name and belongs to one session only (names compare case-folded).
  sweep(renames)     settles the pending entry of every old name in the project record, in whichever project holds it (the session may have moved to another project in the same step):
                     dropped when the new name is registered somewhere (a page lists it, or a project's pending map holds it), renamed to the new name in place when it is registered
                     nowhere (so the page line it owes is not lost), skipped for 10 minutes after its `at` (a new session may be registered before sala lists it; the next sweep takes it).
                     Every entry it touches is logged to the server log, with the fields it held. Run on every roles build (projects/project_registry.py, _roles_sync), where sala is read once anyway.
  the roles file     carries `renamed_to` on such a name (anchors.session_roles), and the Projects page leaves a name with `renamed_to` out (ui/render_lookup.py agent_live).
```

The old name stops drawing. The new name draws only when a page lists it or a project's pending map holds it: an old name that is dropped has the new name registered already, and one
that is renamed becomes the pending entry of the new name. A name sala also lists as a current session is never an old name here: a name reused by a new session is that session's.
Stdlib only; projects.py is its one import.

## fleet/versions.py

Installed vs latest for the Machines panel.

The packages come from stackshot.toml `[machines_panel]`: `installed = "fleet"` (one version per machine, from the machine.json
`claude` (or the key `fact` names, e.g. `fact = "gbrain"`: only the machines that report it get a row) of the session and machine state the server keeps of its clients (clients.py, fleet.py), the publisher's own from
`self_cmd`) or `"cmd:<command>"` (this box; the first version-shaped token the command prints); `latest = "npm:<package>"` or
`"github-release:<owner/repo>"`; `machines = [letters]` where a host-only package runs.
A machine is online while its puller checks in, within `[client] online_minutes` (machine.json `online`, written by clients.py),
else "offline since" its last check-in; a machine with no puller on record is offline since it was last seen. The publisher is
always live; it is the box the server runs on, `[fleet] publisher_letter` when set, else found from the hostname (fleet.publisher). (The ssh probe of the fleet-state writer, and `[client] liveness`, were removed.)
A machine with no sala fleet letter has no row here: the Machines panel draws it from the machine list a fleet manager posts (`ui/render_panel.py`, `service/machines_panel.py`).
Output: `<state>/site/versions.json`
{"checked", "packages": [{name, installed, latest, state, machines?, `machine_state`?}]}. The latest lookups (network) are cached `CACHE_MIN` minutes in versions.latest.json;
write(force=True) refreshes them. Installed versions are read on every call (cheap, no network).

## fleet/job_drift.py

The timers installed on this machine held against the jobs record (`client.py job-drift`). Stdlib only: it runs on every box.

```text
    installed(user_dir, system_dir, account)  -> {(account, name): sorted trigger lines} of the timers that are not a package's
    under_users(records, timers, system_dir)  -> the same, a system timer filed under its service's User= where a record names that account
    drift(records, timers, accounts)          -> [(kind, account, name, detail)], in a stable order
    windows_host()                            -> whether this is a Windows machine, WSL included
```

A timer file (or the file it links to) under /usr/ or /lib/ is a package's, as is one snapd writes (`snap.*`); a template (`@`) is not a job. A system timer's account is the User= of the service it starts (drop-ins applied) when a record names that
account for it, else `root`. The trigger lines are the `On...=`
lines of [Timer], drop-ins applied in name order (an empty assignment clears the list, as systemd reads it). Kinds: unrecorded (a timer with no record: made by hand), missing (a repeating job with no timer),
schedule (the two differ), archived (an archived job's timer is still here), member-left and runs-as-gone (what the record itself says no longer holds).
A Windows machine's scheduled tasks are not read, so there a repeating job with no timer is `not-checked` instead of missing; it is not drift.

## fleet/fleet.py

Where stackshot reads the session and machine state (live state moved out of git).

The directory is `config.fleet_dir()`: the view the server materialises from its own clients (clients.py, `<state>/clients/fleet`),
`<letter>/machine.json` and sessions.json, written atomically and only when a fact changes. The shape: machine.json {letter,
fleet, claude, checked, master, `master_session`, online, source}, sessions.json {transcript UUID: {name, url, seen, machine}}.
It is the shape the external fleet-state writer (the fleet tool's heartbeat) had, which stackshot read until an earlier change; the
readers never changed. One field comes from the fleet tool's store
again, a session's `url`: clients.py copies it in by transcript id from `[client] session_links` (unset: no links), so every
reader here gets the tool's link and builds none of its own. `STACKSHOT_FLEET_DIR` points them elsewhere (tests). The store in git keeps
items only.
