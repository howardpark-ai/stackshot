## text SAID_FORM trail
said: {{OWNER}}'s own words {tag: Acked-by | Suggested-by | Reported-by, quote, msg, session} (quote verbatim, msg the
uuid of his message's transcript entry; checked against that transcript, refused when it does not match; post his
conclusions, never his questions), or proof he did a step {kind: acted, quote, msg, session} with no tag (a message he
sends while your session is working is an attachment entry, type queued_command, origin human: msg is that entry's
uuid, quote a piece of its attachment.prompt; stored as Done-by, kind acted, and counts only as proof of steps he did
within 24 hours after its date).

## text CAP_FORM lead trail
An until date runs at most {{CAP_DAYS}} days from the item's last move: a date further out is refused without {{OWNER}}'s
words. A due date is a deadline and is accepted as it is.

## text AGENT_DUE_FORM lead trail
Agent work carries no expected time: a create sets none, and the item shows how long its work has run. Doing is work
in hand (a session building, running tests, reviewing, a release running); a wait on a date, a timer, someone else's
step or release is not doing: park it with update (until, adding wait_basis past the cap; or after=["<board name>#N"]; or
wait_kind="relay" with wait_event, until and needs=["external"]). A bare date (until) is a wait
until then and the board lists the item as waiting; a hand-off makes the date only a backstop, no
wait, unless the item is parked or wait_kind, wait_basis or an after link is set. A stored doing
item whose date (one it still carries from before until) is more than {{DATED_WAIT_MIN_HOURS}} hour(s) away
(`[waiting] dated_wait_min_hours`) while every open step of its next is dated for that day or later is listed as
waiting too (one undated step means it can act now): date a step only when it really cannot run before then; the daily
audit asks the item's mover why such a step cannot run now.
A next line that says the item waits ("waits for", "waiting on", "waiting for", "until … merges", "after … releases")
while no wait is set is refused: set the wait (until, wait_kind and wait_event, or after) or reword the line as the action
someone takes now. An item already stored with such a line is listed under Waiting, the line naming the wait, not On agent.

## param ASK_BY_PARAM_NEW
Retired: a call that passes it is refused. The day a wait on another item, a relay or an event comes back to someone
if it has not ended is until, YYYY-MM-DD, tomorrow at the earliest: until="<day, within {{CAP_DAYS}} days>".

## param UNTIL_PARAM_NEW
The one date the new item's wait ends on, in the future: YYYY-MM-DD, or YYYY-MM-DDTHH:MM, in the board timezone (a
relay or event wait takes the day alone, YYYY-MM-DD. Left out, a wait_kind passed in the call takes the next day or the
day the item's words give; a wait with no end and no wait_kind in the call (on an item, an anchor, a relay or event)
takes the server's backstop day, 14 days from today, and the reply says so; never while the new item waits on
{{OWNER}}). wait_kind goes only beside it (none: the date alone). Beside
waits it is the list's backstop day, required. A step for him whose time follows after or from ("call the clinic after 08:00 Thu"), with no deadline or closing word, parks itself: a wait until ten minutes before it, and he is the mover then.

