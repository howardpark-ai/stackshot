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
got, e = route("pat", item_id="g7", to="alpha-main")
check("an item id and a recipient of the same board agree: that board", got == "board-a", (got, e))
got, e = route("pat", item_id="g7", to="beta-main")
check("an item id one board claims and a recipient only the other has is a conflict, both named, never the first's pick", not got and "board-a" in e and "board-b" in e and "item id" in e and 'pass board="board-a" or "board-b"' in e, (got, e))
got, e = route("pat", item_id="s12", to="shared-main")
check("... an item id one board claims with a recipient both have is that board's", got == "board-b", (got, e))
got, e = route("pat", item_id="x99", to="beta-main")
check("an id no board claims leaves the recipient to decide", got == "board-b", (got, e))
got, e = route("pat")
check("no id and no recipient asks no board and is refused with the choices", not got and e.startswith("board required:") and not asked, (got, e, asked))
DOWN.add("board-b")
got, e = route("pat", to="shared-main")
check("a board that does not answer: the other's single yes does not decide, the silent board is named with the fix", not got and e == 'board "board-b" did not answer, so this call cannot be placed on one board from its item id or recipient; pass board="board-a" or "board-b" on this call.', (got, e))
got, e = route("pat", item_id="g7")
check("... the same for a bare id", not got and "board-b" in e and "did not answer" in e, (got, e))
got, e = route("pat", to="beta-main")
check("... a recipient only the silent board has is refused too, the choices named (no yes to rest a pick on)", not got and e.startswith("board required:") and "board-b" in e, (got, e))
got, e = route("pat", to="nobody-has-it")
check("... a recipient no answering board has is the plain refusal (nothing was picked)", not got and e.startswith("board required:"), (got, e))
got, e = route("pat", board="board-a", to="shared-main")
check("... an explicit board needs no answer", got == "board-a", (got, e))
DOWN.clear()

# a board named by one letter: `a#12` is that board's item, not a bare id
LET = T / "members-letters.json"
LET.write_text(json.dumps({"pat": ["a", "s"]}), encoding="utf-8")
lsettings, _ = fc.parse({"frontdoor": {"identity_header": "x-user", "members_file": str(LET),
                                       "backends": [dict(BASE, name=n, url=f"http://127.0.0.1:{8020 + i}/mcp") for i, n in enumerate(("a", "s"))]}})
ldoor = prov.Door(lsettings, fdback.Backends(lsettings))
HAS.update({"a": {"items": {"a1"}, "to": set()}, "s": {"items": {"s1"}, "to": set()}})
ldoor.probe = probe
HASH = chr(35)
asked.clear()
got = asyncio.run(ldoor.route("pat", {"item_id": "a" + HASH + "12"}))
check("a one-letter board name before the hash names the board by its name, with no question asked", got == "a" and not asked, (got, asked))
got = asyncio.run(ldoor.route("pat", {"item_id": "S" + HASH + "7"}))
check("... the other letter, in any case", got == "s" and not asked, (got, asked))
try:
    asyncio.run(ldoor.route("pat", {"item_id": "a12"})); r12 = ""
except Exception as ex:
    r12 = str(ex)
check("the same letters with no hash are a bare id: asked, and refused with the choices when no board has it", r12.startswith("board required:") and any(a[1] == "a12" for a in asked), (r12, asked))
asked.clear()
got = asyncio.run(ldoor.route("pat", {"item_id": "s1"}))
check("... a bare id of one board's form (s1) goes to it", got == "s" and {a[0] for a in asked} == {"a", "s"}, (got, asked))
try:
    asyncio.run(ldoor.route("pat", {"item_id": "z" + HASH + "5"})); rz = ""
except Exception as ex:
    rz = str(ex)
check("... a letter that is no board's name or alias, before a hash, is read as a bare id: no board has it, so the choices are named", rz.startswith("board required:") and not rz.startswith("board 'z'"), rz)

# one board
got, e = route("lee", item_id="s12", to="gamma-main")
check("a caller on one board needs no board and asks none", got == "board-c" and not asked, (got, e, asked))
got, e = route("nobody", item_id="s12")
check("a caller on no board is refused as before", not got and e == prov.not_a_member("nobody"), (got, e))

