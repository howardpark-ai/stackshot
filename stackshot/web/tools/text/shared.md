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

## param DESCRIPTION
The whole background: `- ` bullets, at most {{DESC_MAX_LINES}} lines of {{DESC_LINE_MAX}} characters, first `- Goal: <finished
outcome>`; no steps or commands.

## param DRAFT
The exact text to post or send; links go in `links`.

## param ASK_ROWS
With `ask`, when the question is about several things: 2 to 8 rows of {"name" (80),"value" (120),"note" (160, optional)}, one line each, drawn under it. name is plain words, value the address or other exact value; option lines use the plain names and repeat no address. A new ask without rows drops them; [] clears.

## param OPTIONS
{{OPTIONS_MIN}}-{{OPTIONS_MAX}} of {"label","line" ({{OPTION_LINE_MAX}}),"recommended"}, one recommended. Say what happens; never "I", "you",
"we" or "{{OWNER}} to …".

## param WAIT_KIND
time | anchor | item | relay | event

## param WAIT_EVENT
relay: who. anchor: what you expect. event: such as box_online <machine>; a refusal lists all.

## param WAITS
2-8 lines {"kind", its fields}, with until; replaces the stored list, [] ends it.

## param WAIT_MODE
all | any

## param STEP_PROOF
The event that finishes a step: [{"step": 1, "proof": "pr_merged #5"}]

## param MOVER
{{OWNER}}, a session name or project lead.

## param THEN
Who takes it after the answer.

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

## text GMAIL_TERMS
Terms are from:, to:, cc:, subject: and person: (or plain text, a subject term), joined by AND, OR and parentheses
(capitals), key:(a OR b) for one key over several values; put text that holds a parenthesis, a colon or the word OR in
quotation marks

## text LEAD trail
Without {{BOARD_WORD}}'s standing rulebook, call the rules tool first.

## param NEXT
One string, one `<who>: <action>` per line, at most {{NEXT_LINE_MAX}} characters each. "none" removes your lines.

## param ASK
One line, at most 240 characters: "Decide: <one question> · Recommend: <label or yes/no> · Stakes: <either way> · By:
<outside date|no date>"

## param UNTIL
YYYY-MM-DD[THH:MM]

## param needs
["decision" (needed from {{OWNER}}), "external", "<background session>"]; one of the sessions moves it. "none" empties.

## param brief
Lines "Question:", "Recommendation:", "Next:", "Risk:" (if real), "Searched:". "Answer:" your reply to a question asked on the item.

## param wait_anchor
A URL already added with the anchors tool.

## param priority
p1 | p2 | p3

## param due
YYYY-MM-DD, only a real outside deadline.

## param HAPPENED_NEW
One sentence, {{HAPPENED_MAX}} characters: what happened and why.
