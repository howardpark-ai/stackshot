"""step_moment.py: the moment a step names in its OPENING words, when that is a date with a clock time ("Thu Dec 10th 17:00 ...", "\uBAA9\uC694\uC77C 17:00 ...").

The write gate for the owner's step (service/gates.py `gate_owner_step`) asks it whether a step put on his move opens with a time he cannot act before. It is narrower than
model_guards.reads_as_opening_wait on purpose: that reader needs a leading word (after, until, on) and is shared by the audit checks; this one reads only a step that opens directly with a date and a
clock, the shape a person writes for an appointment. A miss is fine, a false flag is not: a bare date, a clock alone ("17:00\uC5D0 \uC5F0\uB77D"), a deadline inside the text ("sign it by Thu") and a word before the
time are not read.

Forms read, at the very start of the step (its `<name>: ` opener already off):
  English   [weekday] <month> <day>[st|nd|rd|th] HH:MM          "Thu Dec 10th 17:00", "Dec 10 17:00"
            <weekday> HH:MM                                    the next such weekday after now
            YYYY-MM-DD HH:MM  (or with a T between)
  Korean    <M>\uC6D4 <D>\uC77C [<\uC694\uC77C>] <clock>                        "12\uC6D4 10\uC77C \uBAA9\uC694\uC77C 17:00", "12\uC6D4 10\uC77C \uC624\uD6C4 5\uC2DC"
            <\uC694\uC77C> <clock>                                     "\uBAA9\uC694\uC77C 17:00", "\uBAA9 \uC624\uD6C4 5\uC2DC" (the next such weekday after now)
            <clock> is HH:MM, or [\uC624\uC804|\uC624\uD6C4] H\uC2DC [M\uBD84]

Pure: the caller passes now (a datetime in the instance's zone) and how many hours ahead counts as ahead (the dated-wait threshold).

The second reader, `moments_in` / `step_moment` / `park_plan` (below), reads a moment ANYWHERE in the step's text, for the server's own park of a dated step of his (service/wait_fixes `_dated_step_park`); the gate above is not changed by it."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from stackshot.model import states as _states

_WD_EN = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_WD_KO = "\uC6D4\uD654\uC218\uBAA9\uAE08\uD1A0\uC77C"
_CLOCK = r"(?P<h>\d{1,2}):(?P<m>\d{2})(?![\d:])"
_KO_CLOCK = r"(?:(?P<ap>\uC624\uC804|\uC624\uD6C4)\s*)?(?P<kh>\d{1,2})\s*\uC2DC(?!\uAC04)(?:\s*(?P<km>\d{1,2})\s*\uBD84)?"
_ANY_CLOCK = rf"(?:{_CLOCK}|{_KO_CLOCK})"
_EN_WEEKDAY_RX = re.compile(rf"^(?P<wd>mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+{_CLOCK}", re.I)
_ISO_RX = re.compile(rf"^(?P<y>\d{{4}})-(?P<mo>\d{{2}})-(?P<d>\d{{2}})(?:\s+|T){_CLOCK}")
_KO_DATE_RX = re.compile(rf"^(?P<mo>\d{{1,2}})\s*\uC6D4\s*(?P<d>\d{{1,2}})\s*\uC77C\s*(?:\(?(?P<wd>[{_WD_KO}])(?:\uC694\uC77C)?\)?\s*)?{_ANY_CLOCK}")
_KO_WEEKDAY_RX = re.compile(rf"^(?P<wd>[{_WD_KO}])(?:\uC694\uC77C)?\s*{_ANY_CLOCK}")


def _clock(m: "re.Match[str]") -> tuple[int, int] | None:
    """(hour, minute) of a clock group set, None when it is no time."""
    g = m.groupdict()
    if g.get("h") is not None:
        h, mi = int(g["h"]), int(g["m"])
    else:
        h, mi = int(g["kh"]), int(g.get("km") or 0)
        if g.get("ap") == "\uC624\uD6C4" and h < 12:
            h += 12
        elif g.get("ap") == "\uC624\uC804" and h == 12:
            h = 0
    return (h, mi) if 0 <= h < 24 and 0 <= mi < 60 else None


def _next_weekday(now: dt.datetime, wd: int, hm: tuple[int, int]) -> dt.datetime:
    """The first moment after now that falls on weekday `wd` (0 = Monday) at hm."""
    for k in range(8):
        d = (now + dt.timedelta(days=k)).date()
        if d.weekday() == wd:
            at = dt.datetime.combine(d, dt.time(*hm), now.tzinfo)
            if at > now:
                return at
    return now      # unreachable: eight days hold every weekday twice


def named_moment(text: Any, now: dt.datetime) -> tuple[str, dt.datetime] | None:
    """(the opening words that name the time, the moment) when the step opens with a date and a clock time, None otherwise. `now` is a datetime in the instance's zone."""
    first = next((ln.strip() for ln in str(text or "").splitlines() if ln.strip()), "").replace("**", "").lstrip("-*• ").strip()
    if not first:
        return None
    tz = now.tzinfo
    if m := _ISO_RX.match(first):
        hm = _clock(m)
        try:
            day = dt.date(int(m["y"]), int(m["mo"]), int(m["d"]))
        except ValueError:
            return None
        return (first[:m.end()], dt.datetime.combine(day, dt.time(*hm), tz)) if hm else None
    if m := _EN_WEEKDAY_RX.match(first):
        hm = _clock(m)
        return (first[:m.end()], _next_weekday(now, _WD_EN.index(m["wd"][:3].lower()), hm)) if hm else None
    if m := _KO_WEEKDAY_RX.match(first):
        hm = _clock(m)
        return (first[:m.end()], _next_weekday(now, _WD_KO.index(m["wd"]), hm)) if hm else None
    if m := _KO_DATE_RX.match(first):
        hm = _clock(m)
        if not hm:
            return None
        try:
            day = dt.date(now.year, int(m["mo"]), int(m["d"]))
            if (now.date() - day).days > _states.YEARLESS_ROLL_DAYS:
                day = dt.date(now.year + 1, int(m["mo"]), int(m["d"]))
        except ValueError:
            return None
        return first[:m.end()], dt.datetime.combine(day, dt.time(*hm), tz)
    for word, day in _states.named_dates(first[:40], now.date())[:1]:      # English month and day: the date must start the step and a clock must follow it
        if first.startswith(word) and (c := re.match(rf"\s+{_CLOCK}", first[len(word):])):
            hm = _clock(c)
            return (first[:len(word) + c.end()], dt.datetime.combine(day, dt.time(*hm), tz)) if hm else None
    return None


