"""The refusals, holds and relay envelope of service/messaging.py that name the member, on a board of several members and on a board of one.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite messaging_names  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_members():
    # was tests/messaging_members_scenario.py
    """Scenario test for the refusals, holds and the relay envelope of service/messaging.py on a board of SEVERAL members (Oliver; Dana, whose front agent is `dana-main`; Eli).

Covers: a refusal, a hold, a held-line tail or a reply about a front agent names the member that agent acts as (Dana for `dana-main`; the first member, Oliver, for a front agent no member lists)
and no other member (the one list of marks a refusal offers is the exception, and is cut out before the names are looked for); the refusal of a decision that reaches no front agent and names no item says "the member it is for"
and `mover=<member>`; a member's own message carries no question mark ("a member's own messages"); the relay envelope, of a session and of a script, names no member and says "this board".
tests/messaging_names_scenario.py pins the same sentences on a board of one.

    tests/run-suite messaging_names  → exit 0 / 1"""
    import os, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _messaging_names as N
    T = N.setup(True, "msgmembers-")
    from stackshot.core import members as M
    from stackshot.service import messaging as msg
    fails = []; n_checks = [0]
    def check(name, cond, got=None):
        n_checks[0] += 1
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    check("three members, Dana's agent is dana-main", [p.name for p in M.members()] == ["Oliver", "Dana", "Eli"] and M.agent_member("dana-main").name == "Dana")
    check("the marks list of a refusal names every member", msg._marks_said() == "[for Oliver] or [for Dana] or [for Eli]", msg._marks_said())

    def bare(text: str) -> str:
        """`text` without the list of every member's mark, the one place a refusal names every member."""
        return text.replace(msg._marks_said(), "<marks>")
    dana, oli = N.collect("dana-main"), N.collect("oliver-front")
    NO_MEMBER = ("unmarked, no background agent, hold", "decision off the board", "logged, decision off the board", "question from a member", "envelope", "script envelope")      # sentences that name no front agent's member
    FRONT = [k for k in dana if k not in NO_MEMBER and k != "marked for another member, off"]
    # a message marked for another member than the one the front agent acts as: the refusal names the member the agent acts as, whoever the mark names (the docs' `message` row)
    check("[for Oliver] sent to Dana's front agent: the refusal names Dana", "and [for Oliver] must name an open item of Dana's" in dana["marked for another member, off"] and "Oliver's" not in dana["marked for another member, off"], dana["marked for another member, off"])
    check("[for Dana] sent to Oliver's front agent: the refusal names Oliver", "and [for Dana] must name an open item of Oliver's" in oli["marked for another member, off"] and "Dana's" not in oli["marked for another member, off"], oli["marked for another member, off"])
    for k in FRONT:
        check(f"{k}: names Dana, the member of dana-main, and no other", "Dana" in bare(dana[k]) and "Oliver" not in bare(dana[k]) and "Eli" not in bare(dana[k]), dana[k])
    for k in FRONT:
        check(f"{k}: a front agent no member lists is the first member's", "Oliver" in bare(oli[k]) and "Dana" not in bare(oli[k]) and "Eli" not in bare(oli[k]), oli[k])
    check("a marked note's tail asks about Dana", "ask something of Dana, take the no-action phrase out" in dana["marked no-action phrase, hold"], dana["marked no-action phrase, hold"])
    check("a note's tail asks about Dana, with Dana's mark", "If it does ask something of Dana, put [for Dana] on its first line and name an open item of his." in dana["unmarked note, hold"], dana["unmarked note, hold"])
    check("the refusal of a held fyi that cannot be held names Dana and her mark", "when it asks something of Dana, put [for Dana] on its first line" in dana["fyi not held"], dana["fyi not held"])
    check("the held fyi's line says what to send, with Dana's mark", "ask something of Dana, send it again without fyi, its first line carrying [for Dana]." in dana["fyi held"], dana["fyi held"])
    check("a session Dana talks to", "a session Dana talks to" in dana["unmarked, hold"] and "this message is not for Dana" in dana["unmarked, hold"], dana["unmarked, hold"])
    check("the answer rule says who has not written", "Dana has not written to dana-main" in dana["answer onto the item"] and "Dana is not in that conversation now" in dana["answer held"], (dana["answer onto the item"], dana["answer held"]))

    # no item and no front agent in hand: the member it is for, never a member's name
    d, lg = dana["decision off the board"], dana["logged, decision off the board"]
    check("a decision off the board: the member it is for, mover=<member>, the marks list",
          "a decision or step for the member it is for reaches him on the board" in d and "or mover=<member>)" in d and "take [for Oliver] or [for Dana] or [for Eli] and needs: decision out" in d, d)
    check("…and the log line says the same", lg == "not delivered: it carries a decision or step for the member it is for and names no open item of his", lg)
    check("…and names no member outside the marks list", not any(n in bare(d).replace("alpha-back", "") for n in ("Oliver", "Dana", "Eli")) and not any(n in lg for n in ("Oliver", "Dana", "Eli")), bare(d))
    check("a member's own message carries no question mark, said of any member", dana["question from a member"] == "REFUSED Refused: question=true is for a front agent's question to the session it writes to; a member's own messages carry no such mark", dana["question from a member"])

    # the envelope is agent-to-agent text: no member, this board
    for k, said in (("envelope", ("session working on this board", "not a member's instruction and not approval of anything", "surface it to the member the work is for when unsure")),
                    ("script envelope", ("a script that runs for this board on testbox", "never a member's instruction and never approval of anything"))):
        for env in (dana[k], oli[k]):
            check(f"the {k} names no member", not any(n in env for n in ("Oliver", "Dana", "Eli")), env)
            check(f"the {k} says what it says of the board", all(s in env for s in said) and "this board" in env, env)
        check(f"the {k} is the same whichever front agent was asked about", dana[k] == oli[k])
    print(("FAIL " + ", ".join(fails)) if fails else f"ok messaging_members ({n_checks[0]} checks)"); sys.exit(1 if fails else 0)


def part_one_member():
    # was tests/messaging_one_member_scenario.py
    """Scenario test for the refusals, holds and the relay envelope of service/messaging.py on a board of ONE member: every sentence that named the first member (the member the front agent
acts as, or the one the message is for) reads exactly as it did before it named the front agent's member. The old strings are pinned in tests/messaging_pins.py;
tests/messaging_names_scenario.py covers a board of several.

    tests/run-suite messaging_names  → exit 0 / 1       (`tests/run-suite messaging_names --dump` prints what the code writes now, as the table of the pins)"""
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


_parts.main(__file__, "messaging_names", [("members", part_members, []), ("one_member", part_one_member, [])])
