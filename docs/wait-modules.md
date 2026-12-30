# Wait modules: the module notes under `stackshot/waits/`

What this page covers: the module notes of the modules under `stackshot/waits/` that decide on hand-offs, stalls and waits. Back to the [README](../README.md).

## waits/ladder.py

ladder.py — the one ladder an item climbs when the mover that holds it goes quiet.

The pure half, like stall.py (which it builds on): no server import, no clock read, no file. server.py reads the signals and acts; this module decides.

Two things used to climb their own ladders on their own records. A hand-off nobody took went down the hand-off ladder (a reminder for a background agent, the project's builder, the cold call, the
sender, then the fleet's builder asked to recover it); a mover whose pane had no turn running went down the stall ladder (the notice again, the cold call, the builder, then the fleet's builder asked).
Two orders, two records (`metadata.handoff` and the stall pass's entry), and an item could be on both. With `[ladder] enabled = true` there is one record per item (the stall pass's entry,
`<state>/stall.json`, which carries who brought the item to the ladder in `via`) and one order:

```text
    rung 0  ask      the mover is sent the notice again (a hand-off's own notice for an untaken hand-off, the stall notice for a silent pane; a front agent only gets the History line, except the new mover of a peer hand-off in a front-only project, which gets the notice again)
    rung 1  look     `LOOK` (30) minutes after the ask, and only then, the pane is looked at: a pane with no turn running is sent the notice again; a pane with a turn running is left alone. A background
                     agent's pane is never looked at (it is nearly always busy or showing a background shell): it is sent the notice again, unless a step status of the item in progress, changed within 90
                     minutes, shows it at work on it, and a live one is asked and then its silence is told to the project's -main agent, not replaced (the cold call and the builder are for a mover whose pane is not live)
    main     `minutes` after the look, for a live background mover that is still silent: a notice to the project's -main agent (one per -main agent per pass, listing every item due for it), which decides whether the item needs a nudge or a different mover; the
             same notice again every `MAIN_EVERY` (4 hours) while the silence lasts. It is no step of its own (the entry stays on its rung, so the cold call and the builder stay reachable if the pane stops
             being live): the entry's `main_at` is its clock
    rung 2  cold     `minutes` (10) later, still no turn and no write: one `claude -p` call names who takes it, or closes the item (it never asks the owner); a peer hand-off's item skips it and goes on to rung 3
    rung 3  builder  `minutes` later (at once when the cold call named no taker): the project's builder; when none can take it, ONE message asks the fleet's builder to recover the session (a front-only project, one with no builder, asks its -main agent instead: `_recovery_target` in `service/pane_recovery.py`). The
                     item stays with its mover and is not put to the owner
```

What brings an item to the ladder is still two audits, and they stay apart: the hand-off audit (an untaken hand-off past `handoff_minutes`, a turn that ended with no write, a gone pane) enters it with `via` = "handoff", and the stall pass (a pane with no turn running for `[stall] minutes`) with `via` = "stall". An untaken hand-off to a session is the hand-off audit's
alone: the stall pass does not start it, so one item never climbs two ladders at once; and the hand-off audit leaves an item already on the ladder. The sender rung is gone: an untaken hand-off no
longer goes back to the session that handed it over.

A failed delivery alone moves nothing. A second failed push of a hand-off notice sends the item on only when the mover's pane is gone; while the pane is there the item stays, and the take clock runs
from that failure as it does for a line that waits. A retired session is never picked to take an item.

The dates pass is a third way in, and the pane stops being one: the dates pass (a wake passed with no write since) sends its
message to the mover, and that message is the ask: `enter_quiet` writes the item's entry with `via` = "silence", on the look, its clock started when the message went. The entry is for that silence alone (`act`, the item's activity clock then):
it ends with activity on the item or a new mover (`quiet_over`), and neither a write that is no activity nor the mover's bare confirm restarts it. The stall pass does not start a ladder from a pane with no turn running; it takes the rungs of
the entries the hand-off audit and the dates pass made.

