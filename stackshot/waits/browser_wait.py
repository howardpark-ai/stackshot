"""browser_wait.py: a park, a wait or a hold is not set on a browser being connected.

A visual check of a frontend change runs headless on a server box (the repo's browser fixtures, a signed-in test user, 390 and 1280 px, light and dark). So a write
that sets a wait and gives, as the reason or the step, that a Chrome is not connected, a Chrome check or the like is refused, unless the same write says what a headless
try was and what it returned: `headless try: render-page <what you ran> failed at <its failing step text>`, at least HEADLESS_MIN characters after the colon.

`refusal(texts, sets_wait=...)` is the whole rule: the update tool (service/update.py `_update`) and the create tool (service/create.py `create_item`) call it, so every route
that writes an item goes through it. Only the texts of the write are read, never the stored item: an item already parked on such a reason is refused nothing until a write
sets a reason again."""
from __future__ import annotations

import re
from typing import Iterable

HEADLESS_MIN = 12          # non-space characters the `headless try:` marker needs after it

# The one place the pointer to the recipe is written; a change of the recipe's home is an edit of this line.
RECIPE_POINTER = "run `render-page <url|file>` for the headless render; if it fails, write `headless try: render-page <what you ran> failed at <its failing step text>`"

MARKER = "headless try:"

FORM = f"{MARKER} render-page <what you ran> failed at <its failing step text>"

REFUSAL = (
    "Refused: this write parks or holds the item on a Chrome (a browser being connected, a Chrome check). A visual check of a frontend change runs headless on a server box "
    "with the repo's browser fixtures and a signed-in test user, at 390 and 1280 px, in light and dark, so a Chrome being connected is not a reason to wait. "
    f"Do the headless render now and close on it; or, if it truly failed, a stated try lifts this refusal: write `{FORM}` in the reason (at least {HEADLESS_MIN} characters after the colon) "
    f"and send the call again. Pointer: {RECIPE_POINTER}.")

KO_CHROME = "".join(map(chr, (0xD06C, 0xB86C)))      # the Korean word for Chrome, written as code points: no file of the repository holds a Hangul letter
_RX_BROWSER = re.compile(r"chrome|" + KO_CHROME + r"|browser\s+(?:is\s+)?(?:not\s+|dis)?connected|browser\s+checks?", re.IGNORECASE)
_RX_TRY = re.compile(re.escape(MARKER) + r"(.*)", re.IGNORECASE | re.DOTALL)


def names_browser(text: str) -> bool:
    """Does the text name the browser, a Chrome, as what is waited for?"""
    return bool(_RX_BROWSER.search(text or ""))


def states_try(text: str) -> bool:
    """Does the text carry the marker with at least HEADLESS_MIN non-space characters after it?"""
    return any(len(re.sub(r"\s+", "", m.group(1))) >= HEADLESS_MIN for m in _RX_TRY.finditer(text or ""))


def refusal(texts: Iterable[str], *, sets_wait: bool, skip: Iterable[str] = ()) -> str:
    """The refusal ("" when the write may go through). `texts` = the reason and step text of the write; `sets_wait` = the write sets a park, a wait or a hold; `skip` = texts the item
    already stores (a re-sent one is no new reason)."""
    if not sets_wait:
        return ""
    same = {" ".join(str(s or "").split()).lower() for s in skip if str(s or "").strip()}
    mine = [str(t) for t in texts if str(t or "").strip() and " ".join(str(t).split()).lower() not in same]
    if not any(names_browser(t) for t in mine) or any(states_try(t) for t in mine):
        return ""
    return REFUSAL
