"""line_forms.py: how one line of an item is read: the name it opens with, its list marker, a fenced block, a numbered step, an ask's Decide part.

Several model modules read these, so they stand below all of them: this module imports core/ only, and nothing of model/."""
from __future__ import annotations

import re
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.text import one_line as clean

BLOCK_RX = re.compile(r"(?m)^[ \t]*(?:```|~~~)[^`\n]*\n(?:.*\n)*?[ \t]*(?:```|~~~)[ \t]*$")      # a fenced block, its fence lines included: a fence line holds only the marker and an optional info string (no second ```); an unclosed fence is no fence
MARK_RX = re.compile(r"^\s*(?:[-*+•]|\d+[.)])?\s*")
NAME_RX = re.compile("^" + _cfg.actor_name() + r"(?:\s*\([^)\n]{1,40}\))?\s*:(?:\s+|$)")      # an optional parenthetical after the name (`my-agent (builder):`) is a role, not part of the name
NUM_RX = re.compile(r"^[ \t]*(\d{1,3})[.)][ \t]+(\S.*)$")
FENCE_RX = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([\w+.#-]*)[ \t]*$")      # group 2: the tag (```bash)
YOU_RX = re.compile(r"[Yy]ou\s*:")          # the opener that names no member (members.opener_rx reads it as the first member's, so it is told apart here)


def lines_of(text: Any) -> list[str]:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def structured(text: Any) -> bool:
    """Does the step hold a numbered line or a fenced block (so it is kept as lines, not collapsed to one)?"""
    return any(NUM_RX.match(ln) or FENCE_RX.match(ln) for ln in lines_of(text))


def opener(text: Any) -> str:
    """The name before the colon that opens a step's first line (`the owner`, `my-x`), "" when it opens with none."""
    first = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    m = NAME_RX.match(MARK_RX.sub("", first.strip().replace("**", "")))
    return m.group("name") if m else ""


def named_in(decide: Any) -> Any:
    """The member a Decide part names by its opener: `<name>:` or `<name> to …`, the name or an alias in any case; None when it opens with none (`you:` names nobody). The one reading of whom a
    question names, used for the member asked (asked_member) and for a stored record (partial)."""
    text = str(decide or "")
    if YOU_RX.match(text.lstrip()):
        return None
    return _members.person_of(opener(text)) or _members.opener_person(text)


def decide_of(ask: Any) -> str:
    """The Decide part of an ask line (`Decide: … · Recommend: … · Stakes: … · By: …`), else the ask itself without a leading `Decide:` and cut at its first ` · ` (a watcher's ask has another shape)."""
    t = clean(ask)
    if t.lower().startswith("decide:"):
        t = t[len("decide:"):].strip()
    return t.split(" · ", 1)[0].strip()
