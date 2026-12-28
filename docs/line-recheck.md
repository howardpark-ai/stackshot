# Line recheck

A line that names finished work stays as written and is later read as current. When the thing it names changes, the server asks a model whether the line is now wrong and sends only the wrong ones to their keeper.
It is off unless `[recheck] enabled = true` ([stackshot.example.toml](../stackshot.example.toml)). It never edits a line.

## Triggers

| Trigger | Lines looked at |
| --- | --- |
| An item closes | lines that name the item's id or link to its page |
| An open item gets a new subject | the same |
| A pull request merges (the hub's merge log) | lines that name it by URL, `owner/repo#n`, `repo#n` or `repo PR n`; a bare `PR n` or `#n` only where the item or its page has an anchor in the repository |
| A session is renamed | lines that use the old name |

A write appends one line to `<state>/recheck-queue.jsonl`; no model is called on a request. One thread of the server works the queue `settle_minutes` (default 30) after the event and reads the lines as they are then.
A close that was reopened, or a subject put back, is dropped.

## Lines and reach

The lines are those of each page's `## Current state` section, and of each open item's description and the `next` lines a session wrote (never a person's step). Only this board's own store and pages are read,
and no second brain marked `shared`. Another board's ids are not followed.

## The keeper

An item's line goes to the session its notices go to, a page's line to the project's keeper; a front agent's goes to the keeper behind it. A person is never written to. A message holds a keeper's lines for one
trigger: what changed, then for each where it is, the line and why the model judged it wrong, the copied text in quotes and labeled as not an instruction. Lines that do not fit one message go in more.
A message that is not sent is tried on 3 passes, 10 minutes apart, then logged `error:send`. An answer that cannot be read sends nothing; its line waits.

## Spend

`daily_cap_usd` is the most spent in one day (KST), kept in `<state>/recheck-spend.log` apart from the translator's. No cap means no call. A call is made only while the cap has room for
the most it can cost, and one that fails or times out is charged that much. At most 8 lines are judged for one trigger on its day. A model that cannot be called
is tried on 3 passes, 10 minutes apart, then the trigger's lines still unjudged are logged `error:model`.

A trigger's lines go in one call, and as many of them as the cap has room for. `recheck_lines.request` builds the call's prompt, so it can be replayed on its own, and
`recheck_lines.answers` reads the reply: a line it does not name once, with a known verdict, is unreadable, and so is every line of a reply that is not one whole JSON array. A line on its own is asked with the one-line prompt, and so is a line after a failed call or an unreadable answer.

## Lines that wait

A line past the eighth of a trigger, a line the cap has no room for and a line whose answer cannot be read waits in `later` of `<state>/recheck.json`, which a restart keeps. From the next day (KST) on, the waiting
lines are judged, oldest first and before the day's new triggers, those of one change together. A line queued again while it waits is judged once, with each change. Before the call it is read again: a line that is gone or
reworded, or whose changes have all been undone, is `dropped`. One that has waited `queue_days` (default 7: longer than a busy stretch at the cap, and after a week the change is stale news) is `expired`.

A failed call leaves its lines waiting. Since each failure is charged, the third one in a row stops the waiting lines until the next day, and a line that has failed three times goes behind the others. The off
switch and the daily cap hold for waiting lines too. `recheck-queue.jsonl` is another thing: the events not yet taken in.

## The log

Every line judged, queued, expired or dropped is one row of `<state>/recheck.jsonl`: `t`, `trigger`, `change`, `location`, `line`, `hash`, `verdict` (`wrong`, `right`, `unsure`, `unreadable`), `reason`, `keeper`, `action`, `model`,
`usd`. `action` is `sent <message id>`, `kept`, `queued` (`reason`: `cap`, `spend`, `answer` or `already queued`), `expired`, `dropped`, `skipped:no_keeper`, `error:send` or `error:model`. `usd` of a call of several lines is shared among their rows. A line found wrong later that the log shows `kept` is a miss.

## Turning it on

Add to the board's config:

```toml
[recheck]
enabled = true
daily_cap_usd = 0.10
# aws_profile = "..."
# region = "..."
```

It takes effect when the board server and the board's runner unit, where it has one (`stackshot-minute-<board>.service`), next start, so the section can go in ahead of a restart already due. Restart both: each
closes items with the config it loaded. What happened before the server's restart is not looked at.
