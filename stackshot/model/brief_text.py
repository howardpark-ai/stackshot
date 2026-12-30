"""brief_text.py — the item's brief: the text its mover writes when it puts a decision to the owner, so he can decide from the item's panel without reading the whole item.

Not the `brief` tool (the board at a glance, web/tools/brief.py). This is the item field `metadata.brief`, read as `item.brief`.

It is one string of plain text, many lines, stored and shown as written. Its parts are labeled lines (LABELS): the question, the recommendation, what comes next once he answers, as a
real scenario, the risk when there is a real one, and the answer to a note of his (the mover's reply to a question or request he sent on the item, the latest one only). The parts an older brief also holds (FOLDED) are still read. A mover writes it in one go and a person can read it raw; the panel (ui/brief.py) draws each labeled part under
its own label and any other text as it is. At most MAX characters; this module is the one place that reads, cuts and measures it.

Required on a session's write that puts a decision or a step to the owner (owed, REFUSAL): a create or update through the tools that leaves an open item with a decision put to him (needs has
decision) or a step for him (state your-step, he is the mover) and no brief, and that sets it (the decision or step is new, or its ask, options or step text changes), is refused. A decision or step
already open keeps working: a write that leaves it alone is not refused (a decision with no brief is only hinted, hint). A later write that does not pass the
brief keeps it; clear_brief=true, or brief="none", removes it.
"""
from __future__ import annotations

import re
from typing import Any

from stackshot.model import draft as _draft
from stackshot.model import owner_steps as _hs
from stackshot.model import states as _states
from stackshot.model import steps as _steps
from stackshot.model.needs import _needs_of
from stackshot.core.text import one_line, text_or_empty
from stackshot.model.schema import Item
from stackshot.model.item import is_open, meta_of

MAX = 2000                                    # the characters a brief may hold
NONE = ("none", "clear", "-")                 # a whole value of these clears the field (brief="" is the default and means "not passed")
KEY = "brief"                                 # the item's metadata key

# The parts of a brief: (key, the label a mover writes). A new brief has Question, Recommendation, Next, Risk (only when there is a real one) and Answer. The FOLDED three are what an older brief also
# holds: still read, and drawn in a closed fold. Another word for a part is read as the part (ALIASES).
LABELS: tuple[tuple[str, str], ...] = (
    ("question", "Question"),
    ("recommendation", "Recommendation"),
    ("next", "Next"),
    ("risk", "Risk"),
    ("searched", "Searched"),
    ("now", "Now"),
    ("check", "How to check"),
    ("said", "First said"),
    ("answer", "Answer"),
)
FOLDED = ("now", "check", "said")
ALIASES = {"recommend": "recommendation", "after": "next", "later": "next", "before": "now", "today": "now", "how he can check": "check",
           "where first said": "said", "where he first said it": "said", "first said by him": "said",
           "now and after": "now", "now / after": "now", "before and after": "now"}      # the last three are the old combined part: a stored brief that has it shows its text as the Now part
_BY_WORD = {**{label.lower(): key for key, label in LABELS}, **ALIASES}
ANSWER = "answer"                             # the part that holds the mover's answer to his latest note


def answer_of(item: Item) -> str:
    """The text of the item's Answer part ("" when the brief has none); a brief that names the part twice reads as the two joined."""
    return "\n".join(v for k, v in parts(kept(item)) if k == ANSWER)


_LINE = re.compile(r"^\s*([A-Za-z][A-Za-z /]{1,30}?)\s*:\s*(.*)$")      # a line that may open a part: a short label, a colon, the rest of the line

HINT = ("\n(hint: this decision has no brief; pass brief=<question, recommendation, what comes next, and the risk when there is a real one> "
        "so he can decide from its panel; this is the item's brief, not the `brief` tool)")


def normalize(text: Any) -> str:
    """The brief as stored: its line breaks as \\n and its blank lines before and after dropped, nothing else touched."""
    t = str(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"(?:\n[ \t]*)+\Z", "", re.sub(r"\A(?:[ \t]*\n)+", "", t))


def is_clear(text: Any) -> bool:
    """Is the whole value one of none, clear or - (a clear)?"""
    return str(text or "").strip().lower() in NONE


