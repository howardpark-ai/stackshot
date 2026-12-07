"""Scenario test for the notice of a decision whose ask rests on nothing to open (the create and update tools' replies) — fixture data, no live store, no network.

Covers: a create of a needs=decision item whose ask links no page, with no draft and no canvas, is accepted (a notice, never a refusal) and its reply carries the one line; none when the ask links a
page, when the item has a draft, or when it needs no decision; an update that sets such an ask carries the line too; the line is a reply line only (the item is stored as sent).

    uv run tests/create_page_notice_scenario.py        → exit 0 / 1"""
from _create_env import *

NOTE = "rests on nothing to open"
out, e = attempt(lambda: mk())
check("an ask with no page, draft or canvas: created, with the one notice line", created(out) and out.count(NOTE) == 1 and "\nnotice: this decision's ask" in out and "problems in this call" not in out, e or out[-400:])
check("the notice says what to link", "Link the page it rests on in the ask's Decide part" in out and "draft" in out, out[-500:])
out, e = attempt(lambda: mk(ask=ask_of(f"whether to ship the fix [page]({LINK})")))
check("the ask links a page: no notice", created(out) and NOTE not in out, e or out[-400:])
out, e = attempt(lambda: mk(draft="The text to decide on, as the owner will read it."))
check("the item holds a draft: no notice", created(out) and NOTE not in out, e or out[-400:])
out, e = attempt(lambda: mk(needs=[], ask=None, next="Oliver: read the item"))
check("no decision needed: no notice", not NOTE in str(out), e or out[-400:])

item(1, needs=["decision"], ask=ask_of(f"ship the fix [page]({LINK})"))
from stackshot.web.tools import update as _wt_update      # the tool's reply (the notice is its last lines), not the service's
out, e = attempt(lambda: _wt_update.stackshot_update("a1", sender="home-front", ask=ask_of("ship the other fix")))
check("update: a new ask with no page carries the notice", NOTE in out, e or out[-400:])
check("update: the ask is stored as sent", rd(1)["metadata"]["ask"] == ask_of("ship the other fix"), rd(1)["metadata"].get("ask"))
finish("create page notice scenario")
