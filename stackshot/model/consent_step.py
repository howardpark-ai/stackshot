"""consent_step.py: the consent decision step of a shared item that waits on a member's personal source (pure functions on an item's metadata, no config and no store).

The step is the member's own, asked while the item keeps waiting: an item that waits cannot hold a needs=decision (model.derive lets the wait win), so the question is not stored as an ask. It is
derived from `metadata.consent` while its state is `asked` (model/consent.py): `ask_line` and `options` are what the member's Home row and the item page draw, and the member's answer is one of the
labels below (A only when the record carries the offer marker, which `settle` sets when the member has a personal board). The step also stands as an ordinary `<member>:` line of the item's checklist (`metadata.consent_step` records its text, the one thing that tells it from a line a session wrote), so
it is on the item where a session reads it; the answer ticks it, and an item that closes drops it.

  A         the member's personal board watches the source and tells the item a verdict (stage 3's `consent-verdict`): `consent.state` A, `may_cross` none; offered only to a member with a personal board
  B         the member checks the source by hand and tells the item (no automatic watching: that is a later stage): `consent.state` B, `may_cross` none
  Decline   no consent: `consent.state` declined, the item stays unwatched

The answer writes the six fields of model/consent.py and nothing the source holds."""
from __future__ import annotations

from typing import Any

from stackshot.model import consent as _consent
from stackshot.model import model as _model
from stackshot.model import nextlines as _nl
from stackshot.model import owner_steps as _hs
from stackshot.model import steps as _steps
from stackshot.core.text import one_line

KEY = "consent_step"                  # metadata: the text of the checklist line this step made, while it is open
LABEL_A = "My personal board watches"
LABEL_B = "I check by hand"
LABEL_NO = "Decline"
LABELS = {LABEL_A: "A", LABEL_B: "B", LABEL_NO: "declined"}
_CONDITION_MAX = 60
ASK_OPENER = "Decide: whether you check "      # how the stored question begins, in English: what tells a recorded consent question from any other (the page draws it from the string table, web/consent_words.py)


def asking(meta: dict[str, Any] | None) -> dict[str, str] | None:
    """The consent record of an item whose member has not answered yet (state `asked`), else None."""
    c = _consent.of(meta)
    return c if c is not None and c["state"] == "asked" else None


def asks(meta: dict[str, Any] | None, viewer: str = "") -> bool:
    """Is the step open for `viewer` (any viewer when none is named)? The member it asks is the item's member at the time of the ask (consent.member)."""
    c = asking(meta)
    return c is not None and (not viewer or _model.names_member(c["member"], viewer))


def source_words(anchor: str) -> str:
    """The personal source an anchor id reads, as the member names it."""
    a = str(anchor or "")
    if a.startswith("gmail:"):
        return "the mail thread"
    if a.startswith("drive:"):
        return "the Drive file"
    if a.startswith("github:"):
        return "the repo notifications"
    return "the Slack direct message"


def is_ask(ask: Any) -> bool:
    """Is this stored ask line the consent question (as ask_line words it)?"""
    return str(ask or "").startswith(ASK_OPENER)


def short_condition(c: dict[str, str]) -> str:
    """The condition as the question names it: cut at 60 characters."""
    return c["condition"] if len(c["condition"]) <= _CONDITION_MAX else c["condition"][:_CONDITION_MAX - 1].rstrip() + "…"


def offers_a(c: dict[str, str] | None) -> bool:
    """Does the question offer state A (the record carries the offer marker)?"""
    return c is not None and c.get(_consent.OFFER) == "A"


def ask_line(c: dict[str, str]) -> str:
    """The question the member is asked, in the board's ask form (Decide, Recommend, Stakes, By), in English: the wording the answer record keeps. A page draws the same question from the string table in the
    reader's language (web/consent_words.py), whose English is this text (the consent scenario checks they agree)."""
    if offers_a(c):
        return (f"{ASK_OPENER}{c['source']} yourself and tell this item when it has {short_condition(c)}, or your personal board watches it and tells the item · Recommend: your personal board watches · "
                "Stakes: this board never reads your account, and nothing from it is stored here · By: when you next open this item")
    return (f"{ASK_OPENER}{c['source']} yourself and tell this item when it has {short_condition(c)} · Recommend: yes, check by hand (you have no personal board, so it is the only way) · "
            "Stakes: this board never reads your account, and nothing from it is stored here · By: when you next open this item")


def step_text(c: dict[str, str]) -> str:
    return f"{c['member']}: tell the item whether you check {c['source']} by hand ({c['condition']})"[:_consent.FIELD_MAX]


def new_record(gid: str, member: str, anchor: str, event: str, offer_a: bool = False) -> dict[str, str]:
    """The record of a new ask; `offer_a` (the member has a personal board) adds the offer marker, which is the only thing that lets the member answer A."""
    cond = one_line(event)[:_CONDITION_MAX] or "a change"
    rec = {"source": source_words(anchor), "condition": cond, "item": str(gid), "member": member, "state": "asked", "may_cross": "none"}
    if offer_a:
        rec[_consent.OFFER] = "A"
    return rec


def _add_step(meta: dict[str, Any], want: str, keeper: str, writer: str) -> None:
    cl = _steps.view(meta, keeper=keeper)
    if not _hs._same(cl, want, alike=False):
        _nl.append(meta, want, writer, keeper)
        cl.append({"text": want, "status": _steps.OPEN, "by": "", "at": 0})
        _hs._put_steps(meta, cl)
    meta[KEY] = want


def _end_step(meta: dict[str, Any], keeper: str, status: str, by: str, at: float, answer: str = "") -> None:
    rec = _steps.clean(meta.get(KEY))
    cl = _steps.view(meta, keeper=keeper)
    idx = _hs._same(cl, rec, alike=False) if rec else []
    if idx:
        was = [cl[i] for i in idx]
        _hs._mark(cl, idx, status, by, at, answer)
        _steps.unline(meta, was, keeper)
        _hs._put_steps(meta, cl)
    meta.pop(KEY, None)


def ask(meta: dict[str, Any], record: dict[str, str], writer: str) -> None:
    """Make the step: the consent record (state asked) and the member's open line on the checklist."""
    meta["consent"] = record
    _add_step(meta, step_text(record), str(meta.get("owner") or ""), writer)


def answer(meta: dict[str, Any], label: str, by: str, at: float) -> str:
    """The member's answer: the consent state follows the label, the step is ticked with it. → the new state ("" when the item is not asking, the label is none of the options, or it is A and the record does not offer it)."""
    c = asking(meta)
    if c is None or label not in LABELS or (LABELS[label] == "A" and not offers_a(c)):
        return ""
    meta["consent"] = {**c, "state": LABELS[label], "may_cross": "none"}
    _end_step(meta, str(meta.get("owner") or ""), _steps.DONE, by, at, label)
    return LABELS[label]


def close(meta: dict[str, Any], by: str, at: float) -> str:
    """The item closed: a consent that was asked or given ends (state stopped) and an open step goes. → the state it left, "" when there was nothing to end."""
    c = _consent.of(meta)
    if c is None or c["state"] not in ("asked", "A", "B"):
        return ""
    meta["consent"] = {**c, "state": "stopped", "may_cross": "none"}
    _end_step(meta, str(meta.get("owner") or ""), _steps.DROPPED, by, at)
    return c["state"]
