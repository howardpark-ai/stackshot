"""plan_steps.py — the plan steps of a project page, read from its text (the project's details page draws each one beside its item's live state).

The convention is the smallest one that works, and nothing is stored: a page that carries a plan has a heading whose text starts with `Plan` (`## Plan`,
`### Plan: 7 stages`), and each step of it is one line of the section, a list item (`- `, `* `, `1. `, `- [ ] `; a nested one counts only when it names an item) or a sub-heading that names its item as
`<board name>#N` (`board#N` too). The section runs to the next heading of the same or a higher level. A step line that names no item is a step with no item (drawn plain);
a line that is no list item and no heading (prose) is not a step. The item's status is never written on the page: the server reads it from the item.
"""
from __future__ import annotations

import re

from stackshot.github import ghsync as _gh

MAX_STEPS = 200      # a plan longer than this is cut here (the page itself is whole)

_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_PLAN = re.compile(r"^plan\b", re.I)
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?(.*\S)\s*$")
_REF = _gh.NamedRx(r"(?<![\w-])<B>#(\d+)\b")      # <B>: board or this board's own name (ghsync.id_word)
_FENCE = re.compile(r"^\s*(```|~~~)")


def refs(text: str) -> list[str]:
    """The items a step line names, as <id_prefix()>#N, in order, once each."""
    out: list[str] = []
    for n in _REF.findall(text):
        r = f"{_gh.id_prefix()}#{n}"
        if r not in out:
            out.append(r)
    return out


def steps(compiled_truth: str | None) -> list[tuple[str, list[str]]]:
    """[(the step's text, [<id_prefix()>#N, ...])] of every plan section of the page's compiled truth, in page order. No plan: []."""
    out: list[tuple[str, list[str]]] = []
    level = 0               # the heading level of the plan section being read; 0 = not in one
    fenced = False
    for ln in (compiled_truth or "").split("\n"):
        if _FENCE.match(ln):
            fenced = not fenced
            continue
        if fenced:
            continue
        h = _HEAD.match(ln)
        if h:
            n = len(h.group(1))
            if level and n <= level:
                level = 0
            if not level and _PLAN.match(h.group(2)):
                level = n
                continue
            if level and n > level:      # a sub-heading inside the plan is a step when it names an item
                if refs(h.group(2)):
                    out.append((h.group(2), refs(h.group(2))))
            continue
        if not level:
            continue
        m = _ITEM.match(ln)
        if m and (not ln[:1].isspace() or refs(m.group(1))):      # a nested bullet is a detail of its step, unless it names an item of its own
            out.append((m.group(1), refs(m.group(1))))
        if len(out) >= MAX_STEPS:
            break
    return out[:MAX_STEPS]