The episode, its restarts and its bounds are stall.py's (`episode`, `expired`, `spent`, `not_due`, `due_at`): any write to the item, a new mover, or the mover's own confirm (at most
`stall.RESTARTS` times) starts a new episode. On this ladder (`episode` here) an item the hand-off audit brought stays on it through such a restart, for the same mover and a hand-off still
untaken: the ask is not sent twice, and the look comes `LOOK` minutes after the last rung. A new mover, or the mover starting work on it (the hand-off is taken), ends it. The cold call is made at most
once per item in `stall.KEEP` seconds. The rungs after the ask are taken by the stall pass, so they wait while it is paused. `unwind` reads an entry back in stall.py's shorter table when the flag
is turned off in the middle of a ladder.

## waits/server_fixes.py

server_fixes.py: the server's facts-only fixes, and the record that keeps them from fighting a mover.

A write or a stored item that is not quite right in a way the server can tell from facts it already holds (a wake that is the whole of a wait, a front agent named mover where the
project has a builder, a wait reason written in the item's own next or description, a past pick quoted in a wait's words) is put right by the server, which then says what was wrong:
the write goes through, the fix is a line in History (`stall.note`, shown as "stackshot: ..."), and the reply (or a message, for a fix made by a pass) names it. The server never closes an
item, never writes an ask, and never changes an item the owner moves (needs decision, the owner as mover).

The fixes (each a key of FIXES):

```text
  wake_park     a wake that is the whole of the mover's wait is parked: hold=true with a wait_basis made from the step's own words (the write: service/wait_fixes `_date_only_wait`; the ten-minute filing
                pass: service/wait_fixes `_wake_park`, through audit_run.Env.wake_park)
  front_mover   mover or then set to a front agent by another session is set to the project's builder instead (service/gates.py `fix_front_mover`); with no builder the write is refused as before, except a `mover` or `then` set to a live front agent of the item's own front-only project by a session some project page lists (a mover's target is told by a notice, a then's by the answer or the wake); and a value that a live front agent of the item's own project sets to a sibling front agent of it with the owner's words in `said` is kept as sent and told (a mover's target by the hand-off notice)
  wait_reason   a hold with a wake and no reason, whose own next or description already says what the item waits for on the wake's day, takes that line as its wait_basis (`_fix_loose_reason` in service/update.py)
  wait_end      a next line that waits in words for another item, a pull request, a machine coming online or a link, with nothing telling the item when that happens, gets the wait the line names
                (after, an event wait, an anchor wait, or a step proof), with a backstop day; the ten-minute filing pass only (service/wait_fixes `_wait_end_fix`, wait_end.py, through audit_run.Env.wait_end)
  outside_park  an idle item whose every open step is an outsider's (a name that is no session and no member) is stored as a relay wait on that outsider, until a day within the wait cap; the ten-minute filing
                pass only (audit/outside_park.py decides, service/wait_fixes `_outside_park` writes, through audit_run.Env.outside_park); no message is sent
  dated_step    a step of the owner's that names a time ahead ("call the clinic after 08:00 Thu"), on his move with no wait, is stored as a wait until ten minutes before that time; the item keeps his
                step and he is the mover when the wait ends (model/step_moment.py reads the moment; service/wait_fixes `_dated_step_park`: after an update or create tool write, and in the ten-minute pass through
                audit_run.Env.dated_step_park). A write that ends the wait (clear_wait, clear_hold, clear_wake, until none) records the moment in `metadata.fix_declined` and it is parked no more; no message is sent
  settled_pick  not a write: the readers that take words for a wait on the owner (board_report's mislabeled-state check, the server's hold note) skip a quoted span and a pick he already made
                (`settled_out`), so a past answer quoted in a wait is no wait on him
```

A mover who disagrees sends that fix back and the server leaves the field alone: for wait_end `clear_after`, `clear_wait` or `step_proof=none` on what the server set records the line's token in
`metadata.fix_declined` and the pass leaves that line alone; for wake_park `clear_hold=true` on the item the server parked records the wake in `metadata.fix_declined`,
and neither the write nor the pass parks that wake again; for outside_park `clear_wait=true` records the steps' words (`send_back`) and the pass parks the same words no more; for front_mover the same mover value sent again by the session whose write was fixed, less than a day after, goes through as sent
(`metadata.server_fixed` holds the value it substituted, bound to that sender and the time, until it is sent or a day passes; another session sending the value is substituted as a new case);
for wait_reason the mover's own wait_basis in the call is used as given, and for settled_pick nothing is sent back (it is a reading, not a write). A fix is bound to a token (the wake, the
field=value), so a changed value is a new fact. Both keys are the server's bookkeeping and move no clock of the item. Each fix made while a write runs is counted in the call log (`call_log.counted`), and the same writer's next write on the item within an hour that sends it back is counted there as a bounce-back
(`call_log.undone`), for the weekly report; a fix a pass makes (no writer) is not counted, and its send-back stays in `fix_declined` alone.
Stdlib plus the repo's stall module.

