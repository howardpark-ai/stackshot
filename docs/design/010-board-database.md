# Board data in a database, so that no read waits

What this page covers: the design that moves a board's current state from files to PostgreSQL: why, the end state, what moves, the schema, the write and read paths, the staged migration, the trial, the drawbacks and the risks. A design: nothing here is built yet. Back to the [docs index](../README.md).

## What git history is read for today, and where each value goes

Each row is one reason the code reads git history now. "Home" is where the value lives in this design. Four rows had no home; the home proposed here is marked **Proposed**.

| Read from history today | Why it is read | Home |
|---|---|---|
| When an item was created, closed and last moved, and last confirmed | To see whether work moves or stands still, and what finished when. `get` and `brief` no longer read git for these | `items.created_at`, `completed_at`, `progressed_at`, `confirmed_at`, set at each save |
| The stall alarm | To tell the mover and the owner's agent that urgent work has stopped. It does not read git: it reads the last-progress record kept on the item | `items.doc` and `progressed_at`. Its own once-an-hour record stays a file |
| An item's History | To show each change, who made it and who created the item | `item_versions` (`at`, `writer`, `doc`) and `items.created_by` |
| The search index | To find an item by words that appear only in its History | The index reads `item_versions`. An `outbox` entry tells it what changed |
| Delivery and decision figures | To see how long work and decisions take, and how long they stood parked | Worked out from `item_versions`. The kept figure stays held in memory |
| Filling an item's last-activity record | So that older items show when they last saw activity | `item_versions` |
| Who wrote an item since a given time | To decide whether an agent is told of a change, and to check that it did its work | `item_versions.writer` |
| What an item's state was before its current wait | To accept the owner's words as the reason an item is parked | `item_versions` |
| The commit that first held those words | To show where a recorded quote came from | **Proposed:** `item_versions.git_commit`, filled by the import. A quote recorded later names the version's `seq` |
| Older text of closed items | To put back a description that a close replaced | `item_versions` |
| Older text of items, for translation | To translate the earlier entries that History shows | `item_versions`; translations in `item_text` |
| The creation time of an item moved to another board | So the moved item does not look new | The new board's `items.created_at`, set from the date the move records |
| When a project page was last edited | To show page dates and to settle a page debt | `page_times.changed_at` |
| Whether a page's Current state changed since a write | A page keeper's debt is settled only by that, not by a new timeline line | **Proposed:** `page_times.current_state_at`, set when the pages repository is committed or pulled |
| Page edits fetched but not yet pulled | So a page already written is not still named as owed | **Proposed:** the background fetch writes their times into the same two `page_times` columns |
| How fresh a second notes copy is | To skip pages of a copy that has stopped syncing | **Proposed:** not board data, so held in memory and read behind, like running releases |
| Earlier versions of the project record | For an operator to restore it | Stays in git: the record stays a file and `project_restore` keeps using git |
| What code is merged, released and running | To settle release steps, show release state and name stale services | Stays in the code repositories' git. Passes read it; pages use the copy held in memory |

## Why

A read asks what is true now. Its cost should follow the size of its answer, not the length of the board's history and not what anyone else is doing. Today current state is spread over files, and facts such as an item's dates are worked out from git history when asked. On a board of about 2,500 items and 30,000 commits that takes seconds, far more than the processor time a page needs (*Numbers* below).

## Goal

- **No read waits on a lock, a write or git, and every wait has a time limit.** No page or read opens a file it has to wait for, or starts a process.
- A page's HTML is sent in full within 0.5 s (95th percentile, at the server) with five times today's items and readers, while writes run, each route within its CPU budget. A load test in CI proves it.
- A write commits once, with every derived value. Git is an export, for backup and for reading history outside the board.
- A board that stands still stops no other board, no sign-in and no key check.

## Decided

