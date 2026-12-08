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

Pure: the caller passes now (a datetime in the instance's zone) and how many hours ahead counts as ahead (the dated-wait threshold)."""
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
