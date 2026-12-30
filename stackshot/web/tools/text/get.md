## text STALL_FORM lead
A `stall:` line is a step the stall pass took because the item's mover had no turn running (a read shows the last 3 of the
last 7 days, then `N earlier stall lines hidden`; for a background agent as
mover, follow-ups after the first notice go by the item's step status, not its pane): resend (the notice again), cold
(a call named who takes it, or closed it), builder (handed to the project's builder), recovery (nobody could take it:
one message goes to the front agent when the project has no builder, to the fleet's builder
otherwise, and the item stays with its mover). When a step is wrong: (1) undo it on the item with update: mover and
next back; status=open with a new next for a close; a notice or a recovery message already sent cannot be unsent and
needs nothing; (2) fix the cause through a normal PR to {{NAME}} (hand it to the project's builder); (3) if wrong
steps keep reaching {{OWNER}}'s call before the fix lands, ask him for a pause that ends by itself. Never switch the
pass off: {{NAME}} refuses `[stall] enabled = false` and a `paused_until` unless `[stall] pause_item` names a board
item that carries {{OWNER}}'s own answer approving a pause (it says pause) from the 4 hours before it saw the setting,
and no pause lasts longer than 24 hours. An `audit:` line is the newest hourly audit line the server wrote on the item
(`Audit hh:mm: verified …`, `Audit hh:mm: idle, nothing verified`, or, when the server could not tell and the item is
not idle, `Audit hh:mm: a subagent of the mover is running, not tied to an item, nothing verified` or `Audit hh:mm:
the mover's subagents could not be read, nothing verified`), about every 50 minutes for the first 24 hours the item is
silent and then every 6 hours; it is the server's own record of what it saw, not a step of the stall pass and not a
write by the mover. A `p1 alarm:` line is the stalled top-priority alarm, which is no step of the stall pass: an open p1
item an agent moves (not one waiting on {{OWNER}}, not a parked one) that has had no real progress for 30 minutes
(`[stall] alarm_minutes`), or whose newest work line states an `ETA HH:MM` that has passed, sends one message to its
mover and one to {{OWNER}}'s front agent (the item's contact, when that is a front agent), at most once an hour per item, grouped when more than 3
items alarm together. Real progress is a step marked done, a pull request opened or merged on one of the item's anchors,
a commit on an anchored pull request or a passed verification; a confirm, a next edit, a work-line edit, a note and a
description edit are not. The ETA is read only in the form `ETA HH:MM` (24-hour, {{OWNER}}'s time zone, any case, an
optional colon after ETA) on the newest work line. A `health:` line is a step of the board health check (every 30 minutes, over every board): it woke or handed on an item whose session mover had made no progress for an hour or had not answered a wake for half an hour, or raised it as a decision after another hour with no move; it is the server's record and no write by the mover.

