"""Scenario test for the By part of an ask: the tools teach `By: no date` in the tool text and in the refusals (the checks at the real boundary: the create and update tools) — fixture data, no live store, no network.

Covers: an ask refused for its shape tells what By names (a real outside date, never a made-up buffer) and that "By: no date" is the form when there is none;  the create and update tool text say the same; an ask with "By: no date" is accepted as it is; a real date is accepted too.

    uv run tests/create_by_no_date_scenario.py        → exit 0 / 1"""
from _create_env import *

RULE = 'never a buffer you made up; with none, write "By: no date"'

out, e = attempt(lambda: mk(ask=NOASK))
check("a misshaped ask is refused and the refusal teaches By: no date", e.startswith("Refused: ask must read") and RULE in e and "By names a real date from outside" in e, e or out)
out, e = attempt(lambda: mk(ask="Decide: ship the fix · Recommend: yes · Stakes: a week · By: "))
check("an empty By is refused and the refusal teaches By: no date", RULE in e, e or out)
out, e = attempt(lambda: mk(ask="Decide: ship the fix · Recommend: yes · Stakes: a week · By: no date", description=DESC))
check("By: no date is accepted as it is", created(out), e or out)
out, e = attempt(lambda: mk(ask=ask_of("ship the fix", by="Mon Jun 8th 2099")))
check("a real date is accepted as it is", created(out), e or out)

item(1, needs=["decision"], ask=ask_of("ship the fix"))
out, e = attempt(lambda: upd(1, ask=NOASK))
check("update: a misshaped ask is refused with the same teaching", RULE in e, e or out)

for tool in ("create", "update"):
    text = (pathlib.Path(STACK) / f"stackshot/web/tools/text/{tool}.md").read_text(encoding="utf-8")
    check(f"{tool} tool text teaches By: no date", "never a buffer you made up" in text and 'By: no date' in text, None)
shared = (pathlib.Path(STACK) / "stackshot/web/tools/text/shared.md").read_text(encoding="utf-8")
check("the shared ask text teaches By: no date", "never a buffer you made up" in shared and "no date" in shared, None)
finish("create by no date scenario")