def kept(item: Item) -> str:
    """The brief an item holds; "" when it has none."""
    v = (meta_of(item)).get(KEY)
    return text_or_empty(v)


def parts(text: str) -> list[tuple[str, str]]:
    """The brief cut into (key, text) pieces in the order written: a line that opens with one of the labels starts that part, and the lines under it belong to it until the next
    label. Text before the first label (or a brief with no label at all) is one piece with the key "". A label's own line keeps what follows its colon."""
    out: list[list[str]] = []
    for line in text.splitlines():
        m = _LINE.match(line)
        key = _BY_WORD.get(m.group(1).strip().lower()) if m else None
        if key:
            out.append([key, (m.group(2) if m else "").strip()])
        elif out:
            out[-1][1] += "\n" + line
        elif line.strip():
            out.append(["", line])
    return [(k, v.strip()) for k, v in out if v.strip()]


def folded_note(text: str) -> str:
    """The reply line of a write whose brief uses a part the panel folds away (FOLDED); "" when it uses none. A note: the brief is stored as written."""
    used = {k for k, _ in parts(text)}
    names = [label for key, label in LABELS if key in FOLDED and key in used]
    if not names:
        return ""
    return f"\n(note: the brief is stored as written, and his panel folds away {', '.join(names)}: a brief needs only Question, Recommendation, Next, Risk when there is a real one, and Answer)"


def hint(item: Item) -> str:
    """The one line a write's reply adds when the item is an open decision with no brief; "" otherwise (an item that is not put to him, a closed item, an item that has one)."""
    deciding = "decision" in [x.lower() for x in _needs_of(meta_of(item))]
    return HINT if is_open(item) and deciding and not kept(item) else ""


REFUSAL = ("Refused: {what} needs a brief, and this write leaves none. Add brief=<text> to this same call: labeled lines Question (what he is asked to decide or do), Recommendation, "
           "Next (what happens once he answers, with real names and numbers), Risk (only when there is a real one); at most {max} characters. It is the item's own field "
           "(not the `brief` tool); his panel shows it. Nothing was written. (To put nothing to him instead, clear the step or the decision in the same call.)")


CLEAR_NOTE = (" This write only clears the ask of a decision that is still open, which also leaves it with no brief: to drop the decision, change needs in the same call; "
              "to keep it, add the brief.")


def clears_ask(item: Item, was: Item | None) -> bool:
    """Does this write take the ask off a decision that had one (so a refusal for the brief reads as a clear, not as a new question)?"""
    return bool(was) and bool(str((meta_of(was)).get("ask") or "").strip()) and not str((meta_of(item)).get("ask") or "").strip()


def deciding(item: Item | None) -> bool:
    """Is this an open item that holds the owner's decision (needs has decision)?"""
    return bool(item) and is_open(item) and "decision" in [x.lower() for x in _needs_of(meta_of(item))]


def stepping(item: Item | None) -> bool:
    """Is this an open item that holds a step for the owner (state your-step, the owner as the mover, a step written)? A done or dropped step is not one: it is no longer the item's step."""
    return bool(item) and is_open(item) and _draft.owner_steps(item) and bool(_draft.clean((meta_of(item)).get("step")))


def _put(item: Item | None) -> tuple[Any, Any]:
    """What the item puts to him, as a write can change it: the decision's ask and options (None when it holds no decision) and the step's text (None when it holds no step of his)."""
    m = meta_of(item or {})
    return ((str(m.get("ask") or "").strip(), m.get("options")) if deciding(item) else None, str(m.get("step") or "").strip() if stepping(item) else None)


def what(item: Item) -> str:
    """The words for what the item puts to him, for the refusal."""
    return {(True, False): "a decision put to him", (False, True): "a step for him"}.get((deciding(item), stepping(item)), "a decision put to him and a step for him")


def put_anew(item: Item, was: Item | None = None) -> bool:
    """Does this write newly put something to the owner? The item as the write leaves it holds a decision put to him or a step for him (deciding, stepping), and the write sets it: it was not there
    before, or its ask, options or step text changes. What an open item already put to him that this write leaves alone is not new; a decision or step this write clears, a completed or dropped step
    and an item that puts nothing to him are not judged."""
    if not (deciding(item) or stepping(item)):
        return False
    now, before = _put(item), _put(was)
    return any(n is not None and n != b for n, b in zip(now, before))


