"""Scenario test for: the moment a step names in its opening words (stackshot/model/step_moment.py) - pure functions, no store, no network.

The reader behind the write gate for a step of the board's owner that opens with a time still ahead. It reads only a date AND a clock at the very start of the step:
  1  the forms it reads: the replayed step shape, a generic one, English month and day (with and without an ordinal), weekday and clock, an ISO date and clock, the Korean month and day (with a weekday,
     with the clock as HH:MM or as a morning/afternoon hour), a Korean weekday and clock
  2  what it deliberately does not read: a bare date, a clock alone, a deadline inside the text, a word before the time, a count ("May 5 items"), a clock with no sense (25:00), an empty step
  3  still ahead: a time already past, a time within the threshold and a time past it; a weekday with a clock and no date is its next occurrence after now (today when the clock is still ahead by the threshold)

    tests/run-suite step_moment        -> exit 0 / 1"""
import datetime as dt, os, sys, logging
from zoneinfo import ZoneInfo
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.model import step_moment as SM

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

NOW = dt.datetime(2026, 12, 8, 22, 0, tzinfo=ZoneInfo("Asia/Dubai"))      # a Tuesday
def at(d, h, m=0): return dt.datetime(2026, 12, d, h, m, tzinfo=NOW.tzinfo)
def moment(text):
    got = SM.named_moment(text, NOW)
    return got[1] if got else None

# ---- 1. forms read
READ = {
    "Thu Dec 10th 17:00\uC5D0 \uC5D0\uC2A4\uB354\uB2D8 \uC5F0\uB77D\uC744 \uBC1B\uC544 PC\uB85C \uC601\uC0C1 \uC778\uC99D\uC744 \uD558\uACE0, \uC801\uC5B4 \uC8FC\uC138\uC694": at(10, 17),
    "Thu Dec 10th 17:00 \uCCAB \uC5F0\uB77D\uC744 \uBC1B\uC73C\uBA74 \uC601\uC0C1 \uC778\uC99D\uC744 \uD55C\uB2E4": at(10, 17),
    "Dec 10 17:00 call him": at(10, 17),
    "December 10th 09:30 call him": at(10, 9, 30),
    "Thu 17:00 call him": at(10, 17),
    "Thursday, 17:00 call him": at(10, 17),
    "2026-12-10 17:00 call him": at(10, 17),
    "2026-12-10T17:00 call him": at(10, 17),
    "12\uC6D4 10\uC77C \uBAA9\uC694\uC77C 17:00 \uC5F0\uB77D": at(10, 17),
    "12\uC6D4 10\uC77C 17:00 \uC5F0\uB77D": at(10, 17),
    "12\uC6D4 10\uC77C \uC624\uD6C4 5\uC2DC \uC5F0\uB77D": at(10, 17),
    "12\uC6D4 10\uC77C \uC624\uC804 9\uC2DC 30\uBD84 \uC5F0\uB77D": at(10, 9, 30),
    "\uBAA9\uC694\uC77C 17:00 \uC5F0\uB77D": at(10, 17),
    "\uBAA9\uC694\uC77C \uC624\uD6C4 5\uC2DC \uC5F0\uB77D": at(10, 17),
    "- **Thu Dec 10th 17:00** call him": at(10, 17),
}
for text, want in READ.items():
    check(f"1 read: {text[:40]}", moment(text) == want, moment(text))
check("1 the words returned are the opening ones", SM.opens_ahead("Thu Dec 10th 17:00\uC5D0 \uC5F0\uB77D", NOW, 1.0) == "Thu Dec 10th 17:00", SM.opens_ahead("Thu Dec 10th 17:00\uC5D0 \uC5F0\uB77D", NOW, 1.0))

# ---- 2. not read
for text in ("Dec 10th, do it", "Thu Dec 10th \uCCAB \uC5F0\uB77D\uC744 \uBC1B\uC73C\uBA74 \uD55C\uB2E4", "17:00\uC5D0 \uC5F0\uB77D", "\uC624\uD6C4 5\uC2DC\uC5D0 \uC5F0\uB77D", "Sign it by Thu 17:00", "do it by Thu Dec 10th 17:00",
             "after Thu Dec 10th 17:00, do it", "May 5 items are left", "Dec 10th 25:00 call", "12\uC6D4 10\uC77C \uC5F0\uB77D", "\uBAA9\uC694\uC77C\uC5D0 \uC5F0\uB77D", "Thu call him", "", "   ", None):
    check(f"2 not read: {str(text)[:40]!r}", moment(text) is None, moment(text))

# ---- 3. still ahead
check("3 a time ahead reads", SM.opens_ahead("Thu Dec 10th 17:00 x", NOW, 1.0) != "")
check("3 a time already past does not", SM.opens_ahead("Mon Dec 7th 09:00 x", NOW, 1.0) == "" and SM.opens_ahead("Tue Dec 8th 09:00 x", NOW, 1.0) == "")
check("3 a time within the threshold does not (and exactly at it does not)", SM.opens_ahead("Dec 8th 22:30 x", NOW, 1.0) == "" and SM.opens_ahead("Dec 8th 23:00 x", NOW, 1.0) == "")
check("3 a time past the threshold does", SM.opens_ahead("Dec 8th 23:01 x", NOW, 1.0) != "")
check("3 a weekday with a clock is its next occurrence after now: today when it is still ahead, else next week", moment("Tue 23:30 x") == at(8, 23, 30) and moment("Tue 17:00 x") == at(15, 17), (moment("Tue 23:30 x"), moment("Tue 17:00 x")))
check("3 …so a weekday's clock that is today and within the threshold does not read", SM.opens_ahead("Tue 22:30 x", NOW, 1.0) == "")
check("3 a yearless date long past is next year's", moment("Jan 5th 10:00 x") == dt.datetime(2027, 1, 5, 10, tzinfo=NOW.tzinfo), moment("Jan 5th 10:00 x"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
