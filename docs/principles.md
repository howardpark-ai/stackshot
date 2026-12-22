# Principles

What this page covers: the goals stackshot is built to, each with its why where one is recorded and the test that checks it. Back to the [README](README.md).

Each principle has a code `SS-NN`, the principle, a why where one is recorded and a `Test:` line. A change that conflicts with a principle is not patched: it is reopened with the owner as a question about the goal or the why. A principle no test checks says `no test yet`. The page states goals: where today's code differs from a principle, its `Note:` line says so. A test name is a file stem: `foo_scenario` means `tests/foo_scenario.py` exists (`tests/principles_scenario.py` checks this page).

## SS-01 The front agent is only the owner's contact

The front agent (the one the owner talks to) is never a receiver of work, by any route, fallback included.
Why: work that lands on the agent the owner talks to is lost to the owner.
Test: front_agents_scenario, front_reroute_scenario
Note: a front-only project (no builder) is a known exception today, so this is the goal and not yet true everywhere; see projects.md, client-contract.md and audit.md. The two tests check parts of the principle: a step given to a front agent is refused, and a listed front agent's message to a front agent goes to the background agent instead.

## SS-02 A wrong state is stopped at its entry

A wrong state is made impossible where it would be entered. Cleaning it up afterwards is not enough.
Why: a cleanup does not stop the next wrong entry.
Test: no test yet

## SS-03 The owner sets the goal and the why

The owner sets the goal and the why. The builder owns the how and does not ask the owner for it.
Why: asking the owner for the how pushes the builder's work onto the owner.
Test: no test yet

## SS-04 A feature is built to industry process

Tests replay real cases and fail before the fix.
Why: weak tests and a naive design let a feature break in the owner's real use.
Test: no test yet

## SS-05 A feature works in real use every time

The panel shows an open request, and a request is done when its answer reaches the chat.
Why: the owner has never had a panel to trust.
Test: no test yet

## SS-06 A stale item wakes its mover and moves on

A stale item wakes its mover and moves on by itself.
Why: staleness reached the owner three times in one night.
Test: stale_wake_scenario, stale_waits_scenario

## SS-07 Catching staleness costs no model tokens

Catching staleness is code that spends no model tokens and runs on a fixed interval.
Why: a check that costs model tokens on every run is not affordable.
Test: stale_wake_scenario
Note: the test covers the stale wake check only, which spends no model tokens. The stale-waits judge still makes a model call today, so the goal is not yet true of it.

## SS-08 One source of truth for a text

A text is stored once and served as it is. A client never keeps its own copy.
Why: a copy drifts from the original.
Test: client_ko_scenario, korean_reads_scenario, translate_scenario

## SS-09 An agent belongs to one board

An agent of a shared board belongs to exactly one board and writes only on it; a note for another board goes as a `message` to that board's agents. Only the personal board's user agent acts across boards.
Why: it is the board-boundary rule the owner set.
Test: no test yet

## SS-10 Look it up before saying "I don't know"

An agent looks a thing up (an item, a pull request, a page) before it says it does not know.
Why: a "don't know" given without a lookup wastes the owner's time.
Test: no test yet

## SS-11 No silent stop or hold

Work the owner must be told about is never stopped or held silently.
Why: a hold the owner did not see looks like a failure.
Test: no test yet

## SS-12 A project is defined on its own

A project is defined by its own record and only points to a knowledge-base page.
Why: a new user may have no knowledge base at all.
Test: no test yet

## SS-13 The front agent is one continuous person

The front agent reads to the owner as one continuous person, never as someone who lost memory or changed shift without a handoff.
Test: no test yet

## SS-14 A repeated failure gets a harness

When a failure repeats, find how it happened and add a harness so it cannot happen again.
Test: no test yet

## SS-15 What must hold is enforced in code

A promise made in words does not count. What must hold is enforced in code, and replies do not pile up while the owner is away.
Test: no test yet

## SS-16 One UI on the app and the mobile web

The Android app and the mobile web show the same UI. At minimum every app build pulls the latest web UI.
Test: no test yet

## SS-17 The flat-rate lane is used fully

The flat-rate subscription lane is used as fully as possible. Token use is judged by efficiency (use against work done), never by raw amount.
Test: no test yet

## SS-18 Merging keeps pace with the owner

Merging keeps pace with how fast the owner gives requirements.
Test: no test yet

## SS-19 Opening an item keeps the list

Opening an item never changes the list view or selects a board chip.
Test: no test yet
