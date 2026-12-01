"""Scenario test for the audit and watch sentences that name the member an item is for, on a board of ONE member: every sentence that named the first member reads exactly as it did before it named
the item's member. The old strings are pinned in tests/audit_name_pins.py (written from the code of the commit before the change); tests/audit_names_members_scenario.py covers a board of several.

    tests/run-suite audit_names_one_member  -> exit 0 / 1       (`tests/run-suite audit_names_one_member --dump` prints what the code writes now, as the table of the pins)"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _audit_names as A
T = A.setup(False, "auditone-")
from stackshot.core import members as M
from stackshot.model import model
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("one member", [p.name for p in M.members()] == ["Oliver"])
got = A.collect(T, "Oliver")
if "--dump" in sys.argv:
    for k, v in got.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
from audit_name_pins import PINS
check("every sentence is pinned", set(got) == set(PINS), sorted(set(got) ^ set(PINS)))
for k, v in PINS.items(): check(f"{k}: reads as it always did", got.get(k) == v, got.get(k))
check("member_word with no item is the first member's name", model.member_word() == "Oliver", model.member_word())
print(("FAIL " + ", ".join(fails)) if fails else f"ok audit_names_one_member ({len(PINS)} pins)"); sys.exit(1 if fails else 0)
