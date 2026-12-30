## text NEEDS_FORM
needs: whose move it is now, a list: "decision" ({{OWNER}}'s: decide, judge, review, give the go-ahead), "external"
(someone outside, named in next) and session names (a background agent of any project, or the item's one mover; a
user-facing agent that is not the mover is refused: its part becomes its own item, linked with after=), e.g.
needs=["decision", "my-engineer"] or one comma-separated string. An item has one mover: a session named that is not a
background agent of the item's project counts as a mover, and two of them, or decision beside one, are refused (name
the one who moves it now, and who takes it after his answer in then=); a background agent of this project never counts
as a second mover; empty means the item's mover (mover=, else the project's builder, else the front agent, which the board's `back` field refuses) moves it.
With needs= and no mover=, the first session named becomes the mover (a stored mover that needs still names stays).
The lane follows the first of decision, external, a session (your call · on others · on agent). A session named is
told when added, is asked about the item at each turn end and hears its date, recycle and after notices; it passes
sender=<its name> on its writes, so they reach the mover as another session's. needs= replaces the whole list
(name again what should stay); needs="none" or clear_needs=true empties it. decision vs your-step: needs=decision is
{{OWNER}}'s call, a choice between options; a thing that is {{OWNER}}'s own to do is step=<his action> (update; a
create has no step), and the board ticks it when he says it is done, so an ask that only asks whether he has done it
is refused. agent=<session> is the older form: it makes that session the one named in needs (the decision and external
entries stay); agent="none" takes the sessions out. observers: sessions that hear only a close or a reopen;
observers="none" clears. tell_him: front agents he asked to tell him of it, a turn even while he is away; the write needs his words in said; "none" clears. after: items of any project that must close first (after=["<board name>#N"]); while one is open the
item counts as waiting without a park, and when the last one closes it wakes and the sessions in its needs (else its
mover) are told; a dropped one releases it too, a superseded one is followed to its replacement; a loop is refused;
after="none" clears. after is for a real dependency (this item needs that one's output), never for the order a builder
takes its items in. A park (until with wait_kind="time") names what it waits for (a date, after items, an anchor notice, a recycle, or a
wait_basis window); one that names none and gives no date is not refused: the server stores a backstop day 14 days out, marked
as set by the server, and says so (replace it with the real day), unless the item waits on {{OWNER}} in any form (needs=decision or his name, an ask, options he has not answered, a your-call or your-step, mover={{OWNER}}, a step line of his still open):
then it is refused. An item waiting on {{OWNER}} carries needs=decision
with its ask, or after=<the item that carries the ask>; to park his call, see update (until with wait_kind="time", mover={{OWNER}}). needs names only who can move now.{{MEMBERS_NOTE}} An item that waits on
{{OWNER}} and on a session at once: where his answer could change with the session's work, or its work with his
answer, the session goes first and adds decision when it is done (or the decision is its own item, linked with
after=); decision sits beside this project's background agents only when the two are independent (beside any other
session it is refused), and when unsure, in sequence. When decision leaves needs (he has decided), the sessions still
named are told at once; a session whose work changes the question rewrites the ask. The server hands no item to a
front agent on its own motion: one back with its front mover alone tells the project's builder (the mover, if the project has no builder).

## text ANCHOR_SHAPES
Slack channel/DM, Drive file/folder, Gmail thread, gmail:q:<query> or gmail:q@<mailbox>:<query>, Notion page or
database, GitHub issue/PR, …/releases or a repo root

## text NEXT_WORDS
the item's checklist: one step per line, in order, opening with who takes it (`<session>:`, `{{OWNER}}:` or the
outside party's name; a role may follow the name, `my-x (builder):`; a space follows the colon); a line naming no one
(`Status:`) is refused, and a `- ` line under a named step belongs to it. {{OWNER}}'s steps are made by the server
from the ask and the step and ticked by his answer: never write them, and mark one only when his note on it finishes
it. Mark your step done=[n] when it is done
and dropped=[n] when it is no longer wanted; never reword an open step to add progress, and a parked item still has
the open step its date leads to. Results, PRs, commit ids and test counts go on the project page, never in next. A job of several stages has its plan on the
project page under a `Plan` heading, one list line per stage that names the stage's own item as `<board name>#N` (one item per stage,
made with that project); the server shows each item's live state beside its plan line on the project's page, so a plan line
never says open, done, blocked, parked or a date, and the stage's status is kept only on its item.

## text NEXT_REFUSALS trail
A session's writes are refused: (1) a line of next that opens with no `<actor>:` (right: `my-x: open the PR`, or an
outside party, `Acme support: reply on the invoice`; `Status:` and `Note:` are no actor, `my-x:do` with no space after
the colon is refused); (2) on an update, an open step reworded in next alone (its text with words added, the old step
left unmarked): keep the step as it is, mark it done=[n] when the work is finished, or write a different action as a
new line (a step marked dropped=[n] may be replaced by a longer one); progress goes on the project page, never in a
step (to give an open step other words, pass reword={n: "<new text>"}); (3) a write that leaves an item that stays
open with no open step in next: name who takes the next step, keep one open step (a parked item's is the one its date
leads to), or close the item with complete, which is exempt; {{OWNER}}'s server-made step counts; (4) a new or reworded step
that quotes a commit id as a result (right after "merged", "pushed", "head", "at" and the like): put it on the project
page, or link the words that name the commit. A hash the step waits on passes when the wait word is right before it
("once <hash> reaches main"), and only the step's first line is read, not the indented lines under it; (5) a new or reworded step
whose first line reads as a report: a test count with a result word on it ("12 tests passed", "3 tests failed", "12/12 tests"; "fix 3
tests" passes, and the number in "PR 12" is no count), a past-tense report ("merged", "PR 12 deployed"), or "is/was/now/already/got/been
live, merged, deployed or released"; none of these with a condition word before it (once, when, after, if, as soon as, check, confirm,
verify, make sure ...); and an "at work since" stamp, with or without a condition word: write the action, and put the result on
the project page. A step that work= makes is judged the same way by (4) and (5). A step with a bare
"PR 12 live" or a bare "since 09:30" is written all the same and the reply notes it.

