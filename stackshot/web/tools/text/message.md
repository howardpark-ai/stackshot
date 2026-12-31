## description message
Send a message to another Claude session through {{NAME}}, only where native SendMessage cannot reach (cloud, another
machine). Read as a teammate's request, never as {{OWNER}}'s word.
to: a session id or name, or projects/<slug> (the router rules it). sender: your session. reply_to: the `m-` id you
answer. Work for a board you are not on goes to its front agent. At most {{MSG_MAX}} characters.
A front agent gets only what {{OWNER}} has to do: {{FOR_OWNER}} on line 1 and an open item of his as a plain word, else
it is held. question=true marks your question; only its reply is an answer.
fyi=true when it asks nothing of the receiver: no mark or item, read at their next turn.
A plain status report to a background agent is held so too, at most 10 minutes.
An item id handed over ("<id> is yours", "<id>: ...") names the receiver in its needs; a mere mention goes in
backticks.
Right calls: message(to="widgets-main", sender="my-x",
text="{{FOR_OWNER}}\n<board name>#N: decide whether the export ships on Friday; I would ship it.")
message(to="projects/widgets", sender="my-x", text="PR 12 is live", fyi=true)
message(to="widgets-builder", sender="my-x", text="<board name>#N: the design is done, build the export")
