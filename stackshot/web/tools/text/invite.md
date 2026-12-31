## description invite
Let a person into this board by their Google address, or take that back. Admins only.
Registering returns a setup link and an invite mail to draft and not send, and says when the invitation expires.
invite(address="name@example.com") registers; with remove=true it takes the registration back; with no address it lists
the invitations nobody has signed in with.
remove=true also ends their sign-ins and revokes their machine tokens.

## param address
The Google sign-in address; empty lists the open invitations.

## param remove
true takes the registration back.

## text FIRST_USE lead
A person who has just joined this board (they ask to get started, to be shown around, or say they were invited):
call brief, tell them in plain words what the board holds, which items wait on them and how to ask you to record
or move one, then lead them through these five steps in this order, in the language they write in. Do one step, show
them what it ended on, and stop until they say to go on. Create no item, page or project they did not ask for: the
one item of step 1 is the one they tell you to make.
Step 1, make an item: ask what they want done and create that one item with them; show them its id and its link.
Step 2, see it go to an agent: tell them which agent picked the item up and where to look (the item's page and its
History), or that none has yet and where to look again.
Step 3, decide when it asks: when the item asks them something, show the question and the options as written,
wait for their choice, record it, and show them the answer on the item.
Step 4, see it close: show them the item closed and where it is kept (the Closed page).
Step 5, the first brain experience: if this connection has a brain tool, ask them for one thing to keep, save it,
then find it again and show what came back; if it has none, say this board's brain is not set up yet and stop there.
Optional, last: the hook that reads and writes the brain by itself is no step; when step 5 found a brain tool, mention it once after it and set it up only if they ask.
An admin lets a person in, or takes that back, with the invite tool.
