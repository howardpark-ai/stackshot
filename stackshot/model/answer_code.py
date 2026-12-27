"""answer_code.py: the codes an answer on an item ends in and the kind its stored record has, each declared once.

service/answer.py returns one, the page's notice is looked up by it (web/ui/render_parts.py) and POST /client/answer sends it as `sent`. A member is its own word, so
it compares, formats and serializes as that string. Standard library only: every layer may import this."""
from __future__ import annotations

from enum import StrEnum


class AnswerCode(StrEnum):
    # recorded
    DECISION = "decision"
    COMMENT = "comment"
    DONE = "done"
    STEPREPLY = "stepreply"          # a note on a step: the session that takes the item judges it
    PARTDONE = "partdone"            # a member's part of a shared step is done, the item stays where it is
    STALENOTE = "stalenote"          # a note on a question that changed, kept as a comment
    CLOSEDNOTE = "closednote"        # a note on a closed item, kept as a comment
    # nothing written
    STALE = "stale"
    CLOSED = "closed"
    EMPTY = "empty"
    EMPTYNOTE = "emptynote"
    TOOLONG = "toolong"
    NOSTEP = "nostep"
    NOMOVER = "nomover"
    NOTYOURS = "notyours"
    ASKWAITS = "askwaits"            # the Done of a member's step while a question on the item holds it back
    KEYITEM = "keyitem"              # anyone but the owner, on the item that asks about a caller's key
    # nothing written, only of a sent mail's tick: no page shows these
    CHANGED = "changed"
    BESIDE = "beside"


class AnswerKind(StrEnum):
    """What a record in an item's `metadata.answers` is (its `kind`), as stored."""
    DECISION = "decision"            # a decision, and a bare Done on a step
    COMMENT = "comment"
    STEPREPLY = "step-reply"         # a note on a step (stored with a hyphen; AnswerCode.STEPREPLY has none)
