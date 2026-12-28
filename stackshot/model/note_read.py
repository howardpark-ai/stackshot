"""note_read.py — what the owner's typed words say, read by the server so it can apply them (a pure module, no config and no store).

The owner's note box on a step (the Send note button) takes a note. Two kinds of note say what the owner did or will do, and the server applies them itself instead of leaving the session that takes the item to
read them:

  done   the whole note says he did the step ("ran it", "done", "I did it"; "I ran it and will check tomorrow" too, which ticks and holds nothing): his step is ticked as a Done ticks it. A
         bare imperative ("run it") is no `done`. A note that goes on to say more ("ran it but it says forbidden"), asks something ("did it work?") or says he did not ("didn't run it") is no `done`:
         it goes to the session to judge, as before.
  until  the note is a first-person future with a later time ("I'll do it tomorrow evening", "I will look at it next week", "I'm going to do it in 3 days", "I'll do it on Friday"): the item goes on hold
         until then, with his words behind the wake (the hold and wake machinery is the answer path's own: a park). Anything else is no `until`: a note that asks something, speaks of a past time, is
         negated ("not tomorrow", "can't do it tomorrow"), is a deadline ("by tomorrow evening", "need this by next week"), says "go ahead", is conditional ("if", "unless", "maybe"), does the step now ("I'll do it now, then check tomorrow"), is no action of the step ("I'll let you know tomorrow", "I'll be traveling tomorrow") or names no time cue.
         A Korean note counts too (`_until_ko`): a park word (parking, putting off, on hold) with exactly one day cue (today/tomorrow/the day after, a weekday, next week's weekday, M month D day) and an optional
         time ("Monday 10 am, park until then"; am/pm or a 24-hour hour; a weekday that is today with its time past means next week); a question (with or without a mark), a negation or cancel, a past tense, a condition or no day cue is no `until`, and a note it does not claim is read by the English rules as before.

One more kind of note does not say the step was done, so the server ticks nothing on it and the session that takes the item judges it: a note that only asks (`asks_only`: clear question words,
with or without a mark, and nothing reported beside them). A question mark alone is not enough: a note that reports a result and ends in one ticks.

`read(text, now, parse_date)` answers {"done": bool, "until": ""}; `until` is YYYY-MM-DDTHH:MM (a day alone gets 09:00, a part of the day its hour). `parse_date(text, today)` is
watchers.parse_date, passed in so this module needs no config. In doubt nothing is found: a note the server does not read is a note the session judges, which is today's behaviour.

A question. Words he typed with no option picked (an answer in the box, a comment) that are nothing but a question are no call of his (`is_question`): the answer path records them as a comment marked
`question`, and the decision is not asked again until the item's description has been rewritten (`question_fields`, `answered_on_item`; service/gates.py `gate_decision_again`). Only the server writes that
mark, on a record only the server writes (metadata.answers). In doubt the words are no question: they stay the decision they would otherwise be.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from typing import Any, Callable, Iterable

ASK_MARKS = ("?", chr(0xFF1F))      # the question mark and its full-width form (the router reads a notice that asks something by the same two)
_CLOSERS = "\"')]}*_`" + chr(0x201D) + chr(0x2019) + chr(0xFF09) + chr(0x300D)      # what may follow a sentence's last mark
_EA_MARKS = chr(0x3002) + chr(0xFF01) + chr(0xFF1F)      # the East Asian full stop, exclamation and question marks: a sentence ends at one with no space after
_ELLIPSIS = chr(0x2026)
_SENTENCE_RX = re.compile(      # where one sentence ends: a mark or an ellipsis and a space, an East Asian mark, a line end; with no space, an ellipsis before a letter, a full stop between two lower-case letters and a capital, or one before a letter outside ASCII (before a lower-case letter it may be a file name or a web address)
    rf"(?<=[.!?{_ELLIPSIS}])[\"'{chr(0x201D)}{chr(0x2019)})\]]*\s+|(?<=[{_EA_MARKS}])|\n+"
    rf"|(?<={_ELLIPSIS})(?=[^\W\d_])|(?<=\.\.\.)(?=[^\W\d_])|(?<=[a-z]{{2}}\.)(?=[A-Z])|(?<=\.)(?=[^\W\d_a-zA-Z])")
_JOINED_RX = re.compile(r";|\s--?\s|\s–\s|—")      # a semicolon or a dash may join a statement to a question inside one sentence

_DONE_VERBS = r"(?:ran|did|done|finished|completed|executed|applied|deleted|merged|pasted|posted|sent)"      # no bare "run": "run it" asks for the step, it does not say it was done
_DONE_RX = re.compile(
    rf"^\W*(?:(?:ok(?:ay)?|yes|yep|yeah)\W+)?(?:(?:i(?:'ve|’ve| have| just)?\s+)?{_DONE_VERBS}|i(?:'ve|’ve| have)\s+run)\b"
    r"(?:\s+(?:it|them|that|this|both|those|these|all(?:\s+of\s+(?:it|them))?))?"
    r"(?:\s+(?:already|now|just now|earlier|today|successfully|a (?:minute|moment) ago))*"
    r"(?:\s*(?:,|and|then|;)\s*(?:i\s*)?(?:will|'ll|’ll|am going to|'m going to|’m going to)\s+(?:check|look|verify|see|confirm|report|tell you|let you know|follow up|test)\b[^?!.]*)?\W*$", re.I)      # "ran it and will check tomorrow": done, and no hold
_DONE_ITS_RX = re.compile(r"^\W*(?:it(?:'s|’s| is)|that(?:'s|’s| is)|all)\s+(?:all\s+)?done\W*$", re.I)
_CUE_RX = re.compile(
    r"\b(?:tomorrow|tonight|next week|this (?:evening|afternoon|morning|weekend)|next (?:mon|tues|wednes|thurs|fri|satur|sun)day|on (?:mon|tues|wednes|thurs|fri|satur|sun)day"
    r"|in\s+\d{1,3}\s+(?:days?|weeks?|hours?)|\d{4}-\d{2}-\d{2})\b", re.I)
_FUTURE_RX = re.compile(      # a first-person future at the start of the note: "I will …", "I'll …", "I'm going to …", "we will …"
    r"^\W*(?:(?:ok(?:ay)?|yes|yep|yeah|sure|thanks?|thank you)\W+)*(?:i|we)(?:\s+will|\s*'ll|\s*’ll|\s+am\s+going\s+to|\s*'m\s+going\s+to|\s*’m\s+going\s+to|\s+plan\s+to|\s+am\s+planning\s+to)\b", re.I)
_NEG_RX = re.compile(r"\b(?:not|never|no|can['’]?t|cannot|can\s+not|won['’]?t|don['’]?t|doesn['’]?t|didn['’]?t|isn['’]?t|unable|without|except|instead)\b|n['’]t\b", re.I)
_DEADLINE_RX = re.compile(r"\b(?:by|before|due|deadline|within|no later than|at the latest|need(?:s|ed)?\s+(?:this|it|that)|go ahead|proceed|carry on)\b", re.I)
_NOW_RX = re.compile(r"\b(?:now|today|right away|right now|straight away|immediately|this (?:minute|moment)|asap)\b", re.I)      # the action is for now, the later time is only a follow-up
_NONACT_RX = re.compile(r"\b(?:let (?:you|us|me) know|get back to you|update you|tell you|report back|travel\w*|out of (?:the )?office|ooo|vacation|holiday|on leave|away|sick|unavailable|offline)\b", re.I)      # a later time that is not the step being done
_COND_RX = re.compile(r"\b(?:if|unless|maybe|perhaps|might|depends?|assuming|provided)\b", re.I)
_PAST_RX = re.compile(r"\b(?:yesterday|last night|last week|earlier|already|ago)\b", re.I)
_PARTS = (("morning", "09:00"), ("afternoon", "14:00"), ("evening", "19:00"), ("night", "21:00"), ("noon", "12:00"))
_TEXT_MAX = 240          # a longer note is a message to read, not a one-line statement of when

# Korean park notes ("Monday 10 am, park it until then"). Hangul is written as \uXXXX escapes, as elsewhere in this repo. A note is read only when it has a park word AND exactly one day cue; a question, a negation, a past tense,
# a condition or a note with no day cue is no `until` (in doubt nothing is found).
_KO_HANGUL_RX = re.compile(r"[\uac00-\ud7a3]")
_KO_PARK_RX = re.compile(r"\ud30c\ud0b9|\ubbf8\ub904|\ubbf8\ub8e8|\ubcf4\ub958")      # parking, putting off (and its forms), on hold
_KO_STOP_RX = re.compile(      # a negation or a cancel (do not, stop, no need, can't, not), a past tense, a condition, an earlier time, a question with no mark (-kka, -nayo, -jyo; the kka of the word for 'until' is no question), a question with no mark (-kka, -nayo, -jyo; the -kka of the word for 'until' is no question)
    r"\ud558\uc9c0\s*\ub9c8|\uc9c0\s*\ub9c8|\ub9d0\uc544|\ub9d0\uace0|\ub9d0\ub77c|\uc548\s*\ud574|\uc548\s*\ub3fc|\uc548\s*\ub428|\uc54a|\ucde8\uc18c|\ubabb|\uc544\ub2c8|\uae08\uc9c0|\ud544\uc694\s*\uc5c6|\uc5c6\uc774"
    r"|\ud588|\uc558|\uc5c8|\ub1a8|\uc5b4\uc81c|\uc9c0\ub09c|\uc774\ubbf8|\ubc29\uae08|\ub9cc\uc57d|\ud639\uc2dc|\uba74"
    r"|\uae4c(?!\uc9c0)|\ub098\uc694|\uc8e0")
_KO_TIME_RX = re.compile(r"(?:(\uc624\uc804|\uc624\ud6c4|\uc544\uce68|\uc800\ub141|\ub0ae|\ubc24)\s*)?(\d{1,2})\s*\uc2dc(?:\s*(?:(\ubc18)|(\d{1,2})\s*\ubd84))?")      # (am/pm/morning/evening/day/night) N o'clock (half | M minutes)
_KO_DATE_RX = re.compile(r"(\d{1,2})\s*\uc6d4\s*(\d{1,2})\s*\uc77c")      # M month D day
_KO_REL_RX = re.compile(r"\uc624\ub298|\ub0b4\uc77c|\ubaa8\ub808|\uae00\ud53c")      # today, tomorrow, the day after, in three days
_KO_REL_DAYS = {"\uc624\ub298": 0, "\ub0b4\uc77c": 1, "\ubaa8\ub808": 2, "\uae00\ud53c": 3}
_KO_WEEKDAY_RX = re.compile(r"(\ub2e4\uc74c\s*\uc8fc|\uc774\ubc88\s*\uc8fc)?\s*([\uc6d4\ud654\uc218\ubaa9\uae08\ud1a0\uc77c])\s*\uc694\uc77c")      # (next week | this week) weekday
_KO_WEEKDAYS = "\uc6d4\ud654\uc218\ubaa9\uae08\ud1a0\uc77c"      # Monday first, as date.weekday()

_KO_WH_RX = re.compile(r"\ubb58|\ubb50|\ubb34\uc5c7|\ubb34\uc2a8|\uc5b4\ub514|\uc5b4\ub5bb\uac8c|\uc5b4\ub5a1|\uc65c|\uc5b4\ub290|\uc5b4\ub5a4|\ub204\uad6c|\ub204\uac00|\uc5b8\uc81c|\uba87")      # what, where, how, why, which, who, when, how many
_KO_ASK_END_RX = re.compile(r"(?:\uac70\uc57c|\uac70\uc608\uc694|\uac70\uc5d0\uc694|\uac70\uc8e0|\uac70\uc9c0|\uac74\uac00|\uac74\uac00\uc694|\uae4c|\uae4c\uc694|\ub0d0|\ub098\uc694|\uac00\uc694|(?:\ubb50|\uc5b4\ub514|\uc65c|\ub204\uad6c|\uc5b8\uc81c)(?:\uc57c|\uc9c0|\uc608\uc694|\uc5d0\uc694|\uc8e0))$")      # an ending that asks with no mark
_KO_YESNO_END_RX = re.compile(r"(?:\ub098\uc694|\uae4c|\uae4c\uc694|\uac74\uac00|\uac74\uac00\uc694|\uac00\uc694)$")      # an ending that asks once it has a mark
_KO_NOTICE_END_RX = re.compile(r"\ub124\uc694?\W*$")      # the ending of someone noticing a result, mark or no mark
_KO_COMPANION_RX = re.compile(      # said beside a question and reporting nothing: explain, tell me, I don't know, I don't follow
    r"^(?:\S+\s+){0,2}?(?:\uc124\uba85\ud574\s*(?:\uc918|\uc8fc\uc138\uc694|\uc904\ub798)(?:\uc694)?|\uc54c\ub824\s*(?:\uc918|\uc8fc\uc138\uc694|\uc904\ub798)(?:\uc694)?|\ubaa8\ub974\uaca0(?:\uc5b4|\uc5b4\uc694|\ub294\ub370|\ub124|\ub124\uc694)?|\uc774\ud574\uac00?\s*(?:\uc548\s*(?:\ub3fc|\ub3fc\uc694|\uac00|\uac00\uc694|\ub428)))\W*$")
_EN_WH = r"(?:what|which|where|how|why|who|when)"
_EN_OPENER_RX = re.compile(r"^\W*(?:(?:ok(?:ay)?|so|and|but|wait|sorry|um+|hm+|hey|also)\b\W*)*", re.I)
_EN_ASK_RX = re.compile(      # asks with or without a mark: "what do you mean", "which file should I open", "where is it"
    rf"^{_EN_WH}(?:(?:\s+\w+){{0,2}}?\s+(?:do|does|should|shall|can|could|would|am|must)\s+(?:i|you|we)\b|(?:['\u2019]s|\s+(?:is|are))\s+(?:it|this|that|the)\b)", re.I)
_EN_MARKED_RX = re.compile(      # asks once it has a mark
    rf"^{_EN_WH}\b|^(?:do|does|did|is|are|am|can|could|should|shall|will|would|may)\s+(?:i|you|we|it|this|that|they|there|the)\b(?!\s*[,;:])|\bwhat\W*$", re.I)
_EN_COMPANION_RX = re.compile(
    r"^(?:i\s+(?:don['\u2019]?t|do\s+not|can['\u2019]?t)\s+(?:get|understand|follow|know|see)(?:\s+(?:it|this|that|why|how))?|(?:please\s+)?explain(?:\s+(?:it|this|that))?|i['\u2019]?m\s+(?:lost|confused))\W*$", re.I)

def _ko_hour(m: re.Match) -> tuple[int, int] | None:
    mark, h, mins = m[1] or "", int(m[2]), 30 if m[3] else int(m[4] or 0)
    if h > 24 or mins > 59:
        return None
    if mark in ("\uc624\uc804", "\uc544\uce68"):
        h = h % 12 if h <= 12 else -1
    elif mark in ("\uc624\ud6c4", "\uc800\ub141", "\ub0ae"):
        h = h % 12 + 12 if h <= 12 else -1
    elif mark == "\ubc24":
        h = h + 12 if 6 <= h <= 11 else -1      # night 12 is midnight: that is no day to read
    elif not 8 <= h <= 23:      # a bare hour is read as typed (24-hour) only where it is plainly a day hour
        h = -1
    return (h, mins) if 0 <= h <= 23 else None


def _until_ko(t: str, now: dt.datetime) -> str:
    """The later time a Korean park note names ("" when none): a park word and exactly one day cue, no question, negation, past tense or condition."""
    if "?" in t or chr(0xFF1F) in t or not _KO_PARK_RX.search(t) or _KO_STOP_RX.search(t):
        return ""
    today = now.date()
    cues: list[dt.date | None] = []      # None: a cue whose day is no later day (or is unreadable): the note is no `until`
    tm = _KO_TIME_RX.search(t)
    hm = _ko_hour(tm) if tm else None
    if tm and not hm:
        return ""
    def at(d: dt.date) -> dt.datetime:
        return dt.datetime.combine(d, dt.time(*(hm or (9, 0))), tzinfo=now.tzinfo)
    for m in _KO_REL_RX.finditer(t):
        cues.append(today + dt.timedelta(days=_KO_REL_DAYS[m[0]]))
    for m in _KO_DATE_RX.finditer(t):
        cand = None
        for year in (today.year, today.year + 1):
            try:
                d = dt.date(year, int(m[1]), int(m[2]))
            except ValueError:
                continue
            if at(d) > now:
                cand = d
                break
        cues.append(cand)
    for m in _KO_WEEKDAY_RX.finditer(t):
        wd = _KO_WEEKDAYS.index(m[2])
        if m[1] and m[1].startswith("\ub2e4\uc74c"):      # next week: that weekday of the week after this one
            cues.append(today - dt.timedelta(days=today.weekday()) + dt.timedelta(days=7 + wd))
            continue
        d = today + dt.timedelta(days=(wd - today.weekday()) % 7)
        cues.append(d if at(d) > now else d + dt.timedelta(days=7))      # a weekday that is today with its time past is next week's
    if len(cues) != 1 or cues[0] is None:
        return ""
    when = at(cues[0])
    return when.strftime("%Y-%m-%dT%H:%M") if when > now else ""


def is_question(text: str, takes_stance: Callable[[str], bool], option_names: Iterable[str] = ()) -> bool:
    """The words are nothing but a question: every sentence ends in a question mark. They are not when they open with a yes or a no (`takes_stance`, ask_read.recommend_stance, passed in so this module
    needs no config) or with one of `option_names` set off by a comma, a colon or a bracket, or when a semicolon or a dash joins two parts: each of these may say what he decided beside what he asks."""
    t = str(text or "").strip()
    if not t or takes_stance(t) or _JOINED_RX.search(t):
        return False
    names = "|".join(re.escape(n.strip()) for n in option_names if n and n.strip())
    if names and re.match(rf"\W*(?:option\s+)?(?:{names})\s*[,:)]", t, re.I):
        return False
    parts = [p for p in (x.strip().rstrip(_CLOSERS) for x in _SENTENCE_RX.split(t)) if p]
    return bool(parts) and all(p.endswith(ASK_MARKS) for p in parts)


def _description_mark(description: Any) -> str:
    """A short digest of a description's words (a change of spacing or line breaks alone changes nothing)."""
    return hashlib.sha256(" ".join(str(description or "").split()).encode("utf-8", "replace")).hexdigest()[:16]


