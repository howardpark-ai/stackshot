## text RANK_RETIRED
Refused: ranks are retired. A builder starts every item handed to it at its next turn and releases go out in
merge-queue order; drop rank and clear_rank from the call (an item handed to a builder needs the builder in needs and
a next).

## param step
One line, no command: what {{OWNER}} does.

## param DONE
Step numbers from get, or their first lines. dropped likewise.

## param REWORD
{"<n>": "<new text>"}

## param WORK
{"text": "PR 83 up" ({{WORK_TEXT_MAX}} characters), "state": "in progress"|"done"}; {"remove": true}.

## param status
open (reopen; needs a new next) | completed

## param OUTCOME_NEW
done | dropped | superseded

## param OUTCOME_TEXT_NEW
`- ` bullets, {{DESC_LINE_MAX}} characters a line.

## param WAIT_BASIS
What happens, with its date YYYY-MM-DD.

## param recycle
Set only after the change it waits for is installed.

## param REASON_NEW
The end state and why, one line of {{CLOSE_REASON_MAX}} characters.

## param clear_next
Wipes every line of next, another session's too.

## param superseded_by
The replacing item's id, same board.

## description update
Change an item; only what you pass changes. item_id="<board>#N", sender=your session.
Right call: update(item_id="<board>#N", sender="my-x", done=[1], next="my-x: open the PR", happened="Tests pass")
Changes that bite without a refusal:
- next replaces your own lines only; one left out unmarked stays open. Mark done=[n] or dropped=[n] (n from get).
- description and needs replace the whole value: get first, resend what stays.
- A new draft, changed links, options or ask, or work "in progress", takes an open decision off {{OWNER}}'s queue unless the same
call writes ask and options.
- A date is a wait: the item stops reading as work in hand.
To park: until="YYYY-MM-DD" plus wait_reason. On another item: after=["<board>#N"]. To unpark: clear_wait=true alone.
To give {{OWNER}} a step or decision: step= or needs="decision" with ask and options, plus brief and happened.
Close with complete. Every other rule is in the refusal that names it.
