# Model modules: the module notes under `stackshot/model/`

What this page covers: the module notes of the modules under `stackshot/model/`. Back to the [README](../README.md).

## model/ask_leaves.py

ask_leaves.py — a wrong ask leaves the owner's move on its own, a dropped dependency reminds its author (a pure module, no config and no store).

An ask that stands on an item is the owner's move. The server removes it from his move in ONE case: its author writes, alone, one plain sentence saying the ask is wrong or moot. A board item the ask
waits on being dropped only reminds the author, on his next write to the item: a gate is a precondition, not the thing asked, so a dropped gate often makes the ask more live, and only the author can
tell. Four things are read here, each from what the item already holds; the server's writes are in service/asks.py (`_ask_leave`, `_ask_after_write`).

```text
  the record of an ask   `metadata.ask_rec` = {by, at, text}: who wrote the ask, when, and its text. Stamped by `stamp` on every save that changes the ask (the author is the writing session; a
                         server save has none); a new ask also drops `ask_left`, the record of the one taken off. It counts only while its text is the ask's, so a stale record is never read.
  the author's word      `author_says_wrong(texts)`: the ENTIRE new text of a write by the ask's author (all its new lines, joined) is exactly one sentence of the closed shape, with at most one list bullet
                         ("- ") before it and a full stop after it: "the|this|my ask is wrong|moot|stale|void|obsolete|no longer needed|no longer valid" or "this|my question is ...", with "now" or
                         "anymore" at most after it. Any other new line or sentence in the write, a label ("Note:", "Fix:", "Pat's review:", "infra-reviewer:"), a quote, a hedge, a question or another
                         language leaves the ask standing. Only text that is new in the write is read (`new_lines`): a line that is, whole, a line the item already held (compared line by line, never as a
                         part of a longer line) is not the author's word again. The server acts on this and on nothing else a session writes.
  the dependency         `depends_on(ask)`: the board ids the ask's text names after a gate form, "after|once|when|until|following board#N lands|is merged|is live|is done|...", "waiting for|on board#N to
                         land|merge|finish|complete" or "depends on board#N landing|merging|finishing". `dropped_deps(ask, lookup, ask_at)`: those of them closed as DROPPED AFTER the ask was written (a
                         superseded item continues in its replacement, so it counts only when the chain ends in a dropped item, which `lookup` follows; with no ask time nothing is found). Only a
                         reminder reads them (`dropped_line`), never a removal.
  the owner's notes      `notes_since(meta, since)`: his comments and notes on a step since a time, for the author to read at an ask-time check and in the reminder.
```

The server only takes the ask off his move on the author's plain sentence (and keeps what he wrote as comments); it never writes an ask, closes an item or answers for him.

## model/bullet_text.py

bullet_text.py — the pure half of the board's bullet form: how long a line reads, whether a description keeps the form, and how a script's or a model's
text is made into short `- ` bullets.

Used by server.py's description and next gates, by the cold call's close (cold_call.validate), by the question route (service/question.py `_question_text`) and by the re-bullet pass
(rebullet.verdict), so every one of them counts, judges and clips alike. Stdlib only; no state.

```text
  visible_len   a line's length as it reads: a Markdown link counts as its words (its destination, in any common form, is cut out) and a naked URL not at all
  bare_urls     the http(s) URLs a text writes outside a Markdown link, a code span and a fenced block (the ones the page may not draw as a link)
  judge         the one judgement of a description's form: at most max_lines lines, every line a `- ` bullet of at most line_max visible characters, with two exemptions
                (a `>` quote line is not held to the marker, a fenced block is held to nothing but the line count)
  first_bullet  the text of a description's first `- ` bullet (a fenced block and a `>` quote line are not bullets), None when it has none
  goal_of       the sentence a description's first bullet gives after its `Goal:` label (the label is case-sensitive and sits right after the dash), None when the first bullet does not open that way
  stated_goal   the goal a stored description gives however it wrote it: `goal_of`, the same once the label in another form is put right (relabel_goal), else the first bullet
  goal_words    the words of a goal sentence, for asking whether a rewrite changed them: case left out, spacing and punctuation only between words, a link as its words
  split_long    a description's long bullets cut at a sentence end (first tier), else at a comma, colon, spaced dash or opening parenthesis (second tier: `split_long_ex` also says how many needed it)
  clip_bullet   one bullet shortened to `line_max` visible characters at a word boundary that lies outside any link and any naked URL, then an ellipsis
  bullets       a text as `- ` bullets, split on lines only, each clipped, at most `max_lines` of them (the last says how many more there were)
  _clip_line    free text as one line of a notice: whitespace collapsed, cut at a word before a limit with an ellipsis
  cut_words     one line cut at the last whole word that fits with " …" after it (None when no whole word fits): the cut of a subject or a status line over its limit
  link_bare_urls  a text with each bare http(s) URL written as a link to itself, `[url](url)` (the address ends at its last URL character; none inside an angle autolink, a link, a reference definition, an attribute or code, nor one `skip` holds)
```

Every pattern here is linear in the line's length (no nested quantifier over the same characters, the open-ended parts are bounded, and whitespace that two neighbours could
match is matched possessively), so a 40,000-character line of brackets, angle marks or spaces costs milliseconds, not seconds.

## model/cold_call.py

cold_call.py — the cold call of the item model's section 5 (the design: docs/design, section 5, and
its build plan).

When the named mover cannot take an item and the project's background agent cannot either (none on the page, or its pane gone too), a stackshot-wide cold `claude -p` call
judges the item from the board and its page alone: no standing session, no tools, the way the router's and the page-debt calls run (router.run_call, which unsets
ANTHROPIC_API_KEY and the other provider variables, so the call runs on the signed-in lane and never on a key). It is given the item and its page's Current state and answers
exactly one of:

```text
  hand to <session>      {"action": "hand_to", "to": "<a session from the list>", "reason": "<one line>"}
  close with <outcome>   {"action": "close", "outcome": "done" | "dropped", "reason": "<one line>", "outcome_text": "<how the item ended>"}
  ask the owner             {"action": "ask_owner", "ask": "Decide: … · Recommend: … · Stakes: … · By: …", "options": [{"label", "line", "recommended"}, …]}
```

The stall pass makes the same call as the second step of its ladder, with `STALL_RUBRIC`: only hand_to and close are offered, and "when unsure" is `{"action": "none"}`. A stall
cold call never asks `<owner>`: at the ladder's last step, after the project's builder has had the item, the fleet's builder is sent one message (a recovery request). An ask_owner or none answer to it
is `none` in `validate(..., stall=True)`, which the server does not write; the ladder goes on to the builder.

