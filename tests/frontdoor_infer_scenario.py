"""tests/frontdoor_infer_scenario.py: the board a call goes to when it names none and the caller is on several boards (frontdoor/infer.py, `Door.route`), offline and hermetic.

A door over three made-up boards (board-a, board-b, board-c) and one member on the first two (the third is someone else's), and a stand-in for the question the door asks each board (`door.probe`, which
stands for `GET /frontdoor/owns`). No server, no network. The board's own answer (`web/routes/door_owns.py`) is checked where the board is real, in tests/all_boards_scenario.py.

Checked, one scenario for each way a board is told: an explicit board wins over a qualified id and a recipient; a qualified id (`board-b#2386`, `board-b#s12`) names its board without a question to any board; a qualified id of a board the caller is not on
(or of no board) is refused like any name that does not exist; a bare id (`s12`) in the form of one board only; a bare id both boards claim is refused, naming the choices; a recipient registered on one board only; a recipient on both (or on none) is refused,
naming the choices and the one-line fix; a board that does not answer claims nothing; a caller on one board needs nothing and asks no board; the refusal text for two boards and for three.

    tests/run-suite frontdoor_infer         -> exit 0 / 1"""
import asyncio, json, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
from stackshot.core import frontdoor_config as fc
from stackshot.frontdoor import backend as fdback, infer, provider as prov

tmp = _scratch.mkdtemp(prefix="frontdoor-infer-"); T = pathlib.Path(tmp)
fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")


MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"pat": ["board-a", "board-b"], "lee": ["board-c"], "sam": ["board-a", "board-b", "board-c"]}), encoding="utf-8")
BASE = {"kind": "board", "token_file": f"{tmp}/t"}
cfg = {"frontdoor": {"identity_header": "x-user", "members_file": str(MEMBERS),
                     "backends": [dict(BASE, name=n, url=f"http://127.0.0.1:{8010 + i}/mcp") for i, n in enumerate(("board-a", "board-b", "board-c"))]}}
settings, _ = fc.parse(cfg)
door = prov.Door(settings, fdback.Backends(settings))

# what each board answers: the ids in its letter form and the recipients it has registered
HAS = {"board-a": {"items": {"g7"}, "to": {"alpha-main", "shared-main"}},
       "board-b": {"items": {"s12", "s13"}, "to": {"beta-main", "shared-main"}},
       "board-c": {"items": {"s12"}, "to": {"gamma-main"}}}
asked = []
DOWN = set()
async def probe(board, user, item, to):
    asked.append((board, item, to))
    if board in DOWN:
        return None
    h = HAS[board]
    return {"item": None if item is None else item.lower().replace("#", "") in h["items"], "to": None if to is None else to in h["to"]}
door.probe = probe


def route(user, **args):
    """(the board id, "") or ("", the refusal text) of a call with these arguments."""
    asked.clear()
    try:
        return asyncio.run(door.route(user, dict(args))), ""
    except Exception as e:
        return "", str(e)


# explicit board wins
got, e = route("pat", board="board-a", item_id="board-b#5", to="beta-main")
check("an explicit board wins over a qualified id and a recipient of the other board", got == "board-a" and not asked, (got, e, asked))
got, e = route("pat", board="board-b")
check("an explicit board with nothing else is that board", got == "board-b", (got, e))
got, e = route("pat", board="board-c", item_id="s12")
check("an explicit board the caller is not on is refused as before", not got and "not one of your boards" in e and "board-a, board-b" in e, (got, e))

