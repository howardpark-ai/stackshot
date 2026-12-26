# The main-user check

What this page covers: the browser check that acts as the board's owner on a seeded two-board Korean board and presses every your-move action of the home, what it asserts, the job that runs it, and how to run or extend it. Back to the [README](../README.md).

**What it is.** `tests/main_user_check.py` starts the real server on a temporary config (the fixture of `tests/_home_look.py`: two boards, `harbor` and `sidekick`, the owner on both, Korean on) and adds the items of `tests/_main_user.py`, so the owner's Your move list holds one of each kind a person answers: two decisions with Yes and No, a decision with three stored options, a step to finish and a step with a command in a Copy box. The owner is signed in with the board's own cookie, and the page's network is the loopback alone. A defect the owner would meet on the home fails the check before the change merges.

**What it presses.** Each row of `ACTIONS` in `tests/_main_user.py` is one item and the buttons pressed on it, in order: pick a card, type a note, Send, Done, Copy. The page is reloaded for each item, because Done and a pick use the item up. Only the board's own rows are pressed: the other board's rows are a stand-in server's copy, and their forms post to an address the edge routes to another server.

**What it asserts.**

- On the home: it answers a page, no script error, no error line (`.aerr`) shown, and no closed section (no section or fold named closed, no heading with the Closed word). The Closed items are the Closed page's, behind the Closed card.
- For each action: the form is shown, the server answers the send with a 200, no error line shows afterward, no script error, and the item's record in the store is different afterward. The result is read from the store, not only from the page.
- The Closed card: one link to the review page, with the Closed word in Korean, that opens a 200 page with a `main` and no script error.
- The Closed page and the old-link item page, against the test's Korean table (it stands in for the owner's locale file, which the check does not read, so it does not check the live file's wording): the Closed page's New, empty-state, Last 14 days and Done words show none of their English; the sheet's box title and Recommend, Stakes and By labels show none of their English and do show the table's Korean words, the Stakes and By pair on one line. `tests/main_user_scenario.py` holds the same on the HTTP page and sheet, and adds the sheet's pick hint and help text.

A failure prints `FAIL <width> px, <scheme>: <what>`. Four renderings run, each in a process of its own on a fresh board (1280 and 390 px, light and dark). `MAIN_USER_SHOTS=<folder>` saves a screenshot of each home and of each failing step; CI keeps them as the run's artifact `browser-screenshots` for 7 days.

**The job.** `.github/workflows/browser.yml` (one of the checks of its `light-checks` job, run whether or not the others pass) runs it on a pull request that changes `stackshot/web/`, `stackshot/core/`, `stackshot/service/`, the check or what it stands on. It needs a browser download, so it is not one of the suites `tests.yml` runs (the suite map ignores `*_check.py`): the same deviation as the other browser checks of `browser.yml`. By hand: `tests/run-suite main_user_check` (once per machine: `uvx playwright@1.63.0 install chromium`), or `tests/run-suite main_user_check --width 390 --scheme dark` for one rendering.

**What `tests.yml` runs of it.** `tests/main_user_scenario.py` needs no browser. It builds the same board, reads the home over HTTP as the owner, and holds what the browser check relies on: every row of `ACTIONS` has its form in the board's own sub-section, the Closed card is a link that opens the review page, the home draws no closed section, the Closed page and the old-link sheet hold no English of those keys, and each action, sent the way the page's script sends it, is taken and changes the item's record. A broken fixture fails there before the browser job runs.

**Adding an action.** Add the item in `tests/_main_user.py` `start()` and a row to `ACTIONS`; the scenario and the check both read the table. A new kind of row (an email decision with a draft, a quiet or an active agent card) is a new item and a new button in the table.

**Not covered yet.** Opening the panel from a title and filtering by a board chip; Undo and Clear on the Closed page (the home rows have no Undo); the live site after a release. `dark_default_check` and `hcard_height_check` run in the `home-look` job of `browser.yml`, after `home_look_check`, and `home_step_send_check` runs in that job too. `phone_width_check` runs in the `light-checks` job.
