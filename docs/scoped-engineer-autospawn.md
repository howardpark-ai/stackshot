# Scoped engineer auto-spawn (stage 1)

What this page covers: the server's own request for a scoped engineer on an idle item, its off switch, its caps, its log and how it answers to sala's exit codes. Stage 1 asks and records; the engineer itself (name, mandate file, registration) is sala's, and retiring it when the item closes comes in a later stage. The plan is kept on the owner's dev board.

**Off by default.** `[autospawn] enabled = false` (`stackshot.example.toml`): the pass does nothing, writes nothing and asks sala nothing. sala's own door is off by default too, so a request made with the setting on still fails closed until sala is opened.

**The trigger** (`stackshot/waits/autospawn.py`, `stackshot/service/autospawn.py`, the runner's `autospawn_tick`, once a minute). An open p1 or p2 item that its project's lead (the project's builder) moves, with no real progress for `idle_minutes` (60), while that lead holds more than `busy_over` (5) open p1/p2 items counted over every board of this machine (`[board_create] boards_dir`, and this board). Real progress is what the stalled-item alarm reads (`stackshot/model/last_activity.py`, `PROGRESS_KINDS`): a step marked done, a pull request opened or merged, a commit on its pull request, a passed verification. A confirm, a next or work-line edit, a note or a description edit is not progress, so an item that only confirms still triggers. The clock counts from the later of the last real progress and the pass's first sight of the item in scope for its mover; an item that is parked, on a wait or waiting on the owner is out of scope.

**The caps**, counted by the server before any request: `per_project` (1) and `total` (4) engineers at once, an engineer counting while its item is open, and also while it is asked for and still pending (exit 15). Over a cap nothing is asked; the agent of `[autospawn] escalate_project` gets one message naming the item and the cap, and the item is looked at again in an hour.

**The request.** `sala op spawn --from stackshot --kind server --reason <item id> --project <project key> --role back --lead <lead>`, at most once per item per answer, and one pass raises at most `per_pass` (2) requests; the items beyond it stay due for the next minute. The reason is the item id, never the owner's words. A project key, lead or item id that starts with `-` is refused before the command is built (read as exit 13). sala's exit code is the answer:

| exit | meaning | the server |
|---|---|---|
| 0 | spawned | records the engineer, log line `spawn` |
| 10 | the door is off (fails closed) | logs once, asks again in an hour |
| 11 | sala's own cap reached | one message to the escalation agent, asks again in an hour |
| 12 | logged no-op | logs once, asks again in an hour |
| 13 | the gate refused the request | one message to the escalation agent, not asked again |
| 14 | an engineer is already on the item | records it as active |
| 15 or no answer in `sala_timeout` | stuck: asked, no engineer | asks once more after five minutes; a second one is one message to the escalation agent |
| anything else | sala missing or failed | logs once, asks again in an hour |

sala may print one JSON object on success, `{"name": ..., "lane": ...}`, which goes into the log.

**The log**, `<state>/autospawn.log`, one JSON object per line: `at`, `when` (the owner's zone), `event` (`spawn`, `door_off`, `cap_reached`, `noop`, `refused`, `exists`, `pending`, `failed`), `item`, `lead`, `project`, `name`, `lane`, `code`, `why`. The weekly report counts the `spawn` lines. State is `<state>/autospawn.json`, saved after each request. The pass writes nothing on the item.
