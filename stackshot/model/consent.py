"""consent.py — the consent record of a shared item that waits on a member's personal source (a pure module, no config and no store).

A shared board never reads a person's own account (mail, Drive, a Slack direct message). An item on it may still wait on one: the member's own personal board would read it and tell the item.
`metadata.consent` is where the item says what the member agreed to, so the item page and `get` show it. It holds six one-line fields and one optional marker, and nothing else:

    source     the personal source the item waits on, as the member names it ("the mail thread with the supplier")
    condition  what the wait is for ("a reply")
    item       the shared item the consent is for (its id as shown)
    member     who the source belongs to
    state      none (no consent given), asked (the member has not answered), A (the member's personal board watches the source and tells the item a verdict), B (no automatic watch: the member checks and tells the item by hand), declined, stopped (the member ended it)
    may_cross  none (a verdict only) or summary (a verdict and a short summary the member ticked); the summary tick is off unless the member sets it, and only under B
    offer      A, only when the member has a personal board the ask could offer; absent otherwise

No mail, Drive or message text is ever stored here: a field is one line of at most FIELD_MAX characters, a key outside the six is refused, and the record is shown as the fields themselves.
An absent key means no consent record; an item without it is drawn, and hashed (model/ask_ref.py), as it always was. Deciding (the answer step that sets `state`) is not in this module.
"""
from __future__ import annotations

from typing import Any

# The end of a refusal of a personal-source anchor on a shared board: what to do instead of anchoring.
SHARED_WAY_THROUGH = ('Do not anchor here: park the item with `until` and `wait_reason` (past 7 days also wait_kind="time" and wait_basis) and read the thread once at the wake, '
                      "or ask the member for the answer as the item's decision")

FIELD_MAX = 200
STATES = ("none", "asked", "A", "B", "declined", "stopped")
MAY_CROSS = ("none", "summary")
TEXT_FIELDS = ("source", "condition", "item", "member")
FIELDS = (*TEXT_FIELDS, "state", "may_cross")
OFFER = "offer"      # a seventh, optional field: "A" when the member's personal board can watch the source (the ask then offers A besides B); absent when only B is offered

FORM = ('consent={"source": "<the personal source>", "condition": "<what the wait is for>", "item": "<the shared item>", "member": "<whose source it is>", '
        f'"state": "{" | ".join(STATES)}", "may_cross": "{" | ".join(MAY_CROSS)}"}}, one line of at most {FIELD_MAX} characters in each text field and no content of the source in any')

# the words of a state, as `get` and the item page say them ({member} and {source} are filled in); web/i18n_catalog.json carries the same text under consent.state.*
STATE_TEXT = {
    "none": "no consent given",
    "asked": "asked of {member}, no answer yet",
    "A": "{member}'s personal board watches {source}",
    "B": "{member} checks {source} and tells the item by hand",
    "declined": "{member} declined",
    "stopped": "stopped by {member}",
}
SCOPE_TEXT = {"none": "a verdict only, no text and no summary crosses", "summary": "a verdict and a short summary the member ticked"}      # consent.scope.* in the catalog
NOT_WATCHED = "not watched: this board is shared and does not read a person's own account"      # wait.not_watched_consent
NOT_WATCHED_NONE = NOT_WATCHED + "; a member's personal board would have to tell the item"      # wait.not_watched (no consent record)
NOT_WATCHED_CHANNEL = "not watched: this board is shared and does not read a Slack channel directly"      # wait.not_watched_channel_consent
NOT_WATCHED_CHANNEL_NONE = NOT_WATCHED_CHANNEL + "; a member's personal board would have to tell the item"      # wait.not_watched_channel (no consent record)


def faults(v: Any) -> list[str]:
    """Why a consent value is refused, one phrase each: [] when it is a whole record."""
    if not isinstance(v, dict):
        return [f"consent is an object of {', '.join(FIELDS)}: {FORM}"]
    out = [f"consent has no {k}" for k in FIELDS if k not in v]
    out += [f"consent.{k} is not one of the fields {', '.join(FIELDS)}" for k in v if k not in FIELDS and k != OFFER]
    if OFFER in v and v[OFFER] != "A":
        out.append(f"consent.{OFFER} is A when the member's personal board can watch the source, and absent otherwise")
    for k in TEXT_FIELDS:
        x = v.get(k)
        if k not in v:
            continue
        if not isinstance(x, str) or not x.strip():
            out.append(f"consent.{k} is a line of text")
        elif "\n" in x or "\r" in x or len(x.strip()) > FIELD_MAX:
            out.append(f"consent.{k} is one line of at most {FIELD_MAX} characters: it names the source, it never holds its text")
    if "state" in v and v["state"] not in STATES:
        out.append(f"consent.state is one of {' | '.join(STATES)} (got {v['state']!r})")
    if "may_cross" in v and v["may_cross"] not in MAY_CROSS:
        out.append(f"consent.may_cross is one of {' | '.join(MAY_CROSS)} (got {v['may_cross']!r})")
    if v.get("may_cross") == "summary" and v.get("state") != "B":
        out.append("consent.may_cross is summary only when the state is B: nothing crosses before the member agrees, and a summary needs the member's tick")
    return out


def parse(v: Any) -> tuple[dict[str, str] | None, list[str]]:
    """consent as given → (the record to store, the faults); (None, []) when not passed."""
    if v is None:
        return None, []
    bad = faults(v)
    if bad:
        return None, [f"Refused: {w}" for w in bad]
    rec = {k: (v[k].strip() if k in TEXT_FIELDS else v[k]) for k in FIELDS}
    if OFFER in v:
        rec[OFFER] = v[OFFER]
    return rec, []


def of(meta: dict[str, Any] | None) -> dict[str, str] | None:
    """The consent record an item's metadata holds, as stored; None for none (a damaged record counts as none, so a page never shows what is not a whole record)."""
    raw = (meta or {}).get("consent")
    return parse(raw)[0] if raw is not None else None


def state_words(c: dict[str, str]) -> str:
    return STATE_TEXT[c["state"]].format(member=c["member"], source=c["source"])


def line(c: dict[str, str]) -> str:
    """get's `consent:` line: the state, what it is for and what may cross, no content."""
    return f"consent: {state_words(c)}; for {c['source']} ({c['condition']}) on {c['item']}; may cross: {SCOPE_TEXT[c['may_cross']]}"


def not_watched(c: dict[str, str] | None, channel: bool = False) -> str:
    """The reason a shared board does not watch a personal-source anchor: with no consent record it says a member's personal board would have to tell the item; with one it points at the consent.
    `channel`: every anchor the wait holds is a Slack channel, which the line names as such (a channel is no person's own account)."""
    base, none = (NOT_WATCHED_CHANNEL, NOT_WATCHED_CHANNEL_NONE) if channel else (NOT_WATCHED, NOT_WATCHED_NONE)
    return none if c is None else f"{base}; consent: {state_words(c)}"


def ref_part(meta: dict[str, Any] | None) -> list[str] | None:
    """What a consent adds to the reference of an item's open question (model/ask_ref.py): its six fields in order, then the offer marker only when the record carries it (so a record without one hashes as it always did); None when the item has none."""
    c = of(meta)
    return None if c is None else [c[k] for k in FIELDS] + ([c[OFFER]] if OFFER in c else [])
