"""Scenario test for a canvas that stays on its board (stackshot/service/elsewhere_address_note.py, stackshot/service/canvas_write.py) — fixture data, no live store, no network.

Covers: a canvas address of another board in an ask, brief, description, option, draft or link gives one `notice:` line in the reply of a create and of an update (never a refusal); this board's own
address, an address with another shape (a host, no canvas number, no board word) and a board with no name give none; a note that fails leaves the write saved; the canvas tool refuses a page whose
opening item link names an item of another board.

    uv run tests/elsewhere_address_note_scenario.py        -> exit 0 / 1"""
from _create_env import *
from stackshot.core import config as _cfg
from stackshot.service import elsewhere_address_note as _cbn
from stackshot.web.tools import canvas as _wt_canvas, update as _wt_update

_cfg.CFG["instance"]["board_url"] = BOARD + "/dev"         # this board is named `dev`
_cfg.CFG.setdefault("canvas", {})["write"] = True
(T / "state/canvas").mkdir(parents=True)
OTHER = f"{BOARD}/ops/canvas/12"
MARK = "is a canvas of the ops board"
DD = lambda tail: DESC + "\n- " + tail                    # the description, with one more line: a canvas link is no longer written in an ask (the save check refuses it), so the notice is read from here
STAYS = "a canvas stays on its board"                  # the module's notice text, whatever board it names

out, e = attempt(lambda: mk(description=DD(f"[canvas]({OTHER})")))
check("create: another board's canvas in the description gives the one notice", created(out) and out.count(MARK) == 1 and "\nnotice: " in out and "ops/canvas/12" in out and "canvas tool" in out and "this board" in out, e or out[-500:])
out, e = attempt(lambda: mk(description=DD(f"[canvas]({BOARD}/dev/canvas/12)")))
check("create: this board's own address gives none", created(out) and MARK not in out and STAYS not in out, e or out[-500:])
out, e = attempt(lambda: mk(description=DD("at /ops/canvas/7")))
check("create: the /<board>/canvas/<n> form gives the notice", created(out) and out.count(MARK) == 1, e or out[-500:])
out, e = attempt(lambda: mk(description=DD("at ops/canvas/7")))
check("create: the <board>/canvas/<n> form gives the notice", created(out) and out.count(MARK) == 1, e or out[-500:])
for name, text in (("a host and a canvas path", f"{BOARD}/canvas/7"), ("no number", "see ops/canvas/new"), ("a canvas word in prose", "the canvas of the ops board is long"), ("a number first", "7/canvas/12")):
    kw = {"links": [{"label": "The page", "url": text}]} if text.startswith("https://") else {"description": DD(f"see {text}")}      # this board's own canvas address is no text of a decision's description either: the typed link holds it
    out, e = attempt(lambda: mk(**kw))
    check(f"create: {name} gives none", created(out) and MARK not in out, e or out[-500:])
for field, kw in (("description", {"description": DESC + f"\n- also {OTHER}"}), ("brief", {"brief": f"Background: the plan is on {OTHER} and nowhere else."}),
                  ("draft", {"draft": f"The text to decide on, see {OTHER}."}), ("options", {"options": [{"label": "Approve", "line": "as drawn on ops/canvas/12", "recommended": True}, OPT_YN[1]]}),
                  ("links", {"links": [{"label": "The canvas", "url": OTHER}]})):
    out, e = attempt(lambda: mk(**kw))
    check(f"create: {field} is read", created(out) and out.count(MARK) == 1, e or out[-500:])

item(1, needs=["decision"], ask=ask_of("ship the fix"))
out, e = attempt(lambda: _wt_update.stackshot_update("a1", sender="home-front", links=[{"label": "The canvas", "url": f"{OTHER}"}]))
check("update: another board's canvas in a typed link gives the one notice", out.count(MARK) == 1, e or out[-500:])
check("update: the link is stored as sent", OTHER in json.dumps(rd(1)["metadata"].get("links")), rd(1)["metadata"].get("links"))
out, e = attempt(lambda: _wt_update.stackshot_update("a1", sender="home-front", links=[{"label": "The canvas", "url": f"{BOARD}/dev/canvas/3"}]))
check("update: this board's own address gives none", out and MARK not in out and STAYS not in out, e or out[-500:])

real = _cbn._strings
_cbn._strings = lambda v: (_ for _ in ()).throw(RuntimeError("unreadable"))
try:
    out, e = attempt(lambda: mk(description=DD(f"[canvas]({OTHER})")))
    check("a note that fails: the item is created, with no line", created(out) and MARK not in out, e or out[-500:])
    out, e = attempt(lambda: _wt_update.stackshot_update("a1", sender="home-front", links=[{"label": "The canvas", "url": f"{OTHER}"}]))
    check("a note that fails: the update is saved, with no line", MARK not in out and OTHER in json.dumps(rd(1)["metadata"].get("links")), e or out[-500:])
finally:
    _cbn._strings = real

_cfg.CFG["instance"]["board_url"] = BOARD          # a board with no name: its own canvases cannot be told from another's
out, e = attempt(lambda: mk(description=DD(f"[canvas]({OTHER})")))
check("a board with no name: no line", created(out) and MARK not in out, e or out[-500:])
_cfg.CFG["instance"]["board_url"] = BOARD + "/dev"

# the canvas tool: a page's opening item link names an item of this board; another board's is refused already, as a page with no item link of this board
page = lambda link: f'<html><body><a href="{link}">x#1</a><p>Approve?</p></body></html>'
ok, e = attempt(lambda: _wt_canvas.stackshot_canvas(action="add", page=page(f"{BOARD}/?item=dev/1"), sender="home-front"))
check("canvas add: an item link of this board is accepted", "result: added" in ok, e or ok)
for name, link in (("the shell form", f"{BOARD}/?item=ops/1"), ("the items form", f"{BOARD}/ops/items/1")):
    _, e = attempt(lambda: _wt_canvas.stackshot_canvas(action="add", page=page(link), sender="home-front"))
    check(f"canvas add: an item link of another board ({name}) is refused", "Refused" in e and "no item link" in e, e)
    _, e = attempt(lambda: _wt_canvas.stackshot_canvas(action="update", number=1, page=page(link), sender="home-front"))
    check(f"canvas update: an item link of another board ({name}) is refused", "Refused" in e and "no item link" in e, e)
finish("elsewhere address note scenario")