## waits/reports.py

reports.py — does a background agent's message to a front agent clearly only report?

the owner's rule: a front agent (a session he talks to) is woken by a message only when it has something to do or to tell him. A builder's
`[for <owner>]` message that only reports done work on a board item wakes the pane for nothing: the item already carries the state. So
the message tool (service/messaging.py `_builder_report`) writes such a message onto the item it names and delivers it to nobody.

A list of ask words always misses some ("awaits your merge", "Take X", a fact he must know that has no ask word in it), so the test
is turned around: **only what clearly reads as a status report is held back; everything else is delivered.** A text is a
report only when ALL of these hold, and `report_doubt` names the first that does not:

```text
  1. no `?` anywhere (a URL's included) and no fenced block; a code span only when it is an id, sha, path or short command;
  2. no word of trouble, waiting, asking, deciding or negation (TROUBLE: fail, broke, rolled back, cost, $, blocked, wait*, await*, pending, need*, must,
     should, require*, review*, ready, approve*, decid*, confirm*, please, option, not, -n't, no longer, yet, still, never, nothing (but not "nothing changed", "nothing else to say"),
     no (but not "no change", "no changes", "no unit changed", and "no change(s) merged" is trouble), none, no one, zero, without, except, partly, partial*, half, in use, red, only, "3 of 5", "3/5", minus,
     "other than", "apart from", "in part", mostly, "for now", omitted, skipped, "timed out", errored, aborted, unreachable, degraded, unmerged, abandoned, superseded (a status that says what is missing:
     "nothing merged", "done except the docs"; the clean bills in CLEAN are no trouble: "no issues", "no conflicts", "no errors", "nothing to report", "closed without merging" ...), plus the configured
     [keywords.reports] ask_words …); a sentence that opens with an answer word ("yes, finished", "no, merged") is not a report either (see ANSWER);
  3. no word that puts the action on someone: the owner or one of his aliases, you, your, owner, keeper, a front agent's name (`avoid`);
  4. no future or conditional (will, once, when, if, then, until …): a plan is not a status;
  5. every sentence, once the mark, the `For <agent>,` address and the ids (items, PRs, shas, numbers) are taken out, is short and says one
     of the status shapes (STATUS): done, live, merged, released, deployed, closed, opened, fixed, passes, green, recorded, written, pushed,
     landed, unchanged, complete, finished, removed, retired, "is up", "no change". A sentence holds one of them anywhere ("the item is complete", "Done (<sha>)").
     Two words are status only in one form, because in another they are trouble: "taken" only as a sentence of its own ("Taken." is the claim of an
     item; "the port is taken" is a problem) and "stopped" only in the passive ("the watch is stopped"; "the runner stopped" is a crash). The words of
     trouble, negation, asking and planning above still stop it.
```