The answer is data: the server validates it (a session named must be on the list, a close must carry its outcome, reason and outcome_text) and writes it through the normal
update path as the author `cold-call`, so every gate of a write still applies; an answer the write refuses is written once more, and refused twice the fleet's builder is asked to recover the session, with the refusal on the request. This module is
pure (the message, the parse and the validation) with one call to the runner, which a test replaces. No daily audit here: that comes later (the design's section 5).

## model/contact.py

contact.py — an item's contact: the front agent the person the board is for talks to about the item; where there is no front agent, it reads as the project's lead.

An item stores it as `metadata.contact`, the session by its permanent id where the fleet registry resolves it (a rename then changes nothing stored), else by the name it was given.
The item page's side column leads with it ("Owner"), linked to its session. It is a filing field: setting it moves no state clock, changes no mover and sends no notice (an update that sets it still moves `updated`, as any write does).

Who is the contact:

```text
  - an item created by a front agent (a user-facing agent: the sessions the person talks to): that agent;
  - an item created by a background agent: the front agent the creator names, one of the project's front agents (the server lists them with their mandates and refuses any other
    name), else the project's -main agent;
  - when the contact retires or turns background, or the item moves to another project, it falls to the project's -main agent, else the configured one front (service/contacts.py `_contact_fall_retired`,
    `_contact_fall_background`, `_contact_after_move` in service/update.py);
  - the configured one front (anchors.sole_front) may be named as the contact of an item of any project;
  - where no front agent can be named (none of the project's, no configured or general one), nothing is stored and the contact READS as the project's lead (anchors.contact_lead, which passes over an agent
    that is front on another page). It is worked out at each read and never written; a lead cannot be named in `contact`, and nothing is sent to it for being shown;
  - every open item without one is given one by `tools/backfill_contact.py` (the creator when that was a front agent, else the project's -main).
```

Why `contact` and not `owner`: `owner` is a retired term (tests/retired_terms.toml: it once meant the item's mover, later the stored creator), `metadata.owner` is still the stored
creator, and the deprecated `owner` parameter of create and update is accepted until [model] owner_param_until. A second meaning for the same key or the same word would make every old
reader and every old session read the wrong thing. `contact` is free, and says what the person does with it.

Pure rules here, no item store: the server (server.py) reads the registry and the sessions and calls these. Imports anchors.py (the page registry) and projects.py (agents only the
record holds), both stdlib only.

## model/draft.py

draft.py — the draft of an item: the verbatim text the owner pastes elsewhere (an item whose step is to post a text carries the text on its page to copy;
such a message once lived only in a session's chat).

An item can carry `metadata.draft`: the text exactly as it is to be posted, sent or pasted, many lines, any language, stored and shown as written (no bullet form, no line
cap; one size cap, MAX). The item page draws it inside the step of the Your step block that uses it, under a "Message to paste" label ("Email text to paste" for an email) with Copy beside it and the text in the page's body font, and the home row
does the same, collapsed behind that label with the same Copy; get shows it as a `draft:` block. A close drops it, and so does his Done or Send note when that leaves no step of his open.

THE STEP IT SERVES. A draft is offered for copying only while a step of his that it could serve is open. The server stores no link from a draft to one step (one text per item; the write guard ties it
to `step`, the page places it by the words of the steps), so among several open ones it never guesses. It is RETIRED by the write that leaves nothing of his open (his_open: the open `<member>:` lines
of the checklist, the step of a your-step item, the question of a decision): all dropped or ticked with nothing of his in their place, or all ticked even when the write adds another. A step reworded
or replaced in that write keeps the draft, and so do any step of his still open, a draft the write itself sets, and a draft stored before any step of his. Retiring destroys nothing: the text stays in
metadata.draft. Every step of his that closes while the draft is offered is recorded under it, since any of them may be the one it serves; once it is retired, one of those open again shows it again, as
a new draft does. Another step does not.

AN ANSWERED TEXT. Once he has answered a decision the draft was offered under (to_send), the session may still have to send it: get keeps printing it when it is retired, and neither a Done nor a note of
his drops it, whatever is added, said or closed afterwards, until a new draft, a clear or the close. No page shows a retired one. A write that asks or rewords a decision whose option offers such a text
while the draft stays retired is refused unless it passes draft= (offer_problem), and so is a new question after his answer on a text whatever its options say. A decision that stands open shows the item's current draft on its card
whatever the record says (retired is not true beside one unless he already answered on that text; _closed is the record's own reading, which the guards and the record's upkeep use).

THE RECORD: metadata.draft_closed (CLOSED) is the keys of the steps of his closed under the draft (True: set by the write being made), metadata.draft_retired (RETIRED) is True while it is retired,
metadata.draft_answered (ANSWERED) is True once he has answered a decision on it.
A draft with no CLOSED was stored before the record and is read from the item as it stands: retired when nothing waits on him and his checklist holds a closed step. A text written after all his steps
had closed, for a step not yet made, reads the same there and cannot be told apart, so it is not offered either (kept; draft= shows it). Every other draft with no record is shown.

The write guards judge the draft as the save will leave it (writes.settled), so one write is judged as the same change in two. `problem`: an item that a write leaves in state your-step with the owner as the mover, whose step names text to post, send or paste (a word of STEMS, or one of [keywords.draft]), is
refused unless it carries a draft or its step or description links the document that holds the text. Pure functions of an item and a text: no server import, so the server, the
renderer and the guard share one copy.

## model/item_project.py

item_project.py — an item's project by its permanent id: the id an item stores, and the page key it reads through that id.

An item has always stored the page key of its project (`metadata.project`). A page key is not permanent: the project's page moves, and the registry derived everything from the page. The
project record (project_registry.py, projects.py) gives every project a permanent id and holds, per project, the page it points at and the keys the page had before. An item now stores that id
too (`metadata.project_id`), and every reader that groups, filters or labels items by project reads the page through it:

```text
    metadata.project_id   the permanent id (`prj_<8 hex>`) of the TOP-LEVEL project the item belongs to. A sub-page is no project (the record has entries for top-level projects only), so an item
                          filed on a sub-page stores the id of the project that owns the sub-page.
    metadata.project      still stored, as before: the page the item is filed on. It is the item's plain link to its detail page when that is a sub-page, and a copy of the project's own page key
                          otherwise. The copy is never trusted over the id: key_of() reads the project's page through the id.
```

The functions, all stdlib plus project_registry and config, none of them writing a file:

```text
    key_of(meta)        the page key the item is filed under now, as every reader wants it: the project's current page when the stored key is that page or one of the project's former keys
                        (the page moved or was renamed); the stored key itself when it is a sub-page of the project (the plain detail link), or names another project or a page no project owns (the id is stale: the key wins),
                        or the item has no id; the stored value as it is when nothing is known about the id.
    id_of(meta)         the stored id, else the id the stored key derives to ("" when it names no project)
    derive(key)         the id of the top-level project that a page key, a former key, a bare slug or a sub-page's key names ("" for none): through the record's entries first, then through its id table
                        (a project that has no entry yet is known by the id table alone)
    stamp(meta)         the write path: set `project_id` from the stored key when the key names a project whose id the item does not carry → True when it changed
    read_through(item)  the item as a reader sees it: `metadata.project` replaced by key_of() in the in-memory dict (a file is never written by it)
    project_of(meta)    the page key of the item's TOP-LEVEL project: what a reader that SHOWS, groups or counts an item by its project writes. An item filed on a sub-page reads as the project that owns the sub-page; one on a
                        top-level page, or on a key that names no project, reads as key_of() does. Display only: a reader that needs the PAGE (page debt, the keeper, anchors scoped to a page, the page-update gate, a move or rename of
                        a page) keeps reading key_of(), the page the item is filed on, which is also the item's plain link to its detail page.
    line_of(meta)       the `project:` line's value in get and brief: the top-level key, with `(filed on <sub-page>)` after it for an item on a sub-page
    top_of(key)         the same for a page key: the top-level project's page key, or `key` itself when it names no project
```

Reads the record file and the page registry file through caches that look at their size and time (one `stat` each per call); an unreadable file reads as empty, so key_of() gives the stored key.
Nothing here raises.

## model/last_activity.py

last_activity.py: the item's one "last activity" record, `metadata.last_activity = {"at": epoch seconds, "kind": what sort of activity (KINDS), "what": "short words"}`.

Beside it, `metadata.last_pr_event` (the same shape) keeps the newest event on a tied pull request (PR_KINDS: a push, a verification verdict (a FAIL included, which verifies nothing), a merge, a CI result, a review, a comment), so a later update, step or
state change, which takes the record over, does not hide it from the readers that judge an item by those events (`pr_event`; the hourly audit line, audit/hourly.py). `apply` stores both.

The pure half: no server import, no clock read, no file. Part A of the rule that no item an agent moves goes more than an hour without visible activity: this records the
last visible activity. The home page's On agent rows and the item page show it (ui/render_home.py `act_parts`); no flag and no notice read it yet, a later part does.

The one definition of activity. Something visible happened to the item when:

```text
  a save moved the item (model/progress.py `moved`, the same test, so this adds no second opinion): a step marked done or dropped, a state change (status, phase, the kind
  of a wait, mover, state, needs), a pull request recorded as merged, the item created. A save that is no one's write about the work (progress.moved with real=False) is the server's
  own bookkeeping and counts only by a status or phase change, as it does for progress; or
  a pull request tied to the item had an event: a CI result (failed, or a new head passing), a comment by a person, a review, a merge, a new head commit, a verification verdict (anchors/event_log.py, tied by merge_tie).
```

What is not activity: a status line that repeats the previous text, or one written by anyone but the item's mover (a new text by the mover is an `update`, below), a reply or a "no change" answer, a note, a message, a bare confirm, a new or reworded step, a description edit; and the server's own
writes about the item, which are not in progress either: a History line (the ladder's, an audit pass's, a merge pass's reason), the ask itself, the step a session or the server
makes for the owner. Those move the `activity` clock (activity.py), which this does not touch, and not this record.

Signals have named kinds, and the record keeps the kind of the newest: `step_done`, `step_dropped`, `state_change`, `pr_merged`, `ci_result`, `review`, `comment`, `commit`, `verdict`, `verdict_fail` (stamped today: the
progress signals of a save and the events of a tied pull request), `audit` (stamped by the hourly audit line, audit/hourly.py `stamp_signal`, when the line verified something: a pane in a turn, a subagent running; its `what` is "audit verified …"; a line that verified nothing stamps nothing),
and `update` (a mover's own status write whose text differs from the previous status text: `update_signal` is the test, `update_signals` finds the writes of a save, and service/writes.py stamps it when the writer is the item's mover; its `what` is the short text itself).
A reply that says nothing changed is no `update` (same text as before), a status written by anyone but the mover is none, and the ladder's and the server's own lines are none of these kinds.

Newest wins: a candidate replaces the stored record only when it is strictly later; a record never goes back. A candidate that is torn (no time, no words, a time that is not a number or is past MAX_AT, a kind that is none of KINDS)
is skipped. The caller passes `now`; a candidate time after it is read as `now`.

How a page reads the record (the On agent rows and the item page, model/last_activity.py `age_s`, `band`): the age is the time since `at`, taken at render and by the page script after; a band by that age: `ok` under
BAND_WARN_S (45 minutes), `warn` from there up to and including BAND_BAD_S (1 hour: exactly an hour is still amber), `bad` only past an hour (strictly more than 60 minutes). An item with no record has no age here and nothing is made up for it.
A stored time ahead of the reader's clock by more than SKEW_S (the window an event's own time is allowed, anchors/event_log.py AHEAD_S) is not a time that happened: the reader (`read`, `at`, `age_s` given a `now`) treats it as
no record, never as "0 minutes ago"; one ahead by less is a skew of clocks and reads as just now. A time that is not a number (a bool, a string) is torn, whatever it spells.

A `commit` is the pull request's head commit changing: GitHub sends no push notification, so the hub's GitHub receiver notices the new head sha in the pull request read it already makes. Seen live it is stamped at the time
the hub saw it (a push of an old commit, or a commit whose author clock is off, still happened now); seen after the hub was away it is stamped at the commit's committer date, so downtime does not shift it, and at the time seen
when that date cannot be read. A force-push to an older commit is a push like any other.

## model/last_activity_pass.py

last_activity_pass.py: the data change that fills `metadata.last_activity` for the open items that have no record yet (the ops lastact and unlastact of POST /client/migrate run it).

The record (last_activity.py) is stamped by every save and by the hub's event pass from the day it shipped, so an item nobody has touched since carries none and its On agent row can say nothing about it. This pass
works the record out from what the item's History already holds, with the same kinds of signal and the same newest-wins rule, and stores it. It writes `metadata.last_activity` and nothing else: no clock, no mover, no
needs, no state, no step, no History line (the file is replaced whole under the item lock with a sha256 check, as the stamp, retire and until passes do).

Where the time comes from (`signals`):

```text
  the item's own History, the store's git versions of its file replayed oldest first: each version against the one before it goes through the very function a save goes through (`last_activity.save_signals`, which
  asks `progress.moved`): a step marked done or dropped, a state change, a pull request recorded as merged, and the first version as the item being created. Whether a version was someone's write about the work
  (progress.moved's `real`) is read from the item's own `activity` clock, which a real write moves and the server's bookkeeping leaves: a version whose clock is later than what the version before it read as
  (activity.at) was real. The version's time is its own (`updated` or `confirmed`, else the commit's); a version of the file on disk the store has not committed yet is the last one.
  the hub's logs of pull request events, merge log and event log, tied to the item as the live pass ties them (`service/merge_progress.py`'s `_merge_tied`, the same anchors, bodies and words), each at the time the hub saw it.
```

The record is the newest of them; of two at the same time the later given wins. Nothing is made up: an item whose History cannot be read, or holds a time ahead of the clock, is refused and listed.

What it leaves alone: an item that already has a record (one that reads; a torn one, or one stamped further ahead of the clock than last_activity.SKEW_S, is no record and is replaced, its old value kept in the undo
entry), a closed item, an item with no History to read.

The refused class (`CLASS_HISTORY`): the History cannot be read (the store is outside git, git did not answer, a version does not parse or is missing; an item file git saw deleted and then added back is such a case, as no version of it stands at the deleting commit) or holds a time ahead of the clock (more than SKEW_S: a clock that
jumped; a time inside it is read as now, as everywhere). Those items are refused, named in the output with the reason, and left as they are: the record is not guessed from a History that cannot be trusted. A hub log
line stamped more than SKEW_S ahead is dropped as the live pass drops it (a torn line), and says nothing against the item.

Pure functions of dicts and the git store, and `one` / `undo_one` / `write_op`, which take `S`, the server module (the running server passes `stamp.PassHost`; the item lock, the file helpers and the refusal shape are the migration route's own).

## model/migration.py

migration.py — the planner of the item model's migration (the design: docs/design, sections 2, 5, 6 and 9, and
its build plan, Step 4).

The migration moves every item onto the model: an open item gets stored what model.derive only infers (its mover, `then`, the wait's kind, input and post-wake mover), the guards'
residue is filled where the item states what is missing, and a closed item without an outcome gets one. This module is the PLAN, pure of the server: it reads items, the session
registry, the fleet and the anchors (through model_guards.Ctx) and returns writes and residue lists; it changes nothing. tools/migrate_model.py runs it (and the cold call it needs),
and the server applies the writes (service/migrations.py `migrate_write`, op `apply`, behind POST /client/migrate): the script plans, the server is the only writer.

A write is `{item, set, drop, expect, kind, note}`: the metadata fields to set and to drop, the item's `updated` it was planned on (an item that moved since is planned again, never
overwritten), the transition it stands for and a one-line note for the History (no issue comment since an earlier change). The migration records no hand-off, sends no notice and wakes nobody (the server holds the
board-wide pause while it applies, and the due waits fire in one batch when it lifts).

What each open item gets, by the table of section 2 (the mover and the post-wake mover are what model.derive reads today, so an item reads the same before and after):

```text
  your-call, your-step    alive, <owner>: mover the owner, `then` the asker
  doing                   alive, the agent: mover the first session in needs, else the owner
  outside                 waiting on an anchor (the one scoped to the item) or on the owner's relay: wait_kind and the anchor; wait_event and ask_by as stored
  blocked                 waiting on an item: wait_kind item (after stays)
  parked, verifying       waiting on a time: wait_kind time (wake)
```

and the residue of the guards:

```text
  wait input, wait with no end   the input and the end from the item's own fields (wait_event, ask_by, wake, the anchor scoped to it), else from a confident read of its text; else listed
  snooze                         the hold stays when a quote of his that parks is found in the item's answers (copied, never typed); otherwise the hold goes and the item is alive with its last mover
  next line with no name         the line gets the item's mover as its name
  mover gone                     the project's background agent takes the item
  a wait hidden in next          a confident read of the text sets the wait; the rest are listed
```

A state-defining write the guards would still refuse is not made (the item stays as it is, on the old machinery, and is listed); the text edit that passes alone is.

## model/model.py

model.py — the item model of the redesign (the design: docs/design): an item is dead, alive or waiting.

```text
  dead      closed (completed, not planned, duplicate)
  alive     someone inside the perimeter is working: one mover (the owner, a session, or the project's background agent), and `then`, who takes it after
            the owner's answer or step
  waiting   nothing happens until something outside arrives: a time (wake), an anchor's event, another item's close (after), or news only the owner
            relays; the post-wake mover judges the arrival
```

This module is the data layer of that model, additive to today's fields: it reads an item and says which of the three it is, who the effective mover is
(and whether the item stored it or the model defaulted it), and the effective wait. It changes no stored field and no page. The fields it reads, all
optional and all in the item's metadata:

```text
  goal              the end-state in one sentence (shown by get and the brief; not used to derive anything)
  mover             who moves an alive item now: the owner, a session name, or the project's background agent; on a waiting item, who picks it up when the wait ends
  then              who takes an item after the owner's answer or step: it stands only while the owner is the mover (an alive item he moves, or a waiting one he picks up), whatever is stored
  wait_kind         time | anchor | item | relay | event | list, what an item waits on (list: several waits at once, the lines in `waits`, `all` or `any` of them in `wait_mode`, the backstop day in `until`; waits/wait_list.py)
  wait_anchor       the anchor (URL) an anchor wait watches
  wait_event        the event expected: of the anchor (anchor wait), the party or event the owner relays (relay wait), or the fleet event an event wait watches for (event_waits.py)
  ask_by            YYYY-MM-DD, the day a relay wait turns into a question to the owner
  until             YYYY-MM-DD or YYYY-MM-DDTHH:MM, the one date a wait ends on (read as a wake is read): an open item that stores one is waiting, wait_kind or not (no kind = a wait on the date
                    alone, kind time); with a kind it is the date the wait comes back anyway (the backstop), for a relay the day it turns into a question. Read first, the legacy wake and ask_by after
  (the wait's other inputs are fields an item already had: wake for a time, after for an item; for an anchor or an item wait a wake is its backstop)
  phase             alive | waiting, what the board SHOWS the open item as, written by every save of an open item (stamp._phase_stamp, the one place) and kept true as the clock moves by the
                    minute set's phase sweep (stamp._phase_sweep: a dated wait's wake coming within the hour, local midnight (instance timezone), an `after` item closing). The readers (view) take the alive-or-waiting
                    decision and the kind of the wait from this stored pair and from nothing else; the fields give the details of the item (its mover, the wake, the anchor), never the decision. Only
                    the writer (view with check=False) works the pair out from the fields
  waits_on          time | anchor | item | relay | event | list, the kind of the wait the board SHOWS a waiting open item as (shown_pair), stored beside `phase` by the same stamp (stamp._phase_stamp), absent for an
                    alive item and dropped by a close. It is NOT `wait_kind`: that field is a behaviour switch (a stored one hands the item to the watchers), this one is a label
```

Where nothing is stored, today's fields decide (design section 2: today's states map onto the three) and section 3's defaults give the mover. Pure
functions of an item and a time, no server import (it reads states.py and waiting.py, as states.py does), so the server, the renderer and the guards
of the next PR share one copy.

## model/nested_repair.py

nested_repair.py: the open items whose long step was split into flat lines before a list under a lead-in was split into one line with sub-lines, read in the new shape.

A long step once split into one flat line of next per action, a lead-in that ends with a colon and each item of its numbered list included (step_split.py). Now such a list is one line with the items
as indented `- ` lines under it, and the checklist ticks it as one step. This puts an item that was split the old way into the new shape, once, and says what it did.

WHAT IT TOUCHES. Only an open item that records the lines the server made from its step (metadata.step_lines, kept while the step is stored): a line the server made is a split's line by its record, and a line
that a writer wrote flat on purpose has none, so it is never read as a list. Within the open lines of next that are in that record, a run of three or more, one after the other, single-line, his, written by one session. In
a run the first line whose words end with a colon and that has at least two lines after it is the lead-in; the lines after it become its items (each on a `- ` line under it, his name off), and the lines before
it stay as they are. THE ONE GUESS: the old split dropped the numbers and the full stops, so the last item and a closing sentence after it read the same. The last line is taken for a closing sentence (and left
a line of its own) only when there are at least three lines after the lead-in, it starts with a capital letter and no line before it does; in every other run every line after the lead-in is an item.

THE WORDS ARE KEPT. An item's text is the line as it stands, with only its list marker and his name's opener taken off: no `**` removed, no spaces collapsed (`git add **/*.md`, `2**8`, a command with two spaces, a bold
word all come out byte for byte). The normalised key (steps.key) is for matching lines only, never for what is written.

POSITIONS, NOT WORDS. The lines that are nested, and the checklist steps of them, are found by their place among the lines of next (nextlines.resolve, steps.view_rows), so an earlier open line that reads the same
as an item is never the one taken out.

THE SUMMARY. The summary the old split stored ends `(+N more)`, N the lines after the first; with the items nested N is smaller by their number. When the server's own line for the summary (metadata.owner_step) is the
line of that step, summary and line are reworded together in place (the position, the writer and the tick of the line kept), so the next save finds them agreeing and drops and adds nothing. A summary with no such tail, a line
of the server's that does not match it, or one a proof waits on, is left as it is.

TICKS. A line already ticked done or dropped is no open line, so it is in no run: it stays on the checklist as it was, and the open lines around it are nested as they stand. The merged line is the lead-in's step (its tag, its
writer, its place in next kept), the lines nested into it leave the checklist (they are in the lead-in's step now) and `step_lines` follows. A run holding a line that a proof (metadata.step_proof) waits on, or the line the
server keeps for the step itself (metadata.owner_step), is left as it is.

IDEMPOTENT: the merged line has sub-lines, so it is no single-line line and starts no run; a second pass finds nothing and changes nothing.

Pure functions on an item's metadata dict (`nest` changes it in place; the dry run is `plan`, which does not): no store, no server.

## model/nextlines.py

nextlines.py — whose lines are in an item's next.

An item's `next` is one text of lines, each naming who takes the step. Before per-writer lines every update(next=...) replaced the whole text, so when two
sessions both had lines on one item each update wiped the other's. Now every line has a WRITER: the session whose update wrote it (the sender, or the
item's creator when the call names none). That is not the name the line starts with: a line may name another session as the one taking the step.

```text
  * update(next=<text>) replaces only the lines whose writer is the sender. Other writers' lines stay where they are; the sender's new lines take the
    place of its old ones (all of them at the position of the first old line), or go at the end when it had none.
  * update(next="none") (or "clear", "-") removes only the sender's lines; update(clear_next=true) wipes every line, then sets the sender's when next is
    also given.
```

STORAGE. `metadata.next` stays the text it always was, so every reader of it (get, the board, the item page, the guards, the mirror) is unchanged. The writers
sit beside it in `metadata.next_by`, a list of [writer, key] pairs in the order of the lines, where key is a short hash of the line's text and writer the
writer's canonical session id (a /rename does not change it). A line is found by its text, not by its position, so a write that edits `next` without knowing
about writers (a migration naming the lines, the ask lifted out of next) leaves the other lines' writers right; a line with no pair, which is every line
stored before an earlier change, has no writer and is the item's creator's (metadata.owner). Nothing is migrated: the writers are resolved when read, and written for every line on
the next save that touches `next`.

A "line" here is a top-level line with whatever hangs under it: an indented line, a server note in parentheses, a blank line and a fenced block stay with the
line above. Pure functions on the metadata dict; the identity comparison (`same`) is the server's.

## model/owner_steps.py

owner_steps.py — the owner's steps on an item's checklist, made and ticked by the server.

The rules of the Next design this module serves (N2, N4 and N5, for the owner's part only):

```text
  N2  every action is a step, his included: when an item asks him for a decision (needs decision with its ask) or for a step (state your-step), the SERVER adds the open step
      `<owner>: <what to decide>` to the item's checklist: the Decide part of the ask, or the step's one line. Nobody writes it, so it cannot be left out or disagree with the ask.
  N4  a step of his is ticked only by his answer, which the step shows: `<owner>: <what to decide> → <the option he picked>`. A session cannot tick it (an update whose `done` names it is
      refused); it may withdraw its ask or step, which drops the step. A note on his step is not read as an answer to it: the session that takes the item judges the note, and its `done` on that step says
      that the note is the answer, which the step then shows (waits/parked_step.py).
  N5  the checklist and the item's state agree: an open the owner step exists exactly when the item waits on him. The stored fields (needs, ask, options, state, step) stay what decides
      that, and the server keeps the step in line with them on EVERY save (mover_steps._owner_steps_on_save, beside the mover settle), so the two cannot drift.
      Two exceptions (waits/parked_step.py): a step he postponed stays open while the item is parked, and is his again when the wait ends; a step with a note of his stays open until a session judges the note.
```

THE STORAGE. A step the server made is an ordinary line of `next` (written by the server, `stackshot`, so no session's update replaces it) and an ordinary step of `metadata.steps`. Beside them
`metadata.owner_step` holds that line's text, the one thing that tells the server's own step from a `<owner>:` line a session wrote: a changed ask rewords the server's step (the old one is dropped,
the new one added: N3), and an answer ticks the server's step and nothing else. A `<owner>:` line a session wrote that says the same as the ask or the step (the cold call's "answer the ask on the item") is
adopted: it is recorded as the server's step and no second one is added beside it. A `<owner>:` line about something else (a session's "review PR 12 when you can") is the session's own:
the server adds its step beside it, and neither his answer, a withdrawn ask nor a `done` touches that line.

His name stands once: a text that already opens with it (any spelling is_named accepts) is not named again by line_of, and every comparison of a step with the server's line goes by steps.owner_key, so a step
stored with the name twice (made before this) is still the same step and no stored data changes.

Pure functions on an item's metadata dict, no server import (steps and nextlines are the one copy of the checklist and its lines).

## model/queued.py

queued.py: a mover busy on another item reads waiting, queued behind that item, not on agent.

A session that moves several open items works on one at a time. The board used to show every one of them on an agent, so the quiet ones were chased (the 45-minute news ask, the hourly audit line, the stall
ladder) as if nobody had them. This module is the one rule that tells which of a mover's on-agent items it is working on and which wait in line behind it. It is DERIVED, never stored: nothing is written to an
item, nothing is migrated, and a reader that stops asking sees the item as it always did. `[model] queued_behind` (default false, read at use) switches it on.

The rule, for each mover separately:

```text
  1. the candidates are the mover's open items the board shows on an agent (not waiting, not the owner's move). A mover with ONE candidate changes nothing.
  2. the item it is working on is the one with the newest visible activity (`metadata.last_activity`, model/last_activity.py: a step, a state change, a commit, a review, CI or a merge on a tied pull request);
     a tie goes to the lower item number. That item stays on agent even when it is idle too (no activity within `WINDOW_S`, an hour, or none recorded): a mover keeps ONE item in hand, and the idle-mover tell reaches it about that one.
  3. each OTHER candidate with no activity for more than `WINDOW_S` is queued behind that item. One with activity in the last hour stays on agent.
  4. a front agent (the owner talks to it) keeps today's reading: its items are never queued.
```

It ends by itself, because the same rule is read again every time: the mover moves a queued item (it has the newest activity and becomes the item in hand), the item it waits behind closes, is handed to another mover, or the mover's other items thin out to one.

A queued item reads as a wait of the `item` kind (`model.Wait.queued`, `after` = the item it is behind), so the board lists it under Waiting with the reason `queued behind <item>`, and the passes that leave a waiting
item alone (audit/hourly.py, audit/hand_idle.py, the stall pass) leave it alone too. Pure: no server import, no clock read, no file; the callers supply the candidates and `now`.

## model/said.py

said.py — the owner's own words on an item, checked against his message (the trailers):
the `said` parameter of create, update and complete, a list of {tag, quote, msg, session}, stored on the
item as metadata.said and posted to the item's GitHub issue as kernel-style trailer lines ("Acked-by: the owner `<link>`"), never
with the quote. The tags are the Linux kernel's: Acked-by (his decision), Suggested-by (his idea or request), Reported-by (a
problem he reported). The check: the message named by `msg` is found in the session's transcript on the server box
(`~/.claude/projects/*/<session uuid>.jsonl`, and the same under every other configured root), it is his own (type user, origin.kind human, not a meta entry, not a tool
result), not text a tool typed into the pane for him (it starts with the configured marker, [said] injected_marker, which
the fleet tool puts at the start of what it types: sala's `<!-- sala -->`; or, for messages from before the marker, it starts with one of the configured prefixes or contains one of the
configured phrases: stopgaps nothing newer relies on), and the quote is in it, whitespace aside. A readable
transcript that fails the check refuses the write; a transcript the box cannot read (a cloud session, another machine)
stores the entry unchecked. With [agents_box] ssh set the transcripts are on that box and are read there over ssh (`locate`; core/agentbox.py): a session with no transcript on it is
unchecked as before, but a box that does not answer (`agentbox.BoxError`) is never read as "no transcript": the gate refuses the write and says why.

