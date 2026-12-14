"""The live-read rule: an item whose description has a bullet that opens `State handling:` (or `State-handling:`) shows or changes stored state, so it is closed done only
with a line in its outcome_text that opens `Live data read:` and says what was read in the real data behind the screen (at least 10 letters or digits after the colon: a count,
a row id, a time). Pure text rules, no store: the close gate (service/gates.py) and the two closes the server makes by itself (service/proofs.py, service/checks.py) all ask `fault`."""
from __future__ import annotations

import re
from typing import Any

MARK = "State handling:"
PROOF = "Live data read:"
MIN_ALNUM = 10      # letters or digits the proof line must carry after its colon: padding (dashes, dots, spaces) is no read

_RX_MARK = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?state[- ]handling(?:\*\*)?\s*:", re.I | re.M)
_RX_PROOF = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?live data read(?:\*\*)?\s*:[ \t]*([^\n]*)$", re.I | re.M)


def marked(item: dict[str, Any] | None) -> bool:
    """Is the item marked state-handling: a description bullet that opens `State handling:` (case, a hyphen for the space and a bold label are read the same)."""
    return bool(_RX_MARK.search(str((item or {}).get("description") or "")))


def proven(outcome_text: str) -> bool:
    """Does the outcome_text carry a `Live data read:` line with at least MIN_ALNUM letters or digits after its colon."""
    return any(sum(c.isalnum() for c in m.group(1)) >= MIN_ALNUM for m in _RX_PROOF.finditer(outcome_text or ""))


def hint() -> str:
    """What to add, in the words every refusal of this rule shares."""
    return (f"add a line to outcome_text that starts `{PROOF}` and says what you read in the real data behind the screen (a count, a row id, a time; at least {MIN_ALNUM} letters or digits after the colon), "
            f"e.g. `- {PROOF} 14 rows in the orders table at 09:12`")


def fault(gid: str, item: dict[str, Any] | None, outcome: str, outcome_text: str) -> str:
    """The refusal of a done close of a marked item whose outcome_text has no proof line, else "". A close that is dropped or superseded and an item with no mark are never judged."""
    if outcome != "done" or not marked(item) or proven(outcome_text):
        return ""
    return (f"Refused: {gid} is marked `{MARK}` in its description, so a done close needs the live data read behind the screen: {hint()}. "
            "Read the real data the screen shows (the database, the file, the API), not the test fixture, then send the close again.")