# the real probe (`infer.over_http`): URL, headers, timeout and JSON guard, against stand-in boards answering /frontdoor/owns on the loopback
async def real_probe():
    from urllib.parse import parse_qs, urlsplit
    ident_file = T / "identity.key"
    fd = os.open(ident_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write("identity-secret-0123456789abcdef\n")
    tokens = {}
    for n in ("north", "south", "slow", "junk", "oops", "wrong", "refused"):
        tokens[n] = T / f"{n}.token"
        fd = os.open(tokens[n], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: f.write(f"TOKEN-{n}-0123456789abcdef\n")
    seen, release, tasks, servers = [], asyncio.Event(), set(), {}
    body_of = {"north": b'{"item": true, "to": false}', "south": b'{"item": false, "to": null}', "junk": b"<html>not json</html>", "oops": b"", "slow": b"", "wrong": b'{"item": "yes", "to": null}'}

    def handler(name):
        async def serve(reader, writer):
            tasks.add(asyncio.current_task())
            try:
                head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
                hdr = {k.lower(): v for k, _, v in (ln.partition(": ") for ln in head[1:] if ln)}
                seen.append((name, head[0], hdr))
                if name == "slow":
                    await release.wait()
                    return
                status = b"500 Internal Server Error" if name == "oops" else b"200 OK"
                body = body_of[name]
                writer.write(b"HTTP/1.1 " + status + b"\r\nContent-Type: application/json\r\nContent-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
                await writer.drain()
            except (asyncio.CancelledError, ConnectionError, asyncio.IncompleteReadError):
                pass
            finally:
                writer.close()
        return serve
    try:
        for n in body_of:
            servers[n] = await asyncio.start_server(handler(n), "127.0.0.1", 0)
        port = {n: sv.sockets[0].getsockname()[1] for n, sv in servers.items()}
        import socket
        with socket.socket() as probe_sock:
            probe_sock.bind(("127.0.0.1", 0)); port["refused"] = probe_sock.getsockname()[1]      # bound and then closed: nothing listens, a connection is refused
        mf = T / "members-real.json"; mf.write_text(json.dumps({"pat": ["north", "south", "slow", "junk", "oops", "wrong", "refused"]}), encoding="utf-8")
        st, _ = fc.parse({"frontdoor": {"identity_header": "x-user", "members_file": str(mf), "identity_secret_file": str(ident_file), "backend_timeout_seconds": 0.5,
                                        "backends": [dict(kind="board", name=n, url=f"http://127.0.0.1:{port[n]}/mcp", token_file=str(tokens[n])) for n in tokens]}})
        d = prov.Door(st, fdback.Backends(st))
        got = await infer.over_http(d, "north", "pat", "s12", "alpha-main")
        check("the real probe asks <board origin>/frontdoor/owns with item and to, and reads the JSON object", got == {"item": True, "to": False}, got)
        sent = [x for x in seen if x[0] == "north"]
        q = parse_qs(urlsplit(sent[0][1].split(" ")[1]).query) if sent else {}
        check("... the request line, the board's own bearer and the signed identity of the caller",
              sent and sent[0][1].startswith("GET /frontdoor/owns?") and q == {"item": ["s12"], "to": ["alpha-main"]} and sent[0][2].get("authorization") == "Bearer TOKEN-north-0123456789abcdef"
              and sent[0][2].get("x-stackshot-identity", "").startswith("v1."), sent)
        await infer.over_http(d, "north", "pat", None, "alpha-main")
        last = [x for x in seen if x[0] == "north"][-1]
        check("... a question without an item sends no item", "item" not in parse_qs(urlsplit(last[1].split(" ")[1]).query), last)
        t0 = asyncio.get_running_loop().time()
        got = await infer.over_http(d, "slow", "pat", "s12", None)
        took = asyncio.get_running_loop().time() - t0
        check("a board that never answers is None inside the timeout (0.5 s here), and the wait ends", got is None and took < 3, (got, took))
        check("... a body that is no JSON, and an HTTP 500, are None", await infer.over_http(d, "junk", "pat", "s12", None) is None and await infer.over_http(d, "oops", "pat", "s12", None) is None)
        check("... an object whose asked key is no true or false is None: a yes must be a boolean", await infer.over_http(d, "wrong", "pat", "s12", None) is None)
        check("... a board whose connection is refused is None at once", await infer.over_http(d, "refused", "pat", "s12", None) is None)
        d.members = lambda: {"pat": ["north", "south", "slow"]}
        try:
            await d.route("pat", {"item_id": "s12"}); r = ""
        except Exception as ex:
            r = str(ex)
        check("through the door: south says no, north says yes, slow never answers: refused, slow named, the fix given",
              r == 'board "slow" did not answer, so this call cannot be placed on one board from its item id or recipient; pass board="north", "south" or "slow" on this call.', r)
        d.members = lambda: {"pat": ["north", "south"]}
        got = await d.route("pat", {"item_id": "s12"})
        check("through the door: with both boards answering, one yes decides", got == "north", got)
    finally:
        release.set()
        for t in list(tasks): t.cancel()
        for sv in servers.values(): sv.close()
        for sv in servers.values(): await sv.wait_closed()

asyncio.run(real_probe())

# texts
check("the refusal names the one-line fix", prov.board_required(["a", "b"]) == 'board required: you are on 2 boards (a, b); pass board="a" or "b" on this call.', prov.board_required(["a", "b"]))
check("the board parameter's text says what decides it", "<board>#N" in prov.BOARD_PARAM["description"] and "`to`" in prov.BOARD_PARAM["description"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
