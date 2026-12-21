"""Scenario test for a mockup named by its number ("canvas 296", "mockup 12") with no link in the ask (the checks at the real boundary: the create and update tools) — fixture data, no live store, no network.

Covers: a needs=decision create whose description, next, options or ask names a canvas or a mockup by number and links none in the ask is refused the way a missing link is, with the board's canvas
address built for a canvas number; no refusal when the ask holds the link, when the number is part of a link, when the words are no design ("canvas" with no number) or the item needs no decision; the
same on an update; it comes in the one reply with other faults; nothing is written.

    uv run tests/create_mockup_number_scenario.py        → exit 0 / 1"""
from _create_env import *

D = lambda tail: DESC + "\n- " + tail
import hashlib
from stackshot.service import canvas as _canvas_store
def put_canvas(number, title):      # a canvas record of this board: canvas=<n> is stored only for a canvas the board keeps
    d = pathlib.Path(_canvas_store.root()) / str(number); d.mkdir(parents=True)
    page = f"<!doctype html><title>{title}</title><p>{title}</p>".encode(); sha = hashlib.sha256(page).hexdigest(); (d / f"{sha}.html").write_bytes(page)
    (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": number, "title": title, "item": "a10", "current": {"sha256": sha, "bytes": len(page), "modified": now0 - 600, "session": "home-front"}, "versions": []}))
put_canvas(296, "The layout")
out, e = attempt(lambda: mk(description=D("The layout is drawn in canvas 296.")))
check("create: canvas 296 in the description is refused", e.startswith("Refused: this needs=decision item names canvas 296 in its description in words") and not out, e or out)
check("create: the refusal says to pass canvas=296 and hands back no link to put in the ask", "Pass canvas=296" in e and "[mockup](" not in e, e)
check("create: the canvas refusal says the board draws the canvas on its own line under the question", "on its own line right under the question" in e, e)
check("create: nothing is written", nfiles() == 0, nfiles())
out, e = attempt(lambda: mk(description=D("See Mockup #12 for the layout.")))
check("create: a mockup number is refused too, with the link left to the writer", "names mockup 12 in its description" in e and "[mockup](<the mockup link>)" in e, e or out)
out, e = attempt(lambda: mk(**{"next": "Oliver: look at canvas 296 and answer the ask"}))
check("create: a number in next is refused", "names canvas 296 in its next" in e, e or out)
out, e = attempt(lambda: mk(options=[{"label": "Approve", "line": "Take the layout of canvas 296.", "recommended": True}, {"label": "Decline", "line": "Keep things as they are.", "recommended": False}]))
check("create: a number in an option is refused", "names canvas 296 in its options" in e, e or out)
out, e = attempt(lambda: mk(ask=ask_of("ship the layout of canvas 296")))
check("create: a number in the ask itself is refused", "names canvas 296 in its ask" in e, e or out)

out, e = attempt(lambda: mk(description=D("The layout is drawn in canvas 296."), canvas=296))
check("the canvas field is set: the mention in the description is fine", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D(f"Drawn in [canvas 296]({CANVAS}).")))
check("a link whose words hold the number is judged as a link (refused: the number goes in canvas=)", e.startswith("Refused: this needs=decision item links canvas 296") and "Pass canvas=296" in e, e or out)
out, e = attempt(lambda: mk(description=D("The canvas is wide and the mockup is plain.")))
check("the words with no number are no design: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D("Version 2 of the canvas, 3 mockups.")))
check("a number that is not the next word is no design: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D("The `canvas 296` command opens nothing; the `mockup 12` flag is old.")))
check("a number inside a backtick code span is no design: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D("Reviewed canvas 3 of 5 and mockup 2 of 4 so far.")))
check("an N of M count is no design: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D("Reviewed canvas 3/5 so far.")))
check("an N/M count is no design: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(description=D("The `x` flag is old; see canvas 296.")))
check("a code span elsewhere does not hide a plain mention: refused", "names canvas 296 in its description" in e, e or out)
out, e = attempt(lambda: mk(description=D("A stray ` here.\n- The layout is drawn in canvas 296.\n- And another ` there.")))
check("two stray backticks on different lines hide nothing: refused", "names canvas 296 in its description" in e, e or out)
out, e = attempt(lambda: mk(description=D("A stray ` here.\n- Run `canvas 296` once.")))
check("a stray backtick on an earlier line leaves a later one-line code span hiding its own words: created", created(out), e or out[-300:])
out, e = attempt(lambda: mk(needs=[], ask=None, next="home-front: write the page", description=D("Drawn in canvas 296.")))
check("no decision needed: the mention is not judged", created(out), e or out[-300:])

n0 = nfiles()
out, e = attempt(lambda: mk(ask=NOASK, description=D("Drawn in canvas 296.")))
check("a bare mention and a bad ask come in one reply", e.startswith("Refused: 2 problems in this call") and "ask must read" in e and "names canvas 296" in e, e or out)
check("nothing is written by the refusals", nfiles() == n0, (nfiles(), n0))

item(1, needs=["decision"], ask=ask_of("ship the fix"))
was = raw(1)
out, e = attempt(lambda: upd(1, description=D("Drawn in canvas 296.")))
check("update: a bare mention in the description is refused", "names canvas 296 in its description" in e, e or out)
check("update: nothing is written", raw(1) == was, None)
out, e = attempt(lambda: upd(1, canvas=296, description=D("Drawn in canvas 296.")))
check("update: the canvas field is set with the mention: accepted", not e and rd(1)["metadata"].get("canvas") == 296, e or rd(1)["metadata"])
finish("create bare canvas scenario")
