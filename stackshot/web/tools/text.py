"""text.py: the words the tools carry and the limits they state: the opener every tool's description starts with, the description pieces and parameter texts that create and update share, and the constants server.py and the tools both read."""
from __future__ import annotations

from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.instance import NAME
from stackshot.core.lines import MSG_MAX      # re-exported: server.py and the tools read it from here
from stackshot.model import timeline as _timeline
from stackshot.web import render as _rmod
from stackshot.model.field_gates import _close_reason_max, _subject_max
from stackshot.web.tools import textfile as _tf

# What each tool registration tells a client about the call (MCP tool annotations). destructiveHint is said outright because the spec reads a missing one as true:
# false means the tool only adds, true means a call may change or remove what is already there. A tool that writes for some arguments is a writing tool. openWorldHint is said outright
# too, since a missing one reads as true: false for a write that stays in the board, true for a tool whose job is to ask an outside service (_REACHES).
_READS = ToolAnnotations(read_only_hint=True)
_ADDS = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
_CHANGES = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)
_REACHES = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=True)

# On a board of several members (a restart-only setting) the static text says "the item's member" where it means the member an item is for, never the first member: a board of one reads as it always did.
_SEVERAL = len(_members.members()) > 1
_WHO = "the item's member" if _SEVERAL else _members.first_name()      # fills {{OWNER}}: the name (one member) or the role (several; its possessive is "the item's member's")
_BOARD = "the board" if _SEVERAL else _members.first_name()      # fills {{BOARD_WORD}}: where the rulebook, the sessions and the fleet are meant, which no item owns
_FOR_OWNER = "[for <member>]" if _SEVERAL else f"[for {_members.first_name()}]"   # the mark a message to a front agent carries on its first line ("[for <name>]" on the instance's)
ZONE = _cfg.tz()

_DESC_MAX_LINES = int(_cfg.CFG["description"].get("max_lines", 8))        # the limits the tool texts state; the gates read the config live
_DESC_LINE_MAX = int(_cfg.CFG["description"].get("line_max", 120))
_SUBJECT_MAX = _subject_max()                  # the subject and close-reason limits the tool texts state; the gates read the config live
_CLOSE_REASON_MAX = _close_reason_max()
_NEXT_LINE_MAX = int(_cfg.CFG.get("metadata", {}).get("next", {}).get("line_max", 200))

# The words are in text/shared.md (the pieces and parameter texts more than one tool uses) and in one text/<tool>.md per tool; a {{NAME}} in them is filled
# from the values here or from the values the tool's own module passes to load_text. A name no text uses, or a {{NAME}} nothing defines, fails at import.
VALUES = {
    "OWNER": _WHO,
    "BOARD_WORD": _BOARD,
    "NAME": NAME,
    "FOR_OWNER": _FOR_OWNER,
    "SUBJECT_MAX": str(_SUBJECT_MAX),
    "DESC_MAX_LINES": str(_DESC_MAX_LINES),
    "DESC_LINE_MAX": str(_DESC_LINE_MAX),
    "NEXT_LINE_MAX": str(_NEXT_LINE_MAX),
    "CLOSE_REASON_MAX": str(_CLOSE_REASON_MAX),
    "OPTIONS_MIN": str(_rmod.OPTIONS_MIN),
    "OPTIONS_MAX": str(_rmod.OPTIONS_MAX),
    "OPTION_LINE_MAX": str(_rmod.OPTION_LINE_MAX),
    "HAPPENED_MAX": str(_timeline.MAX),
}
_T = _tf.load("shared", VALUES, common=True)


def load_text(name: str, values: dict[str, str] | None = None, *, late: tuple[str, ...] = ()) -> _tf.Texts:
    """The text file of one tool module (text/<name>.md), read through the shared file; `values` are what the module's own texts fill in, `late` the names it passes when it asks for a text."""
    return _tf.load(name, values, late=late, parent=_T)


# The pieces below are the shared texts under the names the tests and server.py read; the words are in text/shared.md.
# A piece used by one tool's description only is not bound here (the description's own file places it).

_ANCHOR_SHAPES = _T.piece("ANCHOR_SHAPES")

_NEXT_WORDS = _T.piece("NEXT_WORDS")      # the words every tool text carries for next, one copy (the create and update descriptions, the connector's instructions)


def _lead(desc: str) -> str:
    """The description of every tool but rules and start opens with the one directive a session behind the portal (cloud, Cowork), which never receives the server's `instructions=`, would otherwise miss: call rules first."""
    return _T.piece("LEAD") + desc


# `owner` is no longer an agent's parameter of create or update: who moves an item is `mover`; the item model is on this page.
_MODEL_PAGE = "docs/design"

_ASK_RULE = _T.piece("ASK_RULE")      # what the server does with an ask on its own: the close text and the update text carry the same words
_CLOSE_REFUSAL = _T.piece("CLOSE_REFUSAL")      # the full close rule (a refused close no longer appends it: it shows the accepted call); the tool text carries the shorter CLOSE_FORM
_GMAIL_TERMS = _T.piece("GMAIL_TERMS")

_DESCRIPTION_PARAM = Annotated[str, Field(description=_T.param("DESCRIPTION"))]
_OPTIONS_PARAM = Annotated[list[dict[str, Any]] | str | None, Field(description=_T.param("OPTIONS"))]
_LINKS_PARAM = list[dict[str, str]] | str | None
_CANVAS_PARAM = int | str | None
_DRAFT_PARAM = Annotated[str, Field(description=_T.param("DRAFT"))]
_DRAFT_HEAD_PARAM = dict[str, Any] | str | None
_CHECK_PARAM = str
_STEP_PROOF_PARAM = Annotated[list[dict[str, Any]] | str | None, Field(description=_T.param("STEP_PROOF"))]
_WAIT_KIND_PARAM = Annotated[str, Field(description=_T.param("WAIT_KIND"))]
_WAITS_PARAM = Annotated[list[dict[str, Any]] | str | None, Field(description=_T.param("WAITS"))]
_WAIT_MODE_PARAM = Annotated[str, Field(description=_T.param("WAIT_MODE"))]
_WAIT_EVENT_PARAM = Annotated[str, Field(description=_T.param("WAIT_EVENT"))]
_MOVER_PARAM = Annotated[str, Field(description=_T.param("MOVER"))]
_THEN_PARAM = Annotated[str, Field(description=_T.param("THEN"))]

_NEXT_PARAM = Annotated[str, Field(description=_T.param("NEXT"))]
_ASK_PARAM = Annotated[str, Field(description=_T.param("ASK"))]
_UNTIL_PARAM = Annotated[str, Field(description=_T.param("UNTIL"))]
_NEEDS_PARAM = Annotated[list[str] | str, Field(description=_T.param("needs"))]
_BRIEF_PARAM = Annotated[str, Field(description=_T.param("brief"))]
_WAIT_ANCHOR_PARAM = Annotated[str, Field(description=_T.param("wait_anchor"))]
_PRIORITY_PARAM = Annotated[str, Field(description=_T.param("priority"))]
_DUE_PARAM = Annotated[str, Field(description=_T.param("due"))]
_HAPPENED_NEW_PARAM = Annotated[str, Field(description=_T.param("HAPPENED_NEW"))]      # create and update
