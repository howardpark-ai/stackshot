"""The sentences a notice to an agent says about who it is not for, in one place (service/audit_ticks.py, pane_recovery.py, runner.py).

An audit or recovery notice goes to a session that may act for any member, so it names "the item's member" on a board of several and the one member's name on a board of one
(model.member_word): the text is unchanged on a board of one."""
from __future__ import annotations

from stackshot.model import model as _model


def no_reply_owed() -> str:
    """The closing sentence of a stall or busy-stretch notice to the mover or a -main agent."""
    return f"No reply is owed to the audit; nothing here is for {_model.member_word()}."


def nothing_asked() -> str:
    """The closing sentence of a notice that asks the -main agent nothing."""
    return f"Nothing is asked of you and no reply is owed; nothing here is for {_model.member_word()}."


def stays_with(quiet: str) -> str:
    """What a fleet-recovery notice says of the item meanwhile: it stays with `quiet`, and nothing is for a member."""
    return f"The item stays with {quiet} meanwhile; nothing here is for {_model.member_word()}, and no reply is owed (put the result on the item)."


def sent_once() -> str:
    """The closing sentence of the notice that the minute set's runner has stalled."""
    return f"Sent once for this stall; nothing here is for {_model.member_word()} and no reply is owed."
