## description brief
"What is outstanding?" brief() shows the board at a glance: counts, the Machines panel, the receivers and the project
index (every open item: your move, on agents, waiting), then every open item in full as get shows it (its mover, its
open next steps, its `model:` line and, once a step is done or dropped, its `checklist:`), the items parked after
them. For a doing item the board lists as waiting (see `model:` in get) the `model:` line ends with `· the board lists
it as waiting until <time> (<why>)`. A `state:` line shows only for an item that stores a state. An item's `project:`
line reads as in get. A line at the top says what changed in stackshot for 7 days after a release that changes a tool.
A `Waits no watcher can end` line lists the open items whose wait has no date or anchor a watcher reads, and names those
nothing wakes at all: give each an until, an after or a wait_anchor.
Each item carries a `times:` line as get shows it (created, completed, last progress, and `confirmed <time>` when a confirm is newer than the last progress; a confirm is still not progress). `pages owed:` at the end says how long ago it was last settled. To list what was completed in a
window, pass completed_since (`7d`, `36h` or a day `2026-11-23`): the call then returns only the completed items, newest
first, with created and completed times, the pull requests recorded as merged for each, its count of next lines and its
checklist (done/all), at most 100 rows and a head line that says when the rest was cut.
The reply is plain text (no structured result). On a board too large for one call to carry, items are shortened,
parked ones first and the longest first, to their title, project, needs, ask and `model:` lines, and a line at the top
counts them: get shows each in full.
The item model: docs/design. The full board is at {{BOARD_URL}} (markdown: board.md next to it).

## param completed_since
A window, to list the completed items instead of the board: `7d` or `36h` back from now, or a day `YYYY-MM-DD` (from its start, in the board's time zone). Leave it empty for the board. With it set the call returns only the completed list, newest first, one line per item (at most 100; the head line says when the rest was cut): the item, its title, its outcome, `created`, `completed`, the pull requests recorded as merged for it, the count of its next lines and its checklist (done/all). `completed` is the real close, never a later write; a closed item with no closing time worked out yet (shortly after a server start) is listed last and marked so, and the head line counts them.
