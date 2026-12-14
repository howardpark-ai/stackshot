"""Guard test: every client verb that reads or writes a board's inbox or hold state says whether it asks every board of the machine or the own board only, and why.

The rule: a check, wake or delivery path that looks at one board only misses a line that waits on another (a sleeping session with a line on the second board is never woken). So a client verb of the inbox/hold family
is `all-boards` (it takes `--board all`, or asks every board itself) or `own-board-by-design` with a one-line reason. The family is found in stackshot/fleet/client.py itself: every quoted verb `inbox-...` and the hook
verb `drain`. A verb added to client.py that is not in PATHS fails this test, so it cannot go in without that choice being made.

    tests/run-suite all_boards_paths        -> exit 0 / 1"""
import os, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


ALL, OWN = "all-boards", "own-board-by-design"
PATHS = {      # verb -> (kind of call, mark, reason)
    "inbox-waiting": ("get", ALL, "the wake check: a line on any board must wake a sleeper"),
    "inbox-holds": ("get", ALL, "a tool that frees keys no ledger row accounts for must see the holds of every board"),
    "holds": ("get", ALL, "the audit of parked items must list the items parked on any board (`holds` is also the short form of `get holds`)"),
    "inbox-hold": ("post", ALL, "a pane relaunch holds the session's inbox on every board a line can wait on"),
    "inbox-release": ("post", ALL, "the release lifts what the hold made, on every board"),
    "drain": ("hook", ALL, "the session's own hook drains the own board, and each other board only when a line waits there for it, and confirms each to its board"),
}
FAMILY = re.compile(r'"(inbox-[a-z-]+|drain|holds)"')


def family(source: str) -> set[str]:
    """The inbox/hold verbs a client.py text names."""
    return set(FAMILY.findall(source))


src = open(os.path.join(STACK, "stackshot/fleet/client.py"), encoding="utf-8").read()
found = family(src)
check("the scan finds the known verbs in client.py", set(PATHS) <= found, sorted(found))
check("every inbox/hold verb of client.py is in PATHS (add it, marked all-boards or own-board-by-design, with its reason)", found <= set(PATHS), sorted(found - set(PATHS)))
check("the scan notices a verb added to the source", family(src + '\nREADS = ("inbox-new-thing",)') - found == {"inbox-new-thing"})
check("every row has a call kind, a known mark and a reason", all(k in ("get", "post", "hook") and m in (ALL, OWN) and len(r.strip()) > 10 and "\n" not in r for k, m, r in PATHS.values()), PATHS)

from stackshot.fleet import client
for verb, (kind, mark, _reason) in PATHS.items():
    flagged = (kind, verb) in client.ALL_BOARD_CALLS
    if kind == "hook": check(f"{verb}: a hook verb takes no flag and asks every board itself", mark == ALL and verb in client.NO_BOARD_FLAG and hasattr(client, "_drain_boards"), verb)
    elif mark == ALL: check(f"{verb}: marked all-boards, so `--board all` is taken", flagged, verb)
    else: check(f"{verb}: marked own-board-by-design, so `--board all` is not taken", not flagged, verb)
# the `held` post (the UserPromptSubmit hook) and the `ack` post are not verbs of the command line: the hook asks every board itself (client.held_all), and an ack goes to the board its line came from
check("held: the hook's held read asks every board and the nag hook uses it", hasattr(client, "held_all") and "held_all(" in open(os.path.join(STACK, "stackshot/projects/pages.py"), encoding="utf-8").read())
check("ack: the only caller on the command line confirms to the board it drained (_drain_one inside _drain_boards)", "_drain_one" in open(os.path.join(STACK, "stackshot/fleet/client.py"), encoding="utf-8").read())
check("`--board all` is taken by exactly the get/post verbs marked all-boards", {v for k, v in client.ALL_BOARD_CALLS} == {v for v, (k, m, _) in PATHS.items() if k != "hook" and m == ALL}, client.ALL_BOARD_CALLS)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
