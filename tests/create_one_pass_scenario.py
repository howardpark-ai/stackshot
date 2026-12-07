"""Scenario test for one reply with every fault of a create or an update that sets a decision's ask (the checks at the real boundary: the create and update tools) — fixture data, no live store, no network.

The faults of one create used to show in layers: an ask not in the form stopped the checks of the decision, so a mockup named and not linked, or alternatives with no options, showed one send later
("Not checked yet"). Covers: an ask not in the form, a mockup mention and alternatives named with no options come in one reply on a create and on an update; a bad ask beside bad options; one
fault alone reads as it always did; nothing is written; a good create is unchanged.

    uv run tests/create_one_pass_scenario.py        → exit 0 / 1"""
from _create_env import *

D1 = DESC + f"\n- Pick between two layouts, drawn in [the mockup]({ART})"
out, e = attempt(lambda: mk(ask=NOASK, description=D1))
check("create: refused with every fault in one reply", not out and e.startswith("Refused: 3 problems in this call"), e or out)
check("create: the ask's form fault is listed", "ask must read" in e and "the part By is missing" in e, e)
check("create: the mockup mention is listed", ART in e and "[mockup](" in e, e)
check("create: the alternatives with no options are listed", "names alternatives" in e, e)
check("create: only the checks of the ask's own parts wait for the ask to be fixed, none of the item as stored", "the checks of the item as this create would store it" not in e and e.count("Not checked yet") <= 1 and "other checks of the decision" not in e, e)
check("create: the unchecked parts come after one header, one short line each", "\nNot checked yet (" in e and all(l.startswith("- ") for l in e.split("\nNot checked yet (")[1].split("\n")[1:]), e)
check("create: nothing is written", nfiles() == 0, nfiles())

out, e = attempt(lambda: mk(ask=NOASK))
check("create: one fault alone is refused with its own text", e.startswith("Refused: ask must read") and "problems in this call" not in e, e)
out, e = attempt(lambda: mk(description=DESC + f"\n- Drawn in [the mockup]({ART})"))
check("create: a mockup mention alone is refused with its own text", e.startswith("Refused: this needs=decision item") and "problems in this call" not in e, e or out)

item(1, needs=["decision"], ask=ask_of("ship the fix"))
was = raw(1)
out, e = attempt(lambda: upd(1, ask=NOASK, description=D1))
check("update: the ask's fault, the mockup mention and the alternatives come in one reply",
      e.startswith("Refused: 3 problems in this call") and "ask must read" in e and ART in e and "names alternatives" in e and "the checks of the item as this call would store it" not in e, e or out)
check("update: nothing is written", raw(1) == was, None)

out, e = attempt(lambda: mk(ask=NOASK, options=BAD_OPTS))
check("create: a bad ask and bad options come in one reply", e.startswith("Refused: 2 problems in this call") and "ask must read" in e and "options takes" in e, e or out)
check("create: …and the checks that read the options are named as not made, not kept as a second fault of them",
      "alternatives named" in e and "problems in this call" in e and "(3)" not in e, e)
out, e = attempt(lambda: mk(ask=NOASK, options=BAD_OPTS, description=D1))
check("create: a bad ask, bad options and a mockup mention come in one reply", e.startswith("Refused: 3 problems in this call") and ART in e, e or out)

out, e = attempt(lambda: mk(ask=ask_of(f"whether to ship the fix [page]({LINK})"), options=OPT_YN))
check("a good decision create is accepted as before", created(out) and "problems in this call" not in out, e or out[-300:])
finish("create one pass scenario")
