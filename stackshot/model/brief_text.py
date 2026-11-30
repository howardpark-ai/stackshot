"""brief_text.py — the item's brief: the text its mover writes when it puts a decision to the owner, so he can decide from the item's panel without reading the whole item.

Not the `brief` tool (the board at a glance, web/tools/brief.py). This is the item field `metadata.brief`, read as `item.brief`.

It is one string of plain text, many lines, stored and shown as written. Its seven parts are labeled lines (LABELS): the question, the recommendation, the situation now and the situation after as a
real scenario each, the risk, how he can check it, and where he first said it. A mover writes it in one go and a person can read it raw; the panel (ui/brief.py) draws each labeled part under
its own label and any other text as it is. At most MAX characters; this module is the one place that reads, cuts and measures it.

Required on a session's write that puts a decision to the owner (owed, REFUSAL): a create or update through the tools that leaves an open decision with no brief, and that sets the decision (the
need is new, or its ask changes), is refused. A decision already open keeps working: a write that leaves its ask alone is not refused, only hinted (hint). A later write that does not pass the
brief keeps it; clear_brief=true, or brief="none", removes it.
"""
from __future__ import annotations

import re
from typing import Any

from stackshot.model.needs import _needs_of

MAX = 2000                                    # the characters a brief may hold
NONE = ("none", "clear", "-")                 # a whole value of these clears the field (brief="" is the default and means "not passed")
KEY = "brief"                                 # the item's metadata key

# The seven parts in the order the panel draws them: (key, the label a mover writes). Another word for a part is read as the part (ALIASES).
LABELS: tuple[tuple[str, str], ...] = (
    ("question", "Question"),
    ("recommendation", "Recommendation"),
    ("now", "Now"),
    ("after", "After"),
    ("risk", "Risk"),
    ("check", "How to check"),
    ("said", "First said"),
)
ALIASES = {"recommend": "recommendation", "before": "now", "today": "now", "later": "after", "how he can check": "check",
           "where first said": "said", "where he first said it": "said", "first said by him": "said",
           "now and after": "now", "now / after": "now", "before and after": "now"}      # the last three are the old combined part: a stored brief that has it shows its text as the Now part
_BY_WORD = {**{label.lower(): key for key, label in LABELS}, **ALIASES}
_LINE = re.compile(r"^\s*([A-Za-z][A-Za-z /]{1,30}?)\s*:\s*(.*)$")      # a line that may open a part: a short label, a colon, the rest of the line

HINT = ("\n(hint: this decision has no brief; pass brief=<question, recommendation, now and after, risk, how to check, where he first said it> "
        "so he can decide from its panel; this is the item's brief, not the `brief` tool)")


def normalize(text: Any) -> str:
    """The brief as stored: its line breaks as \\n and its blank lines before and after dropped, nothing else touched."""
    t = str(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"(?:\n[ \t]*)+\Z", "", re.sub(r"\A(?:[ \t]*\n)+", "", t))


def is_clear(text: Any) -> bool:
    """Is the whole value one of none, clear or - (a clear)?"""
    return str(text or "").strip().lower() in NONE


def kept(item: dict[str, Any]) -> str:
    """The brief an item holds; "" when it has none."""
    v = (item.get("metadata") or {}).get(KEY)
    return v.strip() if isinstance(v, str) else ""


def parts(text: str) -> list[tuple[str, str]]:
    """The brief cut into (key, text) pieces in the order written: a line that opens with one of the six labels starts that part, and the lines under it belong to it until the next
    label. Text before the first label (or a brief with no label at all) is one piece with the key "". A label's own line keeps what follows its colon."""
    out: list[list[str]] = []
    for line in text.splitlines():
        m = _LINE.match(line)
        key = _BY_WORD.get(m.group(1).strip().lower()) if m else None
        if key:
            out.append([key, (m.group(2) if m else "").strip()])
        elif out:
            out[-1][1] += "\n" + line
        elif line.strip():
            out.append(["", line])
    return [(k, v.strip()) for k, v in out if v.strip()]


def hint(item: dict[str, Any]) -> str:
    """The one line a write's reply adds when the item is an open decision with no brief; "" otherwise (an item that is not put to him, a closed item, an item that has one)."""
    deciding = "decision" in [x.lower() for x in _needs_of(item.get("metadata") or {})]
    return HINT if item.get("status") == "open" and deciding and not kept(item) else ""


REFUSAL = ("Refused: a decision put to him needs a brief, and this write leaves none. Add brief=<text> to this same call: labeled lines Question (what he is asked to decide), Recommendation, "
           "Now, After (each a real scenario with names and numbers), Risk, How to check, First said (his own words, the session or item); at most {max} characters. It is the item's own field "
           "(not the `brief` tool); his panel shows it. Nothing was written.")


CLEAR_NOTE = (" This write only clears the ask of a decision that is still open, which also leaves it with no brief: to drop the decision, change needs in the same call; "
              "to keep it, add the brief.")


def clears_ask(item: dict[str, Any], was: dict[str, Any] | None) -> bool:
    """Does this write take the ask off a decision that had one (so a refusal for the brief reads as a clear, not as a new question)?"""
    return bool(was) and bool(str((was.get("metadata") or {}).get("ask") or "").strip()) and not str((item.get("metadata") or {}).get("ask") or "").strip()


def deciding(item: dict[str, Any] | None) -> bool:
    """Is this an open item that holds the owner's decision (needs has decision)?"""
    return bool(item) and item.get("status") == "open" and "decision" in [x.lower() for x in _needs_of(item.get("metadata") or {})]


def owed(item: dict[str, Any], was: dict[str, Any] | None = None) -> bool:
    """Does this write owe a brief? The item as the write leaves it is an open decision with no brief, and the write sets the decision: it was not one open before, or its ask changes.
    A decision already open whose ask this write leaves alone is not owed (an old decision is given its brief when someone next changes its ask, never on an unrelated write)."""
    if not deciding(item) or kept(item):
        return False
    if not deciding(was):
        return True
    return str((item.get("metadata") or {}).get("ask") or "").strip() != str((was.get("metadata") or {}).get("ask") or "").strip()
