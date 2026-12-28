"""timeline.py — an item's timeline: the sentences its writers record with `happened=` (create, update, complete), one for each thing that happened. Pure.

Kept in metadata.timeline as {at, by, text}, oldest first. Not on the steps: a write rebuilds them (steps.stored) and drops any other key. The item brief draws the sentences as its timeline rows
(web/ui/panel_timeline.py), and `get` prints them."""
from __future__ import annotations

from typing import Any

from stackshot.core.text import one_line

KEY = "timeline"                              # the item's metadata key
MAX = 160                                     # the characters one sentence may hold
_WHAT = f"one sentence, at most {MAX} characters, on what happened and why, in the language he reads"

# A write that newly puts a decision or a step to the owner carries its sentence (gates.gate_brief_owed). REFUSAL: only the sentence is missing. ALSO: added to the brief's refusal when both are, so one retry fixes both.
REFUSAL = "Refused: {what} needs happened=, and this call passes none. Add happened=<" + _WHAT + "> to this same call; the item's timeline shows it to him. Nothing was written, so send every other argument again with it."
ALSO = " This call also needs happened=<" + _WHAT + ">; add it beside the brief."
HINT = "\n(hint: a done mark or a close takes happened=<" + _WHAT + ">; the item's timeline shows it to him. Nothing was refused.)"


clean = one_line      # the sentence as stored (its name here: gates.py cleans `happened=` with `timeline.clean`)


def entries(meta: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The stored sentences, oldest first, each {at, by, text}; an entry that is not in that form is left out."""
    v = (meta or {}).get(KEY)
    out = []
    for x in v if isinstance(v, list) else []:
        if isinstance(x, dict) and isinstance(x.get("text"), str) and x["text"].strip():
            at = x.get("at")
            out.append({"at": float(at) if isinstance(at, (int, float)) else 0.0, "by": str(x.get("by") or ""), "text": x["text"]})
    return out


def add(meta: dict[str, Any], text: str, by: str, at: float) -> bool:
    """Appends the sentence to the item's timeline, in a new list. A repeat of the newest entry is not added again. Was it added?"""
    have = entries(meta)
    if not text or (have and have[-1]["text"] == text):
        return False
    meta[KEY] = [*have, {"at": at, "by": by, "text": text}]
    return True
