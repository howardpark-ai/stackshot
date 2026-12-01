"""tests/frontdoor_signin_boards_scenario.py: the sign-in service asks more than one board (`[frontdoor_signin] board_verify_urls`).

Hermetic: no socket and no process. Two stand-in boards, "north" (the `board_verify_url` one) and "south" (named in `board_verify_urls`), answer the service's token check through
an in-process transport; the service is called as an ASGI app. Fixture names and addresses only; one scratch folder (tests/_scratch.py).

Covers:
  * the settings: no `board_verify_urls` reads as no other board (the default, unchanged); a table of name = URL is read in order; a value that is no URL, and a key that is no table, is
    told in the config notes and skipped; a URL that is not the loopback address is told;
  * a token of the first board is answered by it alone (the second board is not asked); a token only the second board knows is accepted, and the member is found by the address it names;
  * a token neither board knows is 401 with the first board's WWW-Authenticate text; with no token it is 401 and the second board is not asked;
  * a second board that does not answer, for a token the first board refused, makes the answer 503 (never 401); a second board that is down does not touch a token the first accepts;
  * with no `board_verify_urls` a token of the second board is 401 (what it did before);
  * the token the service sends to the second board is the caller's, signed with the same verify secret.

    tests/run-suite frontdoor_signin_boards       -> exit 0 / 1"""
import asyncio, json, os, pathlib, sys, traceback
from dataclasses import replace
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

import httpx
from stackshot.core import frontdoor_signin_config as sc
from stackshot.frontdoor import signin

tmp = _scratch.mkdtemp(prefix="signin-boards-"); T = pathlib.Path(tmp)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)


NORTH, SOUTH = "http://127.0.0.1:18001/frontdoor/verify", "http://127.0.0.1:18002/frontdoor/verify"
WWW = 'Bearer error="invalid_token", resource_metadata="https://north.example.org/.well-known/oauth-protected-resource/mcp"'
SFILE = T / "verify.key"
fd = os.open(SFILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("verify-secret-0123456789abcdef\n")
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"user-n": {"boards": ["north"], "emails": ["user-n@example.org"]}, "user-s": {"boards": ["south"], "emails": ["user-s@example.org"]}}))


class Boards:
    """Two stand-in boards behind one transport: `tokens[url]` is {token: address}; `down` is the set of urls that raise; `seen` the urls asked, in order."""
    def __init__(self):
        self.tokens = {NORTH: {"north-token": "user-n@example.org"}, SOUTH: {"south-token": "user-s@example.org"}}
        self.down: set[str] = set(); self.seen: list[str] = []; self.sent: list[dict] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url); self.seen.append(url)
        self.sent.append({"url": url, "auth": request.headers.get("authorization"), "signed": bool(request.headers.get("x-stackshot-verify"))})
        if url in self.down:
            raise httpx.ConnectError("down")
        auth = request.headers.get("authorization") or ""
        token = auth.split(" ", 1)[1] if auth.lower().startswith("bearer ") else ""
        who = self.tokens[url].get(token)
        if who is None:
            return httpx.Response(401, headers={"WWW-Authenticate": WWW} if url == NORTH else {}, content=b'{"error": "invalid_token"}')
        return httpx.Response(200, content=json.dumps({"email": who, "via": "google"}).encode())


async def rig(boards, more):
    s = replace(sc.parse({})[0], present=True, port=1, board_verify_url=NORTH, verify_secret_file=str(SFILE), members_file=str(MEMBERS), timeout_seconds=1.5, cache_seconds=0.0, more_boards=more)
    client = httpx.AsyncClient(transport=httpx.MockTransport(boards.handle), follow_redirects=False)
    app, svc = signin.build(s, client)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid")
    return http, svc


async def get(http, token=None):
    return await http.get("/verify", headers={"Authorization": f"Bearer {token}"} if token is not None else {})


