## param sender
Your session.

## param test
True only for a proof's throwaway item: nobody sees it.

## description create
New item: a deliverable a session owns, a decision {{OWNER}} owes, or a blocker outside; never a working step. Check
brief for a duplicate first.
Right call: create(project="projects/x", sender="my-x", mover="my-x", subject="Make the export finish in a minute",
description="- Goal: the export finishes in under a minute", next="my-x: profile the run")
For a decision: no mover; needs="decision", then="my-x", ask, options, brief, happened.
subject is a task, not a symptom or a question. next needs an open step. With no mover the project's builder moves it.
Waiting on an item: after=["<board>#N"], until="YYYY-MM-DD". Every other rule is in the refusal that names it.