def _lines_for_him(item: Item | None) -> set[str]:
    """The open lines of the checklist that are a member's (steps.is_his, or `you:` / "<owner> to …"), as their keys."""
    m = meta_of(item or {})
    return {_steps.key(x["text"]) for x in _steps.view(m, keeper=str(m.get("owner") or ""))
            if x["status"] == _steps.OPEN and (_steps.is_his(x["text"], unnamed_is_his=False) or _states.next_names_owner(x["text"]))}


def line_anew(item: Item, was: Item | None = None) -> bool:
    """Does this write put a new or reworded next line for a member on an item that is on their move (it holds a decision put to them or a step of theirs)? A line that stood already is not new, nor is the line the server
    keeps for the step or the ask (owner_steps.recorded): that one is judged as what it says (put_anew)."""
    return (deciding(item) or stepping(item)) and bool(_lines_for_him(item) - _lines_for_him(was) - {_steps.key(_hs.recorded(meta_of(item)))})


# A decision or a step a session puts to him names what it searched in his earlier answers and orders, and why none of it settles the matter (a Searched: part). The server cannot see that a search ran:
# it checks the part is there and has a minimum shape, and asks for the why in the refusal.
SEARCHED = "searched"
# The minimum shape: none found, or a place his earlier decisions are written (items, the search, a page, a timeline) named in SEARCHED_MIN_WORDS words or more.
# The line is written in English or Korean. An English word is whole when no letter or digit touches it, but a Korean particle may (\b would not do: Hangul is a word character).
# The Korean words are \uXXXX escapes, as elsewhere in this repo; they match with their endings attached.
_EN_HEAD, _EN_TAIL = r"(?<![^\W\uac00-\ud7a3])", r"(?![^\W\uac00-\ud7a3])"
_SEARCH_NAME = re.compile(_EN_HEAD + r"(?:items?|pages?|timelines?|search(?:es|ed)?)" + _EN_TAIL
                          + r"|\uac80\uc0c9|\ud56d\ubaa9|\uc544\uc774\ud15c|\ud398\uc774\uc9c0|\ud0c0\uc784\ub77c\uc778", re.I)      # search, item (two words for it), page, timeline
_NONE_FOUND = re.compile(
    _EN_HEAD + r"none found" + _EN_TAIL
    + r"|\uac80\uc0c9\s*\uacb0\uacfc(?:\ub294|\uac00|\ub3c4)?[\s:]*(?:\uc5c6|0\s*\uac74)"      # no search result, or 0 of them
    + r"|^\uacb0\uacfc(?:\ub294|\uac00|\ub3c4)?[\s:]*(?:\uc5c6\uc74c|0\s*\uac74)[\s.]*$"      # "no result" without the search word: only as the whole value
    + r"|\ucc3e\uc740\s*(?:\uac83|\uac8c|\uac74|\ubc14|\ub0b4\uc6a9|\uacb0\uc815|\ud56d\ubaa9)(?:\uc740|\ub294|\uc774|\ub3c4)?"
    + r"\s*(?:(?:\ud558\ub098|\ud55c\s*\uac74|\uc544\ubb34\uac83)\ub3c4\s*)?\uc5c6"      # nothing (not one decision or item) that was found
    + r"|(?<![\uac00-\ud7a3])\ubabb\s*\ucc3e(?!\uc544\s*[\ubcf4\ubd04\ubd05\ubd10\ubd24\ubcfc\ubcf8])"      # could not find (not: has not yet been able to look)
    + r"|\ucc3e\uc9c0(?:\ub294|\ub3c4)?\s*\ubabb"      # did not find
    + r"|\ucc3e\uc744\s*\uc218(?:\uac00|\ub294|\ub3c4)?\s*\uc5c6(?:\uc5c8|\uc74c)"      # could not be found
    + r"|\ubc1c\uacac(?:\ub41c|\ud55c)?\s*(?:\uac83|\ubc14|\uacb0\uc815|\ud56d\ubaa9)?(?:\uc740|\ub294|\uc774|\ub3c4)?\s*"
    + r"(?:\uc5c6|\uc548\s*\ub428|\ub418\uc9c0\s*\uc54a|\ud558\uc9c0\s*\ubabb|\ubabb\s*[\ud558\ud568\ud588\ud55c])",      # none discovered
    re.I)