## param NEXT_CREATE
Never write when, after or once in a line: a line is an action; set the wait with after=[ids] or wait_kind="event". The checklist, one step per line, each opening with who takes it: next="my-x: open the PR" (or several lines with \n; next is one string, one step per line; a list of strings is joined with newlines and the reply says so). The steps stand in the order of the lines; on a later update, write next in the order you want (a new step is placed by its line among your open lines). A full pull URL (https://github.com/<owner>/<repo>/pull/<n>) in an open step or work line is added as an anchor scoped to this item, on its project page, unless one is listed; the reply says `anchor added: <url> (scope: this item)`, or `no anchor added for <url>: <reason>` (the write stands). `PR 83` with no URL adds nothing; the reply says to write the full URL. A line of your own dated later than today ("tomorrow" and "next week" too) is a wait: pass wait_reason= in the same call.
Results and PRs go on the project page, never in next. A line opening with `{{OWNER}}:` that asks him to open or check something carries the link itself, never "the link above". A line opening with `{{OWNER}}:` over {{STEP_SPLIT_OVER}} characters
(link addresses not counted) with several actions is split into one line per action (a lead-in that ends with a colon before `1) … 2) …` stays one line, its items indented `- ` lines under it; not one over {{STEP_SPLIT_MAX}} characters or {{STEP_SPLIT_ACTIONS}} actions). A step for him whose time is introduced by after, from or not before ("call the clinic after 08:00 Thu"), or that opens with the date and clock ("Thu Dec 10th 17:00 …"), and that holds no deadline or closing word, parks itself: the server stores a wait until ten minutes before it, with the moment as the reason, and he is the mover then. A time with "at" ("meeting at 16:00 Thu"), a step with by, before, until, due, closes or ends, a moment already past, under ten minutes or over 30 days away is left alone.

## param ASK_PARAM_NEW
The one line a needs=decision item carries, all four parts in this order, each opening with its label and a colon,
joined by " · ", no line break, at most 240 characters in all, every one counted, a link's address too: ask="Decide: whether to approve the sample schema · Recommend: Approve · Stakes: waiting a week
delays the demo · By: Mon Jun 8th 2099" (By names a real date from outside, such as a meeting or a deadline someone else set, never a buffer you made up; with none, write "By: no date"). Before a decision goes to the member, name in Stakes what they lose either way; if nothing, the agents decide and tell them the result. A design or layout they asked to choose or to see first as a mockup (by request or rule) stays theirs; an earlier item's "their pick" counts only if it cites their words.
A real choice, not "have you done X?";
one question per ask, whose answers are the options (no ";" between decisions, no second question joined by "and say if",
"and tell me whether", "and decide whether" or "and, if so, …" when the clause ends there; a bundled action such as
"retire the queue and also allow its jobs to drain" or a conditional such as "merge now and, if green, release" or "approve
it and, if so, start Monday" is one decision and passes). An ask that approves or picks a design, plan, proposal, draft or spec
links it in the ask itself, [design](https://…), never a path on a machine or a summary alone; a short link text keeps room under
the limit (a subscription or payment plan, software package or compound such as "the design system rollout" needs none).
A link in the ask goes to a short decision page made for it (an artifact, a document or a mockup page), never a long project or notes page.
A decision made from a parent item that has a canvas shares it: the canvas's opening part links the parent's result item and each decision item (the first link is the canvas's own item), no copy, never an empty panel (the reply carries a `notice:` line when a decision has no canvas and its ask holds no link).
An item that links a canvas copies the canvas's own words: the reply carries a `notice:` line (never a refusal) when the ask's Decide clause or an option label is not found in the canvas's current text, so copy its words or edit the canvas. The canvas that designs a decision is the one source of its options, in its order, and the item's options follow it: a canvas marks an option with `data-option="A"` on the element that shows it (a shared canvas wraps each item's block in an element with `data-for="<item number>"`), and the reply carries a `notice:` line (never a refusal; nothing is changed) when the item's options, lettered A, B, C by place, differ in letters, order or count from the ones the canvas marks for it; a canvas that marks none says nothing. A canvas stays on its board: an address of another board's canvas (`/<other board>/canvas/<n>`) in the ask, brief, description, options, draft or links is drawn in no panel here, and the reply carries a `notice:` line (never a refusal) to add the canvas on this board and link that address.
Name a canvas with the canvas parameter (canvas=<number>), never as a link or a number in the ask, an option or a step.
Name an item by its board and number, `<board name>#N`: a call whose text (subject, description, next, ask, goal, brief, a close's summary) writes the old single-board id form is refused, and the refusal names the form to write. An id a field already held does not refuse a call that leaves it.
One item is one outcome: at most 5 open steps of the mover's own (steps for a person do not count) and at most 2 PR anchors. A call that leaves the item over either gets a `(note: …)` reply line, never a refusal (and `get` never carries it): open a new item for the later stages, put the plan on the project page under a `Plan` heading with one list line per step naming its item as `<board name>#N`, and keep this item to the current stage.
With no options listed the Recommend is a yes or a no. The ask line never says I, you or me. Once the item is on his
move, a later update that changes its draft, options or ask comes off his move in the same call unless it writes a fresh ask.

## param brief
The item's brief (the item's own field, not the `brief` tool): labeled lines Question, Recommendation, Next, Risk (only when there is a real one); at most {{BRIEF_MAX}} characters. Written by the mover of the decision or step; the home panel shows it. Required, with happened, when this create puts a decision to him (needs=decision, with or without an ask): without them the create is refused. It also needs a Searched: line (see brief): what you searched in his earlier answers and orders and why none of it settles this; a decision's line also names each closed decision that asked the same question. The reply notes when the step, his next lines and the brief are not in one language (Korean or English); never a refusal.

## param test
True marks the new item as a test item, one a proof or a live check makes: the home page, its counts, Your move, the brief, board.md, the For you list, the Landed record, Slack posts, the search and the audit and stall passes all leave it out, and nothing nags a mover about it; its timers and waits do not fire. Set only here at create (no update changes it); default false. `get` by its id still reads it and `client.py get test-items` lists it. Never set it on work a person is to see.

## param wait_reason
What the step waits on that is not available now (a reply, a build or test still running, a window the work needs, a
resource that is down), at least {{WAIT_GUARD_REASON_MIN}} characters: wait_reason="the nightly run finishes at
03:00". Required when this write sets an until, or a line of your own next dated later than today, on an item you move,
or it is refused (a model may refuse it too when the step could be done now). A wait on a date alone keeps it (`get` shows
`wait reason:`, and the board health check reads it as what the wait is for) until that wait ends or its date changes; it
counts for no other check. A park (wait_kind="time" with wait_basis), a wait on another item (after) and needs decision or
external need none. A date after by, due or before is a deadline, not a wait. A wait, park or hold whose reason or step names Chrome or a connected browser is refused, because a visual check runs headless on a server box: do the render now (`render-page <url|file>`), or state the try with `headless try: render-page <what you ran> failed at <its failing step text>` in the reason, which lifts the refusal.

## description create
Create a board item: something {{OWNER}} would ask "is X done?" about (a deliverable a session owns, a decision or
input he must give, a blocker on someone outside, a handoff between sessions), never a working step. The Korean copy of item text leaves anything between `{keep}` and `{/keep}` as written (the markers are not shown).{{OFF_MAP_NOTE}}. A write that sets `step=` or needs="decision" carries `brief` and `happened` in that same call, and a `Searched:` line in its brief (what you searched in his earlier answers and orders, why none settles it), or it is refused.
Right calls (sender = you, the creator, required; project = an existing gbrain page, projects/<slug> or infra/<slug>):
own work: create(project="projects/widgets", subject="Make the export finish in under a minute",
sender="my-x", mover="my-x", description="- Goal: the export finishes in under a minute\n- Problem: the nightly run
takes 9 minutes", next="my-x: profile the nightly run") (description: short `- ` bullets, never a paragraph; every line `- ` included at most
{{DESC_LINE_MAX}} characters); an item that needs {{OWNER}}'s call: the same call with no mover (he moves it) and
needs="decision", then="my-x" (who takes it after his answer), ask="Decide: whether to approve the sample schema ·
Recommend: Approve · Stakes: waiting a week delays the demo · By: Mon Jun 8th 2099", options=[{"label": "Approve",
"line": "Approve the schema", "recommended": true}, {"label": "Decline", "line": "Wait a week", "recommended":
false}]; a step that waits on another item: next="my-x: ship the export once <board name>#N closes", after=["<board name>#N"],
until="<day, within {{CAP_DAYS}} days>"; work for the project's builder: leave mover out. subject: the work that closes the
item, as a task, never a symptom, a statement, a should sentence or a question; the reply names one that reads so; no tag is asked for (the item's group comes from its project; a tag typed at the
start of a subject anyway is stored as written and hidden wherever the title is shown). project must exist (create the page first; a page in a second brain is looked up in that brain's own
copy, and taken unchecked while that copy cannot be read); a project that lives on another of your boards is refused, naming that board (`project projects/x is on board b: pass board="b" …`): pass it only when it is your own; for another board's work send a `message` to its project or lead; a sub-page counts and shows on its hub's row. sender: your
own session (a cloud/Cowork session's cse_… id, or a pane's name or transcript UUID); the server records it as the
item's creator (a background agent may create items too). mover: who moves the item now (and then= after his answer or
step, kept only while he is the mover: on an item a session moves it is dropped, with a note in the reply); with the board's `back` field set the board's front agent is refused here (see the last rule of this paragraph); otherwise a front agent gets no hand-off notice, so a create from another session that sets mover or then to a front agent gets the project's builder instead (the reply and History say so; send it again
to keep it as sent; with no builder it is refused, except from a listed session to a front agent of the item's project;
a sibling front agent is kept on {{OWNER}}'s words in said, see mover; a project's lead, its background agent, may set then to the configured front agent, kept as sent, only while the board's `back` field is not set; mover and needs keep the rule). With no mover= an alive
item is moved by the project's builder (for a page the instance maps to a builder, that one when the project lists
it), else its front agent (the configured front when the page lists none; with the board's `back` field set that default is refused for the board's front agent, so name a mover), never by its creator; an item that waits on {{OWNER}}'s call (needs=decision with its ask)
is taken after him by `then`, which defaults to the builder doing the work, not to the front agent that relayed it, unless that
front agent holds the item's first open named step: then no `then` is stored and its answer reaches it (a
builder that files its own decision item is its own `then`). An item created in his state (his step, or needs holding
decision) has him as mover, and naming a session as mover beside that state is refused; mover={{OWNER}} on an item in
none of his states is refused too (a create sets no state: he is the mover with needs=decision and its ask, else name
a session as mover and put his part in a next line that starts `{{OWNER}}:`). A step of next that opens with a front
agent (a session the owner talks to) is refused on an item another session moves: open it with the mover's name, or
send `For <agent>,` to its project page; with no builder there, its front agents may take the item
by mover= or a step behind an open step. While the board's `back` field is set, the board's front agent takes no part in mover, then, needs, observers or a next line: a write that names it there, a default the server filled included, is refused, naming its back session (what an item already holds stays). What only {{OWNER}} can decide reaches him on the board (needs=decision with its ask), and work for the front agent's side goes to its back session. owner is not a parameter any more: it is still accepted for a few days with a note in the
reply and then refused. owner_name: the sender's session title as claude.ai shows it, nothing appended. priority: p1 |
p2 | p3, shown but not sorted. test: true for an item a proof or a live check makes (never for work a person is to see): it is on no home list, count, brief, For you row, Landed record, Slack post or audit pass, it is set here and never by an update, `get` by its id still reads it, and `client.py get test-items` lists it. {{ITEM_FORM}} {{NEEDS_FORM}}
{{SAID_FORM}}{{CHECK_FORM}}{{STEP_PROOF_FORM}}{{CAP_FORM}}{{AGENT_DUE_FORM}}{{MODEL_FORM}}{{DRAFT_FORM}}{{BRIEF_FORM}}{{SELF_WAIT_FORM}}{{CONTACT_FORM}}{{GLOSSARY_FORM}}The
reply may end with a line listing up to 3 similar open or recently completed items, found by the words of the titles or
of the `Goal:` sentences (a parked item of another project too): the create always goes through, so check them for a
duplicate before working the new item. A daily check also reports a parked item and an open one that state the same goal
in other words. A title or description that names a scheduled job (its unit name, with or without .service) with a
pending or open failure alert, on this board or another you are a member of, gets a `(job alert: …)` reply line naming the
alert: check it before working the same fix. request_id: any random string of yours, without control characters; a retry with the same
one returns the item already created. An argument this tool does not take (work, the status line, is set on update) is refused with its list; a near miss gets "did you mean": title is subject, step is next. Card markup the board would refuse in the description, ask, options, step or next is saved as written, never refused; the reply says what the card changes (the words stay, a link shows as plain words).
