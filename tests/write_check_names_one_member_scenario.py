"""Scenario test for the refusals and notes of the write checks (service/gates.py, owner_words.py, update.py, model/decision_gates.py, draft.py, step_commands.py, model_guards.py,
member_gates.py, field_gates.py, wait_fixes.py) on a board of ONE member: every sentence that named the first member for an item reads exactly as it did before it named the item's member.
The old strings are pinned in tests/write_check_pins.py (written from the code of the commit before the change); tests/write_check_names_members_scenario.py covers a board of several.

    tests/run-suite write_check_names_one_member  → exit 0 / 1       (`tests/run-suite write_check_names_one_member --dump` prints what the code writes now, as the table of the pins)"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _write_check_names as W
T = W.setup(False, "wcone-")
from stackshot.core import members as M
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("one member", [p.name for p in M.members()] == ["Oliver"])
got = W.collect("Oliver")
if "--dump" in sys.argv:
    for k, v in got.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
from write_check_pins import PINS
check("every sentence is pinned", set(got) == set(PINS), sorted(set(got) ^ set(PINS)))
for k, v in PINS.items(): check(f"{k}: reads as it always did", got.get(k) == v.replace("@B@", W.B), got.get(k))
print(("FAIL " + ", ".join(fails)) if fails else f"ok write_check_names_one_member ({len(PINS)} pins)"); sys.exit(1 if fails else 0)
