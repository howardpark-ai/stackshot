"""Scenario test for the last sentences that name the member an item is for (asks.py, agent_names.py, handoff.py, model.words, web/home.py, tools/brief.py, item_sync.py, migration.py, wait_fixes.py,
router_live.py, audit_notice.py), on a board of ONE member: every sentence reads exactly as it did before it named the item's member. The old strings are pinned in tests/rest_name_pins.py (written
from the code of main before the change: `tests/run-suite rest_names_one_member --dump` run on it); tests/rest_names_members_scenario.py covers a board of several.

    tests/run-suite rest_names_one_member  -> exit 0 / 1       (`--dump` prints what the code writes now, as the table of the pins)"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _rest_names as R
T = R.setup(False, "restone-")
from stackshot.core import members as M
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("one member", [p.name for p in M.members()] == ["Oliver"])
got = {**R.collect(T, "Oliver"), **R.collect_neutral(T)}
if "--dump" in sys.argv:
    for k, v in got.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
from rest_name_pins import PINS, NOTICE_PINS
pins = {**PINS, **(NOTICE_PINS if any(k in got for k in NOTICE_PINS) else {})}      # main has the four notice sentences inline: the pin suite runs there on the others
check("every sentence is pinned", set(got) == set(pins), sorted(set(got) ^ set(pins)))
for k, v in pins.items(): check(f"{k}: reads as it always did", got.get(k) == v, got.get(k))
print(("FAIL " + ", ".join(fails)) if fails else f"ok rest_names_one_member ({len(pins)} pins)"); sys.exit(1 if fails else 0)