def question_fields(description: Any) -> dict[str, Any]:
    """What an answer record that is a question carries beside his words: the mark, and the item's description as it stood when he asked (its digest)."""
    return {"question": True, "description_at": _description_mark(description)}


def answered_on_item(rec: dict[str, Any], description: Any) -> bool:
    """Has the question on this record been answered on the item: is the description another one than the one he asked under?"""
    return rec.get("description_at") != _description_mark(description)


def is_done(text: str) -> bool:
    """The whole note says he did the step."""
    t = " ".join(str(text or "").split())
    return bool(t) and len(t) <= 80 and "?" not in t and bool(_DONE_RX.match(t) or _DONE_ITS_RX.match(t))


def _part(low: str) -> str:
    for word, hhmm in _PARTS:
        if re.search(rf"\b{word}\b", low):
            return hhmm
    return ""


def until(text: str, now: dt.datetime, parse_date: Callable[[str, dt.date], str]) -> str:
    """The later time the note names, "" when it is not a first-person future with one: it names none, asks something, speaks of the past, is negated, is a deadline, says "go ahead" or is conditional."""
    t = " ".join(str(text or "").split())
    low = t.lower()
    if t and len(t) <= _TEXT_MAX and _KO_HANGUL_RX.search(t) and (ko := _until_ko(t, now)):      # a Korean park note: its own reading; a note it does not claim goes on to the English gate below, as before
        return ko
    if not t or len(t) > _TEXT_MAX or "?" in t or _PAST_RX.search(t) or is_done(t) or not _CUE_RX.search(t):
        return ""
    if not _FUTURE_RX.search(t) or _NEG_RX.search(t) or _DEADLINE_RX.search(t) or _COND_RX.search(t) or _NOW_RX.search(t) or _NONACT_RX.search(t):
        return ""
    stamp = lambda d: d.strftime("%Y-%m-%dT%H:%M")
    if m := re.search(r"\bin\s+(\d{1,3})\s+hours?\b", low):
        return stamp(now + dt.timedelta(hours=int(m[1])))
    if re.search(r"\btonight\b|\bthis (?:evening|afternoon)\b", low):      # today at the part's hour, while that is still ahead
        hh = "21:00" if "tonight" in low else _part(low)
        cand = dt.datetime.combine(now.date(), dt.time.fromisoformat(hh), tzinfo=now.tzinfo)
        return stamp(cand) if cand > now else ""
    day = parse_date(t, now.date())
    if not day:
        return ""
    return f"{day}T{_part(low) or '09:00'}"