A second, separate kind of entry (kind "acted", stored with the tag Done-by): proof that the owner DID his steps, never his words.
A message he sends while a session is working (a reply he got elsewhere, pasted in) is not stored as a typed user message: Claude Code
stores it as an attachment entry of type queued_command, chained after a tool result (or a meta user entry) inside the session's turn,
with attachment.origin.kind "human" and his text in attachment.prompt. {kind: acted, quote, msg, session} cites such an entry: it must be
an attachment entry, its attachment.type queued_command, its attachment.origin.kind human, and the quote must be in attachment.prompt
(nothing else of the entry is read). That human-origin entry is itself the proof, so it is accepted wherever it sits in the transcript;
no other entry counts by its position. Every other attachment (hook_additional_context, edited_text_file, file, nested_memory …) and a
queued_command whose origin is a peer, a task notification or missing is refused. The origin is not the whole test: the prompt gets the same
check as his typed words (injected(): the marker, the prefixes and the phrases), since a fleet tool can type its own text into the pane as a
queued message. An acted entry never counts where his words or his
decision are needed: it carries no Acked-by, Suggested-by or Reported-by tag. The audit's N4 (tools/next_report.py) reads a checked one as
proof of his steps ticked on the item within a day after its date.

Pure helpers with no config and no store, shared by the server (the gate and the reply), the GitHub mirror (the trailer lines
of a comment) and the renderer (the History's tags): the caller passes the transcript root, the marker and the prefixes it read.
The one exception is `_owner_words`, which tells whether an item shows the owner's own words: it reads the owner's name from core/instance.py and nothing else.

## model/states.py

states.py — an open item's stored `state` (metadata.state), what each state must carry, and the state derived for an item that has none.

An open item now stores alive or waiting directly (the item model, model.py), and no call sets or clears a state word any more: the inputs state, clear_state, party, chase, end and proof of update are
retired (retired_inputs.py, which refuses a call that passes one). This module stays as the reader of what older items still store: a stored state word and the fields a state carried, validated, derived and worded
as before. The only writers left are update(step=...) (stores your-step) and update(supplies=...) (stores blocked); a write that leaves an item unable to stand in its stored state drops the word (mover_steps._state_apply).

The seven words, as an older item stored them:

```text
  doing      next; needs names an agent session. It carries no expected time: an agent's own work shows how long it has run, and a wait on a date is a park (parked)
  your-call  needs holds decision, and an ask line
  your-step  step: one line (a summary; what the owner runs is in the lines of next that start with his name, step_commands.py), of the single thing only the owner does
  outside    needs holds external, party (who, free text) and chase (YYYY-MM-DD, the day to chase)
  blocked    after names an item, and supplies: one line, what that item's output gives this one
  parked     waiting with a wake date (a date alone is a wait until it, outside a hand-off, and states no park), and either the owner's recorded words for it (cap_ok) or a wait_basis
  verifying  proof (one line: what proves it works) and end (YYYY-MM-DD, today to 30 days out, when the checking ends); needs names an agent session.
             A stored `end` is no date of a wait: the model and the watchers read none
```

A closed item keeps status completed and its outcome and has no state: a close drops the state and its carry fields. The carry fields the
states add are step, party, chase, supplies, proof and end (expected_by and expected_reason, which a doing item once carried, stay in CARRY_FIELDS only so that a write drops a stored one); the others (next, ask, after, wake, cap_ok, wait_basis, needs) are
fields the item already had. Pure functions of an item and a date: no server import, so the server and the renderer
share one copy.

## model/step_commands.py

step_commands.py — the step of a your-step item as a numbered list with commands to copy, and the write guards that keep the commands in the step (a step says where a command runs, its shell commands default to PowerShell on a Windows machine with no ssh, they sit in a code block with a copy button
in the step rather than the description, and the steps are a numbered list, not bullets).

The step (metadata.step, states.py) is one line, or, when it has a numbered line (`1.` or `1)` at the start of a line) or a fenced block, a few lines kept as written. parse() reads it into the
parts the item page and the home row draw: plain lines, an ordered list whose items hold their commands, and a command block standing alone. A command is a backticked span with a space in it that reads as one (_is_span_command: a flag, a NAME=value, a path separator, a cmdlet or a known command name first; a label such as `Open Settings` or `read only`, and a lone word, stay inline) or a fenced ``` block; a value he is told to paste (a URL, an address, a path, a pasted token, or a name or message with spaces that he is told to paste, type or send, span_kind) is drawn the same way, with no place to run it, and a name to click (`sala gate` after "click the client named") stays inline; each box is drawn in a code block with a Copy button.

The step is a ONE-LINE SUMMARY of what he does, and what he runs
goes inside the "`<owner>`:" line of next of the step that runs it, which his Your step block draws in full with their copy boxes (render.step_nexts_html). A step that carries a command (a backticked span that looks like a shell command,
a `! ` line, a fenced block) is refused, and the refusal says to put the command inside the "`<owner>`:" line of next of the step that runs it. The check on those next lines (where a command runs, the ssh form) is another build's
(the builder's, model_guards): command_problem below, the check the step used to get, is the one it reuses (`where="next line"`). It also still judges a step stored with a command before this rule,
on a write that leaves the step alone (`problem`); a write that sets the step is judged by step_carries_command instead.

The write guards (`problem`) judge an item a write leaves in state your-step with the owner as the mover, in this order, and give one line that names the field and the fix. One more guard reaches
every item that is his to move (he is its mover, or its state is your-step or your-call, stored or derived, or its needs hold his decision, "Description becomes Background, never steps"): its description holds no numbered line (`1.`, `2)`)
and no `! ` line outside a fenced block (judged on what the write adds); an agent's own items keep their ordinary multi-step descriptions.

```text
  1. description  a shell command in the description (a fenced block with one in it, or a backticked span that looks like a shell command: a known command word or a path, then arguments): it goes in step
  4. step         the step points elsewhere ("in the description", "see below", "see description"): the step says what he does, in one line
  3. step         a step stored with a command before an earlier change, on a write that leaves it alone: a command that is bash for the host (sala, systemctl, python3, ./x, ~/x, $(…) …) without `ssh -t <host> '<command>'`
  2. step         …or a command and no word that says where it runs: PowerShell or Windows (his machine, the default); "a terminal on the host" is not a place
  0. step / next  a `! ` line (or a backticked `! cmd`) is refused first, in a step and in a "<owner>:" line of next, whatever else it says: the board takes no pane form, the command is "In PowerShell:" `ssh -t <host> '<command>'` (or, with [steps] owner_shell = "sala-shell", as typed in sala's Shell)
  2b. step        a step a write SETS that carries a command: it goes in a "<owner>:" line of next, with the place it runs; the step is a one-line summary that says so
```

Where he runs a command is [steps] owner_shell (shell_mode): "powershell" (the rules above), "sala-shell" (a command is bash as typed in sala's Shell, which runs on [steps] bash_host, or `ssh <host> '<command>'` for another
machine: no place is asked for, and a PowerShell or Windows-only command outside ssh is refused: windows_only), or "" (no place asked). In sala's Shell a command that is no ssh hop runs on the bash_host, so its box says
"Runs on `<bash_host>`" and an ssh hop's says "`<bash_host>` → `<target>`" (runs_on); and a step whose text names another machine of the fleet (a whole word) while no command of it is an ssh hop to a machine
it names is refused, with the hop form to use (other_machine_problem): `claude auth login` under "on host-x" would sign in on the bash_host. The machines are those of the fleet's machine list (core/machine_names.py), never the bash host.
The other way to say it: `Type at <host>:` before the command (a command typed at that machine's own console) is accepted, and its box says "Type at `<host>`" with no shell link (runs_on `context`).
Pure functions of a text and an item: no server import, so the server, the renderer and the guard share one copy.

## model/step_proof.py

step_proof.py — a step of an item's `next` that names the event which completes it (the proof), and how the words of a step are read for one.

A step "release PR #4" is finished by one event: PR #4 going live. Before this, nothing tied the two, so the step sat open after the release and the item read
"doing" while its only work was done. A proof is the tie. Two kinds, each an event the server can see for itself:

```text
    pr_merged <owner>/<repo>#<n>     the pull request is merged (GitHub says so; the done check's own read, `checks.pr_merged`)
    pr_released <owner>/<repo>#<n>   the pull request is merged AND live: its merge is in the last-good commit release.sh records and in the checkout's HEAD
                                     (`released_live.released_is_live`); this repository's pull requests, and those of a repository [released.repos] lists (live when their merge is an ancestor of that
                                     checkout's HEAD)
```

Where a step's proof comes from, in the order the server looks:

```text
  1. The explicit form, `metadata.step_proof`: {<the step's key (steps.key): "pr_merged owner/repo#n" | "pr_released owner/repo#n">}, written by `update`/`create`'s `step_proof`
     parameter. The author states that this event completes the step: the step is ticked when it arrives, whatever the step's words say after it.
  2. The step's words, read by the patterns below. A step is a *pure* proof step only when the phrase is all the step does: "release PR #4", "release #4", "release <the PR's URL>",
     "merge PR #4", "merge #4", each optionally followed by one short parenthetical naming nothing to do ("(in its turn)") and a closing full stop, and nothing else in the step but its session prefix. Anything else (words after the phrase, words before it, a second phrase, a gate such as "(after #7)") makes the phrase a follow-up ("and verify the pages", ", restart x", " - check prod", "(needs an ok)", "then ...", "release PR #5 after release PR #4"): the step is never ticked by the words alone, the mover is told once
     that the event happened. When unsure, it is a follow-up. A *gate* ("once #4 is released ...", "when PR #4 is merged, ...", "after #4 lands", "release it after #4", the last
     only on a step that says "release") is a condition on the step, never its proof: it is never ticked, the mover is told once that the condition is met.
  Never matched: a negated or undecided phrase ("do not release PR #4 yet", "do not yet release", "cannot release", "Do NOT, before the freeze lifts, release", "don't merge #4", "pre-release #4", "decide whether to release PR #4"), a step that only mentions a PR ("review PR #4", "verify #4 is live"), "released"/"merged"
  after a PR that is not named by number or URL.
```

Pure functions of strings: no server import, so the server, the backfill tool and the tests share one copy of what a step's words say.

## model/step_split.py

step_split.py: a long step of the owner's put into the shape the board draws, a short summary and one line per action.

The board shows what the owner does as a list: the step is a one-line summary (the tab title and the notice read it), and what he does is the lines of `next` that start with his name, drawn as a
numbered list (step_commands.py, render.step_nexts_html). A step written as one long sentence chain, several actions in one line, reads badly there. This module turns such a text into the shape
the board draws; it never refuses and never drops a word.

WHEN A TEXT IS SPLIT (`actions`). SPLIT_OVER characters (a link counted by its text, a bare address not at all; or over states.LINE_MAX in all), one line and not already structured (a numbered or fenced step is the writer's own shape and is kept), with at least two clauses. An action is a
clause cut at the end of a sentence or at a semicolon (bullet_text._clauses: never inside a link, a naked URL, a code span or a parenthesis, nor after an abbreviation or a number), at the
numbered items written inline (`1) … 2) …`, the numbers dropped, the list draws its own), and, for a clause still over the line limit on its own, at its last comma or colon that leaves the piece within
it (bullet_text._soft_units), else at a space. A text under SPLIT_OVER, or one action, is left as written, and so is one with a piece no cut brings within the line limit (a word, a link's words or a code span
longer than a line; a naked URL is no such piece), and one that is no step but a document: a text over SPLIT_MAX characters, or one that would
make more than MAX_ACTIONS actions, is never split (the old limits then judge it as they did before; a split of a page of text into hundreds of lines is no help to a reader and costs the item lock its time).
An inline `1)` is an item only where a list can start: at the start of the text or after the end of a sentence or a colon (`Pick plan 1) basic or 2) pro` is no list), and a clause with no letter or digit in it (a stray `;` or `.`)
is no action.

A LIST UNDER A LEAD-IN. When the words before the first inline item end with a colon (`Do these in order: 1) a 2) b 3) c. Then report back.`), the last sentence of them (the one with the colon) is ONE action and the items are
the sub-lines under it, drawn as a list inside that step (`<owner>: Do these in order:` with `  - a`, `  - b`, `  - c` indented under it); a sentence after the last item is an action of its own, at the top level, and
a sentence before the lead-in sentence stays a top-level action. Of an item that is not the last, every word stays in its sub-line; of the last, the first sentence is the item and the sentences after it are top-level. Items with
no colon lead-in (no words before them, or words that do not end with a colon) are top-level actions, one each. The summary's `(+N more)` counts top-level actions only; the cap MAX_ACTIONS counts every line made, sub-lines included.

WHAT IT MAKES (`split_step`). The summary: the first action cut at a word to fit SUMMARY_MAX, with `(+N more)` after it (nothing after it when it is the only top-level action: one lead-in with its list), so the summary says there is a list and is never the same words as the
first line (the board skips a line of his that reads as the summary). The lines: every action, each opening with his name (`<owner>: <action>`), each within the line limit, the full stop or semicolon
that ended a clause dropped and nothing else changed. Fed back, the output changes nothing (the summary and every line are under SPLIT_OVER or hold one action, and a line with sub-lines is never split again).

`split_line` does the same for one long line of next that opens with his name: the lines, one per action, with no summary (the item's step or ask is the summary).

Pure functions of a text and the owner's name: no store, no config (the line limit is the caller's).

## model/steps.py

steps.py — the checklist behind `next` (it retains all actions already taken or to be taken on the item, as a checkbox list, taken ones checked and slightly dimmed;
open items start the list now; a dropped step stays, struck through).

THE STORAGE (the one decision of this module). `metadata.next` stays what it always was: the text of the OPEN lines, one step per top-level line. Every reader of next (the brief, the notices, the home
rows, the GitHub mirror, `get`, the write guards, the router, search) reads that text and is untouched. Beside it `metadata.steps` is the checklist: a list, in the order the steps were written, of

```text
    {"text": <the step as written, its sub-lines included>, "status": "open" | "done" | "dropped", "by": <who marked it>, "at": <epoch seconds it was marked>,
     "tag": {"text": <a few words>, "state": <in progress | done | …>, "ts": <epoch seconds>},
     "of": <a member's name, or "">}
```

`of` is written only on a board of several members, on a bare step (a line that names no one): the line its writer wrote it under, as that line's member's name, "-" when the line opens with anyone else,
or "" under no line that names anyone. It is stored at the step's first save there and never changed after it, whoever joins the item (settle_members). A reader that does not know it ignores it.

`tag` is the step's status line (optional): where the step's session is with it ("PR 83 up", "review, scan running"). A `work` write of the update tool changes the tag of the sender's first open step in
place, so a step that takes a night keeps one line, not one line per status; it follows the step's text (the key) through a reorder and stays on the step when it is marked.

(The item page draws the finished steps first, then the open ones: `drawn_order`; the stored order is unchanged.) `next` is derived from it: the open steps' text joined by newlines (an update that writes `next` keeps the text exactly as written, and the steps follow it). A step is a line of next as
nextlines.split groups it (the one rule for what a line is), and the writer of each open line is the one nextlines keeps in `metadata.next_by`, so a step is the sender's own or another
session's. A write path that knows nothing
of steps (a test, the migration, an old client) only changes `next`: `view` lines the stored steps up with the text it finds, so a step whose line is gone reads as dropped and a line that
is new reads as an open step at the end. An item with no `steps` yet has the checklist its `next` lines give (all open): the list starts from now, no backfill from History.

Pure functions of an item's metadata and strings: no server import (it reads nextlines and model_guards for the one copy of what a line of next is), so the server, the renderer and the tests share them.