## param item_id
An item id (<board name>#N, and the old single-board id form still reads; a bare number N or #N is read as <board name>#N; <letter><n> for an older item), or a notice id: the twelve hex
characters a message to a project returns ("notice a1b2c3d4e5f6"; six on an older notice), which shows the router's ruling of that notice.

## description get
Read one item by id as shown (<board name>#N, or the older letter-and-number form for an older item). It shows `needs:`
(whose move it is: decision, external and the sessions named), `after:` (the items that must close first, each with
its state), `observers:` and `contact:` (the agent the person talks to about the item: the one configured front or a front agent the project lists, else the project's lead). `pr ref:` (an open item's public-safe name, `bx-` and eight characters: a pull request in a public repository may not name the item's id, so put the ref on a line of its own in the PR body or end the head branch with it, and the server anchors that PR to the item so the item follows its merge). `project:` is the item's
top-level project; `(filed on <page>)` is the page it is filed on, the one update(project=) takes. It leads with
`mover:` (who moves the item now) and `then:` (who takes it after his answer or step; shown only while he moves the item or picks it up); History says who created
it. A `times:` line under the title gives `created <time>`, `completed <time>` (a closed item) and `last progress <time>`, read from the item's History in the store's git and shown in the board's time zone. Last
progress is the last change that moved the item: a step marked done or dropped, a state change (the status, the wait, the mover, the state or the needs: an answer that hands the item on is one), a pull request recorded as merged, or a
mover's work line with new text; a confirm, an audit line, a note, a reply, a new or reworded step and a description edit do not move it. When a confirm is newer than the last progress the line also says `confirmed <time>`, so a confirmed item does not read stalled; the confirm still is not progress. The times are worked out when an item is written and kept by the server, so the line may be missing shortly after a server start, while older items are filled in; a time that cannot be told is left out. The reply ends with `pages owed:` (page keys) and how long ago they were last settled: a page write or a pass of the server settles them, never this read. A `state:` line (with the fields that state carries) shows only for an item that stores a state; an item that
stores none shows no state line and no derived one, and its `model:` line says alive or waiting and who moves it.
An open item that waits on an anchor also shows `matches: <n> since <time>, last <time>`: the notices the anchor receiver logged for its anchor since the wait's own stamp
(`matches: 0 since <time> (watcher alive, nothing seen)` when none came); it counts log lines, so a burst of events is one, it reads 30 days back at most, and a wait stamped when the watcher first saw it counts from then.
On a shared board an anchor that reads a person's own account (mail, Drive, a Slack direct message) is never watched: the line says `matches: not watched: this board is shared and does not read a person's own account` and, with no consent record, that a member's personal board would have to tell the item. An item with a consent record (`metadata.consent`) also shows `consent: <state>; for <source> (<condition>) on <item>; may cross: <scope>`: whether the member was asked, checks by hand, declined or stopped, and whether only a verdict may cross; it never holds any text of the source.
`model:` says alive or waiting, the mover and what it waits on (a time, the close of other items, an anchor, an answer
relayed to a person, or a fleet event, shown as `a fleet event (<the event>; backstop <day>)`); on a doing item the
board lists as waiting it ends with `· the board lists it as waiting until <time> (<why>)`: the item is stored as
doing, but its date is more than an hour away (`[waiting] dated_wait_min_hours`) and every open step is dated for that
day or later, so it is listed as waiting until then; a date alone (an until) is a wait
until it and the item is listed as waiting, except in a write that hands the item to another session, where the date
is only that hand-off's backstop and is no wait (unless the item is parked or carries wait_kind, wait_basis or an after link,
in this call or stored by an earlier one: then the date stays a wait); for a date an item still carries from before until (a stored wake):
on a stored doing item that is parked, with a wake more than that hour away it is listed as waiting until the wake
(`parked until its wake`), and on a stored doing item that is not parked whose wake is still ahead and carries a
wait_basis: it is listed as waiting until the wake with the basis text as the reason (an item parked keeps `parked
until its wake` as the reason, a basis or not; a wake with no wait_basis there is a backstop and the item stays
active). A wait on a date alone that was accepted with a wait_reason shows `wait reason: <the reason> (for the wait until <day>)`; it is kept while that wait stands and the board health check reads it as what the wait is for. An item shows only its real dates (until, due) and no expected time: nothing is sent when a date
passes, so whoever reads it closes the item or moves it through update. `next:` holds the open steps (the first open
step first), followed by a `named in next:` block with one line for each <board name>#N the next names (up to 8, the item
itself left out) and that item's live state, so nobody relays a stale status: `<board name>#N: closed Tue Feb 3rd 2099 14:10
(done)`, `<board name>#N: open, mover my-engineer`, `<board name>#N: open, waiting after <board name>#N`, `<board name>#N: not found`; and a
`checklist:` block, also while every step is still open, lists every step with its position (its own number, which never moves: finished steps first, then the open ones in the order the writers' lines stand in next, so a new step can read 4 before 1), status, who marked it and
when: the positions `update` takes in done=[…] and dropped=[…] and reword={n: …}. What a write recorded with `said` shows as one line
each: `Acked-by:`, `Suggested-by:`, `Reported-by:` or `Done-by:` (a pasted result that proves a step, not his words)
with the session, the time, checked or unchecked, and the quote. A `brief:` block is the item's brief (the text its mover wrote for deciding; the field, not the `brief` tool), printed as stored (its Answer: part is the mover's reply to his latest note). A `check:` line is the done check the server runs itself and what its last pass read; on an item that came from a request the mover has finished it reads `delivered <session> <message id>` and the delivery state read for that message (waiting, answered, unknown or drawn): the item stays open until the reply that carried the result is drawn on the person's screen, then the server closes it. The item model is on docs/design. item_id can also be
a notice id, the twelve hex characters a message to a project returns ("notice a1b2c3d4e5f6"; six on an older notice): get then shows the notice
instead of an item, with its `sender:`, `sent:` and `project:`, a `text:` excerpt, the router's `ruling:`
(passed to whom, merged, archived, held or dropped) with its `reason:`, its `rule:` (a code rule or the router's call) and
who it was `ruled by:`, the `item:` it went onto and when it was `ruled:`; a repeat dropped by the rule in code also
names the notice it repeats on a `repeat of:` line; a notice not ruled yet shows that it is still held for the router
and when that is `expected:`, and a `last try:` line when the router's last judgment of it failed (a notice the router
gave up on shows `ruling: none, stuck` and its `reason:`); an id no routing log holds answers "no notice
<id>". A note he sent with files shows them on its answer line (`[files: name (size), …]`) and, under his answers,
a `files:` line for each with its address: fetch one with `Authorization: Bearer <this machine's client token>` (a GET to
that address; the same token the client calls take); a session with no token reads it with `get_file` (the item id and the file id in that address). A file is kept until 30 days after the item closes. A reply that begins `moved to` followed by the new board, the new number and a link is a stub: the item left this board, and the new number is the one to use.{{STALL_FORM}}
