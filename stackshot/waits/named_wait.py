"""named_wait.py: whether the words of a free-text relay wait name a decision or an event the server could watch.

A relay wait ("news only the owner relays") ends on its ask_by day, or when an anchor scoped to the item catches the reply: nothing in the words themselves ends it. A wait on a decision or on an event
(an approval, a go-ahead, a merge, a release) must therefore name what it waits for in a form the server reads: `wait_kind="event", wait_event="item_answered <decision item>"` (the answer to a decision item),
`after=[item]` (an item's close), a fleet event (waits/event_waits.py) or a wait_anchor. Free words that only read like one are refused where the wait is saved (service/wait_gates.py).

Pure: stdlib only. The matcher is narrow on purpose (it judges words, not intent): a relay wait on a reply, a quote, a delivery or a person's news passes."""
from __future__ import annotations

import re

_WORDS = re.compile(
    r"\b(approv\w*|decid\w*|decision|go[- ]?ahead|sign(?:s|ed)?[- ]?off|green[- ]?light\w*|"
    r"(?:the )?(?:ok|okay)\b|answer\w*|picks?|chooses?|chosen|"
    r"merg\w*|releas\w*|goes live|go(?:es)? live|lands?|landed|ships?|shipped|closes|closed)\b", re.I)

HOW = ('name it so the server wakes the item: wait_kind="event", wait_event="item_answered <decision item id>" for the answer to a decision item; after=[<item id>] for the close of an item; '
       'a fleet event (pr_merged, pr_released, ...); or a wait_anchor on the anchor where it will be posted. If only a person can say and no item or anchor exists, ask it as a decision item '
       'and wait on its answer')


def reads_as_event(text: object) -> bool:
    """True when the words of a relay wait read as a decision or an event (an approval, a go, a merge, a release, an answer)."""
    return bool(_WORDS.search(str(text or "")))


def refusal(text: object) -> str:
    """The refusal of a relay wait whose words read as a decision or an event and name no item or anchor."""
    t = " ".join(str(text or "").split())
    t = t if len(t) <= 80 else t[:79] + "…"
    return (f"Refused: the relay wait {t!r} waits on a decision or an event but names none, so nothing could wake the item when it happens and it would sleep past it. Only a wait that "
            + HOW)
