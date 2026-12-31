## description complete
Close an item with how it ended. item_id="<board>#N", sender=your session.
Right calls: complete(item_id="<board name>#N", sender="my-x", outcome="done", reason="Export shipped in PR 12",
outcome_text="- PR 12 merged\n- live on the box", happened="Shipped the export, so the nightly run ends in 40 seconds")
complete(item_id="<board name>#N", sender="my-x", outcome="superseded", superseded_by="<board name>#M",
reason="Merged into <board name>#M", outcome_text="- Scope moved to <board name>#M")
outcome: done | dropped (won't do) | superseded.
outcome_text: short `- ` bullets. happened: one sentence for the item's timeline.
A close clears next, ask, needs and any wait.
said: his words as [{tag: "Acked-by"|"Suggested-by"|"Reported-by", quote, msg}], checked against the transcript; never
his questions.

## description confirm
Mark an item still true as it stands, so it reads fresh again; nothing else changes. Re-read it first.
confirm(item_id="<board name>#N", sender="my-x")
