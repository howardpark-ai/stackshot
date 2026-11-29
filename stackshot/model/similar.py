"""similar.py: the create reply's similar-items note, as a rule: `_similar_note` (the reply line naming up to `_SIMILAR_MAX` existing items that look like the new one, "" when none does), with the score it ranks by
(`_similar_score`), the subject's words it compares (`_subject_words`) and the constants they read (`_SIMILAR_DAYS`, `_SIMILAR_MIN`, `_SIMILAR_MAX`, `_SIMILAR_STOP`).

The rule is pure: the caller hands it the stored items to compare with, the function that names an item's parent project and the time now. `service/create.py` reads the store, the anchors registry and the clock,
and keeps the note a note only: any failure there gives "" and the create stands."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any, Callable, Iterable

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model import item_project as _ip
from stackshot.model import title_label as _tl


# A create's reply lists the existing items closest to the new one (a create once duplicated an open item): a note, never a block.
# One pass over the stored items, no network, no model. A candidate is an open item or one completed within _SIMILAR_DAYS days; its score is
# the Dice overlap of the subjects' words (lowercased, a leading tag of title_label.prefixes(), short and filler words dropped, a plural folded)
# plus a bonus for the same project page (+0.10) or the same parent project (+0.05). Shown at _SIMILAR_MIN and above, and only when at least
# two words are shared (or both subjects are the same one word), so a lone common word never matches: 0.55 is four shared words
# of seven, or two of four with the project bonus, while an unrelated subject in the same project stays near 0.2-0.3.
_SIMILAR_DAYS = 14
_SIMILAR_MIN = 0.55
_SIMILAR_MAX = 3
_SIMILAR_STOP = frozenset("the and for with from into that this when then than not are was were has have its our your new add fix make use via per all any can will should "
                          "one two who how what why where which item board get set pick hold date result check".split())


def _subject_words(subject: str) -> frozenset[str]:
    s = _tl.bare(subject).lower().strip()      # every leading tag off, stacked ones too (title_label.bare), not just the first one a plain startswith caught
    out = set()
    for w in re.findall(r"\w+", s):
        if w.isascii() and len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]                     # a plural folds into its singular
        if w in _SIMILAR_STOP or (w.isascii() and len(w) <= 2):
            continue
        out.add(w)
    return frozenset(out)


# The description (goal bullets) is read too: two items that word one goal differently share few title words (an older one parked in another project was once missed). A text's words are those of the bare title and the
# first _TEXT_CHARS of the description, the goal label and a few bullet-opening words dropped. It matches only at _TEXT_SHARED shared words and a Dice overlap of _TEXT_MIN: a restatement of one goal
# in other words keeps about 0.4 and up, a different item in the same field about 0.25 and less, an unrelated one under 0.1.
_TEXT_CHARS = 700
_TEXT_SHARED = 4
_TEXT_MIN = 0.35
_COMMON_MIN_ITEMS = 3     # a word in half of the candidates (a quarter once there are 8 or more) is dropped from the comparison
_TEXT_STOP = frozenset("goal done today needs need still also only more each about there their they them been being does doing".split())


def _text_words(subject: str, description: str) -> frozenset[str]:
    return _subject_words(subject) | frozenset(w for w in _subject_words(str(description or "")[:_TEXT_CHARS]) if w not in _TEXT_STOP)


def _text_score(a: frozenset[str], b: frozenset[str]) -> float:
    shared = len(a & b)
    if shared < _TEXT_SHARED:
        return 0.0
    d = 2 * shared / (len(a) + len(b))
    return d if d >= _TEXT_MIN - 1e-9 else 0.0


def _similar_score(a: frozenset[str], b: frozenset[str], same_project: bool, same_parent: bool) -> float:
    shared = len(a & b)
    if not shared or (shared < 2 and a != b):
        return 0.0
    return 2 * shared / (len(a) + len(b)) + (0.10 if same_project else 0.05 if same_parent else 0.0)


def _similar_note(gid: str, subject: str, project: str, items: Iterable[tuple[str, dict[str, Any]]], parent_of: Callable[[str], str], now: float,
                   grp: Callable[[dict[str, Any]], str] | None = None, description: str = "", waiting: Callable[[dict[str, Any]], bool] | None = None) -> str:
    """The reply line for a create naming up to _SIMILAR_MAX existing items that look like the new one; "" when none passes. `items` is every stored item as (id, item), read when the loop
    reaches it (nothing is read for a subject with no words); `parent_of` names the project a project belongs to; `now` is the time the age of a completed item is counted from; `grp` is a
    candidate item's title as the line shows it, group and all, with no tag (anchors.group_title); the bare stored subject when not given.
    `description` is the new item's goal text, compared with each candidate's title and description in any project; `waiting` says whether the board shows a candidate as waiting: a match on such a parked item gets the stronger line."""
    words = _subject_words(subject)
    twords = _text_words(subject, description) if description else frozenset()
    if not words and len(twords) < _TEXT_SHARED:
        return ""
    mine_parent, rows, cands = parent_of(project), [], []
    for g, it in items:
        if g == gid:
            continue
        status = str(it.get("status") or "")
        if status != "open":
            try:
                closed = float(it.get("state_updated") or it.get("updated") or 0)
            except (TypeError, ValueError):
                closed = 0.0
            if status != "completed" or not closed or now - closed > _SIMILAR_DAYS * 86400:
                continue
        other = _ip.key_of(it.get("metadata") or {})
        score = _similar_score(words, _subject_words(str(it.get("subject") or "")), bool(project) and other == project, bool(other) and parent_of(other) == mine_parent)
        if score >= _SIMILAR_MIN - 1e-9:      # a float sum may land a hair under the bound it equals
            rows.append((score, g, it, status))
        elif twords:
            cands.append((g, it, status, _text_words(str(it.get("subject") or ""), it.get("description") or "")))
    if cands:
        # a word that most open items carry (the labels of the item form, a project's own name) says nothing of one goal: dropped from both sides once there are enough items to tell
        common = frozenset(w for w, n in Counter(w for c in cands for w in c[3]).items() if len(cands) >= _COMMON_MIN_ITEMS and n * (2 if len(cands) < 8 else 4) >= len(cands))
        for g, it, status, cw in cands:
            score = _text_score(twords - common, cw - common)
            if score:
                rows.append((score, g, it, status))
    out = []
    for score, g, it, status in rows:
        if score:
            try:
                parked = status == "open" and bool(waiting and waiting(it))
            except Exception:
                parked = False
            out.append((score, int(g[1:]) if g[1:].isdigit() else 0, g, it, "waiting" if parked else status))
    rows = sorted(out, key=lambda r: (-r[0], -r[1]))
    if not rows:
        return ""
    title = (lambda it_: grp(it_) if grp else _tl.bare(it_.get("subject")))
    shown = ", ".join(f'{_gh.shown(g)} "{" ".join(title(it_).split())[:90]}" [{st if st in ("open", "waiting") else "completed"}]' for _s, _n, g, it_, st in rows[:_SIMILAR_MAX])
    if any(r[4] == "waiting" for r in rows[:_SIMILAR_MAX]):
        return (f"\n(similar PARKED item, a waiting item may already carry this goal: {shown}; read it before working this one, then either supersede or complete one of the two, "
                f"or say in the new item why both stay)")
    return f"\n(similar items, check before working this one: {shown}; if one already carries this, update it and close the new one as superseded)"