Anything else is delivered, and so is a failure in the check (the caller's). Stdlib only.

## waits/watchers.py

watchers.py — the waits' watchers of the item model (the design: docs/design, section 4 and the pause line of section 5).

A waiting item names what it waits on (model.py: wait_kind time | item | anchor | relay | event), and this module says when that wait is over and what the item turns into. The pure
half lives here: the readings (which items the watchers own, which are due, on what cause), the text of each arrival, the relay's fixed ask and its options, the chases, the
reading of the owner's answer to those asks, the date he gives. The server (server.py, the `_watch_*` functions) reads and writes the items, sends the messages and calls these.

```text
  The watchers act ONLY on an item with a stored wait_kind. Every other item keeps today's wake pass and `after` release
  until the step 4 migration, so no item is moved by two mechanisms (`watches` is the gate those read). That pass reads an ask_by only beside a relay or event kind, so a waiting item whose one date is an
  ask_by with no wait_kind is woken by nothing (`nothing_wakes`): the audit reports it (wait_end.py) and the brief lists it.

  time    the wake passes → alive, the post-wake mover
  item    the last `after` item closes → alive, the post-wake mover; the backstop (ask_by, else the wake) passes first → alive, the post-wake mover, with the note that the item
          it waited on is still open
  anchor  the anchor module delivers a notice for the anchor → alive, the post-wake mover, the notice's gist on the item (the mover judges a false hit); the backstop passes
          first → alive, the post-wake mover, "the anchor stayed silent"
  event   the server is told of the fleet event the wait names (event_waits.py: a PR merged or released, a recycle, a fleet op's result, a job's run) → alive, the post-wake mover, with what
          happened; the backstop passes first → alive, the post-wake mover, "the event did not come". The stall pass does not run for it (a waiting item has no mover to nag)
  relay   the ask-by day comes → alive with the owner as mover, a ready question: Q_RELAY, with what is waited for after it on its own, and three choices: it happened / wait 1 more week / stop waiting (any other wait is a note in the box). Not when the item's own steps show its work done (one done, none open) or the wait's event names a session the registry knows (and needs holds no decision or external): then the item goes to its mover, to close it or to ask that session, like a wait whose needs names a session
  list    several waits of any of the kinds above at once (waits/wait_list.py): each line is marked when it arrives, and the item comes back when every line has (`all`) or the first has (`any`) → alive,
          the post-wake mover, with what arrived and what did not; the backstop day passing first → the same (an open relay line then asks the owner, as a relay's ask-by day does). No chases on a list

  Chases (a relay or anchor wait): a follow-up an older item logged is only read (no call logs one now). With two on the item, the wait's next end (the ask-by day or the
  backstop) brings the item to the owner as the "stop waiting?" question (Q_DROP, the same three choices) instead of the usual arrival. Reading taken: "after two chases with no reply"
  is judged when the wait comes due, since only then has the last chase had its time to be answered.
```

[model] pause = true holds every transition here (and the wake pass beside them); when it turns false the due ones fire in one pass, one message per recipient.

## waits/successor.py

successor.py: open items left behind by a session that is gone reach their closest live successor.

When a project's last agent is retired (or any session that moves an open item goes), the item must not sit with a mover nobody can reach. The audit finds those items
(`orphans`) and hands each one to the closest live agent (`pick`); this module only decides, the server writes (service/handoff.py `orphan_handover`, through the hand-off path of the
minute pass) and the audit run reports (audit_run.orphan_stage). Pure functions of items and the registry: no server import, no clock, no write, so the same call gives the same
answer twice and a second run finds nothing left to do.

```text
  agents_of(entry)                         a registry page's agents as (name, kind) pairs, closest first: its -main (kind "main"), its other front agents ("front"), its background agents, builder first
                                           ("back"); a page with a name line and no front agent has that one session as its front agent
  pick(project, reg, live, ...)            → Pick(name, reason, tier) | None: the closest LIVE session for an item of `project`, by closeness, the first that is live:
                                           1. own      the project's own agents (the page that lists any: the item's page, else the nearest page above it): -main, other front, background
                                           2. parent   the pages above that one, nearest first: their -main, then their other front agents
                                           3. hub      the hub page named by a `hub:` line: the same
                                           4. scope    the scope's general -main agent (anchors.general_main)
                                           None when nothing is live: the item stays and is reported, never given to a guess
                                           The board's front agent takes no item while the board's `back` field is set (anchors.past_door): its back session is the candidate in its place, at the same closeness
                                           An ALIVE item tries the project's background agents first (tier "back": the builder, then the others): the minute pass sends no notice to a front agent
                                           and never chases one, so a front agent takes an alive item only when no background agent is live (Pick.front, and the History line says so). A FRONT-ONLY project
                                           (anchors.front_only) has no builder to go to, so its new holder is told once (Pick.told, FRONT_TOLD: the server sends the hand-off notice, service/handoff.py `handoff_exec`).
                                           `pick` decides that once (`front_only`, default: judged from `reg`; the server passes the roster-first anchors.front_only) and the server sends by Pick.told, never by asking again
  orphans(items, derive, gone)             the open items whose session of record is gone: an alive item's mover, a waiting item's post-wake mover; never an item a human moves
  plan(items, reg, derive, gone, ...)      orphans(), each with its pick: a row {gid, project, state, from, gone, to, reason, why} with `to` "" when nothing is live
```

A session of record is "gone" when `gone(name)` answers a reason (the server's dead-pane rule); an item whose mover cannot be named at all is an orphan when its project has no live agent.
The owner (a human) is never a session of record to move: an item he moves, or waits on him, is left alone, and neither is a name that is no session (handoff.is_session_name: the server's, the cold call's, a script's label).
A HELD item (metadata.hold) is left alone: it waits on its wake. A parked item (no hold flag) whose post-wake mover is gone is moved. Stdlib plus anchors.py, handoff.py and model.py.

## waits/wait_loop.py

wait_loop.py: a loop of waits (item A waits on item B, B waits on A, or a longer ring) and how it is found.

The write path refuses an `after` that would close a ring (service/mover_steps.py `_after_reaches`), but a ring can still form: a wait written only in a step's words ("once board#N closes") is no link the write
test reads, two writes can cross, and an older item can carry a link the test never saw. Nothing then moves either side until the backstop day of one of them. This module reads every wait one open item has
on another open item and finds the rings. It is pure: functions of dicts and strings, no store, no clock, no message. The walk that feeds it and the notice that follows are audit/wait_loops.py's.

What counts as a link (`reads`):

```text
  after   an id the item's `after` names, and an item line of its list of waits that has not arrived (the two sources the write test walks, wait_list.item_ids) when the list is mode `all`; a parked item's
          `until` with an `after` is the same `after` link, the date is only its backstop. A list in mode `any` is no link at all, whatever its lines: it ends when ANY line arrives, so it always has another
          way out (a time, an anchor, another item) and is no wait that none of the items can break. (The simpler of the two rules: one test of the mode, no weighing of which lines could arrive.)
  words   an open step of the item whose words wait ON another item: `waits_on` below. The wait-end rule (wait_end.py `_item_refs`) reads any clause with a time word before an id ("after merging, post the
          result on board#N", "when done, tell board#N") because it only asks a mover to state the wait; a ring told to two movers and told again must be a wait for certain, so this reader keeps only the
          clauses where the item is the thing waited for, and skips an ambiguous one (a ring missed is cheaper than a false alarm that is told again and again). A wait the server later turns into an `after`
          (the wait-end rule) is the same link under its other name, so it keeps its place in the ring and its age
```

A link counts only between two OPEN items. A link to a closed item or to an id no item has ends nothing and loops nothing (the target closed: the wait is over; no such item: nothing to wait for), and a step that
names its own item is no wait. An item that names itself in `after` is a ring of one.

The rings (`loops`) are the strongly connected parts of the graph of those links (Tarjan), so a ring of two, of three or longer, and a ring with a chord, are each one finding. For a part with more than one
ring in it the loop told is the shortest ring through the newest link (`cycle`), which is also the link to break: the link written last is the one a writer added to a graph that worked, so cutting it
restores what held before. The age of a link is what the caller knows of when it was written (`stamp`); a tie is settled by the higher item number, so the answer never depends on the order the items were read.
The fingerprint of a loop is a short digest of its links, so a ring that stands is the same ring minute after minute and a ring that gained or lost a link, or moved to other items, is a new one.

Imports the domain only (model, waits).

## waits/handover.py

handover.py: a finished step reaches the session the next step names, by the system, not by whoever remembers.

A step is done (ticked by its proof, or marked by hand) and the next open step opens with another session: the item's mover becomes that session and it is told, with the step's text. The notice of
a ticked step goes to the item's mover; the session named on the next step is told by this module. This module decides; the item is written and the session told by the server
(`proofs.handover` (service/proofs.py), called by `proofs.proof_item` and by `update` when it marks a step done), and the audit reads the record it leaves (`audit_checks.check_step_handover`).

```text
  next_open(meta, keeper)                      (text, opener) of the first open step that is not a bare sub-step: the step whose session is next
  peer_opener(row, item_project, front_only)   is the step's opener a live front agent of the item's own project in a front-only project: the one front agent a hand-over, the write check and the audit's reword treat as a session
  open_before(steps, i)                        is a step open before position i of the checklist: only then can a hand-over carry the item to the step at i
  decide(meta, keeper, mover, kind_of, down_of, same)   {"action": move | fallback | none, "to", "step", "hash", "why"}
  mark(meta, h, kind, to, at, why)             the record, `metadata.handover` = {"step": <hash>, "kind": moved | fallback, "to", "at"[, "why"]}; one record, the last step handled
  skip_reason(meta, mover, same, label, owner)   why the hand-over leaves an item alone: parked, a decision wait, needs naming another session (the server and the audit share it)
  fresh(before, after)                         the record after a write when it is new or changed: the History's `step hand-over: …` line
  handled(meta, h, kind)                       was the step with hash `h` handed over (kind "moved") or fallen back on (kind "fallback") already?
```

The first open step decides, in the checklist's order: several open steps are several sessions' turns, each handed over in its turn when the one before is done. The rules, in this order:

```text
  - no open step, a step that names no one, or one that names the item's mover: nothing to do;
  - the owner (his step is his; the system never moves an item to him), a front agent or a retired session (the front-step rule of front_step.py moves its step on, and no item notice wakes a front agent),
    a name that is no session of the fleet: nothing is moved. One front agent is a session here: a live front agent of the item's own project when that project is front-only (peer_opener: the pair
    `mover=` already allows, and a hand-off notice is exempt from the front gate), so the step hands the item to it like to any other session;
  - a session that is down or unknown (no pane, its last turn ended in an error): the item stays with its mover, who is told the step and why ("fallback"); the step is never lost;
  - otherwise the mover becomes that session ("move").
```

Idempotent: a step already handed over (kind "moved") is not handled again, and one that fell back is told once; it is handled again only when the session can be reached.
Pure functions of strings and metadata: no server import.

## waits/dated_wait.py

dated_wait.py — a doing item that is only waiting for a later day (an item that something holds up is marked waiting, not alive).

A stored `doing` item carries no expected time, so a doing item that is really a wait is written one way: the item has a wake (one it still carries from before `until`) some hours or a day away, and every open step of its
next is dated for that day or later ("Mon Mar 2nd after the 09:00 run", "after 2099-03-02"). Nothing can happen before then, so the board shows it as waiting on a time until the wake, without a write; the stored state stays doing.

The rule, deterministic and conservative (a doubt keeps the item doing):

```text
  * the item is open, its state is doing (stored, or read from its fields when none is stored: a wake and a mover with no stored state read as doing), it is not parked and its mover is a session;
  * it has a readable wake, more than [waiting] dated_wait_min_hours (1) ahead of now;
  * it has at least one open step, and every open step names a date (states.named_dates: "Mon Mar 2nd", "Mar 2", "2099-03-02") that is a later calendar day than today and not before the day of
    that time and at most MAX_AHEAD_DAYS (60) after the day of that time (a yearless date that rolled a year forward is no wait). A date counts as a wait only when the step
    says it waits for it: a waiting word (after, once, until, till, when, following, wait, waiting) stands directly before it, or with one filler word (the, a, on) between, in the same clause, or it opens the step (line start, or right after its `<name>:` opener) with a waiting word right after it ("Mon Mar 2nd after the run"). A date right after
    by, due, before, deadline, closed, since, on, ended, finished, done, eta or target is a deadline or a reference, never a wait, and neither is one followed by deadline or due, or one after a
    comma, colon or dash behind other text ("deadline: Mar 3", "land the PR, Mar 3 at the latest", "Mar 3 - draft the notes"). A step with several waiting dates counts by its earliest. A step with no such date means the agent can act now: the item stays doing. A bare sub-bullet (a line with no `<name>:` opener) is part of
    the step above it, as the checklist draws it. A time of day in a step is not read: the day decides.
```

A doing item whose wake stands on a stated real-world reason (metadata.wait_basis, read for that very wake: `waiting.basis_of`) and is still ahead is a wait whether or not it is parked (`basis_wait`): the basis
names what the item waits for, so the board lists it as waiting until the wake with that text as the reason, and nothing is read from its steps. A wake with no wait_basis and no until is a backstop and the item stays active. Once the wake has passed
the item reads as it is stored again.

A doing item that is PARKED with a wake more than that hour ahead is the other case (`held_wait`): the hold is the park, the wake the day it ends, and nothing is read from its steps. A hold with no wake, or a
wake already past or within the hour, is no wait here.

Pure functions of an item and a time, no server import; model.view and audit_run share this one copy.

## waits/until_pass.py

until_pass.py: the data change that rewrites the waits stored before `until` as `until` (until_write.py has the mapping; the ops until and ununtil of POST /client/migrate run it).

Items stored before the until writers carry a wait in the old fields: `wake`, `ask_by` and `hold`. The writers store the same wait as one date, `until`, and a `wait_kind` where the old fields
imply one. This pass gives a stored item the form the writers would give the same wait today, through their own `fold` (until_write.py), and nothing else: it is not a second mapping.

What a stored item gets (`plan_for`; the server's `one` refuses any item whose reading would change):

```text
  wake (+ hold)        until = the wake, the hold flag gone (a wait on the date alone, or the stored kind time); its stamp (hold_set: who set the hold, and when) stays on the item; a hold that waits on an anchor scoped to the item or on a pane recycle keeps its flag
  ask_by, wait_kind    until = the ask-by day (a relay), or the earlier of ask_by and wake (an anchor, item or event wait); the kind stays
  ask_by / wake beside an after link with no kind    until = the date, wait_kind = item (as create and update store it)
  a bare wake (no hold, no kind, no wait_basis, no after link)    kept as it is: it is a backstop (a hand-off's, or one stored before until), not a wait, and as `until` it would park the item
  an ask_by with nothing beside it (no wake either) on an item that waits    kept as it is and listed: no watcher and no wake pass reads that date, so nothing wakes the item until someone re-saves it with a date
  an item with no old date, or one that stores an until and an old date both    left as it is (the second is listed)
  a date the old code did not act on (an ask_by the old watchers did not read: they read it only for a relay, or as the backstop of an item wait, or of an anchor or event wait they could end, so one beside no kind, a time kind, an anchor wait with no anchor or an event wait with a bad phrase was never read; or a wake with no hold on a wait the watchers did not own (no kind, an anchor wait with no anchor, an event wait with a bad phrase), which only got a notice)
                       As until the watchers act on it. A date already past is NOT migrated (it would wake the item on the next tick): it is listed as "already due" for a person to re-save with the date meant;
                       a future one is migrated and listed as "newly watched", with the day it wakes and how it was read before (never watched, or only a notice). An item with a wake and a hold is not in
                       this class: the old wake pass released it at the date, as the watchers do.
```

A rewritten item also gets one History line (metadata.stall.log, shown as "stackshot: ..."), which says the wait was rewritten as until; no other key changes (the other keys of `stall` stay; a `stall` that is not an object with a plain log is left alone and the item gets no line), no clock moves, nobody is told.
A hold + wake whose release differs from the old wake pass's (release_differs) is migrated and listed with the reason; an item whose reading would change, its model conflicts included, is refused.

Pure functions of a metadata dict and callbacks: no server import. `entry_for` builds the undo entry (the keys before and after), `apply_edits` the new item.

## waits/wait_list.py

wait_list.py — a wait on a LIST of waits (pure functions of an item's metadata, no I/O, no model import; the one module that reads `waits`).

An item can wait on several things at once, of any kind (time, anchor, item, relay, event), and the list has a mode: `all` (the item comes back when every line has arrived) or `any`
(when the first does). Either way it comes back on its backstop day at the latest. An item with ONE wait is not a list: it keeps its single-wait fields (wait_kind, wait_anchor, wait_event, after,
until) and nothing here reads it. Mixed groups such as A and (B or C) are not supported.

The stored shape (a contract):

```text
  wait_kind   "list" (the sixth kind)
  wait_mode   "all" | "any"
  until       the backstop day (required): the one date of the item, in the stored `until` format (YYYY-MM-DD or YYYY-MM-DDTHH:MM)
  waits       2 to 8 dicts, each {"kind": time | anchor | item | relay | event, ...} with the fields of its kind:
                time    until (a date or date-time in the stored `until` format)
                anchor  anchor (the url) and event (the text of what is expected there)
                item    after (ONE item id, a string)
                relay   event (what the owner relays, text)
                event   event (a fleet event spec: event_waits.py)
              and, set by the server only, "arrived": {"at": <epoch seconds>, "what": <short text>}
```

A list that does not hold (fewer than two lines or more than eight, an unknown kind, a missing field, a mode that is not all or any, no backstop day) is not a list: `valid` is false, `lines` is
empty and the item reads as it would without it. Every caller goes through this module; nothing else reads `waits` by hand.