def _ko_reports(sentence: str) -> bool:
    """The sentence says something happened: a past-tense syllable (a final double s, other than in the words for "there is" and "will"), or the ending of someone noticing a result."""
    past = any(0xAC00 <= ord(c) <= 0xD7A3 and (ord(c) - 0xAC00) % 28 == 20 and c not in "\uc788\uaca0" for c in sentence)
    return past or any(_KO_NOTICE_END_RX.search(clause) for clause in sentence.split(","))


def _asks(sentence: str) -> bool:
    """One sentence with clear question words. A mark alone does not make one."""
    marked = sentence.rstrip(_CLOSERS).endswith(ASK_MARKS)
    bare = sentence.rstrip(_CLOSERS + "".join(ASK_MARKS) + ".!~ ")
    if _KO_HANGUL_RX.search(sentence):
        if _ko_reports(bare):
            return False
        if _KO_WH_RX.search(bare):
            return marked or bool(_KO_ASK_END_RX.search(bare))
        return marked and bool(_KO_YESNO_END_RX.search(bare))
    low = _EN_OPENER_RX.sub("", sentence)
    return bool(_EN_ASK_RX.match(low) or (marked and "," not in low and _EN_MARKED_RX.search(low)))      # a comma may join a report to the question


def asks_only(text: str) -> bool:
    """The note asks and reports nothing: at least one sentence has clear question words, and every other one is a request to explain or says he does not follow. In doubt it is no question."""
    t = str(text or "").strip()
    if _JOINED_RX.search(t):
        return False
    parts = [p.strip() for p in _SENTENCE_RX.split(t) if p and p.strip()]
    asked = False
    for p in parts:
        if _asks(p):
            asked = True
        elif not (_EN_COMPANION_RX.match(p) or (_KO_COMPANION_RX.match(p) and not _ko_reports(p))):
            return False
    return asked


def read(text: str, now: dt.datetime, parse_date: Callable[[str, dt.date], str]) -> dict[str, Any]:
    """What the note says: {"done": it says he did the step, "until": the later time it names or ""}; never both."""
    if is_done(text):
        return {"done": True, "until": ""}
    return {"done": False, "until": until(text, now, parse_date)}
