# Scoped engineer auto-spawn (stage 1)

What this page covers: the server's own request for a scoped engineer on an idle item of a builder that holds more started items than it can work, its off switch, its caps, the counts it shows, its log and how it answers to sala's exit codes. Stage 1 asks and records; the engineer itself (name, mandate file, registration) is sala's, and retiring it when the item closes comes in a later stage. The plan is kept on the owner's dev board.

**Off by default.** `[autospawn] enabled = false` (`stackshot.example.toml`): the pass does nothing, writes nothing and asks sala nothing. sala's own door is off by default too, so a request made with the setting on still fails closed until sala is opened.

**The trigger** (`stackshot/waits/autospawn.py`, `stackshot/service/autospawn.py`, the runner's `autospawn_tick`, once a minute). An open p1 or p2 item that its project's lead (the project's builder) moves, with no real progress for `idle_minutes` (60), while that lead holds more than `busy_over` (6) STARTED items counted over every board of this machine (`[board_create] boards_dir`, and this board). An item is the lead's when it is open and the lead is its mover, of any priority; it is started by the audit's own reading, `hand_idle.started_reason` (the one the idle hand-over and the balancer use): its hand-off was taken, a step of the mover has a status in progress or done or is marked done, a subagent is running on it, an anchor is scoped to it, or a pull request event is its last activity. An item the lead holds and has not started is not counted: a builder with ten items and five started is not busy. Real progress is what the stalled-item alarm reads (`stackshot/model/last_activity.py`, `PROGRESS_KINDS`): a step marked done, a pull request opened or merged, a commit on its pull request, a passed verification. A confirm, a next or work-line edit, a note or a description edit is not progress, so an item that only confirms still triggers. The clock counts from the later of the last real progress and the pass's first sight of the item in scope for its mover; an item that is parked, on a wait or waiting on the owner is out of scope.

**The caps**, counted by the server before any request: `per_project` (3, engineers beyond the lead) and `total` (9, so that three projects can each reach their cap) engineers at once, an engineer counting while its item is open, and also while it is asked for and still pending (exit 15). Over a cap nothing is asked; the agent of `[autospawn] escalate_project` gets one message naming the item and the cap, and the item is looked at again in an hour.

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

**The counts**, per builder: the started items it holds, the cap they are read against (`busy_over`), the engineers asked for and still pending, and the engineers running. `GET /audit/status` (the audit's status route, behind the same sign-in as the Audits page) carries them under `autospawn`: `enabled`, `builders` (one object per builder: `builder`, `started`, `cap`, `asked`, `running`, `per_project`, `total`) and `lines`, one line of key=value words per builder for a session to read:

```
autospawn builder=team-back started=7 cap=6 asked=0 running=1 per_project=3 total=9
```

A builder is listed when it holds a started item or has an engineer asked for or running. With `[autospawn] enabled = false` the key is `{"enabled": false, "lines": [], "builders": []}`.

**Switching it on** is two steps by two owners and this change makes neither: `[autospawn] enabled = true` in the server's live config (`stackshot.toml`; read at use, no restart), and sala's own door, which is off by default and fails the request closed (exit 10) until it is opened. The example config stays `enabled = false`.
