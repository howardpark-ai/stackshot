# Audit modules: the module notes under `stackshot/audit/`

What this page covers: the module notes of the modules under `stackshot/audit/`. Back to the [README](../README.md).

## audit/audit.py

audit.py — the server side of the daily board audit (a script; the audit agent is the alternative mode).

Two modes, `[audit] mode`. "script" (the default): the audit is a script, audit_run.py, in code where a check reads only item fields and one `claude -p` call per suspect item where it needs
judgment; it writes the run record and sends the findings. "agent": the audit is done by a Claude Code session, the audit agent ([audit] agent), which reads the board, writes the record
and reports; this module only cues it. Switching `mode` back to "agent" is the rollback. In both modes the record is read the same way (audit/run_records.py):

```text
    <paths.state>/audit/run-<YYYY-MM-DD>-<HHMMSS>.json   one per run, the start time in the [instance] timezone (a script run; a second run the same day, as the twice-a-day timer makes, keeps the first one's record), or
    <paths.state>/audit/run-<YYYY-MM-DD>.json            the agent's plain name; readers take the newest of a day by its `started`. Written by the run (the agent or audit_run.py):
        {"started": epoch | ISO-8601, "finished": epoch | ISO-8601 | null while in progress, "items_read": int,
         "findings": [{"id", "project", "owner", "category"}, …], "by_session": {name: count}, "by_category": {category: count}}
        (a script run adds detail and source to each finding, and idle_pass, stuck, judged, calls and messages beside them; a run that died has `error` and is finished)
    <paths.state>/audit/cues.jsonl              one line per cue, whatever its outcome, and one per script run that ends (finished or died): {"ts", "reason", "code", "text"}
    <paths.state>/audit/cue.lock                the exclusive lock a cue (and `audit.py run`) takes around the check "is a run in progress" and the writing of the running record
    <paths.state>/audit/run.log                 the output of the detached run the button starts
```

