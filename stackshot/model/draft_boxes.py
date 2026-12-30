"""draft_boxes.py — the open steps of a member that name a draft box his page does not draw (missing_boxes).

It stands above draft.py and step_commands.py, which imports draft.py.
"""
from __future__ import annotations

import re

from stackshot.core.text import one_line as clean
from stackshot.model import draft as _draft
from stackshot.model import draft_head as _dhead
from stackshot.model import line_forms as _forms
from stackshot.model import model as _model
from stackshot.model import owner_steps as _os
from stackshot.model import ref_links as _reflinks
from stackshot.model import step_commands as _sc
from stackshot.model import steps as _steps
from stackshot.model.item import is_completed, meta_of
from stackshot.model.schema import Item

# What a step says when it points him at the box his page draws the draft in. It names the BOX: "Gmail draft" or "post the draft in #channel" is none, and "the text below the heading" points elsewhere. "the box below" alone is left out, because it is as often a form's tick box.
_BOX = re.compile(r"(?<![\w-])(?:(?:draft|paste|copy)[ -]box|the (?:(?:draft|drafted) )?(?:draft|text) (?:below|above)(?!\s+(?:the|a|an|your)\b))(?![\w-])", re.I)
_VALUE_BOX = re.compile(r"copy[ -]box|the (?:(?:draft|drafted) )?text (?:below|above)", re.I)      # these may also mean the Copy box the board draws for a command or a value of the step


def _box_named(text: str) -> str:
    """The words of a step that name a box the step does not draw itself ("" when none do). A fenced block in the step is a box of its own, and so is a backticked value for "copy box" and "the text below"."""
    if any(_forms.FENCE_RX.match(line) for line in text.split("\n")):
        return ""
    valued = bool(_sc.commands_of(text))
    return next((m.group(0) for m in _BOX.finditer(_draft._CODE.sub(" ", text)) if not (valued and _VALUE_BOX.fullmatch(m.group(0)))), "")


def missing_boxes(item: Item) -> list[tuple[str, str, str, str]]:
    """The open steps of a member (his `step` and his open `next` lines) that name a draft box his page does not draw, each as (the step's key, the member, the phrase, why: "none", "retired" or "gmail");
    [] when there is none or the box is drawn."""
    if is_completed(item):
        return []
    m = meta_of(item)
    if _draft.retired(item):
        why = "retired"
    elif not _draft.of(item):
        why = "none"
    elif _dhead.box_hidden(m, _reflinks.of(m)):
        why = "gmail"
    else:
        return []
    texts = [_os.line_of(m.get("step"), m)] if _draft.owner_steps(item) and clean(m.get("step")) else []
    texts += [s["text"] for s in _draft._checklist(m) if s["status"] == _steps.OPEN]
    found: dict[str, tuple[str, str, str, str]] = {}
    for t in texts:
        if hit := _box_named(t):
            key = _steps.owner_key(t)
            found.setdefault(key, (key, _model.norm_who(_steps.opener(t)), hit, why))
    return list(found.values())