def opens_ahead(text: Any, now: dt.datetime, min_hours: float) -> str:
    """The opening words that name a moment more than `min_hours` hours after now, "" when the step opens with none or the moment is sooner (or past)."""
    got = named_moment(text, now)
    if not got:
        return ""
    words, at = got
    return words if at > now + dt.timedelta(hours=min_hours) else ""


# ---------------------------------------------------------------- a moment ANYWHERE in the step (the self-park of a dated step of his)
# The opening form above is the write gate's. This reader serves the server's own park of a step that names a time he cannot act before ("call the clinic after 08:00 Thu"): it finds a clock time in the
# step's text and the day written beside it, and nothing else. A clock is read with the day written right before it ("Thu 08:00", "after Dec 12 08:00", "2026-12-12 08:00", "12\uC6D4 12\uC77C \uC624\uD6C4 5\uC2DC") or right
# after it ("08:00 Thu", "08:00 on Dec 12", "08:00 \uBAA9\uC694\uC77C"), a weekday being its next occurrence after now. A clock with no day is read only after a marker word (after, from, starting, not before, or
# "\uC774\uD6C4"/"\uBD80\uD130" after it) and only when it is still ahead today (no guess that it means tomorrow), and only when the step names no other day. A step with a deadline or closing word is kind "deadline" and a moment with no not-before word beside it is "event" (see below): neither parks. A step that names two moments, a day that no clock sits beside, or today's weekday with a clock
# already past is ambiguous and reads as none. Pure: the caller passes now.
_WD_EN_ANY = r"(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
_SCAN_CLOCK_RX = re.compile(rf"(?<![\d:.]){_ANY_CLOCK}")
_TAIL = r"(?:[\s,@]*(?:\bat\b[\s,]*)?)$"
_B_ISO_RX = re.compile(rf"(?P<y>\d{{4}})-(?P<mo>\d{{2}})-(?P<d>\d{{2}})(?:T|{_TAIL})")
_B_EN_WD_RX = re.compile(rf"\b(?P<wd>{_WD_EN_ANY})\b\.?{_TAIL}", re.I)
_B_KO_DATE_RX = re.compile(r"(?P<mo>\d{1,2})\s*\uC6D4\s*(?P<d>\d{1,2})\s*\uC77C\s*(?:\(?(?P<wd>[" + _WD_KO + r"])(?:\uC694\uC77C)?\)?\s*)?$")
_B_KO_WD_RX = re.compile(r"(?<![\uAC00-\uD7A3])(?P<wd>[" + _WD_KO + r"])(?:\uC694\uC77C)?\s*$")
_A_LEAD = r"^[\s,]*(?:on\s+|@\s*)?"
_A_ISO_RX = re.compile(_A_LEAD + r"(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})(?![\d-])", re.I)
_A_EN_WD_RX = re.compile(_A_LEAD + rf"(?P<wd>{_WD_EN_ANY})\b(?!\s*\d)", re.I)
_A_KO_DATE_RX = re.compile(r"^\s*(?P<mo>\d{1,2})\s*\uC6D4\s*(?P<d>\d{1,2})\s*\uC77C\s*(?:\(?(?P<wd>[" + _WD_KO + r"])(?:\uC694\uC77C)?\)?)?")
_A_KO_WD_RX = re.compile(r"^\s*(?P<wd>[" + _WD_KO + r"])\uC694\uC77C")
# A moment is a time he must wait for (kind "start") only when a NOT-BEFORE word stands right beside it (after, from, starting, not before; "\uC774\uD6C4"/"\uBD80\uD130" right after it) or the step
# opens with it ("Thu Dec 10th 17:00 ..."); "at" alone is no such word (a time the world fixes: "meeting at 16:00 Thu"), and neither is a bare clock after "at" or "around". A step that holds a
# deadline or closing word anywhere (by, before, until, deadline, due, expires, ends, closes, ..., "\uAE4C\uC9C0", "\uC804\uC5D0", "\uC774\uC804", "\uB9C8\uAC10", ...) is kind "deadline" for every moment in it.
_NOT_BEFORE_RX = re.compile(r"\bnot\s+before\b", re.I)
_DEADLINE_WORD_RX = re.compile(
    r"\b(?:by|before|until|till|til|through|thru|within|due|deadlines?|no\s+later\s+than|not\s+after|expires?|expired|expiry|expiration|ends?|ended|ending|end\s+of|closes?|closed|closing|"
    r"last\s+day|cut-?offs?|final\s+day|ahead\s+of|prior\s+to)\b|\uAE4C\uC9C0|\uC804\uC5D0|\uC804\uAE4C\uC9C0|\uC774\uC804|\uB9C8\uAC10|\uB9CC\uB8CC|\uC885\uB8CC|\uAE30\uD55C|\uB370\uB4DC\uB77C\uC778", re.I)
