## The instructions text

The front door writes its own: the `preface` of the config, for a person on a board one line telling a chat app to call the board's [`start` tool](board-and-connector.md) first (an agent's key gets none), a line naming the caller's backends, then each backend's own instructions verbatim (backends with the same text share one block). Each backend's text is read live and kept five minutes for the caller it was read for (a board gives its text to its members only, so one caller's text is never handed to another); a backend that does not answer, or gives the caller no text, is left out and asked again at the next request.

