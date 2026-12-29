"""The front door and the board names behind it: its access log, the board it picks for a call that names none and the name a board behind it checks.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite door_names  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_frontdoor_access():
    """tests/frontdoor_access_scenario.py: the front door's access-log lines (`stackshot/core/access_log.py`, written by `frontdoor/provider.py`, `frontdoor/app.py` and `frontdoor/signin.py`).

Hermetic: stand-in brains on loopback ports behind the real front door, the sign-in service as an ASGI app with its board's answer stood in, fake clock, scratch folder, no network.

Covers:
  * a call a member makes writes one `call` line with the member's key, the board, the tool and `ok`; never the arguments, the token or the caller's address;
  * the same (member, board, tool) in one minute is one line, and the next minute's line carries `count` (the calls since the last line); another tool, board or member has a line of its own;
  * a call that fails (the board is down) still writes one line, outcome `error`, and a second failure in the same minute does not write another;
  * a refusal (a member of no board, a board the member is not on, a tool that is not offered, no identity) goes through the rate-limited `refusal`: once per member and reason in an hour,
    at most 60 lines a reason, and never carries the typed board name;
  * a tool name that is not name-shaped (an address, a sentence) is written as `?`; only [A-Za-z0-9_.-], at most 64 characters, is kept;
  * the sign-in service writes `token_refused` for a token the board refuses, a machine token and an address that is a key of the members file, with no token text in it;
  * no token (the caller's bearer, the board's token) is in the file or in what the logger printed; `/healthz` writes nothing.

    tests/run-suite door_names       -> exit 0 / 1"""
    import asyncio, io, json, logging, os, pathlib, sys
    from dataclasses import replace

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _env, _scratch
    import _frontdoor_brains as fb
    import httpx
    from stackshot.core import access_log, frontdoor_signin_config as sc
    from stackshot.frontdoor import signin

    logging.getLogger("fastmcp").setLevel(logging.CRITICAL)
    tmp = _scratch.mkdtemp(prefix="frontdoor-access-"); T = pathlib.Path(tmp)
    fails, ran = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}: {str(got)[:600]}", flush=True)

    CLOCK = [1_800_000_000.0]
    FILE = T / "access" / "log.jsonl"
    _env.clock(lambda: CLOCK[0], "access_log")
    access_log._mono = lambda: CLOCK[0]
    from stackshot.core import frontdoor_identity as ident
    access_log._file = lambda ts: FILE
    JOURNAL = io.StringIO()
    jh = logging.StreamHandler(JOURNAL); jh.setFormatter(logging.Formatter("%(message)s"))
    access_log._handler_ready = True; access_log.LOG.addHandler(jh); access_log.LOG.setLevel(logging.INFO); access_log.LOG.propagate = False
    ALL = io.StringIO()      # every line the front door's own loggers print too
    ah = logging.StreamHandler(ALL)
    for n in ("stackshot.frontdoor", "stackshot.access"):
        logging.getLogger(n).addHandler(ah); logging.getLogger(n).setLevel(logging.INFO)


    def lines():
        return [json.loads(x) for x in FILE.read_text().splitlines()] if FILE.exists() else []


    def calls(since=0):
        return [x for x in lines()[since:] if x["event"] == "call"]


    async def main():
        team, other = fb.Brain("team").start(), fb.Brain("other").start()
        team.pages["notes/a"] = "SECRET-PAGE-BODY"
        stopped = fb.Brain("gone").start()
        members = {"alice": ["team", "gone"], "bob": ["team", "other"], "carol": ["other"], "dave@example.com": ["team"]}
        d = fb.Door(tmp, {"team": (team, "team"), "other": (other, "other"), "gone": (stopped, "gone")}, members)
        tokens = [team.token, other.token, stopped.token, "CALLER-alice", "CALLER-bob"]
        try:
            # --- accepted calls
            async with d.client("alice") as ca, d.client("bob") as cb:
                await ca.list_tools()
                n0 = len(lines())
                await fb.call(ca, "get_page", {"slug": "notes/a", "board": "team"})
                got = calls(n0)
                check("a call writes one line", len(got) == 1, got)
                r = got[0] if got else {}
                check("the line says member, board, tool and ok", (r.get("actor"), r.get("board"), r.get("tool"), r.get("outcome"), r.get("count")) == ("alice", "team", "get_page", "ok", 1), r)
                check("the line holds no argument and no address", "notes/a" not in json.dumps(r) and "@" not in json.dumps(r), r)
                n1 = len(lines())
                for _ in range(5):
                    await fb.call(ca, "get_page", {"slug": "notes/a", "board": "team"})
                check("the same member, board and tool in one minute writes no more", calls(n1) == [], calls(n1))
                await fb.call(ca, "search", {"query": "x", "board": "team"})
                await fb.call(cb, "get_page", {"slug": "notes/a", "board": "team"})
                got = calls(n1)
                check("another tool and another member each write a line", sorted((x["actor"], x["tool"]) for x in got) == [("alice", "search"), ("bob", "get_page")], got)
                CLOCK[0] += 61
                n2 = len(lines())
                await fb.call(ca, "get_page", {"slug": "notes/a", "board": "team"})
                got = calls(n2)
                check("the next minute writes a line that counts the calls since the last one", len(got) == 1 and got[0]["count"] == 6, got)
                n3 = len(lines())
                await fb.call(cb, "get_page", {"slug": "notes/a", "board": "other"})
                check("another board is another line", [x["board"] for x in calls(n3)] == ["other"], calls(n3))

                # --- a call that fails still logs once
                stopped.stop()
                n4 = len(lines())
                e1 = await fb.refusal(ca, "get_page", {"slug": "x", "board": "gone"})
                e2 = await fb.refusal(ca, "get_page", {"slug": "x", "board": "gone"})
                got = calls(n4)
                check("a call to a board that is down fails", e1 is not None and e2 is not None, (e1, e2))
                check("it still writes one line, outcome error, once in the minute", len(got) == 1 and got[0]["outcome"] == "error" and got[0]["board"] == "gone" and got[0]["reason"] == "backend_failed", got)

                # --- refusals
                n5 = len(lines())
                for _ in range(4):
                    await fb.refusal(cb, "get_page", {"slug": "x", "board": "typed-name-xyz"})
                got = lines()[n5:]
                check("a board the member is not on is one refusal line a member and reason in an hour", len(got) == 1 and got[0]["event"] == "call" and got[0]["outcome"] == "refused" and got[0]["reason"] == "unknown_board" and got[0]["actor"] == "bob" and got[0]["tool"] == "get_page", got)
                check("the refusal does not carry the typed board name", "typed-name-xyz" not in json.dumps(got), got)
                async with d.client("nobody@example.com") as cn:
                    n6 = len(lines())
                    try:
                        await cn.list_tools()
                    except Exception:
                        pass
                    e = await fb.refusal(cn, "get_page", {"slug": "x"})
                    got = lines()[n6:]
                    check("a caller on no board is refused with a reason", e is not None and any(x["reason"] == "not_member" and x["outcome"] == "refused" for x in got), (e, got))
                WHY = sorted(ident.REFUSALS)[0]
                BARRED = ident.barred(WHY, "barred.person@example.com")
                async with d.client(BARRED) as cbar:
                    n6b = len(lines())
                    await fb.refusal(cbar, "get_page", {"slug": "x"})
                    got = [x for x in lines()[n6b:] if x["event"] == "call"]
                    check("a barred sign-in is one refusal line, reason not_admitted, with no actor", len(got) == 1 and got[0]["reason"] == "not_admitted" and got[0]["actor"] == "", got)
                check("no address of the caller on no board or a barred one is in the file or the logger output",
                      not any(a in FILE.read_text() + JOURNAL.getvalue() + ALL.getvalue() for a in ("nobody@example.com", "barred.person@example.com")),
                      [a for a in ("nobody@example.com", "barred.person@example.com") if a in FILE.read_text() + JOURNAL.getvalue()])
                check("the not_member line has no actor", all(x["actor"] == "" for x in lines() if x["reason"] == "not_member"), [x for x in lines() if x["reason"] == "not_member"])
                async with d.client("dave@example.com") as cd:
                    await cd.list_tools()
                    n6c = len(lines())
                    await fb.refusal(cd, "dave@example.com_" + "x" * 200, {})
                    got = [x for x in lines()[n6c:] if x["event"] == "call"]
                    check("a tool that is not offered, asked by an identity that is an address, is one refusal with no actor and a short tool name",
                          len(got) == 1 and got[0]["reason"] == "not_offered" and got[0]["actor"] == "" and 0 < len(got[0]["tool"]) <= 64, got)
                    check("a tool name typed as an address is written as a question mark, never as typed text", len(got) == 1 and got[0]["tool"] == "?", got)
                    check("that address is not in the file or the logger output", "dave@example.com" not in FILE.read_text() + JOURNAL.getvalue())
                CLOCK[0] += 3601
                n7 = len(lines())
                await fb.refusal(cb, "get_page", {"slug": "x", "board": "typed-name-xyz"})
                check("the refusal is written again in the next hour", len(lines()) > n7, lines()[n7:])

            # --- refusals are capped for whoever asks
            n8 = len(lines())
            for i in range(200):
                access_log.refusal("call", reason="not_member", actor=f"m{i}", tool="get_page")
            got = [x for x in lines()[n8:] if x["event"] == "call"]
            check("refusals of one reason are capped at the hour's limit", len(got) <= access_log.CAP, len(got))

            # --- the gate and /healthz
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=d.server.srv.config.app), base_url="http://door.invalid") as h:
                n9 = len(lines())
                await h.get("/healthz")
                check("a health check writes nothing", len(lines()) == n9)
                r = await h.post("/mcp", json={})
                check("a request with no identity is 401 and one refusal line", r.status_code == 401 and any(x["reason"] == "no_identity" for x in lines()[n9:]), (r.status_code, lines()[n9:]))

            # --- the sign-in service
            vf = T / "verify.key"; vf.write_text("verify-secret-for-this-test-0002\n"); vf.chmod(0o600)
            mf = T / "signin-members.json"; mf.write_text(json.dumps({"alice": {"boards": ["team"], "emails": ["alice@example.com"]}, "stray@example.com": {"boards": ["team"], "emails": ["x@example.com"]}}))
            st = replace(sc.parse({})[0], present=True, port=1, board_verify_url="http://127.0.0.1:9/frontdoor/verify", verify_secret_file=str(vf), members_file=str(mf), timeout_seconds=1.0)
            app, svc = signin.build(st)
            verdicts = {}
            async def ask(secret, token):
                return verdicts.get(token, ("refused", ""))
            svc.ask = ask
            BAD, MACH, STRAY, GOOD = "tok-bad-aaaaaaaaaaaaaaaa", "tok-machine-bbbbbbbbbbbb", "tok-stray-cccccccccccc", "tok-good-dddddddddddd"
            verdicts.update({MACH: ("machine", "ops@example.com"), STRAY: ("ok", "stray@example.com"), GOOD: ("ok", "alice@example.com")})
            tokens += [BAD, MACH, STRAY, GOOD]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid") as h:
                n10 = len(lines())
                for tk, want in ((BAD, 401), (MACH, 403), (STRAY, 403), (GOOD, 200)):
                    r = await h.get("/verify", headers={"Authorization": f"Bearer {tk}"})
                    check(f"sign-in answers {want}", r.status_code == want, r.status_code)
                r = await h.get("/verify")
                got = [x for x in lines()[n10:] if x["event"] == "token_refused"]
                check("each refused token class writes one token_refused line with its reason", sorted(x["reason"] for x in got) == ["bad_token", "machine_token", "no_token", "not_a_sign_in_address"], got)
                check("an accepted token writes no refusal", all(x["outcome"] == "refused" for x in got), got)
                for _ in range(10):
                    await h.get("/verify", headers={"Authorization": f"Bearer {BAD}"})
                check("a token refused again is not written again", len([x for x in lines()[n10:] if x["reason"] == "bad_token"]) == 1)
            await svc.aclose()

            # --- no token in anything written
            text = FILE.read_text() + JOURNAL.getvalue() + ALL.getvalue()
            check("no token text in the file or the logger output", not any(t in text for t in tokens), [t for t in tokens if t in text])
            check("the file has the member keys and the journal has the same lines", '"actor":"alice"' in text and "access {" in JOURNAL.getvalue())
            check("every file line is one JSON object", all(isinstance(x, dict) for x in lines()))
            check("no page body in the log", "SECRET-PAGE-BODY" not in text)
        finally:
            d.stop()
            for b in (team, other, stopped):
                b.stop()


    try:
        asyncio.run(main())
    except Exception as e:      # noqa: BLE001
        import traceback; traceback.print_exc(); fails.append(f"the scenario raised {type(e).__name__}: {e}")
    print(("ok" if not fails else "FAILED") + f": front door access-log scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
    sys.exit(1 if fails else 0)


def part_frontdoor_infer():
    """tests/frontdoor_infer_scenario.py: the board a call goes to when it names none and the caller is on several boards (frontdoor/infer.py, `Door.route`), offline and hermetic.

