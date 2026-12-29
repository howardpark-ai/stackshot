## description slack_post
Post one message to the one Slack direct message the board allows, with the server's token. Only the one agent the board's [slack_post] names may call
it, signed in by its own agent key, and only to the one direct message listed there. The text goes as written: `<`, `>` and `&`
are escaped, so it makes no mention and no formatted link, and links get no preview. It returns
`posted to <channel>, ts <ts>`. `Refused:` and `Failed:` mean nothing was posted. `Unknown:` means it may have been:
look in the channel before sending again.

## param channel
The direct message's name in the board's [slack_post] list, not a Slack id. A refusal names the listed one.

## param text
The message, at most {{MAX_CHARS}} characters.

## param thread_ts
The ts of a message to reply to, as this tool returned it; empty = a new message.