## text ITEM_FORM
subject (a create's, or one an update sets): the work that closes the item, read at a glance as a task (an English
imperative, "Keep hand-off times on closed items"; in Korean, ending in -hagi or a noun task); never a symptom ("X fails
when Y"), a statement ("X is live"), a "should" or "must" sentence, a question ("Should X change?") or a bare topic ("X
settings"); a short whole line of at most {{SUBJECT_MAX}} characters, worded short from the start: a longer one, or one
ending in "..." or "…" (a clipped title), is refused, so reword it, never clip it; the rest goes in the description
bullets. An update that leaves subject out or sets the stored one is never refused for its length. description: the item's background as `- ` bullets of live state, one fact each: at most {{DESC_MAX_LINES}}
lines, and every line, `- ` included, at most {{DESC_LINE_MAX}} characters (a link counts by its text); a longer bullet is
split for you at a sentence end or a space (the reply says so) while the description stays within that many lines; numbered items run together on one bullet line (`1) … 2) …`) are put on lines of their own and a doubled `- - ` mark is made one, the reply says so; prose, a bullet that cannot be split (one unbroken token) and more lines are refused. When the split would pass that many lines, the refusal names the longest bullets with their lengths: merge or cut those, then send again. The first bullet
opens `Goal:` (`goal:` or a bold label is put right) with the finished outcome that work reaches, in a sentence; a symptom,
cause or trigger goes in a later bullet that opens `Problem:`. Then what the item is and where it lives (his words as
a bullet such as `- {{OWNER}}: …`; parallel bullets go under one parent bullet, indented two spaces); never steps or
commands for {{OWNER}} (those go in step, below), no working notes, status or history; prune what is no longer live;
details go on the project page. A create, or an update that replaces the description, whose first bullet is no goal
is refused; an update that leaves description out is never judged. A refusal lists the faults it can check together. Item text renders as
markdown (nested `- ` lists, **bold**, `code`, > quotes; no raw HTML, headings or tables). next: {{NEXT_WORDS}}
{{NEXT_REFUSALS}}A line of next is refused unless it is <= {{NEXT_LINE_MAX}} characters after its `<actor>: ` prefix,
and <= {{NEXT_LINE_FULL}} in all (a link counts by its text); only the text you write in a call is checked. Each line
remembers the session whose write put it there, and a later update changes only its own sender's lines. A command
{{OWNER}} runs goes in a next line that starts `{{OWNER}}:`, in backticks or a ``` block, never in the description or in the
step (step=…: a one-line summary, see step below); his item page shows it in Your step as its own block with a copy
button. The command goes inside the line of the step that runs it, with words that say what to do and what a good result
looks like (restart the sync, `the command`; good: it prints ok); a line
that is only a command shows as a step of its own and is refused. A command does not count to the line limit. A value he pastes, types or sends (a URL, a URI, an id, a name or message with spaces, or a command) stands alone in
backticks and shows as a copy box (`paste `https://…``); one with spaces follows the word that hands it over (enter the
name `…`, send `…`), so that it is not read as a command (a line that names a shell reads it as one), which alone names the machine it runs on; a name he clicks is written without backticks or in bold and stays inline, never a box. A web address he opens is written [name](url), never in backticks (a chrome:// one goes in backticks, since the board draws no link for it). A line that starts
`{{OWNER}}:` and tells him to paste, enter or type a URL, path or id outside backticks is refused as `next line: …`: put the
value alone in backticks so it shows as a copy box. A URL he only opens is no value to paste: write it `[words](url)`, a link, never in backticks. A next line that starts `{{OWNER}}:`{{ALIAS_PAREN}} and asks him to run something (an imperative run cue such
as run, type, execute, enter, or a place phrase such as {{P_EX}}; a line where someone else runs it, "say go and I
will run …", is not a cue) gets the command check{{P_CHK}} on create and update, refused as `next line: …`, and only
for the lines the call sets: the command goes in backticks or a fence{{P_RUN}}. A line that only mentions a command,
and lines for other sessions, are not checked. A `! ` line (a command typed into a pane) in a line that starts
`{{OWNER}}:`, bare, in backticks or after a colon or a run cue ("type ! cmd"), is refused whether or not the line asks
him to run it: {{P_BANG}}; "done!" is not a `! ` line. A first line of next that starts `{{OWNER}}:` (or
{{OPENERS_TXT}}, "{{OWNER}} to …") on an item that is doing, blocked or verifying is refused when the call sets next,
needs or the step: set step=<his step in one line>, or needs=decision with an ask (a create has no step). A next line
that defers on another item in words (once, after, when, until or before, then a <board name>#N; the words of
[keywords.model_guards] defer_after_id also count) is refused unless after=["<board name>#N"] names that item in the same
item, since a wait written only in words wakes nobody when the item closes; give the wait its end too,
until=YYYY-MM-DD, the day it comes back to someone if <board name>#N is still open (supplies=<what that item's output gives
this one>). Right: next="my-x: ship the export once <board name>#N closes", after=["<board name>#N"], until="<day, within {{CAP_DAYS}} days>". Only the
lines the call sets are checked; a line that only mentions an item ("see <board name>#N") is not a deferral; on an item
waiting on his call (needs=decision) write "see <board name>#N", not after=; until=YYYY-MM-DD is the way to be reminded on a
day. Links sit on the words (`blocked on [#7](url)`), never a naked URL or a bare id: a naked http(s) URL in
next or ask is refused, in a description it becomes a link to itself; write `[words](url)` (a code span or fence is fine). needs: whose move it is now
(the list is described below). due: YYYY-MM-DD {{TIMEZONE}}, set only from a real deadline ({{OWNER}}'s word, an
outside date, or a date a dependency fixes), otherwise left empty: a made-up date reads to {{OWNER}} as their own
deadline (to expect something back by a date, use until). ask: the line a needs=decision item carries, written so
{{OWNER}} can decide from it alone and refreshed whenever the question moves, one line of at most 240 characters (a
link's address counts too) with all four parts in this order, each opening with its label and a colon, joined by " · ": "Decide: <what to decide> · Recommend: <your recommendation> · Stakes:
<what happens either way> · By: <a real outside date in words such as Mon Jun 8th 2099 (a meeting, a deadline someone else set), never a buffer you made up; with none, no date>"; example: ask="Decide: whether
to approve the sample schema · Recommend: Approve · Stakes: waiting a week delays the demo · By: Mon Jun 8th 2099",
options=[{"label": "Approve", "line": "Approve the schema", "recommended": true}, {"label": "Decline", "line": "Wait a
week", "recommended": false}]. An ask that only confirms {{OWNER}}'s own action is refused ("have you done X?", a bare
"is it done?", or a Decide part that names the action of his own `{{OWNER}}:` next lines, such as "Decide: install the
apps and delete the test repo?"): use step="<his action>" instead (on a create, set it by update after); a real choice
between alternatives, a judgement ("have you decided …", "does it work for you?") and an Approve/Decline go-ahead stay
decisions. One decision per item: an ask that packs several decisions, or points at choices by a number or letter code
the item does not spell out (“choices 2-3”, “2b”), is refused: split it into one item per decision and write each
option out in words in the ask or the description, so that {{OWNER}} can decide from the item page alone. The Decide part
asks one question, and its answers are the options: a second question joined to it (", and say if …", "and tell me
whether …", "and decide whether …", "and whether …", ", and which …", "and, if so, …" when the clause ends there, a
second question after a question mark; "Use A? Or B?" is one question) is refused: ask the first now and put the other on its own item, or fold it into the options. A bundled
action ("retire the queue and also allow its jobs to drain") or a conditional ("merge now and, if green, release tomorrow",
"approve it and, if so, start Monday") is one decision and passes. An ask that approves or picks a design,
plan, proposal, draft, spec or migration package (“approve the six-part design”) links it in the ask line itself, as
[design](https://…) or a bare https URL, or the write is refused: a link only in the description, a path on a machine or a
summary is not the page {{OWNER}} opens from the question; a short link text keeps the line within its character limit. A
subscription or payment plan ("the hosting plan renewal"), a software package ("the package update") and a compound
("the design system rollout", "the spec change") name no design and need none.
A decision
to change wording quotes the current and the proposed text, labeled before and after, in the description or the
options' lines. A needs=decision item whose description or next links a mockup (a https://claude.ai/artifact/… page or a /mockup/<n> page of the fleet tool's web UI, host set in the instance config) puts [mockup](<that link>) in the
ask's Decide part too, or the write is refused: the home row and the item page show it as Mockup ↗ beside the
question. A canvas of the board itself is never a link in the ask, an option or a step (the write is refused, naming canvas): pass canvas=<number> and the board draws "Canvas <n> · <title>" on its own line right under the question, in the reader's language. A mockup link goes in the ask only: an option label or line holding a markdown link or an http(s) URL is
refused. A link's address counts toward the ask's character limit, a mockup link too: keep the words short. The link in an ask is a short decision page made for it (an artifact, a document, or a mockup page of the web UI)
with the decision, its choices and what is at stake on it, never a long project or notes page: where the instance lists
such pages, an ask that links one is refused when the write sets it, and so is an option that links one (an option holds no link: the short link goes in the ask's Decide part). options: for a pick between alternatives, one per line, {{OPT_FORM}}; the ask's Recommend
names the recommended one's label. The server refuses a needs=decision item whose
ask or description names alternatives while it lists none: words such as "which of the two", "pick one", "x, y or z",
"x vs y", "Option A", and labeled choices in the Decide part ("A or B", "A (…) or B (…)", "A: … or B: …"); put each
alternative in as one option, or the page draws only Yes / No for it. A needs=decision item with no options whose
Decide part opens with what, which, how, who, when, where or why is refused (create; an update that sets the ask or
options or puts it on his call), since Yes / No cannot answer it: list its answers as options or reword it as a yes/no
("Decide: whether to …"). The same goes for a needs=decision item with no options whose Recommend part is not a yes or
a no (it names a person, a topic, a date, whatever the Decide part's wording or language), since the page draws only
Yes / No under it: put the choices as options, or make it a yes/no question with a Recommend of yes or no. A
yes/no decision lists two options, "Approve" and "Decline" (the one you recommend marked recommended: true), so
{{OWNER}} gets one-click buttons. options="none" clears them (refused while the ask is an open question). Write the
project page first, then the board: a page write up to five minutes before the change counts.

## text SAID_PARAM
A list of entries, two kinds. (1) His own words {tag: Acked-by (his decision) | Suggested-by (his idea or request) |
Reported-by (a problem he reported), quote: his words verbatim, msg: the uuid of his message's transcript entry,
session: the session that heard him (default: you)}; it is checked against that transcript and the write is refused
when it does not match. Post his conclusions, never his questions. Two bases for his words: his message in a
transcript on the server's box, or his own answer or comment on this item (update only: a plain text said that holds
a run of his words from an answer or comment he made on the board, or on GitHub with its link, is checked against
that record; another member's or a session's comment is never his). A front agent that relays his typed words may
instead pass said as plain text (his sentence verbatim): it counts as checked when the fleet tool has vouched, within
the last 15 minutes, that the sentence is in a human-typed message of your own transcript (the fleet tool makes that
call itself over its own key; a plain connector vouches for nothing); the quote must be at least 8 characters that are not spaces, and a vouched message is spent once an item stores it. Without a vouch, or from a session that is no front agent, it is checked
against your transcript as before. (2) Proof he did a step {kind: "acted", quote, msg,
session} with no tag: a message he sends while your session is working is an attachment entry (type queued_command,
origin human): msg is that entry's uuid, quote a piece of its attachment.prompt verbatim; any other entry is refused.
It is stored as Done-by, kind acted, and counts only as proof of steps he did within 24 hours after its date, never as
his words or his decision. An agent key marked VM-held is refused said, of either kind: the member answers on the board. Such a key may, with `update`, write again an open decision it raised itself and still holds: send ask, happened (one sentence on what changed) and options (when it has them) together with what changed (draft, draft_head, links), and nothing else; no part of the question can be emptied, the member is asked again and an answer to the old text is not taken.

## text CHECK_FORM trail
check: what closes this item once the work handed to another session is done, a check the server runs itself every
minute and, when it passes, closes the item with outcome done and a reason naming the check: pr_merged
<owner>/<repo>#<n> (the pull request is merged), item_closed <id> (that board item is completed), lane <session>
<lane> (the fleet tool's lane record puts that pane on that lane; only where one is configured), unit_active
<unit>.service (the systemd user unit is active on the server box), delivered <session> <message id> (only an item that came
from a request a front agent handed on: the reply that carried the result is drawn on the person's screen; the server sets it
itself when the mover closes such an item, you never write it); nothing else, never a command. A check the server
cannot read (GitHub down, a unit not found) never closes. A release of a pull request of the board's own repository
needs no check: once main's full run passed on its merge and that merge is in the last-good commit and the live
checkout, the server ticks a step that says it releases that PR (`release PR #<n>`, `release #<n>`, or `release`
before the PR's URL; the step events, below, say what counts), only on an item anchored to that PR or naming its URL.
An item whose only open steps are that release is completed, outcome done; on an item with any other open step the
release step is ticked done and the mover told once. A step that only mentions the PR (investigate, review, verify) is
never ticked and never closes the item. A parked item, or one whose needs name his decision or a session other than its
mover, is left alone; a check that passes while the item waits on his decision does not close it until the decision is
cleared. An update whose next hands the work to another session (a line of next in the form `<session>: <action>`, a
list marker before the name at most: any session but the item's mover and you, not one already in needs; a name
elsewhere, in a slug, a link or a sentence, hands nothing over) is refused unless the item carries a check or an until
date, the hand-off's backstop on a bare item: with a hand-off the date is no wait (unless the item is parked or carries wait_kind,
wait_basis or an after link, in this call or stored by an earlier one: then the date stays a wait), the item stays
active in the new mover's lane. A parked item that has an end (its date) is not refused: it keeps its wait, and that wait's end is the backstop, so it needs no new date; a parked item with no end needs a check or a mover= change with no `<session>:` line; a write that leaves an existing hand-off as it was is not asked again. Right:
update(item_id="<board name>#N", sender="my-x", next="other-x: build the export", check="pr_merged acme/widgets#12"). A front
agent is the exception: its hand-off needs neither (a check stays allowed to anyone), because a front agent does not
watch handed-off work itself: the result lands through stackshot when the mover closes the item or hands it back to
you, so a front agent's own until date (no park) on an alive item another session moves is refused (a done
check, a park with its until date stay allowed). To watch anyway, pass watch_reason=<why no push reaches you> (at
least 15 characters) on update, in the same call; it is recorded on the item. check="none" clears it; a check alone
owes no page. A check does not set the item's due time.

## text MODEL_FORM lead trail
The item model (design: docs/design): an item is dead (closed), alive (someone in the perimeter is working: one mover)
or waiting (nothing happens until something outside arrives). mover is how an item says whose move it is (the sender
of a create is recorded as its creator). Optional fields, stored as given (each parameter says how it is set):
goal=<the end-state in one sentence, what {{OWNER}} would ask "is it done?" about>; mover=<who moves the item: on
an alive item now, on a waiting item whoever takes it when the wait ends; {{OWNER}}, a session name or the project's
background agent (a project's lead); the front agent (the one session {{OWNER}} talks to) only by
itself, and never while the board's `back` field is set: a write that sets mover to the board's front agent is then refused, otherwise a create or update from another session that sets it gets the project's builder instead (see
the mover parameter)>; then=<who takes it
after {{OWNER}}'s answer or step; it stands only while he moves the item, and on an item a session moves or
waits on it is dropped with a note in the reply: to hand an item on, set mover=<session>; then=<front agent> from
another session is refused while the board's `back` field is set, else gets the builder the same way, except that, only while the board's `back` field is not set, a project's lead may set then to the configured front agent, and the answer hands it the item>;
wait_kind=time | anchor | item | relay | event; wait_anchor=<url of the anchor an anchor wait watches>, which must be
on the project's anchors list first (add it with the anchors tool, scoped to this item), else the write is refused;
wait_event=<what you expect there (an anchor wait), or the party or event {{OWNER}} relays (a relay wait), or the
fleet event an event wait watches: {{EVENT_FORMS}}>; until=YYYY-MM-DD (a relay wait's end day; an event, item or
anchor wait's backstop day). An event wait is how an item whose mover waits in the background for something the fleet does
says so: update(wait_kind="event", wait_event="pr_released <n>" (this repository's pull request number), until=<the
day it comes back anyway; left out, the server takes tomorrow or the day the item's words give, and says so; it is not the 14-day backstop>, mover=<who takes it then>). Live for now: pr_released, pr_merged,
box_online, recycle, job_ok <job> (a failing job's next green run, .service or not), item_answered <item> (the decision item is answered) and every fleet_op form (any verb, any,
many); job_run is not reported: wait on job_ok <job>.
A wait on a decision or an event names it: wait_event="item_answered <decision item>" for an answer, after=[<item>] for a close, a fleet event, or a wait_anchor; a relay wait whose words read as an approval, answer, merge or release and that names no item or anchor is refused, since nothing would wake the item.
box_online <machine> waits for a machine to be online (its puller checking in, within the minutes the server counts as
online; not proof ssh reaches it): the server reads it itself and the item turns within a minute or two of the machine's return, so an item
waiting on a date for an offline machine says wait_event="box_online <machine>" with that date as until instead; the
machine must be one the fleet knows (an unknown name is refused with the known ones), and only a caller who runs the instance may set this wait. The backstop must be after now,
and a day (until=YYYY-MM-DD) falls due at 00:00 of that day in the instance timezone, so today's date is already
past: give tomorrow at the earliest (a relay or event wait takes the day alone: a time of day is dropped). A step of his, or needs holding decision, makes him the mover: a
write that names a session as mover beside it is refused (leave mover out, or mover={{OWNER}}, and put the session in
then). The mirror is refused too: a write that leaves an open item with mover={{OWNER}} but in none of his states, so
it has no step and no ask, is refused: pass step=<one line>, or needs=["decision"] with ask=…, or give the item to a
session (mover=<session>) and write his part in a next line that starts `{{OWNER}}:`. A waiting item, a close, a
rename, a priority or project write and a re-bullet are not judged by it. A wait that replaces his state drops the
mover, and the session in then picks the item up when the wait ends (it is stored as the mover). "none" clears a field; clear_goal, clear_mover and
clear_then clear theirs, clear_wait the wait's fields (wait_kind, wait_anchor, wait_event, until). A close drops the
mover and the wait and keeps the goal. The wait ends by itself when its kind's event comes: a time at its until date; an
item when the last `after` item closes; an anchor when the anchor watcher's notice for wait_anchor reaches the server,
and any new notice at the anchor that reaches the server and passes the project's keeper wakes the item; an event when
the server is told of it; a relay on its until day, when it comes to {{OWNER}} as a question (it happened / wait 1 more week /
stop waiting; any other wait is a note he writes in the box); a date beside it is its backstop. The item then turns alive with its mover. A moved
until resets the backstop. Several waits at once are a list: waits (2 to 8 lines), wait_mode all | any, until as its backstop day; the item is
back when every line has arrived (all) or the first has (any), at its until at the latest. Example:
update(waits=[{"kind": "item", "after": "<board name>#N"}, {"kind": "event", "event": "pr_merged <n>"}], wait_mode="any",
until="<day, within {{CAP_DAYS}} days>"). Send the lines that remain to edit it: one left is a single wait, waits=[] ends it.

## text SELF_WAIT_FORM lead trail
A wait on your own item names its blocker: when the item's mover (you) sets an until date, or writes a line of its own next
whose step is dated later than today (a date, "next week", "until Monday", "retry tomorrow", "after the weekend", "at
the next nightly run"; a date after by, due, before, target or ETA is a deadline, no wait; a day named about the past
is none), pass wait_reason=<what the step waits on that is not available now, at least {{WAIT_GUARD_REASON_MIN}}
characters> in the same call, or the write is refused. With a reason, one model call judges whether the step could be
done now: if it could, the write is refused with the model's reason, so do the step now or name the real blocker (a
reply, a build or test still running, a window the work itself needs, a resource that is down; a preference for a
scheduled run is none). The check passes the write when the model is unavailable or slow. It does not apply to a wait
on another item (after), on a decision or an outside party (needs decision or external), a park (wait_kind="time" with
wait_basis), a stored wait (wait_kind), a hand-off to another session, or a step you leave as it was. Right:
update(item_id="<board name>#N", sender="my-x", until="<tomorrow or later, within {{CAP_DAYS}} days, YYYY-MM-DD>T04:00",
wait_reason="the nightly run finishes at 03:00"). A wait, park or hold whose reason or step names Chrome or a connected browser is refused, because a visual check runs headless on a server box: do the render now (`render-page <url|file>`), or state the try with `headless try: render-page <what you ran> failed at <its failing step text>` in the reason, which lifts the refusal.

## param AFTER
Items this one waits on: after=["<board name>#N"], with until=<YYYY-MM-DD> as the day it comes back if they are still open
(left out, with no wait_kind in the call, the server stores its default backstop day, 14 days from today, marks it as set
by the server and says so; with a wait_kind it takes the next day or the day the item's words give; never while the item
waits on {{OWNER}}). The wait ends when they close.

## param OUTCOME
How a close ended: done | dropped (won't do, no longer needed, or can't) | superseded (replaced by another item:
reworded, merged or split; send superseded_by=<its id>). With reason and outcome_text, all three are given:
outcome="done", reason="Export shipped in PR 12", outcome_text="- PR 12 merged". Leave all three out only when the item
has no open step and at least one step done: the server then closes it as done and writes the parts you left out
("closed with every step done (set by the server)" as the reason, "- every step is done (set by the server)" as the
outcome bullet; "done or dropped" in both when a step was dropped), and the reply says so. The same fill-in applies when
you send outcome="done" alone, with the reason or the bullet left out. With an open step, no step done, or no step at all, a close with no outcome is refused and
nothing is written. So is one that passes anything besides outcome, reason, outcome_text (or description), superseded_by,
said, done and dropped, one that marks a step of his, one on an item that waits on {{OWNER}} in any form (needs=decision or his name, an ask, options he has not answered, a your-call or your-step, mover={{OWNER}}, a step line of his still open),
or a done check not passed: there every part of the close is yours to give.

## param REASON
One line, at most {{CLOSE_REASON_MAX}} characters (longer is refused; the refusal names your own reason cut at the limit when it can): the end state reached and why. Goes with
outcome on a close.

## param SUBJECT
The item's title, as a task, one short whole line of at most {{SUBJECT_MAX}} characters (longer, or ending in "..." or "…", is refused: reword it short, never clip it); setting it on an update renames the item.

## param DESCRIPTION
The item's background as `- ` bullets, at most {{DESC_MAX_LINES}} lines, every line `- ` included at most
{{DESC_LINE_MAX}} characters, live state only (never steps or commands): description="- Goal: the export finishes in
under a minute\n- Problem: the nightly run takes 9 minutes". What finished looks like goes in a `- Done when: …` bullet: `Done:` and `Resolved:` read as a changelog and are refused. The first bullet opens `Goal:`, a
symptom or cause goes in a later `Problem:` bullet, {{OWNER}}'s words go in a bullet such as `- {{OWNER}}: …`, and
parallel bullets go under one parent bullet, indented two spaces. A longer bullet is split onto further lines, which
count toward the {{DESC_MAX_LINES}}. Wording that must reach a reader as written (a post, an email or a message to send) goes between `{keep}` and `{/keep}`: the Korean copy leaves it untouched and no page shows the markers.

## param LINKS
The reference links of a decision (the Gmail draft, canvas, page or mockup to open before deciding): links=[{"label": "Gmail draft", "url": "https://mail.google.com/..."}],
1 to {{LINKS_MAX}} pairs, a label of at most {{LINK_LABEL_MAX}} characters on one line, an https url of at most {{LINK_URL_MAX}} characters with no space in it; a second pair with the same url is dropped. Never put a link in the
draft text: the card shows these as clickable chips beside the ask. links=[] (or "none") removes them; a write that does not pass links keeps the stored ones. Adding links to a standing ask that had none, with no other change to the ask, the options or the draft, keeps the ask on his move. A write that replaces or removes a link
while the item stands on his move counts as changing its question: the server takes the whole question off his move in that call (the ask, its options and the links, the ones just written too, go; `decision` leaves needs; the item goes back to its author), so write replaced links together with the ask and its options in one call.
A Gmail link is refused when it is one Gmail answers with a 404: an address that holds `compose=r-` (that is the API draft id) or the email address in the path (`https://mail.google.com/mail/u/<email address>/#...`). The forms that open: `https://mail.google.com/mail/?authuser=<email address>#drafts/<message id>` for a draft and `https://mail.google.com/mail/?authuser=<email address>#all/<thread id>` for a thread (a numeric account index, `/mail/u/0/#all/<thread id>`, opens too).

## param CANVAS
The canvas of a decision: the number of a canvas of this board (the number the canvas tool returned), canvas=12. The board draws it on one line of its own right under the question, as "Canvas 12 · <the canvas's title>" in the reader's language (the title is read from the canvas, never
translated), on the item page, the home row, the brief and the panel. Never write the canvas as a link or a number in the ask, an option or a step: a markdown link to a /canvas/<n> address there is refused, naming this field, and the ask's character limit no longer counts it. The number must be
a canvas of this board, or the write is refused. A write that does not pass canvas keeps the stored one; only canvas="none" or 0, or update clear_canvas=true, removes it: an answer, a clear_ask and a close keep it, and the item page and brief keep its link as the earlier question's canvas: a later ask has none until a write passes canvas. A completed item takes canvas too. Setting only canvas does not take the ask off his move.

## param DRAFT
The text exactly as it is to be pasted. A link goes in `links`, never on a line of its own in the draft: a save that changes the draft is Refused when it holds a link line (a line that is a URL, a markdown link or a short "Label: https://...", with a bullet, number, bold or angle brackets around it allowed), and the refusal names `links`.
A URL inside a sentence is fine, and so is a website line in the signature at the end of the text (the last {{DRAFT_TAIL}} lines) unless the same URL is in links (scheme, www, query and fragment ignored) or is a Gmail address. A draft the write leaves unchanged is not judged, so an old card that holds a link line keeps saving.

## param DRAFT_HEAD
The header facts of an email in `draft`: draft_head={"from": "...", "to": "...", "cc": "...", "subject": "...", "attachments": ["report.pdf"]}, at least one key; from, to, cc and subject one line of at most {{HEAD_LINE_MAX}}
characters each, 1 to {{HEAD_ATT_MAX}} attachments. The card shows them above the paste box and Copy never takes them: the draft holds the body alone (no From, To, Cc, Subject or Attachments line in it). Needs a draft.
"in_gmail_draft": true says the session sends the Gmail draft itself and the text is in it: the box is then not drawn (the head still is), and links must hold that Gmail draft to open. A write that does not pass draft_head
keeps the stored one; draft_head={} (or "none") removes it, and so does clear_draft.

## param OPTIONS
The alternatives of a decision, one per line: options=[{"label": "Approve", "line": "Approve the schema",
"recommended": true}, {"label": "Decline", "line": "Wait a week", "recommended": false}]
({{OPTIONS_MIN}}-{{OPTIONS_MAX}} entries, exactly one recommended, each line at most {{OPTION_LINE_MAX}} characters).
A yes/no decision lists Approve and Decline. An option, label and line, says what happens. The member asked reads the card: never name them as the one who acts (write "Connect on the workspace", with no name before it). Name anyone else who acts (a session's name, a role, another person). Never I, you, we, us or me (nor their Korean words, such as the ones for I, we and me). Name an account by its service and sign-in, never by a person's name. A label never opens with a lone letter ("B: strip", "Option C"): the board letters
options itself, except with a mockup linked, where it draws them by name in the order given: name them as the mockup
does, in its order.

## param CHECK
What closes the item once work handed to another session is done; the server runs it every minute: check="pr_merged
acme/widgets#12" (also item_closed <item id>, lane <session> <lane>, unit_active <unit>.service; delivered <session> <message id> is
the server's own, set when the mover closes an item that came from a request). A next line that
hands the item to a session other than its mover and you needs a check or, instead, an until date as the
hand-off's backstop on a bare item: with a hand-off that date is no wait (unless the item is parked or carries wait_kind, wait_basis or an
after link, in this call or stored by an earlier one: then the date stays a wait), the item stays active in the new
mover's lane and the hand-off is recorded. A parked item with an end keeps its wait as the backstop and needs neither; a parked item with no end
needs a check, or a mover= change with no `<session>:` line. A front agent needs neither. check="none" clears it.

## text STEP_PROOF_FORM lead trail
A step can name the event that finishes it, and the server then ticks it done when the event happens: a pull request
merged (pr_merged), or released, i.e. merged and live (pr_released: this repository's with main's tests passed, or a
configured repository's). A step that is only `release PR #<n>`, `release #<n>` or `release <URL>` (or the same with
`merge`), with at most a short parenthetical (`(in its turn)`) and a closing full stop, is ticked when that pull
request is released, on an item anchored to the PR or naming its URL. Anything else after the phrase (`and verify the
pages`, `, restart x`, ` then …`) is a follow-up: the step stays open and its mover is told once; a condition (`once
#<n> is released, …`, `when PR #<n> is merged, …`, `release it after #<n>`) is never ticked either, and its mover is
told once it is met. A negated phrase (`do not release PR #<n>`), a step that only mentions the PR (review, verify,
investigate), another repository's #<n> without its URL, and a step of his never match. step_proof=[{"step": <position
or the step's exact first line>, "proof": "pr_merged <owner>/<repo>#<n>" | "pr_released <owner>/<repo>#<n>"}] states
the proof outright, whatever the step's words say (a bare #<n> is this repository's, a URL works too; "proof": "none"
clears one step's proof, step_proof="none" every one; the step must be open). When the event arrives the server marks
the step done and tells its mover the next open step once; with no open step left the item closes, outcome done. A
pull request closed without a merge ticks nothing. A done step whose next open step names another session makes that
session the mover and tells it. A step that delivers a PR (`release`, `merge`) and is followed by another session's
step must be only that phrase or carry step_proof, or the write is refused.

## text DRAFT_FORM lead trail
draft: the text exactly as it is to be posted, sent or pasted somewhere else by the person whose step it is (a channel
message, an email, a reply), as many lines as it has, stored and shown as written (no bullets, no line limit; at most
{{DRAFT_MAX}} characters). His item page draws it under the step as a block with a Copy button, only while a step of
his that it could serve is open. A close drops it, and so does his Done or Send note when that leaves no step of his
open (not once he has answered a decision on it). A write that leaves nothing of his open (his steps dropped, or the ask or step withdrawn, with nothing of his in
their place, or his steps ticked) retires the draft and the reply says so: nothing offers it for copying, the text stays
stored, and a step of his that closed under it open again, or a new draft=, shows one. A step reworded or replaced in the same write keeps it,
with several steps of his open it stays until the last closes, and a draft stored before any step of his is shown. Once
he has answered a decision on it, get keeps printing it after its step closes (no page shows it), whatever is added or
said later, so send it from there, then pass clear_draft=true or close the item. A write that asks or rewords a decision
after an answer, or with an option such as Send, while the draft stays retired is refused unless it passes draft= or clear_draft=true. An open decision shows its current draft. A text a
session can send itself (a Slack message, an email in his name, new or a reply) is not his step: it goes to him as a decision (needs=decision, an ask, the options Send / Change it /
Leave it unsent, the text in draft), and the session sends it when he picks Send; a step with a draft is for what only he
can post or paste himself (an app or account a session cannot reach). An item whose step is such a post, send or paste
carries the text: a write that sets the step or mover of an item so that it is his step, or that sets or clears its
draft, with a step that names a text to post, send or paste ({{DRAFT_STEMS}}, and the instance's own words of
[keywords.draft]; a heuristic, not a complete list), is refused unless the item has a draft or its step or description
links the document that holds the text (an https:// link to a doc, Drive file, Notion page or Slack thread; a GitHub
issue, pull request or commit link, or a link to the board, does not count). draft="none" (or update clear_draft=true)
removes it; a create can store one before the step exists. The reply carries a note when a step or next line of a member
names a draft box his page does not draw.
An email's From, to, cc, subject and attachments go in draft_head, never into the draft text: the card draws them above the paste box and Copy takes the body alone. When the session sends the Gmail draft itself, set
"in_gmail_draft": true with the Gmail draft in links, and the card draws the head and the link without a box that would only repeat the draft.
Reference links for the decision (a Gmail draft, a canvas, a page): pass them as links=[{label, url}], never inside the draft text; the card shows them as clickable chips beside the ask. The paste box holds only text to paste: a save that changes the draft is Refused when it holds a link on a line of its own (a bare URL or "Label: https://..."), naming links; a URL inside a sentence passes.
A close, or an answer that takes the ask off his move, drops them.

## text BRIEF_FORM lead trail
brief (the item's brief, a field of the item; not the `brief` tool, which lists the board): the text the mover writes when it asks for {{OWNER}}'s call or hands him a step, so he
can decide or act from the item's panel without reading the item. Write it as these labeled lines, each on its own line: Question: (what he is asked to decide or do),
Recommendation: (what you advise and why), Next: (what happens once he answers, as one real scenario with real names and numbers, never a description of the change),
Risk: (what could go wrong and how likely; only when there is a real one), and, on a decision or a step, Searched: (what you searched in his earlier answers and orders, by the word items, search, page or timeline, what you found and why none of it settles this, a bare "none found" is refused; on a decision also name each closed decision with a matching question, which the server finds; if something already settles it, ask nothing and act on it). The panel still reads an older brief's Now, How to check and First said and folds them away; a
write that uses them is accepted, and the reply says so. His note on the item is answered in one more part, Answer: (your reply to his latest question or request, in a line or a few; a new answer replaces it, and a write that leaves it alone does not settle his note); a brief that holds only this part is fine on an item that has none. At most {{BRIEF_MAX}} characters, kept as written; a longer one is refused with the limit. Give it on a create, or on an update
that puts the decision or step to him (needs="decision", with or without an ask; or step=, which makes the item his step). A create that puts a decision to him, or an update that leaves a decision put to him or a step for him, with no brief is refused, and the refusal says to add brief= to the same call; a write that newly puts a decision or a step to him, or changes its ask, options or step text, is also refused without a Searched: line, in the same refusal, and so is one that adds or rewords a `{{OWNER}}:` next line on an item already on his move; one that clears the decision or step in the same write (needs="none", step="none"), a done or dropped step and an item that waits on no one of his are not. An update that leaves an
already open decision's ask and options or step alone is not refused (an old decision or step gets its brief when it next changes; until then a write to a decision returns a hint line). Later writes that do not
pass brief keep it; brief="none" (or update clear_brief=true) removes it. The panel on his home page shows the brief under the item's canvas (when it has one) and no longer repeats the
home row's line; get prints it as a `brief:` block (the `brief` tool only says it is there). An old decision or step keeps no brief until a write that changes it gives one. An update that changes the step text (or his `{{OWNER}}:` next line) of an item that holds a brief, and passes no brief and no clear, is refused: the brief was written for the earlier step, and he would read the new step over it; write a brief for the new step in the same call (brief=), or clear the old one (clear_brief=true); a write that leaves the step as it is is not judged. Write the step, his next lines and the brief in the one language he reads: when they differ (Korean or English, read from the text outside backticks, links, names and ids) the reply carries a note saying which differ, and nothing is refused.

## param HAPPENED
One sentence on what happened and why, at most {{HAPPENED_MAX}} characters, in the language he reads: happened="Switched the export to the nightly queue, because the daytime run timed out". The server adds it to the item's timeline, which his panel shows him; it is not the next step (that is next). Pass it on a done mark or a close (the reply hints when one comes without it). A write that newly puts a decision or a step to him is refused without it, as it is without a brief. The same sentence as the newest one is not added twice.

## param STEP_PROOF
The event that finishes a step, so the server ticks it: [{step: its 1-based position or exact first line, proof:
pr_merged|pr_released <owner>/<repo>#<n> (or none to clear that step's)}], or the string none to clear them all; the
step must be open and not {{OWNER}}'s own.

## param WAIT_KIND
What a waiting item waits on: time | anchor | item | relay | event. A time wait of {{CAP_DAYS}} days or less is a park: it needs your own reason (until with wait_reason, no wait_kind) or his words (unless the item is already parked, on a time wait or verifying); wait_kind="time" with a wait_basis that near is dropped and refused. A time wait is its until date (with none, and no wait_kind in the call, the server stores the default backstop day and
says so, unless the item waits on {{OWNER}}); an item wait its after;
an anchor wait its wait_anchor (on the project's anchors list first: add it with the anchors tool) and wait_event (an
until date is the backstop); a relay wait its wait_event and until day; an event wait its wait_event (a fleet event) and a
backstop day (until). An anchor wait wakes the item on any new notice at its anchor that reaches the server
and passes the project's keeper, not only on the awaited event, so it fits something quiet apart from that event (a
PR, a thread, a file) and not a busy channel or DM; for a busy channel use a relay wait (it is put to someone on a
day) or a time wait (check back on a date). "none" clears it.

## param WAITS
A wait on a list: 2 to 8 lines {"kind": time|anchor|item|relay|event, plus its fields: until; anchor, event; after;
event}. Needs until, the backstop day (an update may omit it); no wait_kind, wait_anchor, wait_event, after,
wait_basis or clear_*. Replaces the list: send the remaining lines, [] ends it.

## param WAIT_MODE
With waits: all (the default, or the stored list's) = every line has arrived; any = the first has.

## param WAIT_EVENT
The event the wait expects. An anchor wait: what you expect at the anchor, which the mover who takes it checks, since any
new notice there that reaches the server and passes the project's keeper wakes the item; a wait_event naming a merge,
close, landing or completion is not woken by a routine push or CI line on the fleet's own PR (only by one that says
merged or closed). A relay wait: the party or news {{OWNER}} relays, never a decision or an event the server can watch (an approval, an answer, a merge, a release): those are named, as item_answered <decision item> or a fleet event in an event wait, after=[<item>], or a wait_anchor, and a relay wait in such words is refused. An event wait: the fleet event, one of
{{EVENT_FORMS}} (live today: pr_released, pr_merged, box_online, recycle, job_ok <job> (fires only once a failing job next succeeds; for a job that has not failed, use a date just after its run), item_answered <item> and every fleet_op form; job_run is not
reported, wait on job_ok <job> instead; box_online <machine> ends when that machine is online (its puller checked in; ssh may still fail) and is refused while it already is, or for
a machine the fleet does not know; an item waiting on a date for an offline machine says wait_event="box_online
<machine>" with that date as until instead). "none" clears it.

## param MOVER
Who moves the item now: {{OWNER}}, a session name or id, or the project's background agent (its lead). On an item that waits it
is who takes the item when the wait ends.
To move a parked item to another mover, send mover=<session> in one write (clear_wait and a new park are not needed): the
park keeps its kind, basis and date, and the new mover takes the item when the wait ends (for a wait on an event, when the
event arrives). The front agent (the one session
{{OWNER}} talks to) only by itself: with the board's `back` field set a write that names the board's front agent as mover is refused, naming its back session; otherwise it gets no hand-off notice, so a create or update from another session that sets
mover=<front agent> gets the project's builder instead (the reply and History say so; send it again to keep it; an update by the item's
mover (no front agent) or the project's builder that names a live front agent of the project holding the item's first open named step, as the item stands before the
write and left open by it, hands it back: kept as sent at once, and a mover is told as a turn;
with no builder it is refused, except from a listed session to a front agent of the item's own project: mover= tells it,
the others leave it to the answer or the date). A front agent of the item's project may
hand it to a sibling front agent on {{OWNER}}'s words: said=[Acked-by …] keeps the sibling in mover, then
or agent as sent, and mover and agent tell it. On an update that sets no needs, the
session needs names for the mover it replaces is swapped for the new one.

## param THEN
Who takes the item after {{OWNER}}'s answer or step (it becomes the mover then): a session name or id, or the
project's background agent (its lead), or, only while the board's `back` field is not set, the configured front agent when the lead hands him a decision step. It stands only while he is the mover: on an item a session moves, or one that waits
on a session, a then is dropped and the reply says so; to hand an item on, set mover=<session>. A front agent only by
itself: with the board's `back` field set, then=<front agent> is refused, naming its back session; otherwise a create or update from another session that sets then=<front agent> gets the project's builder instead, as
for mover; the exception, only while the board's `back` field is not set, is the project's lead (a background agent of the item's project) naming the configured front agent: kept as sent.

## param CONTACT
The item's contact: the front agent (a user-facing agent) that {{OWNER}} talks to about it, by its name. Leave it out
and the contact is the creator when that is a front agent, else the project's front agent (the configured front when the
page lists none), else, with no front agent to name, the project's lead. A lead is the contact by that fallback only: it
is refused here, and being the contact sends it nothing. A background agent that creates an item may name the configured front agent, accepted for any project, or
one of the project's own front agents; any other name is refused, and the refusal lists the project's front agents with their mandates. On an update it changes the contact with the same check; an update that
re-files the item under another project (project=) makes that project's front agent (else its lead) the contact, unless
contact is passed too, the contact is a front agent of that project as well, or the contact is the item's creator and a
front agent of any project (it stays). The contact falls the same way when it retires or turns background.

## text CONTACT_FORM lead trail
Parameter contact (a filing field: it moves no state clock, changes no mover and sends no notice; get shows it as
`contact:`): the front agent that {{OWNER}} talks to about the item, or the project's lead where there is none; the
parameter says how it is set and when it changes.

## text GLOSSARY_FORM trail
subject and description: when the instance has a glossary configured, a retired role word in either is rewritten to its
glossary term when the item is saved, and the reply has a `(glossary: …)` line saying which words were rewritten; a word
that stands for two or more roles is never guessed or refused: it is saved as written and the reply has one line naming
the word and its terms, so use the exact term next time. A word inside a longer word, words in quotes or backticks, and
a term that would push the subject or a description line over its limit are left as written (the line still names the term).

## text ASK_RULE trail
The server takes an ask off {{OWNER}}'s move on an author's word in one case only: its author's own plain sentence. A write by the ask's
author whose whole new text, in every text parameter of the call (description, next, subject, goal and the others, not happened=; a
line sent again whole from before is not new), is exactly one sentence, "The ask is wrong.", "My question is moot." or
"This ask is no longer needed." (also stale, void, obsolete, no longer valid; at most one "- " bullet before it, and
only "now", "anymore" or a full stop after it) removes the ask, its options and his stored your-call, hands the item
back to its author, says so in History and in the reply, and keeps his late answer as a comment. Any other new line or
sentence in that write (a hedge, a label such as Note:, a quote, a question, another language) means no word, and a
write with no sender counts for nothing. A dropped dependency removes nothing: a gate is a precondition, so a dropped
gate often makes the ask more live. When an ask whose text names an item after/once/when/until/waiting for/depends on
has that item closed as dropped after the ask was written, the ask's author is reminded on each of his writes to the
item while that item stays dropped and the ask stands (withdraw the ask with clear_ask=true if it is moot, otherwise
it stands). Apart from a word, the server holds one rule on its own: an update that changes the draft, the options or the
ask of an item standing on {{OWNER}}'s move (needs decision, an ask written), or that a session the item names takes over
and marks in progress (a work status "in progress"), takes the item off his move in that same call, by the path the
author's word uses (the ask and options go, needs go back to the mover by name, History and the reply say what came down
and why), unless the same call writes a fresh ask (a new ask text, with options where the question needs them), which
keeps it on his move and says so in one line. A change of description, next, work or steps takes nothing down. To change
a question he has not answered, write the new ask with its options in the same call. The server never writes an ask,
closes an item or answers for {{OWNER}}.

## text CLOSE_REFUSAL
A close (complete, or update with status=completed) carries outcome: done | dropped (won't do, no longer needed, or
can't) | superseded (replaced by another item: reworded, merged or split), with superseded_by = the replacing item's
id (open or completed). A close that leaves out outcome, reason and outcome_text is accepted when the item has no open
step and at least one step done: the server closes it as done, writes "closed with every step done (set by the
server)" and "- every step is done (set by the server)" for the parts left out (also when you send outcome="done" with the reason or the bullet left out; "done or dropped" when a step was dropped), and the reply says so; with an open step
(named by number), no step done or no step, with any argument besides outcome, reason, outcome_text (or description), superseded_by, said,
done and dropped, marking a step of his, on an item that waits on {{OWNER}} in any form (needs=decision or his name, an ask, options he has not answered, a your-call or your-step, mover={{OWNER}}, a step line of his still open),
or with a done check not passed, it is refused and nothing is written. reason: one line, the end state reached and why, at most {{CLOSE_REASON_MAX}} characters
(longer is refused); and outcome_text: how it ended, as short `- ` bullets (at most {{DESC_MAX_LINES}} lines of
{{DESC_LINE_MAX}} characters), shown in the Outcome block. A close leaves the description as it was (a description
passed with a close is stored as outcome_text) and clears next, ask and needs (and any park, until date or recycle wait);
due stays as a record. Reopening (status=open on a completed item) takes a new next, and drops outcome, outcome_text,
reason and superseded_by. A close ticks only the steps that are still open and are yours (you wrote them, or they open
with your name), by the closer (done when the outcome is done, dropped otherwise; steps marked in the same call keep
their marks; this settles a step of his too, the one case where a session's call marks it, because the item is over).
A step that opens with another session's name stays open, so the close is refused, naming that step, and nothing
changes: ask that session to finish it, or mark it in the closing call itself (update with status=completed and
done=[n] or dropped=[n]). It tells the mover of every other open item whose next or description names the closed item
(<board name>#N), one message per mover (the first 8 items, then a count); the items that wait on it through after are
woken, and the closer is not told. It also tells the mover of each open item the closed item itself names in its description, outcome text or reason (at most 5, once per pair) to check whether
a step or premise of that item changed; nothing on that item is changed. {{ASK_RULE}}

## text CLOSE_FORM
A close (complete, or update with status=completed) carries outcome: done | dropped | superseded (superseded_by = its
id), reason (one line, at most {{CLOSE_REASON_MAX}} characters (longer is refused)) and outcome_text (`- ` bullets,
every line `- ` included at most {{DESC_LINE_MAX}} characters); it clears next, ask and needs (and any park, until date or
recycle wait), leaves the description as it was (one passed with a close is stored as outcome_text) and keeps due as a
record. Reopening (status=open on a completed item) takes a new next, and drops outcome, outcome_text, reason and
superseded_by. A close ticks only the steps that are still open and are yours (you wrote them, or they open with your
name), by the closer (done when the outcome is done, dropped otherwise; this settles a step of his too). A step that
opens with another session's name stays open, so the close is refused, naming that step: ask that session to finish
it, or mark it in the closing call with update (status=completed and done=[n] or dropped=[n]; complete takes no
marks). It tells the mover of every other open item that names the closed item (<board name>#N), one message per mover (the
first 8, then a count); the items that wait on it through after are woken; the closer is not told. It also tells the mover of each open item the closed item names in its description, outcome text or reason (at most 5, once per pair) to check whether a step or premise of that item changed; that item is not changed. A close that leaves out
outcome, reason and outcome_text is accepted when the item has no open step and at least one step done (steps
marked in the same call count): the server closes it as done, writes "closed with every step done (set by the server)" as
the reason and "- every step is done (set by the server)" as the outcome bullet for the parts left out ("done or dropped"
when a step was dropped; also for outcome="done" sent with the reason or the bullet left out), keeps the parts
given, and says so in the reply; with an open step (named by number), no step done or no step at all, with any argument besides
outcome, reason, outcome_text (or description), superseded_by, said, done and dropped, marking a step of his, on an
item that waits on {{OWNER}} in any form (needs=decision or his name, an ask, options he has not answered, a your-call or your-step, mover={{OWNER}}, a step line of his still open), or with a done check
not passed, nothing is written and the item stays open. An item whose description has a bullet that opens `State handling:` (or `State-handling:`; the mark of work that shows or changes stored state) is closed done only with a line in outcome_text that opens
`Live data read:` and says what the builder read in the real data behind the screen (a count, a row id, a time; at least 10 letters or digits after the colon, so padding such as dashes does not count), e.g. `- Live data read: 14 rows in the orders table at 09:12`; without it the close is refused, a close with no outcome_text
gets the same hint, and a dropped or superseded close and every item with no such bullet are never judged. The server never closes a marked item by itself (a merged or released pull request that was its last step, a done check that passed): it stays open and its mover is told to read the data and complete it.
{{ASK_RULE}}

## param OUTCOME_TEXT
A close's summary: how the item ended, as `- ` bullets (at most {{DESC_MAX_LINES}} lines, every line `- ` included at
most {{DESC_LINE_MAX}} characters; a longer bullet is split for you at a sentence end or a space, the reply says so): outcome_text="- PR 12 merged\n- live on the box". Stored in the item's Outcome
field; the item's description is not changed. Goes with a close only.

## text GMAIL_TERMS
Terms are from:, to:, cc:, subject: and person: (or plain text, a subject term), joined by AND, OR and parentheses
(capitals), key:(a OR b) for one key over several values; put text that holds a parenthesis, a colon or the word OR in
quotation marks

## text OFF_MAP_NOTE lead
A sender off the project's agents map gets a note naming its front agent

## text OFF_MAP
{{OFF_MAP_NOTE}}: ask it to list you.

## text SENDER_MIRROR trail
While the GitHub mirror is on, sender is required on every update, confirm and complete, the mover's own included.

## text LEAD trail
If your session did not load {{BOARD_WORD}}'s standing rulebook at start (a cloud or Cowork session), call the rules tool first and follow
it; it overrides defaults.