SEARCHED_MIN_WORDS = 4                         # a value that names a search and what it found takes at least this many words
# A value that is only a nothing-found phrase (_NONE_FOUND) says not what was searched: before it at most "nothing at all", after it at most its own verb ending.
_BARE_BEFORE = re.compile(r"\W*(?:(?:\uc544\ubb34\uac83\ub3c4|\uc804\ud600)\W*)?")
_BARE_AFTER = re.compile(r"[\uac00-\ud7a3]*\W*")
SEARCHED_WANT = ("a Searched: line in the brief that names where you searched his earlier answers and orders (the board's items or search, a page, a timeline), what you found and why none of it settles this, e.g. "
                 "Searched: items and the timeline for \"export queue\", found one closed decision on the nightly run; it does not settle this because it is about the schedule, not the order")
SEARCHED_REFUSAL = ("Refused: {what} needs " + SEARCHED_WANT + ". {lacks} Add or fix it in the brief and send the whole call again, brief= and happened= included: a refused call keeps none of it. If an earlier answer or order of his already "
                    "settles it, put nothing to him and act on that. Nothing was written.")
SEARCHED_CITE = ("Refused: {what} asks a question that closed decision(s) {ids} may already have settled, and its Searched: line does not name {each}. Open {each} and name {each} in the Searched: line with what "
                 "it settled, e.g. Searched: {first} settles the order, so no new ask; or Searched: {first} does not settle this because ... . If one settles the question, raise no new ask. Nothing was written.")
SEARCHED_ALSO = " This call also needs " + SEARCHED_WANT + ". {lacks}"


def searched_lacks(text: str, bare_ok: bool = False) -> str:
    """What the brief's Searched part lacks of the minimum shape, as a sentence for the refusal; "" when it has it: it says nothing was found (not the bare "none found", in English or Korean, unless `bare_ok`), or it names a place searched (_SEARCH_NAME) in at least SEARCHED_MIN_WORDS words."""
    v = " ".join(t for k, t in parts(text) if k == SEARCHED).strip()
    if not v:
        return "The brief has no Searched: line with text after it (it starts its own line)."
    lacks, words = [], len(re.findall(r"\w+", v))
    if found := _NONE_FOUND.search(v):
        bare = _BARE_BEFORE.fullmatch(v[:found.start()]) and _BARE_AFTER.fullmatch(v[found.end():])
        return "Its Searched: line says nothing was found and not what was searched." if bare and not bare_ok else ""
    if not _SEARCH_NAME.search(v):
        lacks.append("names no place searched (write items, search, page or timeline)")
    if words < SEARCHED_MIN_WORDS:
        lacks.append(f"has {words} word{'' if words == 1 else 's'} of the {SEARCHED_MIN_WORDS} it needs to say what was found")
    return f"Its Searched: line {' and '.join(lacks)}." if lacks else ""


def searched_ok(text: str) -> bool:
    """Does the brief carry a Searched part of the minimum shape (searched_lacks)?"""
    return not searched_lacks(text)


def cited(text: str, gid: str) -> bool:
    """Does the Searched part name the item `gid` by its number (the digits of its id, as a whole number)?"""
    v = " ".join(t for k, t in parts(text) if k == SEARCHED)
    n = re.escape(str(gid)[1:] if str(gid)[:1].isalpha() else str(gid))
    return bool(re.search(rf"(?<![0-9]){n}(?![0-9])", v))


def decision_anew(item: Item, was: Item | None = None) -> bool:
    """Does this write newly put a decision to the owner (the item holds one as the write leaves it, and its ask or options are new or changed)? A step alone is not one."""
    now = _put(item)[0]
    return now is not None and now != _put(was)[0]


def owed(item: Item, was: Item | None = None) -> bool:
    """Does this write owe a brief? It newly puts something to the owner (put_anew) and the item has no brief (an old item is given its brief when someone next changes what it puts to him, never on an
    unrelated write)."""
    return not kept(item) and put_anew(item, was)


