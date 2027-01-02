"""update_attached.py: what an update does with the fields that ride beside the item: brief, draft, draft_head, canvas, links, and the write's timeline sentence.

`read` takes their arguments, `check` judges them against the item the write leaves them on, `store` puts them into the metadata; service/update.py calls each at its place in the write, so the faults keep their order.
Faults go to the write's collector (model/faults.py), so they are refused with the others. Nothing here reads the store or saves the item. This module never imports update."""
from __future__ import annotations

import time
from typing import Any, NamedTuple

from stackshot.model import canvas_field as _cf
from stackshot.model import draft as _draft
from stackshot.model import ask_leaves as _askl
from stackshot.model import draft_head as _draft_head
from stackshot.model import faults as _faults
from stackshot.model import ref_links as _ref_links
from stackshot.model import timeline as _timeline
from stackshot.service import canvas_arg as _canvas_arg
from stackshot.service import gates as _gates
from stackshot.service.update_args import UpdateArgs
from stackshot.model.item import meta_of


class Attached(NamedTuple):
    brief_set: str                                  # "" when the call writes no brief
    clear_brief: bool
    happened_set: str                               # the write's timeline sentence
    draft_set: str                                  # "" when the call writes no draft
    clear_draft: bool
    head_set: dict[str, Any] | None                 # None: left as it is; {}: cleared
    canvas_set: int | None                          # None: left as it is; 0: cleared
    links_set: list[dict[str, str]] | None          # None: left as it is; []: cleared
    rows_set: list[dict[str, str]] | None           # None: left as it is; []: cleared


def read(call: UpdateArgs, happened: Any) -> Attached:
    """The arguments as they are to be stored; a bad value is refused before anything is written. `happened` is the sentence with its ids already shown (service/update_input.py)."""
    fc = _faults.current()
    brief_set, clear_brief = fc.call(_gates.gate_brief_args, call.brief, call.clear_brief, default=("", call.clear_brief))
    happened_set = fc.call(_gates.gate_happened_args, happened, default="")      # the write's timeline sentence (timeline.py)
    draft_set, clear_draft = fc.call(_gates.gate_draft_args, call.draft, call.clear_draft, default=("", call.clear_draft))
    head_set = fc.call(_gates.gate_draft_head_arg, call.draft_head, default=None)      # the draft's header facts (draft_head.py): None leaves them, {} clears
    canvas_set = fc.call(_canvas_arg.gate, call.canvas, call.clear_canvas, default=None)      # the decision's canvas (canvas_field.py): None leaves it, 0 clears; a number the board has no canvas for is refused before anything is written
    links_set = fc.call(_gates.gate_links_arg, call.links, default=None)      # the reference links (ref_links.py): None leaves them, [] clears
    rows_set = fc.call(_gates.gate_ask_rows_arg, call.ask_rows, default=None)      # the rows under the question (ask_rows.py): None leaves them, [] clears
    return Attached(brief_set, clear_brief, happened_set, draft_set, clear_draft, head_set, canvas_set, links_set, rows_set)


def check(att: Attached, item: dict[str, Any], status: str) -> None:
    """The faults that need the item: a completed item keeps none of the draft fields, and a draft or a head that is written is judged against the links the item will hold."""
    fc = _faults.current()
    draft_set, clear_draft, head_set, links_set = att.draft_set, att.clear_draft, att.head_set, att.links_set
    if att.rows_set and (status or item.get("status")) == "completed":
        fc.add("Refused: a completed item keeps no ask_rows (a close drops them); they go with an open question")
    if draft_set and (status or item.get("status")) == "completed":
        fc.add("Refused: a completed item keeps no draft (a close drops it); draft goes with an open item")
    if links_set and (status or item.get("status")) == "completed":
        fc.add("Refused: a completed item keeps no links (a close drops them); they go with an open item")
    if head_set and (status or item.get("status")) == "completed":
        fc.add("Refused: a completed item keeps no draft_head (a close drops it); draft_head goes with an open item")
    if draft_set:      # a draft the write changes holds no link line: the link goes in links (draft_links.py); a draft sent as stored is not judged
        for why in _gates.draft_link_faults(draft_set, str((meta_of(item)).get("draft") or ""), links_set if links_set is not None else _ref_links.of(item.get("metadata"))):
            fc.add(why)
    if head_set:      # a head the write sets is judged against the draft and the links the item will hold after it
        for why in _gates.draft_head_faults(head_set, bool(draft_set or (not clear_draft and _draft.kept(item))), links_set if links_set is not None else _ref_links.of(item.get("metadata"))):
            fc.add(why)


def store(att: Attached, meta: dict[str, Any], item_was: dict[str, Any], timeline_by: str) -> None:
    """Put them into `meta`, the metadata this write saves."""
    brief_set, clear_brief, happened_set, draft_set, clear_draft, head_set, canvas_set, links_set, rows_set = att
    if clear_brief:                                                            # the item's brief: a filing edit, no clock moves; a later write that passes none keeps it
        meta.pop("brief", None)
    elif brief_set:
        meta["brief"] = brief_set
    _timeline.add(meta, happened_set, timeline_by, time.time())                   # appended, never replaced: a close and a reopen keep it
    _draft.pin(meta, item_was)                                                 # a draft stored before its record gets one before the write's steps are judged (the guard in update.py reads it)
    if clear_draft:                                                            # the draft: a filing edit like the ask (no clock moves, no page is owed)
        for k in ("draft", _draft_head.KEY, *_draft.RECORD):
            meta.pop(k, None)
    elif draft_set:
        meta["draft"] = draft_set
        meta.pop(_draft.RETIRED, None)
        meta[_draft.CLOSED] = True                                             # set by this write, the same text too: the save reads it as new (draft.settle)
    if head_set is not None:                                                   # the draft's header facts: a filing edit like the draft; they are the draft's own, so a change counts like one (ask_leaves.fields_changed)
        if head_set:
            meta[_draft_head.KEY] = head_set
        else:
            meta.pop(_draft_head.KEY, None)
    new_ask = _askl.one_line(meta.get("ask")) != _askl.one_line(meta_of(item_was).get("ask"))
    if rows_set:
        meta["ask_rows"] = rows_set
    elif rows_set is not None or new_ask:      # cleared, or a new question written without rows: the old list is not about it
        meta.pop("ask_rows", None)
    if links_set is not None:                                                  # the reference links: a filing edit like the draft; a change counts as the ask's own fields changing (ask_leaves.fields_changed), except links added to an ask that had none (ask_leaves.moves_ask)
        if links_set:
            meta["links"] = links_set
        else:
            meta.pop("links", None)
    if canvas_set is not None:                                                 # the canvas: a filing edit like the draft; it is not one of the question's own fields (ask_leaves.fields_changed), so setting it alone keeps the ask on his move
        if canvas_set:
            meta["canvas"] = canvas_set
            meta.pop(_cf.PAST, None)              # named by this write: this question's, so the checks below read it
            meta[_cf.WRITTEN] = True
        else:
            meta.pop("canvas", None)
            meta.pop(_cf.PAST, None)
