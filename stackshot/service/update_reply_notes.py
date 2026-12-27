"""update_reply_notes.py: the stage of an update that runs after the save and only reads: the notes about what the write wrote and about what it left unwatched.

A note that cannot be made is a stderr line, never a failed write. The builders are read on the modules that define them, so a patch of the owner reaches the update. This module never imports update."""
from __future__ import annotations

import sys
from typing import Any, NamedTuple

from stackshot.model import field_gates as _fg
from stackshot.model import item_project as _iproj
from stackshot.model.bullet_text import goal_of, stated_goal
from stackshot.service import anchor_offers as _anchor_offers
from stackshot.service import cue_note as _cue_note
from stackshot.service import update_notes as _notes
from stackshot.service import update_waits as _waits
from stackshot.service import wait_gates as _wait_gates
from stackshot.service import writes as _writes
from stackshot.service.update_hooks import _hooks


class ReplyNotes(NamedTuple):
    """The two runs of notes; the reply puts its own wait note between them."""
    written: str      # about what the write wrote: a wait cleared or lifted, description lines dropped, the Goal, the title, the language
    unwatched: str    # about what nothing watches: an offline machine, a pull request, a relay wait or a source link


def after_save(gid: str, item: dict[str, Any], item_was: dict[str, Any], *, keeper: str, sender: str, description: str, desc_sent: str, subject_sent: str, reformat: bool) -> ReplyNotes:
    """The notes for the reply of a saved update. `description`, `desc_sent` and `subject_sent` are what the call wrote and `item_was` the item as it stood."""
    h = _hooks()
    try:
        stale_wait = _waits._stale_wait_notes(item_was, item, keeper)      # a wait cleared while an open next line still defers on it: named, so the writer rewords the line now
    except Exception as e:  # noqa: BLE001  — the write is saved and published; a note that fails is a stderr line, never a failed write
        print(f"update: {gid} stale-wait notes not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        stale_wait = ""
    try:
        cue_note = _cue_note.note(gid, item_was, item)      # a relay or cue wait lifted: the mover's other open items on a relay wait or the same cue wording are named (read-only)
    except Exception as e:  # noqa: BLE001  — the write is saved and published; a note that fails is a stderr line, never a failed write
        print(f"update: {gid} cue note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        cue_note = ""
    dropped_note = ""
    if description.strip():
        try:
            dropped_note = _notes._dropped_lines_note(item_was.get("description"), item.get("description"))      # lines of the old description the new one lacks: named with their old text, so the writer can put a fact back
        except Exception as e:  # noqa: BLE001  — the write is saved and published; a note that fails is a stderr line, never a failed write
            print(f"update: {gid} dropped-lines note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    goal_note = ""
    if _writes.session_next() and not reformat and not sender.strip().startswith("a script on "):      # the writes the goal gate judges: a session's own words
        try:
            if description.strip():
                goal_note = _notes._goal_moved_note(item_was, item, desc_sent)
        except Exception as e:  # noqa: BLE001  — the write is saved and published; a note that fails is a stderr line, never a failed write
            print(f"update: {gid} goal note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        try:
            # a write that names the item anew, moves its Goal under the same title or gives it its first Goal is told when the open item's title does not read as work. A question title is told on every write once no
            # ask is open: it has been answered, and no write would name the title again
            title, first_goal = str(item.get("subject") or ""), stated_goal(item_was.get("description")) is None and goal_of(item.get("description")) is not None
            answered = not (item.get("metadata") or {}).get("ask") and _fg.subject_reads_as(subject_sent or title) == "a question"
            if item.get("status") == "open" and (goal_note or first_goal or answered or title.strip() != str(item_was.get("subject") or "").strip()):
                goal_note += _fg.subject_form_note(title, subject_sent)
        except Exception as e:  # noqa: BLE001  — as above
            print(f"update: {gid} title note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    try:      # text a session's write put in that is not in the language its project is marked with: a note, never a refusal (the server's own lines are English by design, and a script's write is not judged)
        if _writes.session_next() and not sender.strip().startswith("a script on "):
            goal_note += _fg.language_note(_iproj.language_of(item.get("metadata")), {"subject": item.get("subject"), "description": item.get("description"), "next": (item.get("metadata") or {}).get("next")},
                                           {"subject": item_was.get("subject"), "description": item_was.get("description"), "next": (item_was.get("metadata") or {}).get("next")})
    except Exception as e:  # noqa: BLE001  — the write is saved and published; a note that fails is a stderr line, never a failed write
        print(f"update: {gid} language note not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    pr_note = h.pr_anchor_note(gid, item, keeper)      # a pull URL an open step or work line names that no anchor lists is added scoped to this item, and said: a note, never a refusal
    machine_note = _wait_gates._machine_note(gid, item, keeper)      # an open step names an offline machine and no machine anchor tells the mover when it is back: a note, never a refusal
    offer_note = _anchor_offers.item_line(gid, item, item_was)      # a relay wait this write set, or a source link it put in the description, that no anchor watches: one line with the ready anchors call, never a refusal
    return ReplyNotes(written=stale_wait + cue_note + dropped_note + goal_note, unwatched=machine_note + pr_note + offer_note)