# ----------------------------------------------------------------------------- a step that changes over a brief written for the earlier one; one language for the step, his lines and the brief
STALE = ("Refused: the item's brief was written for an earlier step, and this write changes the step (or his next line) and leaves the brief as it is, so he would read the new step over the old brief. "
         "Fix it in this same call, either way: write a brief for the new step (brief=<text>), or clear the old one (clear_brief=true). Nothing was written.")


def _owner_next(item: Item | None) -> tuple[str, ...]:
    """The texts of the item's next lines that are his (model_guards.owner_next_lines), imported at call time: that module reads this one's neighbours."""
    from stackshot.model import model_guards as _mg
    return tuple(" ".join(t.split()) for _, t in _mg.owner_next_lines((meta_of(item or {})).get("next")))


def _step_text(item: Item | None) -> str:
    return one_line((meta_of(item or {})).get("step"))


def stale(item: Item, was: Item | None, touched: bool) -> bool:
    """Does this write leave the item's brief behind a step it changed? The item is open and holds a brief, the call passes none (`touched`: it sets or clears the brief), and the call changes the step
    text to another text or adds or rewrites a next line of his (a cleared step or line, and a line that leaves the list with the others as they were, are no new step). Nothing records which step a brief was written for, so a changed step is the whole rule: a write
    that leaves the step text as it was is never judged."""
    if touched or not is_open(item) or not kept(item):
        return False
    step, step_was = _step_text(item), _step_text(was)
    nxt, nxt_was = _owner_next(item), _owner_next(was)
    it = iter(nxt_was)
    taken_off = all(line in it for line in nxt)      # every line of his now is one of the old, in order (a line marked done or dropped left the list): no new step text
    return bool(step and step != step_was) or bool(nxt and not taken_off)


_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
_URL = re.compile(r"https?://\S+|\[[^\]]*\]\([^)]*\)")
_ID = re.compile(r"\b[\w-]*#\d+\b|#\d+")
_HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
_WORD = re.compile(r"(?<![\w./@#-])[A-Za-z][A-Za-z']+(?![\w@#/-]|\.\w)")      # a plain word: a machine name (box-a), a file, a tool name with a mark in it or an id is no word
_ENGLISH_WORDS = 2


def language_of(text: Any) -> str:
    """"Korean" when the text holds Hangul outside backtick spans, links and ids; "English" when it holds none and at least two plain Latin words; "" (neutral) otherwise, a text with no letters outside
    backticks and one of ASCII names and ids included."""
    t = _ID.sub(" ", _URL.sub(" ", _CODE.sub(" ", str(text or ""))))
    if _HANGUL.search(t):
        return "Korean"
    return "English" if len(_WORD.findall(t)) >= _ENGLISH_WORDS else ""


def language_note(item: Item, was: Item | None = None) -> str:
    """The reply line of a write on an open item whose step, next lines of his and brief are not all in one language (language_of; a neutral text agrees with any): which part is in which. Only a write that changes
    one of the three (`was`: the item before, none for a create). "" when they agree. A note, never a refusal."""
    if not is_open(item):
        return ""
    was = was or {}
    parts = [("the step", _step_text(item), _step_text(was)), ("his next line" if len(_owner_next(item)) < 2 else "his next lines", "\n".join(_owner_next(item)), "\n".join(_owner_next(was))), ("the brief", kept(item), kept(was))]
    if all(now == before for _, now, before in parts):
        return ""
    langs = [(name, language_of(now)) for name, now, _ in parts if now]
    langs = [(n, v) for n, v in langs if v]
    if len({v for _, v in langs}) < 2:
        return ""
    from stackshot.core import call_log as _calls
    from stackshot.core import config as _cfg
    line = (f"\n(note: {_cfg.owner()} reads one language, and these differ: {', '.join(f'{n} {"are" if n.endswith("lines") else "is"} {v}' for n, v in langs)}; write the step, his lines and the brief in the language he reads, "
            "so he does not read one over another; nothing was refused)")
    _calls.noted("language-mix")      # counted once the line is made (the call log tags the call, no text; `language` is the project-language note, field_gates)
    return line