1. Current state is in PostgreSQL 17, on the server machine, over the local socket. Git history stays apart. No read runs git.
2. Sign-in to the database is by system user (`peer`): no password file is added, none on a client machine or for a session.
3. **One cluster, a database and a role per board**, in the cluster already set aside for the boards, which holds the registry. A cluster per board would survive a machine failure no better and multiplies memory, ports, backups and live copies.
4. **Per-board roles limit, they do not separate.** A role bounds connections and time and stops mistakes; it is no security boundary.
5. It builds on `stackshot/registry/`, in live use, with its migrations, `psycopg` driver and suites on a throwaway cluster. `connect.py` gains "a socket folder and no `password_file` means peer"; `db.py` applies the board migrations from a second folder. No second database layer.

**Why not SQLite.** It would save a server to install, run, update and monitor, and the cluster every board shares (most of drawbacks a, b and d); a backup is a file. In WAL mode readers and the writer do not block each other, with one writer at a time, all on one host ([WAL](https://www.sqlite.org/wal.html)). PostgreSQL is decided all the same: the registry runs on it (SQLite would be a second database layer), and it has per-role limits, statement and transaction time limits and a live copy built in.

## What moves in version one, and what stays

One move: the items with everything a page or tool shows of them, and every record an item write changes. All costs are estimates from the code, at five times today's size; the trial measures them.

| Kind | Read by, how often; estimated cost at 5x | Version one |
|---|---|---|
| Items, steps, answers, history lines, dates, writers | every page and tool; today every item of the board | rows |
| Translations of item text (a file per item and language) | each drawn row of each page: thousands of file reads, 0.1 to 1 s | rows |
| For you, Landed, pending answers | home and lists, each opening, each file whole: milliseconds | rows |
| Page debts, held hand-back lines, recheck queue | `get`, `brief` and item writes: milliseconds | rows |
| Next id and the issue map (old ids, issue numbers) | every create; ids resolved on pages and tools: milliseconds | rows |
| Create request ids (`requests.json`) | each create that carries one; no page: milliseconds | rows: committed with the item, so a retry cannot file it twice |
| Answer timeline queue (`answer_timeline.json`) | each answer and the minute pass; no page: milliseconds | rows: `outbox` entries in the answer's commit, so a crash cannot drop a line; done and failed ones are kept, so none is queued twice |
| Closes already told (`close-names-told.json`) | each close; no page: milliseconds | rows: committed with the notices they claim, so no claim stands for a notice that was never owed |
| Canvas records and their decision blocks | every canvas's record, and a page's bytes for its decision block, at each item page and `brief`: 0.1 s and up | rows; page bytes stay |
| Session registry, heartbeats and hub status per machine; roles, roster, projects, anchors, project record, members, config, versions | every page: small files, milliseconds | stay, held in memory |
| Running releases and the deployed commit | home draw, which asks `systemctl` and `git`: tens of milliseconds, more when the machine is busy | held in memory |
| Client rows | home, member lookups, every poll: one file, milliseconds | stay, held in memory |
| UI preferences | each signed-in page (language, panel order): one file, milliseconds | stay, held in memory |
| Decision-time figure | the runners page: one file a pass writes whole, milliseconds | stay, held in memory |
| Pages repository | page dates (`git log` today), the registry made from it, page debts | stays in git; dates become rows |
| Inbox, push queues, holds | polls from each machine, no page; grows with queued lines, not history: milliseconds | stay |
| Memo files, canvas pages | only the request for that file | stay |
| Routing and live logs | `get` of a notice id; grows with history: seconds | stay; read with a size limit |

**Held in memory** means: one refresher per process re-reads what changed, at most every 5 s; a request takes the current copy and opens no file; the first copy is loaded before serving; a write by the same process replaces its part at once; a copy older than 60 s is shown with its age. Writes and their checks still read the files.

**An access check never trusts an old copy.** Members, roles, client rows and caller keys serve a check only while the copy was compared with its source within 5 s; past that it re-reads with a deadline or refuses. A removal that takes effect at the next call today still does.

**What stays in files stays for good, because:** memo files and canvas pages are blobs written once; heartbeats, hub status and the session registry are each a machine's or another tool's last report, replaced whole and rebuilt by the next; client rows, roles, anchors, the project record and configuration are small and read whole; inbox and queue lines carry their own lease and acknowledgement and are read by small scripts that have the standard library alone; preferences and the decision-time figure are small files no item write touches; the pages repository is git by design; the other pass records (stall, health, wake, job alerts) belong to their pass and no page waits for them.

**The two sides of this list are final when the trial ends:** no kind moves after version one.

## Schema (one database per board)

```sql
board(rev bigint, epoch int, next_id bigint)   -- one row; every write transaction updates rev first; a restore raises epoch
items(uid bigint identity PK, gid text UNIQUE,     -- uid never changes; gid is the id shown and may be re-keyed
      doc json NOT NULL,              -- the item byte for byte as its file holds it (json, not jsonb)
      row json, after_uids bigint[],  -- what a list row shows that follows from items; computed at the write
      issue int,                      -- the mirrored issue
      rev bigint, status text, project text, mover text, needs text[], due date, priority text, test bool,
      updated_at, created_at, completed_at, progressed_at, confirmed_at timestamptz,
      created_by text, written_by text)
item_alias(alias text PK, uid)        -- old and temporary ids
item_versions(seq bigint identity PK, uid, rev, at, writer, doc json, git_commit text)   -- one per save: one transaction may save twice; git_commit: imported ones only
item_text(uid, lang, doc json, rev, PRIMARY KEY (uid, lang))            -- translations and their retry state
records(kind, key, doc json, rev, PRIMARY KEY (kind, key))   -- For you, Landed, pending answers, debts, held lines, recheck
canvases(number int PK, doc json, items bigint[], decision json, rev) -- record and decision block; bytes stay on disk under their hash
page_times(path text PK, changed_at, current_state_at)  -- page dates, filled when the pages repository is committed, pulled or fetched
outbox(seq bigint identity PK, rev, kind, key, payload json, done_at)        -- everything owed outside the database
```

Indexes follow the reads: open items (partial), `(status, completed_at)` for closed pages, `rev` for "changed since", `project`, `mover`, `after_uids`. A field gets a column only when a query filters or sorts by it. Migrations only add (the release before runs on the new schema).

**A row that names an item holds its `uid`, never the shown id** (a record about an item has it in `key`), so a re-key rewrites none of them. The shown id is looked up at the draw; ids inside a stored document resolve through `item_alias`, as the canvas lookup resolves old ids today.

## Write path

1. **The item lock keeps its file lock around the transaction until the database is the only store**, so a writer in another mode or process takes turns; the mode is read inside the hold. `tools/move_item.py` and `tools/standby_copy.py` take these locks directly: they work unchanged until then and are moved to the transaction before the file lock goes.
2. The transaction opens with `UPDATE board SET rev = rev + 1 RETURNING rev`: one writer per board at a time, and `rev` order is commit order. The existing rules run inside it, re-entrant as today. No network, git or model call inside it.
3. Each save writes the item and appends its own version. Everything a page shows that the save changes is in the same transaction: For you, Landed, the pending answer, debts, held lines, and the `row` of items that wait on this one.
4. **Nothing outside the database happens inside a transaction.** Inbox lines, the GitHub mirror job, the search touch, the wake, the exported file and rewrites of other files are `outbox` rows. A consumer runs them after the commit, and again at start and each minute until done; each must be safe to repeat. `NOTIFY` only wakes it sooner. An aborted transaction leaves no effect.

### Writes that touch two things

| Write | Order | After a crash |
|---|---|---|
| Item and canvas | page bytes under their hash (as today), then the row | unnamed bytes stay, as today |
| Item and `anchors.json` (anchor wait, pull request link) | under the item lock, the entry under the anchors lock, then the transaction; a refusal or rollback takes the entry back | an entry nothing waits on stays, watching, until the sweep or the item's close removes it |
| Item and memo file | the file into the item's folder, then the row (today: the reverse) | a daily sweep removes files no row ever named |
| Answer and inbox line | one commit: answer, pending answer, outbox line with a fixed id; then the inbox file under that id | repeated; a line already taken may arrive twice, and none is lost |
| Item and GitHub mirror | commit with outbox row; then the job | the job writes the issue's current state |
| Re-key (temporary id to issue number) | one commit: `gid`, alias, the `after` lists that name it; outbox: replace the exported file and delete the old one, write the issue map file and `anchors.json` | repeated; the alias resolves the old id meanwhile |
| Move to another board (two databases) | the target commits its copy, which names the source; then the source commits the stub | the tool resumes from the target's copy, as today; until then both show it |

## Read path

- **Each route has its own queries; none loads the whole board** (the renderers do today, so switching the reader functions alone would make every request read every document).
- **Fetch, commit, draw.** One `REPEATABLE READ READ ONLY` transaction fetches the page's rows, so a page is one snapshot; the connection goes back before drawing. A plain `SELECT` takes no row lock, so no write blocks it.
- What follows from items is stored at the write (`items.row`). What follows from outside them (session names, release stage, the clock, the viewer) is filled in at the draw from the memory copy.
- **A read never writes, takes no writer's lock, holds no lock across a query and starts no process.** Page debts settled on the way through `get` and `brief` move to the write that causes them. No draw waits for another draw.
- A small pool per process (start: 8 in the server, 2 elsewhere) with a 2 s acquire limit and a bounded queue; past it, 503 with `Retry-After`. Reads: `statement_timeout` 2 s. Writes: `lock_timeout` 5 s, `transaction_timeout` 10 s, `idle_in_transaction_session_timeout` 10 s. Each role has a `CONNECTION LIMIT`; their sum stays under `max_connections`.
- The pool and the CPU are still queues: the promise is about locks, writes and git, and a limit on every other wait.

**CPU is the other half.** A page load was reported with 0.6 s of CPU, more than the whole target, so no storage change reaches it alone. Budgets per request, to be confirmed by the trial: home 200 ms, item page and brief 100 ms, closed, list and search pages 150 ms, tool and client reads 50 ms; database time 50 ms of each. Closed items are drawn by page.

**If one process misses the budgets under load,** more read processes serve page `GET`s and read-only client calls, sent to them by path by the front door or a reverse proxy, each with its own memory copy and a pool of 4. Writes, tool sessions, held polls and background passes stay in the one main process. Two processes may differ by 5 s in what the memory copy holds, not in the database.

## Waits, sign-in and other boards

These need no database and **go on now, as stages of their own**:

- **A. Every wait has a time limit.** Held polls and waits for a shared read are awaited on the event loop, not on a worker thread. Every lock a request waits on has a deadline, then the last copy is served or the answer is 503. Reads of For you, Landed and page debts take no lock (the files are replaced whole; only a writer sets a bad one aside). Running releases and the deployed commit are read behind, not in a draw. Way back: revert.
- **B. Sign-in does not depend on any board's load.** The token check is a process of its own that serves only the verify route; the sign-in service keeps its short cache, gets a deadline and answers 503 (never 401) when the check is down. Way back: point `board_verify_url` at the board again.

The rest:

- **Key checks and rosters** (with the database) read the registry's tables, where agent keys join `members` and `agents`; board roles get read-only grants there. One query, and the registry's last-good copy when the database cannot be read.
- **Other boards' rows:** each board still draws its own, so its visibility rules stay with it. The asking board sends the last answer at once, with its age, and refreshes behind it under a deadline.
- **Front door:** each backend has a deadline; one that stands still is reported alone.
- **Database sign-in:** `pg_hba.conf` `local all +stackshot_board peer map=stackshot`, and one `pg_ident.conf` line mapping the system user to `+stackshot_board`. A new board only needs a role in that group.

**A change on any board draws on `/` at once** (ships with stage 3). Today an open `/` reads a person's boards every 30 s. Each board write then ends with a `NOTIFY` with no payload, delivered only on commit and only inside that database. The process serving `/` keeps one listening connection to each board database on this machine, awaited on the event loop and never in a transaction. A signal drops its kept read of that board and redraws the open pages that show it, at most once a second per board; the rows still come from the board itself (`home-rows`, asking past its kept copy), so the board's own rules decide what the person sees.

- **Access:** a role `stackshot_listen` in the `peer` group, with `CONNECT` on each board database and no table privilege: it learns that something changed, never what. A false signal costs one read. One connection per board and listening process counts toward the limits.
- **A board's database down or the connection lost:** that board falls back to the 30 s read and shows as unread as today; the others are unaffected. It reconnects with a backoff of 1 to 60 s and counts the reconnect as a change, since signals sent meanwhile are lost.
- **The 30 s read stays** for a board on another machine or not yet at `read`, and for what changes with no write (session names, release stage).

## Migration

`[board_database] mode` in the board's config: `off`, `shadow`, `read`, `primary`, `only`. Every kind marked *rows* above goes through the same modes together. Each stage is released alone and moves on only when its compare shows no unexplained difference.

| Stage | What ships | Way back |
|---|---|---|
| 0 | Every read and write of a moving kind goes through one module (items: `core/store`); a test fails a new direct open. Network and git calls leave the item lock. | revert |
| 1 | Schema, `peer` in the connector, provisioning (from the `board-create` database step), CI cluster helper. Nothing uses it. | revert, drop the database |
| 2 `shadow` | Import. Before a file write of **any moving kind** (items, For you, Landed, answers, debts, held lines, recheck, translations, canvas records, next id, issue map, request ids, timeline queue, closes told) a mark with its kind and key goes to disk; it is cleared when the row commits. A mark left behind is re-imported from its file under the item lock, then that record's own lock, at start and each minute; a failed row write never fails the save. A compare tool checks every moving kind, documents byte for byte and dates against today's history code. **The trial copy cannot prove the fields it strips, older answers or the git history: released code compares them here, on the server itself, while both stores are written side by side, and no read is switched over before that compare shows no unexplained difference.** | `off` |
| 3 `read` | Reads answer from the database, one surface at a time (`get`, `brief`; item page and History; home, lists; search; client reads). Files are the authority; a board with a mark older than a few seconds, or whose database does not answer in time, reads files. | `shadow` |
| 4 `primary` | The database commits first and is the authority. The mark, holding the new document, is written before the commit, removed by a rollback and cleared when the file is written; unfinished file writes are replayed from the outbox at start, before writes are accepted. A writer without the database refuses. | `read`, after `export --verify`; with the database down, the marks are applied to the files of every moving kind, record files included, and listed (a crash just before a commit can leave one that never committed) |
| 5 `only` | Saves write no file; the exporter does, for git. Hooks and scripts that read files must be gone first. | `export --all`, then `primary` |
| 6 | The code that reads item files, and the caches built for it, are deleted. | revert the release, `export --all` |

**The publisher's git merge changes item files without a save.** It runs under the item lock; through `read`, the files it brought are marked and imported; in `primary` they are imported as saves; at `only` the export is one-way and a commit from elsewhere that touches item files is refused and reported.

**Import and restore.** Versions imported from git history take `seq` numbers below the live range, in commit order, and an import never overwrites a row newer than its file. A restore sets the sequences and `next_id` above what it loaded and raises `epoch`, so a "changed since" reader with another epoch reads everything again; inbox lines still owed in restored data are listed, not sent. Backups dump the database first and copy files second: a file is in place before the row that names it, and a sweep keeps unnamed files longer than a backup interval. A restore lists the rows whose file is missing.

## Every reader and writer of the files, and where it goes

- **Through the reader functions** (`read_items`, `load_dir`, `_item_files`, `_load`, `_open_files`, `next_report.load_all`): tools, routes, renderers, services, waits, audits and reports. They switch with the functions, and the page routes also get their own queries.
- **Opening item files themselves**, moved to those functions in stage 0: `github/ghsync`; `web/` `client_search`, `middleware`, `client_answer`, `routes/answers`, `routes/memo_files`, `tools/files`; `service/` `agent_names`, `autospawn`, `checks`, `create`, `decision_time`, `gates`, `item_times`, `items`, `member_scope`, `migrations`, `mover_steps`, `outside_reads`, `question`, `translate`; `audit/` `wait_loops`, `send_recheck`; `fleet/` `session_ids`, `stale_notice`; `anchors/anchor_sweep`; `core/config_notes`; `projects/pages`; `stackshot/tools/` `migrate_model`, `pass_runs`, `members_migrate`, `stamp_phase`, `rebullet_descriptions`, `open_item_text`. The test of stage 0, not this list, proves it complete.
- **Reading git history:** `model/last_activity_pass` (behind `item_times` and `decision_time`), `web/item_history` with `history_view`, `ui/render_item`, search, `service/telling`, `tools/decision_time_report`, `model/close_repair`, `waits/waiting`, `stackshot/tools/cap_words` read `item_versions`; `projects/pages` page dates read `page_times`. The publisher and `project_restore` (an operator tool) keep using git.
- **Writers around `save`:** `ghsync` re-keys, `tools/move_item.py`, `tools/scrub_step.py` (which rewrites version rows too), `stackshot/tools/migrate_project_record`, the publisher's merge.
- **Programs other than the board server:** the background runner and the service that watches links open the databases themselves, and the second gains the database library it lacks. The small scripts that run around a session's start and a machine's restart, and around page edits, have the standard library alone: they ask the server over HTTP. A pass that covers every board opens each database as that board is configured.
- **Backup and mirror.** The git export and its push stay, fed from `outbox`; the GitHub issue mirror is unchanged. `standby-copy` and `standby-push` copy files through stage 4; at `only` the standby reads a live copy, or a `pg_dump` inside the copy. `compare_pair_reads`, `sample_board` and `scratch_config` gain a scratch database.

## Trial and load test

Built first, on a test machine, on a copy of one board's data: (1) migrations, importer and compare report, which prints items, versions, mismatches by field, import time and database size; (2) `get`, the item page and the home rows from the database; (3) the load test. Before anything goes live it covers **every page route**, listed from the app's route table, on one fixed reference machine whose specification is printed with the numbers.

**In CI** (a workflow job, PostgreSQL 17 binaries on the runner): a throwaway cluster in a locked scratch folder, socket only; generated data for two boards at five times today's items and history; readers at five times today's peak and writers at five times today's rate, both taken from the request log into a profile file; held polls open; one write transaction held open; one neighbor board stopped. It removes everything, pass or fail. The workflow file is written separately once this design is accepted; the trial on a copy does not wait for it.
**On a copy:** `tools/load_test.py --copy <data dir>` imports, compares, then runs the same load.
**The copy does not prove the stripped fields, older answers or the git history.** A pass on it says nothing about them; they are compared later, at stage 2, on the server itself and before any read is switched over.

It prints, per route at 1x and 5x: requests, p50, p95, p99, max, errors and 503s, CPU seconds, queries and database time; overall: pool wait, busy worker threads at peak, files opened, processes started and locks taken by reads, memory-copy refresh time, write p95; and the counts of items, canvases, inbox lines and client rows.

It passes when page routes are within 0.5 s at p95 and their CPU budget (also with the write held and the neighbor stopped), reads open no file, start no process and take no lock, no wait passes its limit and the compare shows nothing. Counters are exact; time limits are judged on the reference machine, with room for a slower CI runner.

## Numbers

- **Reported as measured on a live board** (not measured again for this page): about 2,500 items and 30,000 commits; 4.5 s for the history walk; page first byte 5 s median and 37 s worst; 0.6 s of CPU (the route was not recorded).
- **Claimed only:** every cost in the table above; "a few hundred canvases at most" (a comment in the code); the CPU budgets, 0.5 s, pool sizes and time limits (choices).
- **Missing:** peak read and write rates; CPU per route at 1x and 5x; import time; database size; counts of canvases, inbox lines and client rows.

## Drawbacks

- **(a) One cluster down stops every board.** Also shared: disk and WAL, `max_connections`, memory and restarts, among the boards and with whatever else the cluster holds. Limited by the per-role limits and `temp_file_limit`; recovered by a streaming live copy on another machine, with a replication slot capped by `max_slot_wal_keep_size`. It is asynchronous: the last seconds of writes can be lost with the machine, and promotion is a deliberate step. Until stage 5 the files are a second way to run; after it there is none.
- **(b) One more server.** Minor updates restart it for seconds; a major upgrade is planned downtime. Nightly `pg_dump` per database with a tested restore. Monitor: replica lag and slot, disk, connections, long transactions, autovacuum, age of the last dump, oldest unfinished outbox row.
- **(c) More code.** Pool, importer, exporter, outbox consumer, compare tool, memory copy, per-route queries, board migrations. Eight suites start a throwaway cluster today; that becomes one helper. About half of the 500 suites seed a store: one cluster per run, a database per suite cloned from a migrated template, seeded through the importer.
- **(d) A heavier install for others.** Client machines need nothing new. The board server needs PostgreSQL 17 or later: a package and one privileged step, which `setup` prints or runs and `doctor` checks. A file store kept for ever beside the database would be two back ends to test, so an install without the database runs on files until stage 6, which ends that: a breaking change, released as one.
- **(e) Why not keep everything in memory?** The server, its background runners and the tools are separate processes, each needing its own copy of the items and a way to learn of the others' writes. Restarts would reload, or derived values would need saving somewhere: a database written by hand, with its own snapshots and durability, its memory growing with history and one process as its ceiling. What stays held in memory here is small, rebuilt from files at any time and never the authority.

## Risks

- Files and rows drift in `shadow` and `read`: the marks, the compare tool and `export --verify` are the guards.
- A path holding the item lock across a slow call now meets `transaction_timeout`: stage 0 has to find them all.
- A migration's table lock is the one way a write can make a read wait: migrations run before the restart, with a short `lock_timeout` and a retry.
- One board's writers still take turns: a slow rule delays other writers, never readers.
- The database records every save and git only each publish, so later History shows finer steps than imported History.

## Repair work this makes needless

- **Needless from stage 3:** the history walk kept on disk (history and dates are rows; do not extend it); answering from the last board read, and `get` without dates until worked out; the kept home-page copy as a time-limited copy (one keyed by `rev` only if the CPU figures ask for it). The 30 s key cache goes once a key check is one registry query; the registry's last-good copy stays.
- **Still needed:** member reads off the event loop (a synchronous query blocks the loop too); batch and changed-since client reads (round trips; `rev` and `epoch` make "changed since" exact); limits on open reads (now the pool's size and queue, no second limiter); fewer rows drawn and no script before the first draw (CPU and browser cost); the board address without a redirect (a round trip); the short wait for a peer board (boards still ask each other over HTTP).

## Sources

Behaviour: PostgreSQL 17 documentation on [MVCC](https://www.postgresql.org/docs/17/mvcc-intro.html), [isolation](https://www.postgresql.org/docs/17/transaction-iso.html), [peer](https://www.postgresql.org/docs/17/auth-peer.html), [user name maps](https://www.postgresql.org/docs/17/auth-username-maps.html), [timeouts](https://www.postgresql.org/docs/17/runtime-config-client.html), [standby and slots](https://www.postgresql.org/docs/17/warm-standby.html), [`NOTIFY`](https://www.postgresql.org/docs/17/sql-notify.html); [SQLite WAL](https://www.sqlite.org/wal.html); [psycopg pool](https://www.psycopg.org/psycopg3/docs/advanced/pool.html). Current practice, only sources dated after Aug 11th 2026: [pool size](https://systemdesignsim.com/learn/connection-pool-size) (Oct 10th 2026: small, counted across all processes), [outbox](https://dev.to/milanjovanovictech/outbox-pattern-in-postgres-concurrent-workers-vs-reading-the-wal-4ba5) (Nov 7th 2026: poll; `NOTIFY` only with a poll behind it), [expand and contract](https://encore.dev/articles/expand-contract-migrations) (Dec 11th 2026: add, write both, backfill, switch reads, remove).