A door over three made-up boards (board-a, board-b, board-c) and one member on the first two (the third is someone else's), and a stand-in for the question the door asks each board (`door.probe`, which
stands for `GET /frontdoor/owns`). No server, no network. The board's own answer (`web/routes/door_owns.py`) is checked where the board is real, in tests/all_boards_scenario.py.

Checked, one scenario for each way a board is told: an explicit board wins over a qualified id and a recipient; a qualified id (`board-b#2386`, `board-b#s12`) names its board without a question to any board; a qualified id of a board the caller is not on
(or of no board) is refused like any name that does not exist; a bare id (`s12`) in the form of one board only; a bare id both boards claim is refused, naming the choices; a recipient registered on one board only; a recipient on both (or on none) is refused,
naming the choices and the one-line fix; a board that does not answer claims nothing; a caller on one board needs nothing and asks no board; the refusal text for two boards and for three.

    tests/run-suite door_names         -> exit 0 / 1"""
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


    # explicit board wins, except over an item id that names another of the caller's boards (below)
    got, e = route("pat", board="board-a", item_id="g7", to="beta-main")
    check("an explicit board wins over a bare id and a recipient of the other board", got == "board-a" and not asked, (got, e, asked))
    got, e = route("pat", board="board-b")
    check("an explicit board with nothing else is that board", got == "board-b", (got, e))
    got, e = route("pat", board="board-c", item_id="s12")
    check("an explicit board the caller is not on is refused as before", not got and "not one of your boards" in e and "board-a, board-b" in e, (got, e))

    # an item id that names another of the caller's boards than `board` does: driven through the tool itself, since what happens depends on the tool
    async def landed(self, arguments, context=None):
        return door.backend.get(), arguments
    prov.ProxyTool.run, real_run = landed, prov.ProxyTool.run
    logged = []
    prov._access.refusal, real_refusal = lambda event, **kw: logged.append(kw.get("reason")), prov._access.refusal
    prov._access.call, real_call = lambda *a, **kw: None, prov._access.call

    def called(tool, user="pat", **args):
        """(the board id the call reached, "") or ("", the refusal text) of a call of the board tool `tool`."""
        door.caller = lambda: user
        t = prov.DoorTool.model_construct(name=tool)
        t._door = door
        try:
            got, sent = asyncio.run(t.run(dict(args)))
            return (got if "board" not in sent else "board not taken out"), ""
        except prov.ToolError as ex:
            return "", str(ex)

    other = "board-b" + chr(35) + "5"
    for tool in ("get", "get_file"):
        got, e = called(tool, board="board-a", item_id=other)
        check(f"{tool}: an id of another of the caller's boards goes to that board, whatever `board` says", got == "board-b", (got, e))
        got, e = called(tool, board="board-b", item_id=other)
        check(f"{tool}: an id and a `board` that agree are that board", got == "board-b", (got, e))
    for tool in ("update", "confirm", "complete", "some_later_write"):
        logged.clear()
        got, e = called(tool, board="board-a", item_id=other)
        check(f"{tool}: an id of another board than `board` names is refused, never resolved silently",
              not got and e == f'item "{other}" is on board "board-b", not "board-a": pass board="board-b" or leave board out.', (got, e))
        check(f"{tool}: ... and the access log says why", logged == ["board_mismatch"], logged)
        got, e = called(tool, board="board-b", item_id=other)
        check(f"{tool}: an id and a `board` that agree are that board", got == "board-b", (got, e))
        got, e = called(tool, item_id=other)
        check(f"{tool}: an id with no `board` names its board", got == "board-b", (got, e))
    # a board the caller is not on: the answer is what it is for a name that does not exist, so nothing tells that the board is there
    for tool in ("get", "update"):
        theirs = called(tool, board="board-a", item_id="board-c" + chr(35) + "5")
        nowhere = called(tool, board="board-a", item_id="nowhere" + chr(35) + "5")
        check(f"{tool}: an id of a board the caller is not on goes where `board` says, as an id of no board does", theirs == nowhere == ("board-a", ""), (theirs, nowhere))
        got, e = called(tool, board="board-c", item_id=other)
        check(f"{tool}: a `board` the caller is not on is refused as before, whatever the id", not got and e == prov.not_your_board("board-c", ["board-a", "board-b"]), (got, e))
        got, e = called(tool, user="lee", board="board-c", item_id=other)
        check(f"{tool}: a caller on one board stays on it, told nothing about the id's board", (got, e) == ("board-c", ""), (got, e))
    prov.ProxyTool.run, prov._access.refusal, prov._access.call = real_run, real_refusal, real_call
    del door.caller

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


def part_behind_door_name():
    """Scenario test for where a board behind a front door checks its board name (stackshot/core/behind_door_settings.name_ok): in-process, made-up config dicts, no files, no network.

