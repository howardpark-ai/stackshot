"""Scenario test for the audit and watch sentences that name the member an item is for (service/watching.py, wait_gates.py, checks.py, wait_fixes.py, released_live.py, waits/handoff.py;
and the audit notices of audit_ticks.py, runner.py, pane_recovery.py) on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli).

Covers: on an item whose member is Dana, each sentence names Dana and no other member (Oliver, the first member, is the one it used to name); the same sentences on an item of Eli name Eli;
the notice an audit pass sends to an agent ("nothing here is for ...") names no member of a board of several ("the item's member"), where it named the first member.
tests/audit_names_one_member_scenario.py pins the same sentences on a board of one.

    tests/run-suite audit_names_members  -> exit 0 / 1"""
import os, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _audit_names as A
T = A.setup(True, "auditmembers-")
from stackshot.core import members as M
from stackshot.model import model
fails = []; n_checks = [0]
def check(name, cond, got=None):
    n_checks[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("three members", [p.name for p in M.members()] == ["Oliver", "Dana", "Eli"])
dana, eli = A.collect(T, "Dana"), A.collect(T, "Eli")
if "--dump" in sys.argv:
    for k, v in dana.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
for who, got in (("Dana", dana), ("Eli", eli)):
    others = [n for n in ("Oliver", "Dana", "Eli") if n != who]
    for k, v in got.items():
        check(f"{k}: ran and said something", v and "Traceback" not in v and v != "None", v)
        check(f"{k}: on an item of {who}'s, names {who} and no other member", who in v and not any(n in v for n in others), v)

# the notices to an agent name no member: a board of several has no first member to say "nothing here is for"
check("member_word with no item is the item's member", model.member_word() == "the item's member", model.member_word())
SRC = {f: open(os.path.join(A.STACK, "stackshot", "service", f), encoding="utf-8").read() for f in ("audit_ticks.py", "runner.py", "pane_recovery.py")}
for f, want in (("audit_ticks.py", 6), ("runner.py", 1), ("pane_recovery.py", 1)):      # the sentences themselves are rendered by tests/rest_names_*_scenario.py (service/audit_notice.py)
    check(f"{f}: {want} notice(s) come from audit_notice and none says it in its own words", SRC[f].count("_notice.") == want and "nothing here is for" not in SRC[f], SRC[f].count("_notice."))
print(("FAIL " + ", ".join(fails)) if fails else f"ok audit_names_members ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)