_START_MARK_BEFORE_RX = re.compile(r"(?:\b(?:after|from|starting|not\s+before))[\s:,]*(?:(?:the|on)\s+)?$", re.I)
_START_MARK_AFTER_RX = re.compile(r"^\s*(?:\uC774\uD6C4|\uBD80\uD130)")
_OPENS_RX = re.compile(r"^[\s\-*\u2022>#]*$")
_BARE_MARK_BEFORE_RX = re.compile(r"(?:\b(?:after|from|starting|not\s+before))\s*$", re.I)
_BARE_MARK_AFTER_RX = _START_MARK_AFTER_RX
_FULL_WD_RX = re.compile(r"\b(?i:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b\.?")


class Moment(tuple):
    """(words, at, kind): the words that name the moment, the moment (a datetime in now's zone) and "start" (he cannot act before it), "deadline" (the step holds a deadline or closing word) or "event" (a time the world fixes: no not-before word beside it)."""
    __slots__ = ()

    def __new__(cls, words: str, at: dt.datetime, kind: str) -> "Moment":
        return tuple.__new__(cls, (words, at, kind))

    words = property(lambda s: s[0])
    at = property(lambda s: s[1])
    kind = property(lambda s: s[2])


class _Ambiguous(Exception):
    """The text names a day or a time the reader cannot pin to one moment."""


