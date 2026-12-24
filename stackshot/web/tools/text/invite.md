## description invite
Let a person into this board by their Google address, or take that back. Admins only: the server checks who is
signed in. Registering returns a setup link and a ready invite mail (subject and body), whose first two lines are for the invitee's own AI agent and whose rest is a short guide for the person; it names only this board. The board sends no mail:
create the mail as a draft with your own mail connector, to that address, and do not send it, because it goes only
when the admin sends it; with no mail connector, show the admin the text to copy. The link holds no secret. The
registration makes the address a member, who reads and writes as any member does; a newcomer gets in only once
registered, with an address Google reports as verified, and the first sign-in binds the Google account, which every
later one has to be. An invitation nobody has signed in with expires 7 days after it was last sent: the reply gives the
date, and after it the sign-in is refused with a line that says to ask the board's admin for a new one. Calling it again
for a registered address returns the same link and mail and, while the person has not signed in, starts a new 7 days.
With no address it lists those waiting invitations with their expiry dates and changes nothing. remove=true takes the
registration back: unless another entry still lets the address in, from the next request on the person gets no list,
read or call of this board through a connector, sign-ins already issued included. Taken off its last board, the web
sessions and connector sign-ins made for that address until then end for good: invited again, it is an ordinary member
that signs in anew, and the first Google account that signs in then is the one it keeps. A person still on another board
stays signed in there, and signs in anew once this board is given back. A machine token that names the person is
revoked with it; one that names no member, and an enrolled key, are revoked separately.

## param address
The person's Google sign-in address, one address, such as name@example.com. Empty lists the invitations nobody has signed in with yet.

## param remove
true takes the registration back; the default registers the address.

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