Covers:
  * a board that reads a members file and names a bad board (a leading dot, a space, a slash) is refused as before: `parse` says the name is missing/not usable, `people` answers () and
    `members_file_absent` answers False;
  * a good name is accepted: `parse` has no name problem, `people` reads the file (an absent file lists nobody) and `members_file_absent` is True for a path with nothing at it;
  * a board that does not read a members file (no table, identity only, members_file absent) never asks the name rule: `parse`, `people` and `members_file_absent` leave it uncalled.

    tests/run-suite door_names      -> exit 0 / 1"""
    import os, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, STACK)
    import _scratch
    from stackshot.core import behind_door_members as dmem, behind_door_settings as dset

    tmp = _scratch.mkdtemp(prefix="bdname-")
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    asked = []
    _real = dset.name_ok
    def counting(board):
        asked.append(board)
        return _real(board)
    dset.name_ok = counting

    MISSING = os.path.join(tmp, "no-such-members.json")


    def cfg(**t):
        return {"behind_frontdoor": t}


    def run(c):
        """(settings problems, people, absent, how many times the rule was asked) for config `c`."""
        del asked[:]
        s, problems = dset.parse(c)
        p, a = dmem.people(c), dmem.members_file_absent(c)
        return s, problems, p, a, len(asked)


    # the members-file branch: a bad name is refused as before
    for bad in (".x", "a b", "a/b", "-x", ""):
        s, problems, p, a, n = run(cfg(members_file=MISSING, board_name=bad))
        check(f"bad name {bad!r}: parse says the name is not usable", any("board_name is" in x for x in problems), problems)
        check(f"bad name {bad!r}: people is ()", p == (), p)
        check(f"bad name {bad!r}: the file is not asked about", a is False, a)
        check(f"bad name {bad!r}: the rule was asked", n >= 3, n)
    s, problems, p, a, n = run(cfg(members_file=MISSING, board_name="x y"))
    check("the refusal text is unchanged", any("board_name is 'x y', so this board has no members until it is fixed" in x and "(letters, digits, '.', '_' and '-')" in x for x in problems), problems)

    # a good name
    s, problems, p, a, n = run(cfg(members_file=MISSING, board_name="b1-x"))
    check("good name: no name problem", not any("board_name" in x for x in problems), problems)
    check("good name: a path with nothing at it is absent", a is True, a)
    check("good name: no member listed", p == (), p)

    # the branches that read no members file never ask
    for label, c in (("no table", {}), ("identity only", cfg(identity_secret_file="/x")), ("verify only", cfg(verify_secret_file="/x"))):
        s, problems, p, a, n = run(c)
        check(f"{label}: the name rule is not asked", n == 0, n)
        check(f"{label}: people is None", p is None, p)
        check(f"{label}: members_file_absent is False", a is False, a)

    dset.name_ok = _real
    print(f"behind_door_name: {len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "door_names", [("frontdoor_access", part_frontdoor_access, []), ("frontdoor_infer", part_frontdoor_infer, []), ("behind_door_name", part_behind_door_name, [])])