# a qualified id names the board
got, e = route("pat", item_id="board-b#2386")
check("a qualified id <board>#N names the board, with no question to any board", got == "board-b" and not asked, (got, e, asked))
got, e = route("pat", item_id="Board-B#s12")
check("a qualified id <board>#sN names the board, in any case", got == "board-b" and not asked, (got, e))
got, e = route("pat", item_id="board-c#2386")
check("a qualified id of a board the caller is not on is refused like a name that does not exist", not got and e == prov.not_your_board("board-c", ["board-a", "board-b"]), (got, e))
got, e = route("pat", item_id="nowhere#7")
check("... and so is one of no board at all (the same text)", not got and e == prov.not_your_board("nowhere", ["board-a", "board-b"]), (got, e))
got, e = route("pat", item_id="board-tmp-demo" + chr(35) + "900001")
check("a generic id (a temporary one, board-tmp-<machine>#N) fits every board and decides nothing: the choices are named", not got and e.startswith("board required:") and not asked, (got, e, asked))
got, e = route("pat", item_id="2386")
check("a bare number decides nothing either", not got and e.startswith("board required:"), (got, e))

# a bare id in one board's form
got, e = route("pat", item_id="g7")
check("a bare id in the form of one board (g7) goes to it", got == "board-a" and {a[0] for a in asked} == {"board-a", "board-b"}, (got, e, asked))
got, e = route("pat", item_id="s13")
check("a bare id in the form of the other board (s13) goes to that one", got == "board-b", (got, e))
got, e = route("pat", item_id="s12")
check("a bare id in the form of one board of the caller's two (the third board is not asked: it is not theirs)", got == "board-b" and "board-c" not in {a[0] for a in asked}, (got, e, asked))
got, e = route("sam", item_id="s12")
check("a bare id two boards of the caller's claim is refused, the choices named", not got and e == 'board required: you are on 3 boards (board-a, board-b, board-c); pass board="board-a", "board-b" or "board-c" on this call.', (got, e))
got, e = route("pat", item_id="s#13")
check("a bare id written with a hash (s#13) is a bare id, not a board named s", got == "board-b", (got, e))
got, e = route("pat", item_id="x99")
check("a bare id no board claims is refused, the choices named", not got and e == 'board required: you are on 2 boards (board-a, board-b); pass board="board-a" or "board-b" on this call.', (got, e))

# a recipient on one board
got, e = route("pat", to="alpha-main", text="hi")
check("a recipient registered on one board goes to that board", got == "board-a", (got, e))
got, e = route("pat", to="beta-main")
check("... and the other board's", got == "board-b", (got, e))
got, e = route("pat", to="shared-main")
check("a recipient on both boards is refused, naming the choices and the fix", not got and e == 'board required: you are on 2 boards (board-a, board-b); pass board="board-a" or "board-b" on this call.', (got, e))
got, e = route("pat", to="gamma-main")
check("a recipient only a board of someone else's has is not the caller's: the choices are named", not got and e.startswith("board required:") and "board-c" not in e, (got, e))
got, e = route("pat", item_id="g7", to="beta-main")
check("the item id decides before the recipient", got == "board-a", (got, e))
got, e = route("pat", item_id="x99", to="beta-main")
check("an id no board claims leaves the recipient to decide", got == "board-b", (got, e))
got, e = route("pat")
check("no id and no recipient asks no board and is refused with the choices", not got and e.startswith("board required:") and not asked, (got, e, asked))
DOWN.add("board-b")
got, e = route("pat", to="shared-main")
check("a board that does not answer claims nothing: the other's claim then decides", got == "board-a", (got, e))
got, e = route("pat", to="beta-main")
check("... and a recipient only the silent board has is refused, not sent elsewhere", not got and e.startswith("board required:"), (got, e))
DOWN.clear()

# one board
got, e = route("lee", item_id="s12", to="gamma-main")
check("a caller on one board needs no board and asks none", got == "board-c" and not asked, (got, e, asked))
got, e = route("nobody", item_id="s12")
check("a caller on no board is refused as before", not got and e == prov.not_a_member("nobody"), (got, e))

# texts
check("the refusal names the one-line fix", prov.board_required(["a", "b"]) == 'board required: you are on 2 boards (a, b); pass board="a" or "b" on this call.', prov.board_required(["a", "b"]))
check("the board parameter's text says what decides it", "<board>#N" in prov.BOARD_PARAM["description"] and "`to`" in prov.BOARD_PARAM["description"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