def _wd_index(word: str) -> int:
    return _WD_EN.index(word[:3].lower())


def _weekday_at(now: dt.datetime, wd: int, hm: tuple[int, int]) -> dt.datetime:
    """The next moment on weekday `wd` at hm; today's weekday with a clock already past is ambiguous (it may mean the day that is gone, or next week's)."""
    if now.weekday() == wd and dt.datetime.combine(now.date(), dt.time(*hm), now.tzinfo) <= now:
        raise _Ambiguous
    return _next_weekday(now, wd, hm)


def _day_before(t: str, s: int, now: dt.datetime) -> tuple[int, Any, bool] | None:
    """(start index in t, a date or a weekday number, whether it is written in English) of the day written right before the clock that starts at s, None when there is none."""
    lo = max(0, s - 60)
    b = t[lo:s]
    if m := _B_ISO_RX.search(b):
        try:
            return lo + m.start(), dt.date(int(m["y"]), int(m["mo"]), int(m["d"])), True
        except ValueError:
            raise _Ambiguous from None
    core = re.sub(r"[\s,@]*(?:\bat\b)?[\s,@]*$", "", b, flags=re.I)
    if m := _B_KO_DATE_RX.search(b):
        try:
            return lo + m.start(), _ko_day(now, int(m["mo"]), int(m["d"])), False
        except ValueError:
            raise _Ambiguous from None
    nd = _states.named_dates(core[-40:], now.date())
    if nd and core.endswith(nd[-1][0]):
        return lo + core.rfind(nd[-1][0]), nd[-1][1], True
    if m := _B_EN_WD_RX.search(b):
        return lo + m.start(), _wd_index(m["wd"]), True
    if m := _B_KO_WD_RX.search(b):
        return lo + m.start(), _WD_KO.index(m["wd"]), False
    return None


def _day_after(t: str, e: int, now: dt.datetime) -> tuple[int, Any, bool] | None:
    """(end index in t, a date or a weekday number, whether it is written in English) of the day written right after the clock that ends at e, None when there is none."""
    a = t[e:e + 60]
    if m := _A_ISO_RX.match(a):
        try:
            return e + m.end(), dt.date(int(m["y"]), int(m["mo"]), int(m["d"])), True
        except ValueError:
            raise _Ambiguous from None
    lead = re.match(_A_LEAD, a, re.I)
    nd = _states.named_dates(a[lead.end():][:40], now.date()) if lead else []
    if lead and nd and a[lead.end():].startswith(nd[0][0]):
        return e + lead.end() + len(nd[0][0]), nd[0][1], True
    if m := _A_EN_WD_RX.match(a):
        return e + m.end(), _wd_index(m["wd"]), True
    if m := _A_KO_DATE_RX.match(a):
        try:
            return e + m.end(), _ko_day(now, int(m["mo"]), int(m["d"])), False
        except ValueError:
            raise _Ambiguous from None
    if m := _A_KO_WD_RX.match(a):
        return e + m.end(), _WD_KO.index(m["wd"]), False
    return None


