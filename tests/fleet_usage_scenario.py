"""Scenario test for the usage text of stackshot/fleet/client.py: on a board of ONE member it reads byte for byte as it always did (pinned in tests/fleet_usage_pin.txt, the text
with the first member's name filled in); on a board of several it says "the item's member" and names the first member nowhere.

    tests/run-suite fleet_usage  → exit 0 / 1       (`tests/run-suite fleet_usage --dump` prints the text the code writes now, for the pin)"""
import importlib, os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _messaging_names as N
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

def usage(several: bool, prefix: str) -> str:
    N.setup(several, prefix)
    for m in [m for m in sys.modules if m.startswith("stackshot")]: del sys.modules[m]
    return importlib.import_module("stackshot.fleet.client")._usage()

one = usage(False, "fleetuse1-")
if "--dump" in sys.argv: sys.stdout.write(one); sys.exit(0)
pin = open(os.path.join(SCR, "fleet_usage_pin.txt"), encoding="utf-8").read()
check("one member: the usage text is the pinned old text", one == pin, [i for i, (a, b) in enumerate(zip(one, pin)) if a != b][:1] or (len(one), len(pin)))
check("one member: names the member", "Oliver" in one and "the item's member" not in one)
for tok in ("{OWNER}", "@MEMBER@", "@FIRST@", "@WHERE@"): check(f"one member: no {tok} left", tok not in one)

many = usage(True, "fleetuse3-")
check("several: says the item's member", "the item's member" in many)
check("several: no first member's name", "Oliver" not in many, [many[i - 30:i + 30] for i in range(len(many)) if many.startswith("Oliver", i)][:2])
check("several: possessive reads", "ask for the item's member's call" in many)
check("several: the first-member remark loses the name", "(else the first member)" in many)
for tok in ("{OWNER}", "@MEMBER@", "@FIRST@", "@WHERE@"): check(f"several: no {tok} left", tok not in many)
check("several: only the member's words differ", many.replace("the item's member", "Oliver").replace("(else the first member)", "(else the first member, Oliver)") == pin)
print(("FAIL " + ", ".join(fails)) if fails else "ok fleet_usage"); sys.exit(1 if fails else 0)
