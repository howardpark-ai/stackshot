# Scoped engineer auto-spawn (stage 1)

What this page covers: the server's own request for a scoped engineer on an idle item of a builder that holds more started items than it can work, its off switch, its caps, the counts it shows, its log and how it answers to sala's exit codes. Stage 1 asks and records; the engineer itself (name, mandate file, registration) is sala's, and retiring it when the item closes comes in a later stage. The plan is kept on the owner's dev board.

**Off by default.** `[autospawn] enabled = false` (`stackshot.example.toml`): the pass does nothing, writes nothing and asks sala nothing. sala's own door is off by default too, so a request made with the setting on still fails closed until sala is opened.

**The trigger** (`stackshot/waits/autospawn.py`, `stackshot/service/autospawn.py`, the runner's `autospawn_tick`, once a minute). An open p1 or p2 item that its project's lead (the project's builder) moves, with no real progress for `idle_minutes` (60), while that lead holds more than `busy_over` (6) STARTED items counted over every board of this machine (`[board_create] boards_dir`, and this board). An item is the lead's when it is open and the lead is its mover, of any priority; it is started by the audit's own reading, `hand_idle.started_reason` (the one the idle hand-over and the balancer use): its hand-off was taken, a step of the mover has a status in progress or done or is marked done, a subagent is running on it, an anchor is scoped to it, or a pull request event is its last activity. An item the lead holds and has not started is not counted: a builder with ten items and five started is not busy. Real progress is what the stalled-item alarm reads (`stackshot/model/last_activity.py`, `PROGRESS_KINDS`): a step marked done, a pull request opened or merged, a commit on its pull request, a passed verification. A confirm, a next or work-line edit, a note or a description edit is not progress, so an item that only confirms still triggers. The clock counts from the later of the last real progress and the pass's first sight of the item in scope for its mover; an item that is parked, on a wait or waiting on the owner is out of scope.

**The caps**, counted by the server before any request: `per_project` (3, engineers beyond the lead) and `total` (9, so that three projects can each reach their cap) engineers at once, an engineer counting while its item is open, and also while it is asked for and still pending (a stuck call). Exit 0 only says the start was queued, so 30 minutes after the request (`NEVER_UP`) an engineer with no live session stops counting: its record gets `ended = no_session`, the log gets `no_session`, and the item is not asked about again. Live is what the sessions index says (running, asleep, or gone within the grace). When that cannot be told (no engineer name, a machine's sessions file unread, or the lead's machine not checking in) the engineer keeps counting. Over a cap nothing is asked; the lead (a background agent, never a front one) of `[autospawn] escalate_project`, or of the item's own project when that is empty (the roster's stored lead, else its builder), gets one message naming the item and the cap, and the item is looked at again in an hour. The pass waits for the push (up to two minutes). A message is sent when the push answers delivered or queued, to the lead or to the session standing in for a lead that is not awake. Anything else is not counted as sent (no lead, a send or push that fails, no one awake to take it, or a stand-in that was just sent another line about the item): the log gets `escalation_unsent` and the next refusal of the item tries again. The server does not resend the notice recorded on the item as undelivered; this retry is the only one. A refusal that is never retried (exit 2, a second stuck answer) is not retried for its message either.

**The request.** `sala op spawn --auto --item <board>#N --project <project key> --lead <lead> --from stackshot-auto`, sala's own auto-spawn door (sala's interface 42), at most once per item per answer, and one pass raises at most `per_pass` (2) requests; the items beyond it stay due for the next minute. The item is written as the board writes it, the board's name and the item's number (`<board>#N`). The request carries no words, name, mandate or lane: sala fills them (the engineer is named after the lead, takes the lead's lane and model, and gets a mandate scoped to the one item). A project key, lead, board name or item that starts with `-` or has no number is refused before the command is built (read as exit 2). sala's exit code is the answer:

| exit | meaning | the server |
|---|---|---|
| 0 | spawned | records the engineer, log line `spawn` |
| 2 | sala reads the request as the wrong shape: a defect of the server's own request | log line `refused`, one message to the lead, not asked again |
| 10 | the door is closed (fails closed) | logs once, asks again in an hour, no message |
| 11 | over sala's own cap | one message to the lead, asks again in an hour |
| 12 | sala already holds an auto engineer for the item | records it as active (`exists`), not asked again, no message |
| 13 or 14 | the lead is not on the project's agents map, or has no lane row: sala cannot place the engineer | log line `refused`, one message to the lead, asks again in an hour |
| 15 | no free engineer name | as 13 and 14 |
| a call that does not end in `sala_timeout` | stuck: asked, no answer | asks once more after five minutes; a second one is one message to the lead |
| anything else (1, 3, sala missing, no answer) | the spawn verb's own refusal, or sala failed | log line `failed`, asks again in an hour |

**sala's caps are a second guard and are lower by default.** The server counts `per_project` 3 and `total` 9. sala counts its own, `SALA_OP_AUTOSPAWN_CAP_PROJECT` (default 1 per project) and `SALA_OP_AUTOSPAWN_CAP_TOTAL` (default 4 in all), set in sala's config file. The server's caps reach their value only when sala's are set at least as high; below that sala answers 11 and the server asks again in an hour.

**Not used yet.** sala has a retire door too, `sala op retire NAME --auto --item <board>#N --from stackshot-auto` (exit 16: NAME is not an auto engineer of that item; 17: no live session of it), and its own idle tick retires an auto engineer idle for 30 minutes whose item the board says is completed. The server does not call the retire door: retiring stays a later stage.

On success sala prints `queued op <id>: salamander spawn <name> ...`; the server reads the engineer's name from that line (or from a JSON object `{"name": ..., "lane": ...}`), and it goes into the log.

**The log**, `<state>/autospawn.log`, one JSON object per line: `at`, `when` (the owner's zone), `event` (`spawn`, `door_off`, `cap_reached`, `refused`, `exists`, `pending`, `failed`, `no_session`), `item`, `lead`, `project`, `name`, `lane`, `code`, `why`. The weekly report counts the `spawn` lines. State is `<state>/autospawn.json`, saved after each request. The pass writes nothing on the item.

**The counts**, per builder: the started items it holds, the cap they are read against (`busy_over`), the engineers asked for and still pending, and the engineers running. `GET /audit/status` (the audit's status route, behind the same sign-in as the Audits page) carries them under `autospawn`: `enabled`, `builders` (one object per builder: `builder`, `started`, `cap`, `asked`, `running`, `per_project`, `total`) and `lines`, one line of key=value words per builder for a session to read:

```
autospawn builder=team-back started=7 cap=6 asked=0 running=1 per_project=3 total=9
```

A builder is listed when it holds a started item or has an engineer asked for or running. With `[autospawn] enabled = false` the key is `{"enabled": false, "lines": [], "builders": []}`.

**Switching it on** is two steps by two owners and this change makes neither: `[autospawn] enabled = true` in the server's live config (`stackshot.toml`; read at use, no restart), and sala's own door, which is off by default and fails the request closed (exit 10) until it is opened. The example config stays `enabled = false`.
