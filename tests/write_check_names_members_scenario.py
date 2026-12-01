"""Scenario test for the refusals and notes of the write checks (service/gates.py, owner_words.py, update.py, model/decision_gates.py, draft.py, step_commands.py, model_guards.py,
member_gates.py, field_gates.py, wait_fixes.py) on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli).

Covers: on an item whose member is Dana, each sentence that names the member an item is for names Dana and no other member (Oliver, the first member, is the one it used to name); a sentence with no item in
hand (tell_him, draft, the box refusal, the sibling pointer of a create) says "the item's member"; the same sentences on an item of Eli name Eli.
tests/write_check_names_one_member_scenario.py pins the same sentences on a board of one.

    tests/run-suite write_check_names_members  → exit 0 / 1"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
import _write_check_names as W
T = W.setup(True, "wcmembers-")
from stackshot.core import members as M
fails = []; n_checks = [0]
def check(name, cond, got=None):
    n_checks[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

check("three members", [p.name for p in M.members()] == ["Oliver", "Dana", "Eli"])
dana, eli = W.collect("Dana"), W.collect("Eli")
if "--dump" in sys.argv:
    for k, v in dana.items(): print(f"    {k!r}: {v!r},")
    sys.exit(0)
NO_ITEM = ("sibling pointer, create", "tell_him without his words", "draft is not a string", "box refusal", "long link, no item")      # no item in hand: "the item's member"
OWNER_RULE = ("long wait without his words", "retired state route", "cap words: another member's entry", "cap words: an entry that parks nothing", "cap words: not his kind of entry",
              "cap words: a GitHub entry without its id", "cap words: a button that parks nothing", "quote source, board answer")      # a rule only the first member's words satisfy (member_gates.owners): the sentence names the first member, on every item
NAMES_NONE = ("a member's step names none",)      # the item has no member yet: the refusal lists the members and gives `<member>: …` as the form
LISTS = ("(Oliver, Dana, Eli)", "<one of Oliver, Dana, Eli>")      # the one place a refusal lists every member
for k, v in dana.items():
    check(f"{k}: ran and said something", not v.startswith(("ERROR", "NOT REFUSED")), v)
    for lst in LISTS: v = v.replace(lst, "<members>")
    if k in OWNER_RULE:
        check(f"{k}: the owner rule names the first member, not the item's", "Oliver" in v and "Dana" not in v.replace("Eli's, not", "") and "Dana's" not in v, v)
    elif k in NAMES_NONE:
        check(f"{k}: names no member but the list, gives <member>: as the form", "<member>: …" in v and not any(n in v for n in ("Oliver", "Dana", "Eli")), v)
    elif k in NO_ITEM:
        check(f"{k}: says the item's member, names no member", "the item's member" in v and not any(n in v for n in ("Oliver", "Dana", "Eli")), v)
    else:
        check(f"{k}: names Dana, the item's member, and no other", "Dana" in v and "Oliver" not in v and "Eli" not in v, v)
for k, v in eli.items():
    for lst in LISTS: v = v.replace(lst, "<members>")
    if k not in NO_ITEM and k not in OWNER_RULE and k not in NAMES_NONE:
        check(f"{k}: on an item of Eli's, names Eli", "Eli" in v and "Oliver" not in v and "Dana" not in v, v)
print(("FAIL " + ", ".join(fails)) if fails else f"ok write_check_names_members ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)
