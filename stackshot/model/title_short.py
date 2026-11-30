"""title_short.py: a title is one short line, never a clipped one. The pure rules of it: what a cut looks like (`ends_cut`), the same text without its cut (`strip_cut`), a long text said short (`short`: whole clauses,
never a mark of a cut) and the title an item's own words give back for one that was stored cut (`restore`). No state, no config: the limit is the caller's."""
from __future__ import annotations

import re

CUT_MARKS = ("...", "…")      # what a clipped text ends in: three dots or the one ellipsis character
_TAIL = " \t,;:-—–(\"“`"      # what a cut leaves dangling after the last kept word
_ENDS_CUT = re.compile(r"(?:\.{3}|…)[\s\"')\]”]*$")
_DANGLING = frozenset("a an the of to for and or but with in on at by from that which is are was were not so as if then than into onto about via per its their his her our your my this these those be been being every each any some all no".split())
_BREAKS = (". ", "? ", "! ", "; ", ": ", " — ", " – ", " - ", ", ", " (")      # where a clause of a title ends, the sentence end first


def ends_cut(text: object) -> bool:
    """True when the text ends in a cut mark ("..." or the ellipsis character), a closing quote or bracket after it allowed."""
    return bool(_ENDS_CUT.search(str(text or "").rstrip()))


def _trim(text: str) -> str:
    """The text without a dangling tail: separators, then connecting words that cannot end a title ("... did, not" is "... did"), repeated."""
    t = text.strip()
    while True:
        t0 = t
        t = t.rstrip(_TAIL)
        head, _, last = t.rpartition(" ")
        if head and last.lower() in _DANGLING:
            t = head
        if t == t0:
            return t


def strip_cut(text: object) -> str:
    """One line without its cut: whitespace collapsed, the cut mark and what it leaves dangling taken off (the title as far as it was written)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    while ends_cut(t):
        t = _ENDS_CUT.sub("", t).rstrip()
    return _trim(t)


def short(text: object, limit: int) -> str:
    """The text as one line of at most `limit` characters (0 = no limit) that is whole, with no cut mark: a text that fits is kept (without a cut mark it carries); a longer one is said by its first clause that fits (to
    a sentence end, else a semicolon, colon, dash, comma or bracket), else by the words that fit with a dangling tail taken off (a single word too long for the line is cut in two, with no cut mark). "" when nothing is left."""
    t = strip_cut(text)
    if not limit or len(t) <= limit:
        return t
    floor = max(limit // 2, 12)      # a clause shorter than this says too little to be the title
    for brk in _BREAKS:
        i = t.rfind(brk, 0, limit + 1)
        while i > 0:
            head = _trim(t[:i + 1] if brk in ("? ", "! ") else t[:i])      # a question's or an exclamation's own mark stays on the clause
            if len(head) < floor:
                break
            if len(head) <= limit:
                return head
            i = t.rfind(brk, 0, i)
    room = t[:limit]
    words = _trim(room.rsplit(" ", 1)[0] if " " in room and t[limit] != " " else room)
    return words if len(words) >= floor else _trim(room)      # one unbroken word (a unit name, a path) too long for the line: its first characters, a title that says too little is no title


def restore(subject: object, description: object, full: object, limit: int) -> str:
    """The title for an item stored with a cut one, from its own words: the long form kept for it (`full`, a text that carries no cut) said short; else the description's first line when it opens with the very words
    the cut title kept (its `Goal:` label and bullet mark off), said short; else the cut title as far as it was written. "" when the item's words give nothing."""
    for long_form in (full,):
        if str(long_form or "").strip() and not ends_cut(long_form):
            return short(long_form, limit)
    kept = strip_cut(subject)
    tag = re.match(r"(?:\[[^\]]*\]\s*)+", kept)      # a leading tag an older title carries stays where it was
    pre, body = (tag.group(0), kept[tag.end():]) if tag else ("", kept)
    if not body.strip():
        return ""      # only a tag was left: no title
    first = next((ln for ln in str(description or "").splitlines() if ln.strip()), "")
    first = re.sub(r"^\s*[-*]\s*(?:goal\s*:\s*)?", "", first, flags=re.I).strip()
    probe = body.lower()[:30]
    if probe and len(body) >= 20 and first.lower().startswith(probe) and not ends_cut(first):
        return pre + short(first, max(limit - len(pre), 1) if limit else 0)
    out = short(kept, limit)
    return out if out[len(pre):].strip() else ""
