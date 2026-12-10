"""The remaining sentences that name the member an item is for, on a board of several members and on a board of one.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite rest_names  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_members():
    # was tests/rest_names_members_scenario.py
    """Scenario test for the last sentences that name the member an item is for (asks.py, agent_names.py, handoff.py, model.words, web/home.py, tools/brief.py, item_sync.py, migration.py, wait_fixes.py,
router_live.py, audit_notice.py) on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli).

Covers: on an item whose member is Dana, each sentence names Dana and no other member (Oliver, the first member, is the one it used to name); the same sentences on an item of Eli name Eli (the
router's mark only for Dana, the one with a front agent); a sentence that is about no one member (a relay an agent picks up, the brief's header, the hand-off words, a wake park nobody's mover is
named for, the four notices to an agent) says "the item's member" and names no member. tests/rest_names_scenario.py pins the same sentences on a board of one.

    tests/run-suite rest_names  -> exit 0 / 1"""
    import os, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _rest_names as R
    T = R.setup(True, "restmembers-")
    from stackshot.core import members as M
    from stackshot.model import model
    fails = []; n_checks = [0]
    def check(name, cond, got=None):
        n_checks[0] += 1
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    NAMES = ("Oliver", "Dana", "Eli")
    check("three members", [p.name for p in M.members()] == list(NAMES))
    dana, eli, neutral = R.collect(T, "Dana"), R.collect(T, "Eli"), R.collect_neutral(T)
    if "--dump" in sys.argv:
        for k, v in {**dana, **neutral}.items(): print(f"    {k!r}: {v!r},")
        sys.exit(0)
    AGENT_KEYS = {"router mark of a pass", "router mark of a digest"}      # an agent is a member's front only when [[members]] lists it: Dana's
    for who, got in (("Dana", dana), ("Eli", eli)):
        others = [n for n in NAMES if n != who]
        for k, v in got.items():
            check(f"{k}: ran and said something", v and "Traceback" not in v and v not in ("None", "NO NOTICE", "NO NOTE"), v)
            check(f"{k}: on an item of {who}'s, names {who} and no other member", who in v and not any(n in v for n in others), v)
    check("Eli has no front agent: no router case for the item of Eli", not (AGENT_KEYS & set(eli)) and AGENT_KEYS <= set(dana), sorted(eli))
    check("the router's mark to Dana's front agent is Dana's", dana["router mark of a pass"].startswith("[for Dana] ") and dana["router mark of a digest"].startswith("[for Dana] "), dana["router mark of a pass"])

    # the one item sentence of each family names the member, one test per family
    FAMILIES = {"ask taken off the move": 6, "one-mover clash": 1, "model line": 1, "home words": 1, "item-sync answer": 1, "wake park": 1, "migration": 3, "router mark": 2}
    for fam, want in FAMILIES.items():
        if want: check(f"family {fam}: {want} sentence(s) on Dana's item", sum(1 for k in dana if k.startswith(fam)) == want, [k for k in dana if k.startswith(fam)])

    # a sentence about no one member says "the item's member"
    for k, v in neutral.items():
        check(f"{k}: ran and said something", v and "Traceback" not in v, v)
        check(f"{k}: names no member", not any(n in v for n in NAMES), v)
    for k in ("handoff notice with words", "model line: a relay an agent picks up", "home words: a relay an agent picks up", "brief: waiting on the world", "wake park: nothing names a mover",
              "notice: no reply is owed", "notice: nothing is asked", "notice: the item stays", "notice: sent once"):
        check(f"{k}: says the item's member", "the item's member" in neutral.get(k, ""), neutral.get(k))
    check("a hand-off's words are the item's member's words", "on the item's member's words" in neutral["handoff notice with words"], neutral["handoff notice with words"])
    check("wake park of an agent-moved item asks the member the decision names", dana["wake park: an agent moves it, a decision is asked of a member"] == "Dana moves it"
          and eli["wake park: an agent moves it, a decision is asked of a member"] == "Eli moves it", dana["wake park: an agent moves it, a decision is asked of a member"])
    check("wait_owner: the picker who is a member", model.wait_owner(model.Model(model.WAITING, wait=model.Wait("relay", True, mover="Dana"))) == "Dana")
    check("wait_owner: an agent picks it up", model.wait_owner(model.Model(model.WAITING, wait=model.Wait("relay", True, mover="alpha-back"))) == "the item's member")
    print(("FAIL " + ", ".join(fails)) if fails else f"ok rest_names_members ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)


def part_one_member():
    # was tests/rest_names_one_member_scenario.py
    """Scenario test for the last sentences that name the member an item is for (asks.py, agent_names.py, handoff.py, model.words, web/home.py, tools/brief.py, item_sync.py, migration.py, wait_fixes.py,
router_live.py, audit_notice.py), on a board of ONE member: every sentence reads exactly as it did before it named the item's member. The old strings are pinned in tests/rest_name_pins.py (written
from the code of main before the change: `tests/run-suite rest_names --dump` run on it); tests/rest_names_scenario.py covers a board of several.

    tests/run-suite rest_names  -> exit 0 / 1       (`--dump` prints what the code writes now, as the table of the pins)"""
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


_parts.main(__file__, "rest_names", [("members", part_members, []), ("one_member", part_one_member, [])])
