# The answer's timeline line

What this page covers: the one timeline line the server writes on an item's project page when the person answers the item on the board: which answers count, the two styles of the line, how it is written once, what happens when a brain write fails, and the two off switches. Back to the [README](README.md).

Notes written for a second reader (a cofounder's catch-up) are made from the notes brains alone. Until now a decision reached a project page only when the item's mover wrote it. With the setting below on, the server writes the line itself, so the mover does not write that line again (it still writes Current state and its own results).

**Off by default.** `[answer_timeline] enabled = false` (`stackshot.example.toml`). Turn it on by setting `enabled = true` in `stackshot.toml`; it is read at each use, no restart. `second_brain = false` is a second switch: it also writes the plain line on a page of a non-default brain (see *A shared brain* below). With it off, only default-brain pages get a line.

**Which answers count** (`answer_timeline.counts`). Only the owner's own answers: a decision from the board given by the owner (an answer a second signed-in member gives is recorded under that member's name and gets no line, because the line would be written as the owner's): his pick of an option, or his words typed as the answer to a call that stood. Not counted: a comment or a question, a note on a step (the mover judges it; it decides nothing, so a Done pressed with words in the box, which is stored as a note on the step, gets no line), a bare Done on a step (no words, no decision), the server's own tick on a mail, a late pick kept as a note (a stale tab's pick that is stored as a comment). One line per answer.

**The line.** It goes to the page the item is filed on (`item_project.key_of`), on the brain that holds that page (`brains.for_key`), through the page store every other timeline line of the server uses (`page_debt.page_io().add_timeline`); there is no second brain client. The date is the board's day.

- A page of the default brain: `- **2026-12-04** | stackshot — <owner> answered <the board's name and the item number>: <subject>: <option label> — <his words>`.
- A page of any other brain: plain words, source `<owner>'s assistant`, no item id, no session name, no link: `- **2026-12-04** | <owner>'s assistant — <owner> decided: <subject>: <option label> — <his words>.`

His words are copied as typed, links or names he typed included, cut at 300 characters, with line breaks shown as ` / `. For another brain the plain line ends with one full stop (a stop already at the end of his words is not doubled).

**Once only.** An answer is keyed `<item id>:<answer time>`. `<state>/answer_timeline.json` keeps `queue`, `done` and `failed` by key; a key in any of them is never queued again, so a retry, a re-read, a double click or a restart writes no second line. The key is also the write's request id, so gbrain's own dedupe holds if a write was cut off after it landed.

**A failed write.** The answer is stored first and returned as before; the line is only queued, and its first write runs in a thread, never in the answer's request. A write that fails stays queued; the server's minute pass (`_answer_tick`) tries it again every 5 minutes, after its escalation work and at most 3 lines per pass. A state file that does not parse is moved aside as `answer_timeline.json.corrupt-<unix time>` (the newest one kept) and the state starts empty; one that cannot be read is left alone and the pass is skipped. After a day the entry moves to `failed` and the page's keeper gets one notice naming the item, the page and the line, so it can write the line by hand; with no keeper the same text is on stderr and the entry stays in the state file.

**A shared brain.** A brain marked `shared = true` gets nothing of the board from stackshot (see [Second brains](second-brains.md#a-shared-brain)), and that stays true: a line for such a page is not queued. The one exception is `[answer_timeline] second_brain = true` (with `enabled = true`), default false: the plain line, and only that line, is let through `BrainIO.add_answer_line` (`stackshot/router/page_debt.py`) onto a second brain's page. It writes one dated timeline line; a put, a create or any other timeline line to a shared brain is still refused, and so is every write to a shared default brain. With `second_brain` off the default-brain lines can go live alone.

**Test items** (`test: true`) write nothing to a real page.
