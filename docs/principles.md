# Principles

What this page covers: the goals stackshot is built to, each with its why and the test that checks it. Back to the [README](README.md).

Each principle has a code `SS-NN`, the principle, its why and a `Test:` line. A change that conflicts with a principle is not patched: it is reopened with the owner as a question about the goal or the why. A principle no test checks says `no test yet`. A test name is a file stem: `foo_scenario` means `tests/foo_scenario.py` exists (`tests/principles_scenario.py` checks this page).

## SS-01 The front agent is only the owner's contact

The front agent (the one the owner talks to) is never a receiver of work, by any route, fallback included.
Why: work sent to it stalls where the owner is not looking.
Test: front_reroute_scenario

## SS-02 A wrong state is stopped at its entry

A wrong state is made impossible where it would be entered. Cleaning it up afterwards is not enough.
Why: a state that can be entered will be.
Test: no test yet

## SS-03 The owner sets the goal and the why

The owner sets the goal and the why. The builder owns the how and does not ask the owner for it.
Why: the owner decides purpose, not mechanics.
Test: no test yet

## SS-04 A feature is built to industry process

Tests replay real cases and fail before the fix.
Why: a test that never failed proves nothing.
Test: no test yet

## SS-05 A feature works in real use every time

The panel shows an open request, and a request is done when its answer reaches the chat.
Why: a fix that works in a test and not in the owner's chat is not a fix.
Test: no test yet

## SS-06 A stale item wakes its mover and moves on

A stale item wakes its mover and moves on by itself.
Why: nobody should have to notice a stuck item.
Test: stale_wake_scenario, stale_waits_scenario

## SS-07 Catching staleness costs no model tokens

Catching staleness is code that spends no model tokens and runs on a fixed interval.
Why: it must be cheap, steady and not depend on a session remembering.
Test: stale_wake_scenario

## SS-08 One source of truth for a text

A text is stored once and served as it is. A client never keeps its own copy.
Why: copies drift.
Test: client_ko_scenario, korean_reads_scenario, translate_scenario

## SS-09 An agent belongs to one board

An agent of a shared board belongs to exactly one board. Only the personal board's user agent acts across boards.
Why: crossing boards puts work and records in the wrong place.
Test: no test yet

## SS-10 Look it up before saying "I don't know"

An agent looks a thing up (an item, a pull request, a page) before it says it does not know.
Why: "I don't know" about something one lookup away wastes the owner's time.
Test: no test yet

## SS-11 No silent stop or hold

Work the owner must be told about is never stopped or held silently.
Why: a silent hold looks like nothing is wrong.
Test: no test yet

## SS-12 A project is defined on its own

A project is defined by its own record and only points to a knowledge-base page.
Why: the project record must not depend on page text.
Test: no test yet

## SS-13 The front agent is one continuous person

The front agent reads to the owner as one continuous person, never as someone who lost memory or changed shift without a handoff.
Why: continuity is what makes it trustworthy.
Test: no test yet

## SS-14 A repeated failure gets a harness

When a failure repeats, find how it happened and add a harness so it cannot happen again.
Why: a fix to one instance leaves the cause.
Test: no test yet

## SS-15 What must hold is enforced in code

A promise made in words does not count. What must hold is enforced in code, and replies do not pile up while the owner is away.
Why: words get skipped, code runs every time.
Test: no test yet

## SS-16 One UI on the app and the mobile web

The Android app and the mobile web show the same UI. At minimum every app build pulls the latest web UI.
Why: two UIs drift apart and the owner meets the difference as a bug.
Test: no test yet

## SS-17 The flat-rate lane is used fully

The flat-rate subscription lane is used as fully as possible. Token use is judged by efficiency (use against work done), never by raw amount.
Why: a total cut can be less work, not less cost per piece of work.
Test: no test yet

## SS-18 Merging keeps pace with the owner

Merging keeps pace with how fast the owner gives requirements.
Why: a queue that lags turns every request into a wait.
Test: no test yet

## SS-19 Opening an item keeps the list

Opening an item never changes the list view or selects a board chip.
Why: the owner loses their place.
Test: no test yet
