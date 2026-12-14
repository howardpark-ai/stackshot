## description message
Send a message to another Claude session through {{NAME}}, only where Claude's own cross-session messaging cannot
reach (cloud → pane, cloud → cloud, another machine → the server box); on the same machine use the native SendMessage.
Right calls (to = the target's session id (cse_… for a cloud/Cowork
session, the transcript UUID for a pane), its pane name, or projects/<slug>): ask the front agent (the one session {{OWNER}}
talks to; the sessions tool shows its role; a project's own session is its lead, a background agent) for input {{OWNER}} must give:
message(to="widgets-main", sender="my-x",
text="{{FOR_OWNER}}\n<board name>#N: decide whether the export ships on Friday; I would ship it."); a plain result (a build is done,
it is live, an FYI): message(to="projects/widgets", sender="my-x", text="PR 12 is live", fyi=true), or put it on the
item (update, complete); a question to a background agent, the id cited only for context:
message(to="widgets-builder", sender="my-x", text="Does `<board name>#N` need the export in the nightly run?"); a hand-off of
an item's done step, which names the item id, written as a plain word, not in backticks or quotes:
message(to="widgets-builder", sender="my-x", text="<board name>#N: the design is done, build the export"), and the server
then names that agent in the item's needs, unless that would leave the item with a second mover (another session
already moves it, or it waits on a decision, which no naming joins): the reply says so in one line: hand the item over with
update(mover=<agent>), which tells the new mover itself. An item id cited only for context, not handed over, goes in backticks, since a plain-word id names the receiver on that item. A message that only informs names nobody: one sent with fyi=true, or one that says as its own statement "no reply needed", "no action needed" or "FYI" and asks nothing else (no question mark, no request); a request that ends "no reply needed" still hands the item over, and so does one with a Korean ask or trouble word beside the phrase; a Korean "no reply needed" phrase alone is a note too. A front agent is given a turn only by what {{OWNER}} has to do: its
message carries {{FOR_OWNER}} on its first line (except fyi=true, below) and names, as a plain word, an open item of his (needs hold decision, or the step is his, or he asked it to tell him about it); naming none, it is held for the agent's next turn and starts none: put his step on an item and name it. It starts a turn only while he talks with that agent or has it in tell_him of an item it names; else it is written onto the open items of his it names (three at most), the reply naming them, any it left out and a History line cut to 360 characters, or held for the next turn when none can take it; a sibling front agent that quotes his words on a line `Acked-by: "<verbatim>" (time, session <name>)`, checked as said is, has it held. One exception, off unless the instance lists the front agent in `[front] result_turn_agents`: a message from a session that agent handed work to is the result coming back and starts the agent's turn, marked or not, whether or not he is there, and is not tested as a status report. A session was handed work when the agent wrote to it within the configured period (any message that reached it), or when the message names an open item the session moves now that the agent itself handed it (the item's hand-off record; having made the item or being its contact is not enough); a script, the person's own message, a peer front agent and fyi=true never qualify, and one session starts at most the configured number of such turns an hour in one agent (`[front] result_turn_cap_per_hour`; past that, or when the cap cannot be counted, the message is handled as below, held for the agent's next turn; two messages at the same moment can exceed it by a few). The result is also written onto the one to three open items it names, as a History line. The agent's reply to the session is itself a hand-over, so two sessions can wake each other: send fyi=true when a message needs no reply. A second exception, off unless the instance lists the script in `[front] turn_senders`: a message that comes in as a script's (a machine's token, never a session's, whatever name it types) from a listed script starts the turn of the front agent it is sent to, marked or not, whether or not he is there; an fyi=true message of it starts none, one script starts at most `[front] turn_sender_cap_per_hour` such turns an hour in one agent (past that the message is handled as below), and the reply says it started a turn. A background agent's hand-back, a done, taken or no-action note, is tested first and is never an answer: written onto the item it names, else held. Any other unmarked message is delivered only as
the answer to a question it wrote to you, while he is in that conversation (30 minutes); later
it goes onto the item it names, else is held; so is a front peer's or a background agent's own. Any other goes to the project's
lead, its background agent (none: held). A front agent marks a question with question=true; only a reply to it, within a day, is an answer; a `?` marks nothing. A done, taken or
no-action note (a plain status report, nothing needed from {{OWNER}}, FYI, no reply needed, …), marked or not, is held. A phrase is a note only as its own statement: opening a sentence or line, or ending a clause after , ; ( or a dash; not mid-sentence or asked. A marked one naming an open item of his is delivered anyway. A background agent's
message to a front agent (marked, or a project message that opens For <front agent>) that names one to three board
items is held back only when it clearly reads as a plain status report: the reply then begins 'Not
delivered: written onto <item> as a History line ...' and the message sits on the item. It reads as a plain status report only when every sentence says done, live, merged, released, deployed, closed, opened, fixed, passes, green, recorded, unchanged, complete, finished, removed or retired (taken only as a sentence of its own, stopped only as 'is stopped'), and the text has no question mark (a URL's included), no prose in a code span, no plan (will, if, when, then), no person or front agent named to act, no opening yes or no and no word of trouble, lack, negation, waiting or asking (failed, blocked, need, must, review, ready, decide, please, not, yet, still, nothing, none, except, only, partly ...). A fixed no-action phrase skips only the status words. Everything else is delivered (the reply begins 'delivered'), and so is a
message whose item waits on a decision (needs: decision) or names the front agent in its needs. A move to
needs=decision reaches {{OWNER}} on the board, not through a message. A merge-queue group number ("group g7",
"[g7]") names no item.
One switch, off unless the instance sets it, changes this. `[front] to_background_senders` lists front agents whose message to a front agent (marked or not, fyi or not, by name or as a project message that opens For <front agent>) goes to that project's live background agent, the reply beginning `Rerouted:`; the background agent gets the text as written, marks and quoted words included; with no live background agent, or one that cannot take it, it is held for the front agent's next turn and the reply says why; when it cannot be held either, the call is handled as with the switch off (delivered, written onto the item or refused, as that says); the router passes such a sender's messages to the background agent too; a decision or step reaches {{OWNER}} on the board, so such a sender's message to a front agent carrying {{FOR_OWNER}} or needs: decision that names no open item of his (and says in no fixed phrase that nothing is needed from him) is refused, sent to nobody and kept in the message log: put it on an item, then send it again naming it; and a hand-off of such a sender that names no open board item ends its reply with a line saying so.
One more switch, off unless the instance sets it: `[front] back` names the one back session that stands at the board's front agent's door. A message to the board's front agent goes to that session instead, the reply beginning `Sent to`; it reaches the front agent itself only when it comes from the person himself or from that session, or when its first line carries {{FOR_OWNER}} and it names an open item that waits on the person, or when its first line is `[answer]`, or when it answers a question the front agent itself put to the sender, and a back session that is dead or cannot take it leaves the message going to the front agent as before.
One more switch, off unless the instance sets it: a hand-off from a sender `[front] request_item_senders` lists to a background agent files its board item (the first line is the title, the recipient moves it; the reply and the message give its id, so create none); an fyi, a question, an answer, a report or a message naming an open item files none.
A message whose `to` is the sender itself (a mistyped `sender`, or `to` your own name) is refused, `Refused: this message would go to the sender itself`: check `sender` and `to`.
A message that asks nothing of its recipient is sent with fyi=true (news, a result, a status it need not act on): a
background agent gets it with the first turn it takes, once (the reply begins 'held for <agent>'s next turn'), and it
names the agent in no item's needs, so send it again without fyi if it does ask; to a project it is held the same way
when the router passes it to an agent; to a front agent it is held for that agent's next
turn (a listed one too), needs no {{FOR_OWNER}} and starts no turn ('not passed on' when its hook cannot fetch held lines); a message that carries {{FOR_OWNER}} or needs: decision is delivered, written onto its item or held whatever the
flag says. A message to a retired session goes to its project for the router to rule, the reply beginning
`'<name>' is retired (<why>), so this went to its project …`; it is refused only when no other agent of a project can take it. A message to an old name of a renamed session (the name it had before a rename) goes to that session under its new name, and the reply says so: `'<old>' is now named '<new>', so this went to '<new>' …`; write the new name from then on. A page key spelled another way (case, - for /, projects/infra-x for infra/x) is read as the one page it matches, the reply saying so; none or two, refused with the nearest keys. A message to
a project is answered `held for the router — the router rules notice <id> …`, ending `get(item_id="<id>") shows its
ruling`: call get. The reply adds NOT PASSED ON when you move the item it names: write
the item to hand a step on. A reply that begins `inbox` means the line waits in the server's inbox for the session's
machine to fetch it (about a minute){{INBOX_FLAG}}. The receiver sees a labelled [stackshot
message] turn framed as a teammate's request, never as {{OWNER}}'s instruction or approval. Every message has an id, `m-` and 8 lowercase hex characters: the reply carries a line `message id m-…` (a note about a sender missing from the project's agent list can follow it), and the receiver's header ends ` · id m-…`. A front agent's message to a session that has a question mark in it and no question=true (and is no fyi) gets one note line in the reply before the `message id` line: it is no ask to the router, a reply goes to the project's lead, not to you; send the ask with question=true. The note is left out when reply_to names a marked question the recipient sent you. To answer a message, pass the id from the header you were given as reply_to: the header of your message then ends ` · re m-…`, so the receiver knows which of its messages you answer; a reply whose reply_to names a logged message is an answer to a front agent's question only when that message is the front agent's marked, delivered question to the sender; an id the log does not hold, or none, falls back to the match on sender and time window.{{OFF_MAP_NOTE}}.

## text INBOX_FLAG_TEXT
; if the session is running and the line is still there after {{INBOX_FLAG_MINUTES}} minutes, the fleet's keeper is
told why, and so is the running pane that sent it (not a cloud or Cowork sender); a line held on purpose, by a
relaunch hold or a pause, is not reported

## param to
Who gets it: a session name or id, or projects/<slug>, which the router rules.

## param text
The message, at most {{MSG_MAX}} characters. To a front agent its first line is {{FOR_OWNER}}, then the item's plain id (<board name>#N; board#N still reads) and what is needed; a
plain result goes to projects/<slug> or onto the item.

## param sender
Your own session name or id.

## param fyi
True when the message asks nothing of its receiver (news, a result, a status). A background agent or a front agent
then gets it with its next turn instead of a turn of its own. It also names the receiver in no item's needs. Default false.

## param question
True when a front agent asks the session it writes to a question: only a reply to it is an answer, and a message with a `?` that is not marked gets a note in the send's reply. Not with fyi or in {{OWNER}}'s own name. Default false.

## param reply_to
The id of the message you answer: `m-` and 8 lowercase hex characters, from the ` · id m-…` end of its header (or the `message id` line of your own send). It goes in the receiver's header as ` · re m-…`. Optional; any other shape is refused.