async def run_service():
    both = (("south", SOUTH),)
    b = Boards(); http, svc = await rig(b, both)
    try:
        r = await get(http, "north-token")
        check("first board's token: accepted", r.status_code == 200 and r.headers.get("x-verified-user") == "user-n", (r.status_code, dict(r.headers)))
        check("first board's token: the second board is not asked", b.seen == [NORTH], b.seen)
        b.seen.clear()
        r = await get(http, "south-token")
        check("second board's token: accepted as its member", r.status_code == 200 and r.headers.get("x-verified-user") == "user-s", (r.status_code, dict(r.headers)))
        check("second board's token: asked of the first board, then the second", b.seen == [NORTH, SOUTH], b.seen)
        check("second board's token: the caller's token, signed, goes to the second board", b.sent[-1] == {"url": SOUTH, "auth": "Bearer south-token", "signed": True}, b.sent[-1])
        b.seen.clear()
        r = await get(http, "nobody-token")
        check("a token no board knows: 401 with the first board's WWW-Authenticate", r.status_code == 401 and r.headers.get("www-authenticate") == WWW, (r.status_code, dict(r.headers)))
        b.seen.clear()
        r = await get(http)
        check("no token: 401, the second board is not asked", r.status_code == 401 and b.seen == [NORTH], (r.status_code, b.seen))
        b.down.add(SOUTH); b.seen.clear()
        r = await get(http, "nobody-token")
        check("second board down, a token the first refused: 503, never 401", r.status_code == 503 and "x-verified-user" not in r.headers, r.status_code)
        r = await get(http, "north-token")
        check("second board down, a token the first accepts: still 200", r.status_code == 200 and r.headers.get("x-verified-user") == "user-n", r.status_code)
    finally:
        await http.aclose(); await svc.aclose()
    b = Boards(); http, svc = await rig(b, ())
    try:
        r = await get(http, "south-token")
        check("no board_verify_urls: the second board's token is 401, only the first board is asked", r.status_code == 401 and b.seen == [NORTH], (r.status_code, b.seen))
    finally:
        await http.aclose(); await svc.aclose()


def settings_part():
    s, notes = sc.parse({})
    check("settings: no table is not present", not s.present and s.more_boards == () and notes == [])
    base = {"board_verify_url": NORTH, "verify_secret_file": str(SFILE), "members_file": str(MEMBERS), "identity_secret_file": str(SFILE)}
    s, notes = sc.parse({"frontdoor_signin": dict(base)})
    check("settings: no board_verify_urls reads as no other board", s.present and s.more_boards == (), s.more_boards)
    s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": SOUTH, "east": "http://127.0.0.1:18003/frontdoor/verify"}}})
    check("settings: a table of name = URL is read in order", s.more_boards == (("south", SOUTH), ("east", "http://127.0.0.1:18003/frontdoor/verify")), s.more_boards)
    check("settings: a blocking list is not widened by it", sc.blocking(s) == [], sc.blocking(s))
    s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": "not a url", "east": SOUTH}}})
    check("settings: a bad URL is told and skipped", s.more_boards == (("east", SOUTH),) and any("board_verify_urls.south" in n for n in notes), (s.more_boards, notes))
    s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": "x"}})
    check("settings: a value that is no table is told", s.more_boards == () and any("board_verify_urls is not a table" in n for n in notes), notes)
    s, notes = sc.parse({"frontdoor_signin": {**base, "board_verify_urls": {"south": "http://board.example.org/frontdoor/verify"}}})
    check("settings: a URL off the loopback is told", any("not the loopback address" in n for n in notes), notes)


def main():
    settings_part()
    asyncio.run(run_service())


if __name__ == "__main__":
    try:
        main()
    except BaseException as e:      # noqa: BLE001
        traceback.print_exc(); fails.append(f"crash: the run: {type(e).__name__}")
    print(("ok" if not fails else "FAILED") + f": sign-in boards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)
