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

    tests/run-suite frontdoor_access       -> exit 0 / 1"""
import asyncio, io, json, logging, os, pathlib, sys
from dataclasses import replace

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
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
access_log._now = lambda: CLOCK[0]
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
