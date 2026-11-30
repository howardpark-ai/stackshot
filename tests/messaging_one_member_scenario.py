"""Scenario test for the refusals, holds and the relay envelope of service/messaging.py on a board of ONE member: every sentence that named the first member (the member the front agent
acts as, or the one the message is for) reads exactly as it did before it named the front agent's member. The old strings are pinned in tests/messaging_pins.py;
tests/messaging_members_scenario.py covers a board of several.

    tests/run-suite messaging_one_member  → exit 0 / 1       (`tests/run-suite messaging_one_member --dump` prints what the code writes now, as the table of the pins)"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _messaging_names as N
T = N.setup(False, "msgone-")
from stackshot.core import members as M
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("one member", [p.name for p in M.members()] == ["Oliver"])
got = N.collect("oliver-front")
if "--dump" in sys.argv:
    for k, v in got.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
from messaging_pins import PINS
check("every sentence is pinned", set(got) == set(PINS), sorted(set(got) ^ set(PINS)))
for k, v in PINS.items(): check(f"{k}: reads as it always did", got.get(k) == v, got.get(k))
other = N.collect("dana-main")      # a front agent no member lists acts as the first member
check("a front agent no member lists reads as the first member's", all(other[k].replace("dana-main", "oliver-front") == got[k] for k in got), [k for k in got if other[k].replace("dana-main", "oliver-front") != got[k]])
print(("FAIL " + ", ".join(fails)) if fails else f"ok messaging_one_member ({len(PINS)} pins)"); sys.exit(1 if fails else 0)