def _ko_day(now: dt.datetime, mo: int, d: int) -> dt.date:
    day = dt.date(now.year, mo, d)
    return dt.date(now.year + 1, mo, d) if (now.date() - day).days > _states.YEARLESS_ROLL_DAYS else day


def moments_in(text: Any, now: dt.datetime) -> list[Moment]:
    """The moments the text names (see the block comment above), in the order they appear. [] when it names none; raises nothing (an ambiguous text reads as none)."""
    try:
        return _moments(str(text or "").replace("**", ""), now)
    except _Ambiguous:
        return []


def _moments(t: str, now: dt.datetime) -> list[Moment]:
    out: list[Moment] = []
    attached = 0
    tz = now.tzinfo
    for m in _SCAN_CLOCK_RX.finditer(t):
        hm = _clock(m)
        if not hm:
            raise _Ambiguous
        s, e = m.start(), m.end()
        before, after = _day_before(t, s, now), None
        if before is None:
            after = _day_after(t, e, now)
        found = before or after
        if found is not None:
            attached += 1 if found[2] else 0
            start, end, day = (before[0], e, before[1]) if before is not None else (s, found[0], found[1])
            at = dt.datetime.combine(day, dt.time(*hm), tz) if isinstance(day, dt.date) else _weekday_at(now, day, hm)
        else:
            if not (_BARE_MARK_BEFORE_RX.search(t[max(0, s - 12):s]) or _BARE_MARK_AFTER_RX.match(t[e:e + 6])):
                continue      # a clock with no day and no marker word ("the 12:30 report") is no moment
            start, end = s, e
            at = dt.datetime.combine(now.date(), dt.time(*hm), tz)
            if at <= now:
                raise _Ambiguous      # today's clock already past: "tomorrow" would be a guess
        pre, post = t[:start], t[end:end + 8]
        kind = "start" if (_OPENS_RX.match(pre) or _START_MARK_BEFORE_RX.search(pre[-24:]) or _START_MARK_AFTER_RX.match(post)) else "event"
        out.append(Moment(t[start:end].strip(), at, kind))
    if _DEADLINE_WORD_RX.search(_NOT_BEFORE_RX.sub(" ", t)):      # a deadline or closing word anywhere in the step: none of its moments is a time to wait for
        out = [Moment(m.words, m.at, "deadline") for m in out]
    nd = _states.named_dates(t, now.date())
    rest = t
    for word, _d in nd:
        rest = rest.replace(word, " ", 1)
    if len(nd) + len(_FULL_WD_RX.findall(rest)) > attached:
        raise _Ambiguous      # an English day or weekday the step names that no clock sits beside: the moment is not pinned
    return out


def step_moment(text: Any, now: dt.datetime) -> Moment | None:
    """The one moment a step's text names, None when it names none or more than one different moment (ambiguous: left alone)."""
    got = moments_in(text, now)
    return got[0] if got and len({m.at for m in got}) == 1 else None


def park_plan(text: Any, now: dt.datetime, lead_minutes: float = 10.0, max_days: float = 30.0) -> "dict[str, Any] | None":
    """The wait a step of his that names a time ahead is stored with: {until: "YYYY-MM-DDTHH:MM" (lead_minutes before the moment), at: the moment, words: how the step names it}, None when the step names no
    moment, names a deadline, names one already past or less than lead_minutes ahead (nothing to wait for), or one more than max_days ahead."""
    got = step_moment(text, now)
    if got is None or got.kind != "start":
        return None
    wake = got.at - dt.timedelta(minutes=lead_minutes)
    if wake <= now or got.at > now + dt.timedelta(days=max_days):
        return None
    return {"until": wake.strftime("%Y-%m-%dT%H:%M"), "at": got.at, "words": got.words}
