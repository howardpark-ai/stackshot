"""Scenario test for where a board behind a front door checks its board name (stackshot/core/behind_door_settings.name_ok): in-process, made-up config dicts, no files, no network.

Covers:
  * a board that reads a members file and names a bad board (a leading dot, a space, a slash) is refused as before: `parse` says the name is missing/not usable, `people` answers () and
    `members_file_absent` answers False;
  * a good name is accepted: `parse` has no name problem, `people` reads the file (an absent file lists nobody) and `members_file_absent` is True for a path with nothing at it;
  * a board that does not read a members file (no table, identity only, members_file absent) never asks the name rule: `parse`, `people` and `members_file_absent` leave it uncalled.

    tests/run-suite behind_door_name      -> exit 0 / 1"""
import os, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
import _scratch
from stackshot.core import behind_door_members as dmem, behind_door_settings as dset

tmp = _scratch.mkdtemp(prefix="bdname-")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

asked = []
_real = dset.name_ok
def counting(board):
    asked.append(board)
    return _real(board)
dset.name_ok = counting

MISSING = os.path.join(tmp, "no-such-members.json")


def cfg(**t):
    return {"behind_frontdoor": t}


def run(c):
    """(settings problems, people, absent, how many times the rule was asked) for config `c`."""
    del asked[:]
    s, problems = dset.parse(c)
    p, a = dmem.people(c), dmem.members_file_absent(c)
    return s, problems, p, a, len(asked)


# the members-file branch: a bad name is refused as before
for bad in (".x", "a b", "a/b", "-x", ""):
    s, problems, p, a, n = run(cfg(members_file=MISSING, board_name=bad))
    check(f"bad name {bad!r}: parse says the name is not usable", any("board_name is" in x for x in problems), problems)
    check(f"bad name {bad!r}: people is ()", p == (), p)
    check(f"bad name {bad!r}: the file is not asked about", a is False, a)
    check(f"bad name {bad!r}: the rule was asked", n >= 3, n)
s, problems, p, a, n = run(cfg(members_file=MISSING, board_name="x y"))
check("the refusal text is unchanged", any("board_name is 'x y', so this board has no members until it is fixed" in x and "(letters, digits, '.', '_' and '-')" in x for x in problems), problems)

# a good name
s, problems, p, a, n = run(cfg(members_file=MISSING, board_name="b1-x"))
check("good name: no name problem", not any("board_name" in x for x in problems), problems)
check("good name: a path with nothing at it is absent", a is True, a)
check("good name: no member listed", p == (), p)

# the branches that read no members file never ask
for label, c in (("no table", {}), ("identity only", cfg(identity_secret_file="/x")), ("verify only", cfg(verify_secret_file="/x"))):
    s, problems, p, a, n = run(c)
    check(f"{label}: the name rule is not asked", n == 0, n)
    check(f"{label}: people is None", p is None, p)
    check(f"{label}: members_file_absent is False", a is False, a)

dset.name_ok = _real
print(f"behind_door_name: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