A cue comes from the timer (stackshot-audit.timer → `audit.py boards`, which cues every board of the registry, at each time of [audit] at: `at = "hourly"` is the top of every hour) or from the board's "Audit now" button (POST /audit/now → cue("button")). In script
mode the timer's `audit.py cue scheduled` runs the audit in its own process, and the button's cue writes the running record and starts `audit.py run` as a detached process (the call
returns at once); in agent mode a cue is one line pushed to the agent through push.py, the same delivery the wake pass uses. Either way: 202 started or delivered · 409 a run is in
progress · 404 [audit] enabled is false · 503 the run could not start (agent mode: the agent is not live; push.py's own answer is in the text). A record whose `finished` is null and
whose `started` is two hours old or more is a crashed run, not a running one: it does not hold a new cue back.

```text
    audit.py cue <reason>     start the audit now (the mode decides how); prints the outcome, exit 0 on 202, 1 otherwise
    audit.py boards [--dry-run]  the scheduled audit over every board of the registry (all_boards.py): one `cue scheduled --registry` per board, each with that board's own config; --dry-run lists the boards
    audit.py run [--dry-run]  one script-mode run now (audit_run.py), refused (exit 1) while a run is in progress, when [audit] enabled is false or when the mode is "agent"; --dry-run lists
                              the field findings and the suspects, makes no model call, sends nothing, writes no record, and is never refused
    audit.py status           print GET /audit/status's JSON
    audit.py red-minutes      print the red-minutes numbers (red_minutes.view, the `red_minutes` of GET /audit/status): per board the items red now and the minutes red today and on the three days before
    audit.py scan [--weekly] [--dry-run] the rulebook scan (tools/rulebook_scan.py): the instruction files sessions read are checked for
                              stackshot tools, parameters, sala verbs and flags and retired terms that no longer exist, and each file's keeper gets
                              one note (a message through client.py, as a script's message); [rulebook_scan] enabled gates it, --dry-run only prints.
                              The timer's unit runs tools/rulebook_scan.py run --weekly just after the cue (ExecStartPost: after the run and its page checks; its failure never fails the unit); --weekly scans only in the first run of each Monday-to-Sunday week.
                              No model, no tokens.
    audit.py refusals [--dry-run] [--force] [--week DATE]  the weekly count of refused board writes (tools/refusal_report.py): the last full week, Monday to Sunday, sent once to [refusal_report] to
                              (default [audit] summary_to) as a message that asks nothing; [refusal_report] enabled gates it, --dry-run only prints. The timer's unit runs it after the run. No model, no tokens.
                              It then runs the daily analysis (refusals and retries of every tool's calls, 24 hours and 7 days, tokens, the kinds that repeat with a hint each), once per day, to the same place; `refusals daily` runs that alone.
    audit.py catches [--dry-run] [--force] [--day DATE]  the daily count of a hook's catches (tools/catch_report.py): yesterday, per source, beside the day before, with the panes and senders caught most, sent once to
                              [catch_report] to (default [audit] summary_to) as a message that asks nothing; [catch_report] enabled gates it, --dry-run only prints. The timer's unit runs it after the run. No model, no tokens.
    audit.py crossings [--dry-run] [--force] [--day DATE]  the daily line of cross-board requests, requests that could not be filed, and board-rule refusals (tools/crossing_report.py): yesterday, over every board's access log, sent once to
                              [crossing_report] to (default [audit] summary_to; a project there means its lead agent) only on a day with one; on by default. The timer's unit runs it once a run (audit/all_boards.py MAIN_SCANS)
    audit.py next-check [--line|--json]   the open items that break the Next rules N1 to N7 (tools/next_report.py): read only, the
                              audit agent lists each as a finding of the category `next rules`. Closed items are left as they are. No model, no tokens.
    audit.py board-check [--line|--json]  the open items that are held for no concrete reason or carry the wrong state (tools/board_report.py):
                              read only, the audit agent lists each as a finding of the category `board checks`, naming the item's mover. No model, no tokens.
    audit.py page-agents [--line|--json]  the lines of a project page's `agents:` map, `agent:` and `display-name:` that name a session sala no longer knows
                              (audit/page_agents.py): read only, nothing is sent. The daily run (audit_run.py, script mode) sends each page's -main agent one message
                              listing its page's leftovers. Nothing is flagged when sala's session list cannot be read or is empty. No model, no tokens.
    audit.py registry [--line|--json]  what is wrong with the project record and the pages it points at, each problem with the command that fixes it (tools/registry_report.py): a page with no project, a
                              project whose page is gone, page lines that differ from the record, an agent on no live session, items whose project id or key no project has, two live projects on one page.
                              Read only, nothing is sent. The daily run puts the findings on its record, and sends each project's -main agent one message a day only with `[registry_audit] send = true` (off by default). Not checked
                              when the record has no projects. No model, no tokens.
    audit.py orphans [--apply]  the open items whose mover is a session that is gone (a project's last agent retired, say) and the closest live agent each would go to (successor.py): a dry run, nothing
                              written and nobody told; --apply hands them over, as the daily run's first stage does ([audit] orphan_handover: "report" the default, which lists and moves nothing even with --apply; "apply" to hand over; "off"). An item an owner moves is never
                              listed, and one with no live agent to take it stays and is listed as such. Needs the server reached: it makes the check and the writes. No model, no tokens.
```
Stdlib only: imported by the server, run by the timer's unit.

## audit/front_pickup.py

front_pickup.py: an idle front agent with an open step of its own on an item it moves gets its turn started, once an hour per item.

Part of the rule that no item an agent moves goes more than an hour without an update (audit/hourly.py is the line side, audit/hand_idle.py the hand-over of an idle builder's item, audit/busy_tell.py the tell of a long busy
stretch, audit/front_handon.py the hand-on of a front agent's own step to a free background agent). An item whose first open step is the front agent's own can sit for as long as the agent has no turn: nothing wakes a front agent for its own
step (a hold or an until of its own is refused it, and a notice about the item only starts a turn while the owner is there). The hand-on is the first answer: it gives the item to a free background agent of the project. This pick-up is its FALLBACK: it
starts the front agent's own turn for an item the hand-on did not move, because no background agent of the project was free or the project has none (an item the hand-on acted on at the same tick is in `skip`, never both). This module decides which front
agent to start; the server sends (`audit_ticks._front_pickup_tick`, run from the ten-minute audit tick after the idle hand-over and the hand-on and before the busy-stretch tell). It rides `[audit] hourly_line` (no key of its own: with the hourly
line off it stands still).

```text
  eligible(items, gid, now, front, idle, present, same, skip, marks)   the row of `due` without its two once-an-hour records (`marks` None): the test the hand-on reads an item by too
  due(items, gid, now, front, idle, present, same, marks, skip)   {"mover", "project", "steps", "more"} when the agent's turn is to be started for the item now, else None
  due_all(...)                                                  [(gid, row)] of every such item, in id order; reads only; an item that cannot be read is left out and its reason goes to `errors`
  pick(rows, same)                                              the rows a tick sends: the first item of each agent, at most `MAX_TURNS_PER_TICK`
  words(row, lead)                                              the one line the agent is sent
  read_marks() / write_marks() / mark() / unmark() / prune()      `<paths.state>/front-pickup.json`, the once-an-hour record (`marked_recently`)
```

An item is picked up when ALL of these hold (a read that fails is "no", never "yes": every test below is fail closed):

  - it is open and on an agent as the board shows it (`silence.reading`): a session moves it, its state is not the owner's move and the board does not show it waiting; so a hold, a park, an `until` or a wake, an open `after`, an anchor wait or any
    other stored wait is left alone, and so is an item whose needs holds a decision; the item model reads it alive with a session mover, never the owner;
  - the mover is a front agent of the item's own project (the role map: role front, not retired, the item's project) and the item's FIRST open step names it as its opener (`steps.opener`): the leading run of its own open steps is the work in
    hand. A first open step that is the owner's (a step naming him, or naming nobody) or another session's is a wait on that person, and nothing is started; a later step of another person does not matter, it is behind the agent's own. Bare
    sub-steps belong to the line above them and are not read;
  - the agent is idle: the fleet's last agent-state snapshot (audit/agent_state.py) says so, fresh, read, state `idle` and the pane word `idle` (`audit_ticks._pane_idle`: a pane that reads `shell` or `sleeping` takes a line into a queue, not a turn).
    Busy, unknown, stale and missing all start nothing;
  - the owner is not in that conversation: his last prompt in that pane is older than `[presence] minutes` (service/front_turn.py `present`, read for the pane by its session id in the fleet's index so that a pane on another box counts; a stamp dated
    ahead of the clock is present), and the stamp folder and the index could be read, the index whole (a partial index, a machine whose sessions.json could not be read, starts nothing);
  - the item has been quiet for `QUIET` (`hourly.EVERY`, 45 minutes, the same figure as the first hourly line: `silence.clock`), so the turn is started on the first ten-minute tick past it, inside the hour;
  - it was not started for in the last `GAP` (an hour): the record `<paths.state>/front-pickup.json` {schema, marks: {item id: the epoch second the turn was started for}}. A mark dated more than an hour ahead of the clock is torn and counts for nothing.
    The busy-stretch tell's own record (`metadata.busy_tell.at`) counts the same way: an item that tell named to the agent in the last hour is not nudged again by this. A delivery that fails (a dead pane, a push that returns nothing) turns the mark
    into a half-hour backoff (`FAIL_BACKOFF`), so a push that keeps failing is tried every half hour, not every ten minutes. A record that cannot be read for now (an OSError) is not a torn one: it stays, nothing is started that tick.

One action per item per tick, and which wins. The hand-on (`front_handon`) wins over this: an item it acted on this tick is in `skip`. The idle hand-over (`hand_idle.due`) wins over this too: an item it hands on this tick is not picked up (it leaves its mover; it cannot be due for a front agent with a step of its own open
anyway, `hand_idle._front_step_open`, so the two never meet unless the mover's step list changed between two reads). The busy-stretch tell (`busy_tell.due`) wins too: it is the older rule, it tells the same front agent about the same item in
the same words of asking, and one message per item per tick is all there is; the pick-up looks again on the next tick, when the tell is on the item (`metadata.busy_tell`) and the agent has likely taken a turn. A background agent's own open
step stays with the hand-over and the ladders: this module reads front agents only. One turn per agent per tick (a second item of the same agent waits for the next tick: by then the agent is in a turn and not idle, so it is not started again while
it works), and at most `MAX_TURNS_PER_TICK` turns in one tick, so a backlog after a long stop (or the first tick after the snapshot starts to arrive) does not flood the panes; the rest follow, ten minutes apart.

Pure but for the one marks file: stdlib plus the repo's modules.

## audit/page_agents.py

audit/page_agents.py — the daily audit's page agent lines check: which names on a project page's agent lines does sala no longer know, and which project page has items and no lead.

A project page names sessions in three places: the `agents:` map (user-facing and `background:` entries), a sub-page's own keeper mark and the page's `display-name:` line. Sessions get renamed and retired; the page does not follow
on its own, so a line goes on naming a session that is gone and a notice or a message to it goes nowhere. This lists those lines, each with the agent it is to go to (the page's -main agent, else the parent page's, the hub's and the
scope's general one: the router's own fallback, `anchors.fallback_main`), so the audit sends it there and that agent fixes the line or retires the name. Read only: it changes no page and sends nothing. Stdlib plus the repo's
modules, Python 3.11+. Beside tools/board_report.py, which it is modeled on.

What counts as a leftover (a page that is retired, done or moved is skipped; so is a line that holds an id and no name):
  agents line      a name of the `agents:` map (user-facing or background) or a sub-page's own keeper mark that is neither a live sala session nor an alias of one (an alias is the name a live session had before a rename:
                   it folds into the live one, so the line still reaches it)
  display-name     the `display-name:` line names the project, and its agents are named `<display-name>-<suffix>`. It is a leftover when no live session is named exactly that and no live session's own name
                   starts with `<display-name>-`. An alias does not excuse it: `<display-name>-` as the start of an alias only says the old name of a session outlives the project's own name (the page was not
                   renamed when its sessions were)
  no agents        a page that is `type: project`, not a sub-page and not retired, done or moved, with no front agent on its `agents:` map (no map at all, or only `background:` entries), (`projects.agent_gap`), and with board items
                   open or touched in the last `projects.LISTED_DAYS` days (a sub-page's items count for the page above it): and with no lead (`anchors.background_lead`: a live background agent of the project). The configured one front is the contact of every project, so a missing front agent alone is no finding. The line is `no agents map` or
                   `no lead`, the name is the item count. A one-session project lists its one session as its one front agent: a name line is no agent. When the board items cannot be read it says so on stderr and makes none

```text
  session off the map   a live session that moves an open item of a project or holds an open step of one (its creator and its contact do not count) and that no board's roster lists (`anchors.off_map`, the rule
                   the write note uses too). One line for each project page: the name lists the sessions with their item counts. A session that any board lists, on any project, is not flagged; a board whose
                   roster cannot be read is named on stderr and lists nobody. The check reads the session list, so it is made only when the session check is

  configured front  `[front] agent` is set and neither an active page nor the board's own record (its roster) names it as a front agent (`anchors.sole_front` over the active pages answers ""): the projects that have no front of their own then refuse questions and contacts (a page move or a retired page can
                   cause it). One line, page `[front] agent`, the name is the configured value. Made with the other checks, so only when sala's session list is read

  agent on two boards  an agent of a project of this board that a project of another board lists too (`boards.agent_boards`, names matched without case), when at least one of the boards that lists it is shared: an agent
                   belongs to exactly one board. A personal board's user agent (`boards.user_agents`) is left out: it acts across boards. One line for each agent, page `[boards] agents`, the name is the agent; it goes to the
                   audit's builder, never to a page's agent. Each board's own run reports the agents it lists, so the agent is told on every board that holds it

  agent name off its board's convention  an agent on the `agents` map of a project of this board (not archived) whose name is not `<board name>-<suffix>` (the board's name: `boards.main_name`, its own `[behind_frontdoor] board_name` when set, else the address of its id `main`; a board with no name of its own
                   is not checked). Left out: `[board] name_exempt` (`boards.name_exempt`), a personal board's user agent (`boards.user_agents`) and an agent that another board's own roles (`roles-own.json`, `boards.other_roles_by_board`) hold: a board's record file can list agents of another board too, and that board's own run checks them. One line for each agent, page `[boards] agents`, the name is the agent; it goes to the audit's
                   builder, never to a page's agent. Each board's own run reports the agents it lists
```

When sala's session list cannot be read (no fleet store configured, no sala, a timeout, a failing call) or is empty, nothing that needs it is flagged and the report says it was not checked: every name would look stale.
The two board name findings (`agent on two boards`, `agent name off its board's convention`) need no session list and are kept. A name check that fails, or a board it cannot read, is named in `failed`.
A list that is cut short but not empty has the same effect on most names, so it is refused the same way: when `UNKNOWN_MIN` or more of the distinct names read are unknown and they are more than `UNKNOWN_SHARE` of all the distinct
names read, the same holds and the note says the list looks partial (a real run flags a few names of a few hundred).

The daily run (audit_run.py) calls `read` and sends the findings; `audit.py page-agents` and tools/page_agent_report.py run `main`. Exit 0.

## audit/busy_tell.py

busy_tell.py: a long busy stretch tells the right agent once. The hourly audit line (audit/hourly.py) can go on for hours saying only that the mover's pane is in a turn, with nothing real happening on the item and nobody told;
this rule tells someone, once per stretch, and never the owner.

Part of the same rule as the hourly line and the idle hand-over (audit/hand_idle.py): that one is for an item the audit could verify NOTHING about; this one is for an item whose only verification, hour after hour, is that a pane is busy. It decides and
the server writes and sends (`audit_ticks._busy_tell_tick`, run from the ten-minute audit tick after the idle hand-over). On by default (`[audit] busy_tell`), after 4 hours (`[audit] busy_tell_hours`).

```text
  enabled() / hours()                      `[audit] busy_tell` (on unless a TOML false) and `[audit] busy_tell_hours` (default 4, never under 1), both read at use
  stretch_start(meta, clock, now)           (where the busy stretch of a background mover's item counts from, the pane-only lines in it), None when it has none (or fewer than MIN_LINES)
  due(items, gid, now, front, queue, hrs)   {"mover", "project", "kind", "since", "shown", "lines"} when the item is to be told of now, else None
  due_all(...)                             [(gid, row)] of every such item, in id order; reads only
  told_since(meta, since, now) / mark(meta, now, to, kind, since)   the record `metadata.busy_tell` ({"at", "to", "kind", "since"}) that keeps the once
  span(since, now, hrs)                    the length the message and the History line name: the real time since `since` in whole hours (rounded down, so it never says more than there was), never under the threshold's own wording
```

Two cases, told apart by who moves the item (the server's own test of a front agent, as the hourly line uses it):

  - A BACKGROUND mover. The item's audit lines since its last real activity (`silence.clock`: a step done or added, a state change, the owner's answer, a message, an event on an anchor, a write by the mover; the audit's own lines are none of these) are read,
    oldest first. A line that verified ONLY that the mover's pane is in a turn (`hourly.pane_only`: the log entry carries `pane_only`) belongs to the stretch, but only when it follows the line before it (or the last real activity) within `EXTEND_GAP`, the
    fast cadence's own gap plus the tick's slack (`hourly.HOUR + hourly.SLACK`): a pane-only line after a longer gap (the slow cadence of a mover silent for over a day, or a stalled server) cannot vouch for the time between, so it STARTS a new stretch at
    its own time instead, and a stretch of 4 hours is only ever built from lines about an hour apart. A line that verified anything else (a subagent, a pull request event), nothing (idle) or could not tell (unknown) ends it, and the stretch counts
    from that line. The stretch is the time since its start, the last real activity, the last line that was not pane-only or the last restart, whichever is later; the item must have at least `MIN_LINES` (two) pane-only lines in it (one sample is not "busy for
    4 hours") and its newest line must be one. At `hours()` the project's -main agent is told ONCE that the mover has looked busy that long with no other sign of progress on the item, and asked to look. An item whose newest line is idle is no case of this rule: it is the idle
    hand-over's.
  - A FRONT mover (a session the owner talks to). Its items are never handed on and its busy pane verifies them, so a long run of hourly lines is all there is to see. With no real activity for `hours()` and an audit line written since, the front agent ITSELF is told once,
    whatever the lines said. The -main agent is not told of an item a front agent holds, and the owner never is.

The once: `metadata.busy_tell.at` is the time the agent was told; the item is told of again only when a NEW stretch starts after it (its start is later than `at`: any real activity moves the clock, a line that verified something else moves the start). It is written in the
save before anything is sent (at most once: a crash between the save and the send loses the message), so it survives a restart, and an audit line is no activity, so the pass's own lines never reset it. A line dated ahead of `now` is not read, a record dated ahead of it by more than an hour (`hourly.HOUR`, the audit's own tolerance) is no record (it would hide the stretch until the clock caught up), and neither is
a background mover's stretch whose newest line is older than `EXTEND_GAP` (the tell is built from lines about an hour apart up to the tell itself: a stretch whose newest line is hours old is not told on that line's word, the hourly pass is off or the item was off the agent since; a front agent's item keeps the wider `FRESH`). A recorded event newer than the stretch's start that no line has seen (the item's `last_activity`, any kind but the audit's own) holds the tell back: the message says no pull request event, and the next line ends the stretch when it verifies the event (an event is verified only within `hourly.HOUR` of the line: after a skipped tick the line is still pane-only, stamps the audit over the event record and lifts the hold with the stretch unbroken). The audit log keeps its last eight lines (`hourly_log.KEEP`); a stretch is judged by the lines it has. Once it has rolled past the last real activity the oldest line left is counted from the activity (`_whole`: the gap before it is unknown), so a told stretch never reads as a new one when the window moves on; the message and the History line measure such a stretch only from that oldest line (`shown`), never from the activity, so a stretch left untold for a day is not told as one of a day.

Pure: no server import, no file, no clock read. Stdlib plus the repo's modules.

## audit/hand_idle.py

hand_idle.py: an item on an agent that has sat an hour with nothing the audit could verify goes to a free builder, and the project's -main agent is told; the owner never is.
It decides and the server writes (`audit_ticks._hand_idle_tick`). On by default (`[audit] hand_idle`).

The rules: docs/stall-and-ladder/18-handing-an-idle-item-on.md (the hand-over), 19-telling-an-idle-mover.md (the mover's tell) and 20-the-balancer.md.
A front agent's item is left where it is only while a step of the owner's or of that agent's own is open on it (`_front_step_open`); one with no such step (an answered item, say) is
idle like any other and goes to the project's builder.

```text
  enabled()                                     `[audit] hand_idle`, on unless a TOML false
  due(items, gid, now, front, same, anchored, slept)   {"mover", "project", "line_at", "told_none", "started"} (and "sleeper" for a started item of a sleeping mover) when the item is to be handed on now, else None
  due_all(items, now, front, same, anchored, slept)                    [(gid, row)] of every such item, in id order; reads only
  busy_movers(items, now)                       the movers of the open items that are on an agent (a builder among them is not free)
  pick_free(candidates, busy, status, dead, same, frm)   the first candidate that is free, "" when none is
  mark_handed / mark_none                       the record `metadata.hand_idle` ({"handed_at", "from", "to", "none_at", "mover_told_at"}) that keeps the limits
  handed_recently / none_told_recently          the 24-hour limits
  mover_due / mover_first / mark_mover_told / idle_hours   the hourly tell of the mover of an item no builder was free to take (`MOVER_EVERY`), and which of its tells is the first of a stretch (`MOVER_STRETCH`)
  skips(items, now, front, queue, same)         [(gid, gate)] of the items with an idle line that the hand-over leaves alone and the `GATE_*` text of the gate that did it (the mover tell tick logs each once, until the gate changes)
  tell_enabled / tell_due / tell_all             the idle mover's tell (`[audit] mover_tell`, on by default), its own tick that runs whether or not `hand_idle` is on: the same clock, no builder asked for, no item moved (`audit_ticks._mover_tell_tick`)
```

THE BALANCER (`[audit] balance`, on by default; `audit_ticks._balance_tick`): an item nobody has started, or queued behind its mover's other item, goes to a less loaded builder of its own project.

```text
  balance_enabled() / balance_minutes()         `[audit] balance` (on unless a TOML false) and `[audit] balance_minutes` (default 10, floor 1), both read at use
  balance_queue(items, now, window, front)      the queue rule (model/queued.py) read over the balancer's own window, whatever `[model] queued_behind` says: {queued item: the item it waits behind}
  balance_due(items, gid, now, minutes, front, behind, same, anchored, builder)    the row of an item to move now, else None
  balance_all(...)                              [(gid, row)] in id order; reads only
  load_counts / load_of / shift                 open items per builder (`busy_movers`, names merged with `same`), updated as the pass moves items
  pick_least(...) / balance_ok(kind, to, frm)   the least-loaded builder, and whether moving to it is an improvement
  mark_balanced / mark_balance_none / mark_balance_capped    the record `metadata.balance` ({"at", "from", "to", "count"} and `none_at` / `capped_at`), apart from `metadata.hand_idle`
```

Pure: no server import, no file, no clock read. Stdlib plus the repo's modules.

## audit/front_step.py

front_step.py: a step held by a front agent that stays stuck moves to the item's mover, by the system, with nobody asking.

A stuck-elsewhere finding about a front agent's step (or a retired session's) goes to the project's page key, never to the front agent (audit_run.recipient), and is sent once; nothing in it
changes the board, so such a step could stay open for as long as the item does. The ten-minute filing pass (audit_run.front_step_pass) now keeps a clock for it and, past the threshold,
rewords the step so it opens with the item's mover. This module is the part that reads and decides; the item is written by the server (service/wait_gates.py `_front_step_mark`, `_front_step_move`),
which the pass reaches through two members of audit_run.Env, so a run without the server (the command line) changes nothing.

```text
  hours()                           [audit] front_step_move_hours (default 3; 0 = off)
  step_hash(text)                   what identifies a step for the clock: a short hash of the step as the checklist compares it (steps.key)
  front_opener(name, roles)         is the step's opener a front agent (role front or keeper) or a retired session, by the role map
  is_peer(name, item, roles, front_only)   a live front agent of the item's own project in a front-only project: its step is no front agent's step here (the write check passes it behind an open step, the step hand-over moves the item to it, the monthly count leaves it out); the reword below does not read it
  candidates(findings, items, by_shown, roles)   the stuck-elsewhere findings the rule covers, each with its step, its hash and who it moves to
  reopen(text, name)                the step with its first line opening with `name` (the rest of the text as it was); "" when its first line has no opener
  clock(meta, h, mover), moved_before(meta, h)   the item's clock record for the step with hash h under that mover (the epoch it was first seen stuck), and whether that step moved already
  still_holds(gid, item, load, mover, now)   the server's recheck under its lock: the same opener, the same mover and the finding still holding
  fix_text(mover, due_at)           the finding's fix line for such a step: what will happen and when
  landed_at(meta, step, mover)      when the step was moved to `mover`, while it is still the item's first open step and still the mover's; None otherwise
  held(text, mover, is_front, same)  the front agent a step opens with when the write check refuses it: the item's mover is another session (service/gates.py gate_front_step; the same test counts the open ones in month_count)
  month_count(items, roles, now)    the monthly number: front-held steps closed in the last 30 days, how many by someone else, and how many open ones the write check would refuse now
```

The clock is `metadata.stuck_since = {"step": <hash>, "mover": <the item's mover>, "at": <epoch>}`: the first pass that sees the finding for a step stores it, a pass that no longer sees the finding for it (the
step is done, dropped, reworded, the opener changed) drops it, a new mover gets a clock of its own (the old one reads as none), and a write to the item by anyone does not touch it. `metadata.stuck_moved` lists the hashes of the steps already moved (the last five), so a step
the owner or a session worded back to the front agent is not moved a second time. Both are the server's bookkeeping: they are no write by a session and move no clock of the item.
`metadata.stuck_landed = {"step": <hash of the reworded step>, "mover": <the mover>, "at": <epoch of the move>}` is what the move leaves: the step is now the mover's and is chased again if the mover does not act (see
landed_at, which the quiet-time clock reads, `silence.clock`: the mover is given its time from the move).
Stdlib plus the repo's modules.

## audit/front_handon.py

front_handon.py: an idle front agent with an open step of its own on an item it moves hands the item to a free background agent of its project; the front agent stays the item's contact and stays named in its needs.

Part of the rule that no item an agent moves goes more than an hour without an update (audit/hourly.py is the line side, audit/hand_idle.py the hand-over of an idle builder's item, audit/front_pickup.py the turn started for the
front agent when no background agent can take its step). A front agent's step is work nothing wakes it for, so while a free background agent of the project can take the item, the item goes to it: the background agent
does the step, and the front agent, which the owner talks to, keeps the item as its contact. This module decides; the server writes (`audit_ticks._front_handon_tick`, run from the ten-minute audit tick right after the idle hand-over
and before the pick-up). It is the idle hand-over's own move: `[audit] hand_idle` must be on, and it rides `[audit] hourly_line` like the pick-up (no key of its own).

```text
  due(items, gid, now, front, idle, present, same, skip)       {"mover", "project", "steps", "more"} when the item is to be handed on now, else None
  due_all(...)                                                 [(gid, row)] of every such item, in id order; reads only; an item that cannot be read is left out and its reason goes to `errors`
  why(label)                                                   the reason the History line and the new mover's notice carry
```

The item is picked by the pick-up's own test (`front_pickup.eligible`: an item the board shows on an agent, no hold, wait or decision; the mover a front agent of the item's own project, never its keeper; the first open step the
agent's own; the agent-state snapshot fresh and saying the agent is idle; the owner not in that conversation; the item quiet for 45 minutes), and was not handed on by the idle pass in the last 24 hours (`hand_idle.handed_recently`,
the hand-over's own guard, which the hand-on writes too: an item goes on once a day at most by either, so an item handed back to a front agent is not handed on again at once, and the pick-up has it). The new mover is
the first FREE background agent of the project, as `hand_idle.pick_free` reads it (the builder before the rest; not the mover of any open item on an agent; the snapshot says it is idle: busy, unknown, stale and missing are not free).
The move is the idle hand-over's own write (`handoff_exec` -> `handoff_write_move`) with the old mover left named in `needs` behind the new one, so the front agent still hears of the item; the item's contact is not touched.
With no background agent free, or none in the project, nothing is handed on and the pick-up (a turn for the front agent) has the item.

The step of the front agent keeps opening with its name until the front-step rule (audit/front_step.py) rewords it to the new mover. No step is read for what it asks (the model has no way to tell a step that brings work to the owner
from any other), so none is worded as a decision ask here.

A background mover is outside this rule (the test needs a front agent), so a handed item is never handed back by it, and the 24-hour guard keeps an item that comes back to a front agent from going on at once.

Pure: no server import, no file, no clock read. Stdlib plus the repo's modules.

## audit/stale_waits.py

stale_waits.py: the check for defunct WAITING or PARKED items, one board per run (stackshot/audit/stale_waits_boards.py runs it for every board).

THE QUESTION. A wait stands for some work or some event ("delete the snapshot on the 30th"). When that work is done by other means, or the reason is gone, the item stays open
and nothing says so. The retired `obsolete-wait` audit suspected only a wait that cites a closed item or a project-page line newer than the wait, so a calendar wait whose stated work
was long done was never a suspect (0 of 20 findings in 14 days). This check asks the wider question of every waiting item: "is the work this wait stands for already done, judged
from the evidence?".

STAGE 1, NO TOKEN (`signals`). Cheap signals ORDER the work and never limit it: a wait that cites a closed or superseded item, a project-page line newer than the wait, a wait whose end
date is past or far off while every other step of the item is done. Every waiting item is judged, the most suspect first, within the per-run cap of calls.

STAGE 2, ONE MODEL CALL PER CHANGED ITEM (`run`; the call and the reading of its answer are audit/stale_waits_judge.py). The evidence pack (`build_pack`) is the item's description, steps, wait fields and timeline, the Current state and the last timeline lines of its
project page, and the state of every item it cites. The cache (`<state>/stale-waits-cache.json`, key = a digest of the pack) makes a call only when the pack changed or the last call is older than
CACHE_DAYS days (or a DEFUNCT verdict of a closing board is due for its second look). The verdict is DEFUNCT, REWORD, LIVE or UNCLEAR with ONE quoted evidence line; a quote that is not in the pack
(whitespace aside) downgrades the verdict to UNCLEAR. A failed call is logged and the run goes on.

ACTING. `[stale_waits] mode`: "report" (the default; any other word but "close" or "off" reads as report) logs every verdict to `<state>/stale-waits.jsonl` and sends the digest; "close" also completes an
item whose verdict is DEFUNCT on two runs at least 12 hours apart (the server's `stale-wait-close` write: service/stale_wait_close.py), with the reason and quote as outcome text and a timeline line.
`[stale_waits] keeper`: a board whose record is kept by one named session: the check never closes there, it messages that session. REWORD, UNCLEAR and (where nothing closes) DEFUNCT go into ONE digest
message per board, new findings only, nothing when nothing is new. It goes to the keeper, else to a builder this board names that is a live agent of this board (`recipient`). A finding counts as told only
when a delivered digest has named it; until then every run sends it again (from the cache, with no model call).

```text
  python -m stackshot.audit.stale_waits [--dry-run]     one board (the one STACKSHOT_CONFIG names) -> exit 0; 1 when the run crashed or a digest was not delivered (a failed model call alone never
                                                        fails the run)
```

## audit/subagent_reader.py

subagent_reader.py: which subagents of a session are running (`running`), read from the transcripts on the box that runs the panes. Which ITEM one is at work on is audit/subagent_tie.py.

THE PRODUCER RULE. `running(session, roots, now)` lists a session's subagents that are running as the transcript Claude Code keeps on the box that runs the panes shows them:

```text
  <root>/<working-directory folder>/<session uuid>/subagents/agent-<id>.meta.json    {"description": "...", "finished": true once it ended, ...}
  <root>/<working-directory folder>/<session uuid>/subagents/agent-<id>.jsonl        its transcript, the first line the brief the mover gave it
```

No `finished` flag and the transcript written within `RUNNING_S`, or a `finished` flag that only says the subagent is PARKED (see `running`). A subagent whose transcript was last written before the session's live
Claude Code process started (`process_started`, the CLI's registry) ended with the process before it and is left out, unless it was resumed since. A subagent whose pane was recycled or killed and not started again leaves neither a flag nor a
later write, so it stops counting after that window (the same 90 minutes the step status is trusted for: silence.SUBAGENT_S).

The sender of the agent-state snapshot imports these names through audit/subagent_tie.py, which is their public interface. Stdlib plus the repo's modules; `running` and its helpers read files.

## audit/subagent_tie.py

subagent_tie.py: which running subagent of a mover is at work on WHICH item (the tie, used by the hourly audit and the busy-hold guard), and the public interface of the producer-side rule for which subagents are running (`running`, in audit/subagent_reader.py).

A step status in progress (silence.subagent_running) is something the mover wrote: a claim, and one mover can carry it on several items while one subagent runs. The pane being busy is
the same sort of claim about the mover, not about an item. The audit therefore asks the subagent itself: the subagents a mover has running come from the fleet's session manager (audit/agent_state.py: its last
snapshot, `POST /client/agent-state`), each with its description and the first part of the brief its mover gave it. The audit tick never calls `running`; it ties what the snapshot lists.

THE TIE. `tied(subagents, shown, keys)` says whether one of them is on an item: its description or its brief names the item (its shown id, `board` and `#` and its number, whole: item 12 is not item 123) or a pull request
anchored to the item (`keys`, "owner/repo#n", by its URL or by `PR n` / `#n`, as merge_tie names a pull request for an item that speaks of its repository). A subagent that names neither is on no item the
audit can tell. What that means for an item (audit/hourly.py): a subagent tied to another item leaves this one idle (part F, audit/hand_idle.py, hands it on); a running subagent tied to NONE of the mover's
items (a brief that names no item and no pull request yet, "Build part D") leaves the mover's items UNKNOWN, not idle, since any of them may be what it builds. So does anything that cannot be read: a mover whose state
the snapshot cannot give (`Unreadable`), a subagent entry the sender could not read (listed with no words).

THE PRODUCER RULE is audit/subagent_reader.py. The session manager (the sender of the agent-state snapshot) calls it on the
box that holds the panes, and the server does not use it for its own audit pass: the sender imports
THIS module and calls `running(session_id, roots, now)` and reads `RUNNING_S`. THESE NAMES ARE A PUBLIC INTERFACE of this module
(`running`, `RUNNING_S`, and the helpers `running` uses: `pending_tasks`, `read_parent`, `resumes`, `interrupted`, `Unreadable`): a change to one is a change to the sender, made with it (tests/subagent_tie_scenario.py pins them).

Stdlib plus the repo's modules; the tie reads no file.

## audit/audit_overview.py

audit_overview.py — what the board's Audits page (GET /audits) and the side panel's Audit card say about the audits.

The audits run at three paces (every minute, every ten minutes, and the scheduled runs at each time of `[audit] at` plus the board's Audit now). This module lists them in groups and counts what
each group found in the last 24 hours, from the data the audits already write; it runs no audit and changes none.

```text
    GROUPS                  the catalog: each group's name, a short description, whether its audits keep a findings log, and its audits as (name, pace, mode key)
    catalog()               the catalog with each audit's mode read from the configuration ("on", or "shadow", "off", ...)
    group_of(source, kind)  the group a findings-log row belongs to, None for a kind that no group lists
    day_rows(now)           the findings log's rows of the last 24 hours, read once
    card(now, rows)         the side panel card's rows: [{"name", "audits", "found"}] and a note on the dashes (found is None for a group that keeps no log: the card draws a dash, never a zero)
    overview(now, runner, rows)   everything the page draws: paces, groups, the latest findings, the recent runs
  card, counts and overview take the day_rows a request has read already (`rows`), so one request reads the log once and its numbers agree.
```

Where the numbers come from:
  * the findings log, `<paths.state>/audit/findings-log.jsonl` (audit_run.log_findings): one row per appearance of a finding, with its time, the pass that made it (`source`), its kind and its item.
    It is kept for 14 days, whatever `[audit] pattern_review` says (a file append, no model call): the review reads it, but its mode does not decide whether it is written.
  * the run records, `<paths.state>/audit/run-*.json` (audit.runs): when a run started and took, how many items it read, its findings and its model calls.
  * the runner's record (service/runner.py status, passed in): when each tick last ran. Absent when the page is drawn without a server (a test), and the page then leaves "last" out.

A group whose audits keep no findings log (Fleet and services, Text and rules: they report to a machine or to CI, not to an item) has found None everywhere, whatever the log holds.
Standard library plus the repo's config and audit modules.

## audit/stale_wake.py

stale_wake.py: wake the mover of an open item once when the item has had no visible activity for an hour. Part 1 of the stale-item rule. Pure reads and one record builder: no server import, no file, no clock read.

Until now an item with no visible activity past `last_activity.BAND_BAD_S` (60 minutes, strictly more) only read "idle over 1 h" on the board. Nobody was woken, so items sat stale for hours. This pass wakes the
item's mover once, naming the item and quoting the last line of its activity record (`metadata.last_activity.what`), and records on the item that it did.

```text
  stale_wake_rows(items, now, queue, front)   [(gid, row)] of the items to wake now, in id order; reads only. row: {"mover", "project", "last_at", "what"}
  message(lead, what)                         the words sent to the mover
  mark(meta, now, last_at)                    the record `metadata.stale_wake = {"at": when it woke, "for": the last_activity time it woke for}`
  timeline_line(who, now_text)                the History line, "woke <mover> at <time>", written whether or not the mover was online (a message to an offline session waits in its queue)
```

An item is picked when all of these hold:

  - it is open and on an agent as the board shows it (`silence.reading`): a session is its mover (not a member, not the owner, not an outside party), its state is not the owner's move, and the board does not
    show it waiting. A park, a dated wake (`until`), an item it waits after, a stored wait and an item queued behind its mover's other item are left alone, as the hourly audit line leaves them. A completed
    item is never read. A front agent's item and an untaken hand-off are left alone (the front gate and the hand-off audit have them);
  - it has a last-activity record and the record is older than an hour (`BAND_BAD_S`, strictly: exactly an hour is still amber, as the row reads it);
  - it was not woken for this record: `stale_wake.for` is older than the record's time. Any later visible activity moves the record on, so the same item woken for its first stale spell wakes again in a
    second one, and one spell wakes once however many ticks it lasts. The wake itself is no activity (a History line and the record are the server's own writes: model/last_activity.py).

Part 2 (moving the item to the least-loaded engineer 30 minutes after the wake) reads `woke_at` here and nothing else of this file; it is not built.

## audit/agent_state.py

agent_state.py: is a registered agent busy or idle, as the fleet's session manager last told the server (service/agent_state.py, `POST /client/agent-state`).

The hourly audit (audit/hourly.py), the idle hand-over and the busy-hold guard (audit/busy_hold.py) need the mover's state and the subagents it has running. The server reads neither a pane registry nor a
transcript of its own: each machine that runs panes pushes a snapshot of its agents about every five minutes, and this module reads the last one of the machine the agent runs on.

```text
  state_of(name, now, snap, aliases)   -> AgentState(state, why, pane, since, subagents): `busy` or `idle` only when a FRESH snapshot names the agent, says it was read and says so itself; else `unknown` and why
  pane_of(st)                          the pane word the hourly line reads: "busy" for a pane in a turn, the pane's own word otherwise, "" when the state is unknown
  subagents_of(st)                     the subagent entries of a busy agent as the audit ties them: {"id", "description", "brief", "text", "at", "quiet"?, "unreadable"?}
  feed_why(now, snap)                  "" when the snapshot reads and is fresh, else the feed-level reason (absent or torn, no time, older than `MAX_AGE_S`, dated ahead): the whole push is quiet, whatever the agent
  feed_fault(why)                      True for exactly those four reasons (the audit tells the builder of the project named in `[audit] stale_feed_project` ONCE per outage, service/audit_ticks.py `_stale_feed_tick`, and writes no fault per item or mover while it lasts)
  snapshot()                           the stored snapshot, else the shared one (`[agent_state] shared_path`, for a board whose box gets the push on another board), None when there is none that reads
```

FAIL CLOSED. A snapshot that is absent, torn, of another schema, older than `MAX_AGE_S` (15 minutes: three missed pushes) or dated ahead of the clock by more than `SKEW_S`, an agent the snapshot does not name, an entry whose
`read` is false and a `state` that is not busy or idle are all UNKNOWN, never idle: the audit then writes its unknown line, flags nothing and hands nothing on. The sender decides the state (busy: the pane is in a turn or a
subagent runs, quiet or unreadable ones included when it counts them; idle: neither), so this module trusts `state` and uses the subagents only for the words a line says and for tying a subagent to an item
(audit/subagent_tie.py). An idle agent has no subagents here: whatever the entry lists is not running as the sender counts it.

Pure but for reading the one file: no ssh, no pane registry, no transcript (the caller may pass the sessions index's other name of the agent as an alias). Stdlib plus the repo's modules.

## audit/folded_open.py

folded_open.py: an open item that says it was folded into another item, or that has an open step naming an item that has since been completed. Pure reads, no config key: the rule is the same on every board.

Two kinds, one finding each per item and named item:

```text
  folded_open         the item is open, and a line of its own words says it was folded, merged or superseded into another item that exists: an open line of `next`, a step status line, or one
                      of the newest three timeline lines its own mover wrote. The same line must carry the other item's id. A negation before the phrase ("not folded into", "no longer",
                      "if", "instead of") reads nothing; a closed item is never read; a phrase in the description is not read.
  step_done_elsewhere an open step names another item that was completed with outcome done after the step was last touched, and the step is no wait ("waits on", "after", "until": the wait reading
                      of the board, `model_guards.wait_lines`, and a short word list of its own).
```

The time the step was written is not stored (an open step carries no time of its own, a done or dropped mark does). The proxy is the item's own last activity (`metadata.last_activity`, else the last
write): a completion later than that came after the step was last touched. A step written long ago on an item that has seen later writes is therefore read as written then; the rule errs toward
saying nothing.

`folded_findings(items, now, queue)` reads the open items and returns the findings, in id order; it writes nothing. The ten-minute tick (service/audit_ticks._folded_tick) tells the mover; the
daily run lists the still-open ones.

## audit/hourly.py

hourly.py: the hourly audit line: an item on an agent that has had no write for 45 minutes gets one short line saying what the audit verified, so the line lands inside the hour.
Handing an idle item on is audit/hand_idle.py. On by default (`[audit] hourly_line`).

When a line is owed, what counts as verified, and the idle and unknown lines: docs/stall-and-ladder/17-the-hourly-audit-line.md.
Also: an item that waits for a release, or is queued behind its mover's other item (`[model] queued_behind`, model/queued.py), is left alone, and a verdict whose outcome is FAIL is no
verified work: the line is idle and names it, `verdict FAIL on PR n, not verified`; a newer event of any kind takes its place.

```text
  enabled()                                    `[audit] hourly_line`, on unless a TOML false
  due(items, gid, now, env, pane, same, subagents, anchored, queue, wait_hint, merging)   the line an item is owed now, None when none: {"text", "verified", "kind"}
  pass_(items, now, env, pane, same, subagents, anchored)      [(gid, line)] of every open item that is owed one; reads only
  last_line(meta)                              the newest audit line on an item (its log entry), None when it has none
  unread_run(meta)                             how many of its newest lines in a row said "the mover's subagents could not be read" (the audit's fault), and whether the run was told
  stamp_signal(line, now)                      the `audit` signal a line that verified something stamps as the item's last_activity, None for one that did not
```

Pure: no server import, no file, no clock read but the zone for the hour and minute in the line. Stdlib plus the repo's modules.

## audit/pr_ended.py

pr_ended.py: the audit's pr-ended check: an open item whose pull request ended (merged, or closed without a merge) ten or more minutes ago.

The item's mover or a member (or, on an item a member moves, the project's -main agent, who gets its findings) who has written it since the pull request ended has answered (`mover_wrote_at`, writes.record_mover_write): that end is no finding, and a later end of another named pull
request is one. A script's write, the server's own, another session's and a write with no sender answer nothing.

The board must not trail the code. A pull request an item names (an anchor of the item that is a GitHub pull request) ends, and the item still reads open: its mover missed the news. The server writes the
merge to the item itself; this check is the net under that write, for a merge the write did not reach and for a pull request closed without one.

No new read of GitHub: the end time comes from two records the server already keeps. `pr_state.known` is the process-wide record of the pull requests the done checks, step proofs and event waits read
(`merged_at`, and `closed_at` for one closed unmerged); `merge_log` is the hub's line for each merge it saw (`ts`, when it saw it). A pull request in neither is no finding: unread is not ended.

Pure apart from the merge log's file read (once per pass, lazily) and the in-memory record; the caller passes `now`.

```text
    tests/run-suite filing        → exit 0 / 1
```

## audit/outside_park.py

outside_park.py: an idle item whose every open step waits on someone outside is parked as that wait (server_fixes.OUTSIDE_PARK), not alarmed every hour.

The hourly audit marks an item `idle, nothing verified` (kind `audit_idle`) and the idle passes (`_hourly_tick`, `_hand_idle_tick`, `_mover_tell_tick`) go on asking its session mover to move it. When the only
open steps are an outsider's (a vendor, a person, an upstream maintainer: a name that is no session and no member) there is nothing for any session to do, and nothing in the record says the item waits. This module
decides; the server writes (service/wait_fixes `_outside_park`, run by audit_run.outside_park_pass in the ten-minute filing pass).

```text
  plan(items, gid, now, names, anchored, is_session)   {"who", "token", "step", "mover"} when the item is to be parked now, else None; reads only
```

An item is parked when ALL of these hold: it is open and on an agent as the board shows it (`silence.reading`), its mover is a session the registry knows (`names`: `audit_checks.session_names`; None, a registry that
cannot be read, parks nothing); it holds nothing, has no wake or until, no wait_kind and no after link; no decision is asked; the newest audit line on it is `audit_idle` and nothing has moved the item since that line;
no subagent runs on it and no anchor is scoped to it (`anchored`: a build or a pull request may be in flight); it has at least one open step, and EVERY open step (a bare sub-step is part of the line above) opens with a
NAMED actor that is no member, no session and no label (`status:`; a session is a name of `names` or one `is_session` knows: a role page's agent, the roster, an id or a short id), so a step that names nobody, the owner or any session is no outsider's; and the mover has not sent this step text back (`server_fixes.declined`).
A wait a session words in its own step ("after upstream replies") is not this module's: it stays with the wait-end rule, which asks.

## audit/all_boards.py

all_boards.py: the scheduled audit over every board of the registry, from the one registry-level unit (stackshot-audit.timer, hourly with `[audit] at = "hourly"`).

There is one unit for the machine, not one per board. Each run reads `boards.listing()` (the main board, then every folder of `[board_create] boards_dir` that holds a readable stackshot.toml), so a board
made by `stackshot board-create` is audited from its next hour with no step and no unit of its own. For each board the run starts `audit.py cue scheduled --registry` as a process of its own, with
STACKSHOT_CONFIG set to that board's toml (the main board keeps the environment's), one board after the other: the same checks and the same outputs (the run record under the board's own state, the
findings sent from its own server) as when the board had a unit, and one board's failure never stops the next. `--registry` makes a board with no [audit] table an audited board; a board that says
`[audit] enabled = false` is left out, and a run already in progress on a board is skipped (exit 0), as the cue's own guard says.

```text
  run(runner=None, boards=None, dry=False)   -> [(board name, exit code | None, text)]
  after_scans(runner=None, boards=None, dry=False) -> [(board name, scan, exit code | None, text)]: the three scans the unit runs after the audit (SCANS), for each board, one process each, with that board's own config; then MAIN_SCANS, once, with the main board's
  main(argv)                                 `audit.py boards [--after-scans] [--dry-run]` -> 0 once every board it was asked to run has run (a board whose run failed or timed out is named on stderr and counted in the last line, and does not
                                             fail the run, so the unit's scans after it still happen); 1 only when the runner cannot run (the board list cannot be read, or it holds no board); 2 for a usage error
```

## audit/config_drift.py

config_drift.py: the report-only drift check of the layered config (core/config.py `include`), a part of the audit run.

Boards may include one base file of the settings every board shares. This check reads each board's own file and the base it includes (the loader's own include rule, config._include_path) and says:
  1. a key a board's own file sets to the same value as the base (the board file need not say it);
  2. a key set in two or more of the files (the base and the board files) to different values, that matches no pattern of the base's `[config_layering] per_board` list
     (glob patterns over "table.key", e.g. `paths.*`, `board.kind`; a key of no table is just its name).
It is a report: nothing is refused, changed or gated, and a reload never looks at it. A board whose file cannot be read is named, never fatal. A value is NEVER printed (it may be a secret):
a line holds a key name and, for 2, the names of the files that hold it. With no board including a base the answer is empty: no line, no cost beyond reading the board files.

```text
    from stackshot.audit import config_drift
    config_drift.read()   → {"checked": bool, "note": str, "lines": [str, ...]}
```
