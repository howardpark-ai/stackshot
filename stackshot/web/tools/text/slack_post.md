## description slack_post
Post one message, as written, to the Slack direct message the board allows; only the agent its [slack_post] names may.
`Unknown:` means it may have posted: look there before sending again.

## param channel
Its name in the board's list, not a Slack id.

## param text
At most {{MAX_CHARS}} characters.

## param thread_ts
The ts of the message to reply to; empty = a new message.
