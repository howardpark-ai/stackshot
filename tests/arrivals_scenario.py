"""arrivals_scenario.py: how a page request arrived (web/requestlog.py `arrival`, kept 14 days in `<state>/arrivals/`), beside the 90-day request log.

Covers:
  * the referer and the target of a redirect are recorded, cleaned: the cookie, an Authorization value, a token or code in the request's or the stored URLs' query string, a token-looking path segment and
    a fragment are in no line of the arrival log (a mutant that removes `clean_url`'s stripping fails this suite);
  * the device class (phone, desktop, bot), the member's short name, and the client address as the server's `scope["client"] gives it (a forwarded header is never read here);
  * only a page request (GET or HEAD, not a tool or client-API call) has an arrival line; the request log's own line is unchanged (same keys);
  * retention: a day's arrival file more than 14 days old is deleted at the first write of a day, a 60 day old request-log file stays (90 days);
  * a failure writing or forming an arrival line never fails the request nor the request log's line; the files are the owner's only (0600 in a 0700 folder);
  * the member-name lookup runs off the response path (a slow lookup does not hold the page up, and the line is the same);
  * a day file has a size ceiling (ARRIVAL_DAY_MAX_BYTES): a line that would pass it is dropped, the page is served, and the next day writes again;
  * clean_url keeps scheme, host and path and drops user, password and port for `//user:pw@h` and its neighbours.

    tests/run-suite arrivals        → exit 0 / 1"""
import asyncio, datetime as dt, gzip, json, logging, os, pathlib, re, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="arrivals-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("STACKSHOT_READ_ONLY", None)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
import httpx
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse, RedirectResponse
from starlette.routing import Route
from stackshot.core import requestlog as RL
from stackshot.web import requestlog as WR
from stackshot.core import readonly as RO

def epoch(s): return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
class Clock:
    def __init__(self, t=0.0): self.t = t
    def __call__(self): return self.t
def lines(path):
    p = pathlib.Path(path); op = gzip.open if str(p).endswith(".gz") else open
    with op(p, "rt", encoding="utf-8") as fh: return [json.loads(x) for x in fh.read().splitlines() if x.strip()]
def all_text(d):
    out = b""
    for p in sorted(pathlib.Path(d).glob("*")):
        raw = p.read_bytes(); out += gzip.decompress(raw) if p.name.endswith(".gz") else raw
    return out.decode("utf-8", "replace")
def run(coro): return asyncio.run(coro)

async def page(request): return PlainTextResponse("a page")
async def moved(request): return RedirectResponse("/items/12.html?token=LOCTOK77&code=LOCCODE88&board=main&item=12#LOCFRAG", status_code=302)
async def tool(request): return PlainTextResponse("ok")
routes = [Route("/page", page, methods=["GET", "HEAD", "POST"]), Route("/moved", moved), Route("/client/poll", tool, methods=["GET"]), Route("/mcp", tool, methods=["GET", "POST"])]
def build(requests, arrivals):
    return WR.RequestLogMiddleware(Starlette(routes=routes), requests=requests, arrivals=arrivals)
class Boom:
    def write(self, rec): raise RuntimeError("disk gone")

COOKIE, AUTH = "stackshot_ui=SECRETCOOKIE9.sig", "Bearer SECRETBEARER9"
REF = "https://user:SECRETPW9@mail.example.com:8443/u/0/AbCdEf0123456789AbCdEf0123456789/inbox?token=SECRETREFTOK9&board=main&item=7&code=SECRETREFCODE9#SECRETFRAG9"
SECRETS = ("SECRETCOOKIE9", "SECRETBEARER9", "SECRETPW9", "SECRETREFTOK9", "SECRETREFCODE9", "SECRETFRAG9", "AbCdEf0123456789AbCdEf0123456789", "LOCTOK77", "LOCCODE88", "LOCFRAG", "SECRETQTOK9")
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148"
DESK = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
BOT = "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)"

# ------------------------------------------------------------------ the record of a request
d1 = T / "req1"; a1 = T / "arr1"
ck = Clock(epoch("2026-11-22T09:36:53") + 0.5)
rq, ar = RL.RequestLog(d1, clock=ck, threaded=False), RL.RequestLog(a1, clock=ck, keep_days=14, threaded=False)
orig_member = WR._member
async def drive(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("203.0.113.9", 4321)), base_url="http://t") as c:
        h = {"Cookie": COOKIE, "Authorization": AUTH, "Referer": REF, "User-Agent": PHONE, "X-Forwarded-For": "198.51.100.77"}
        await c.get("/page?token=SECRETQTOK9&board=main&item=12", headers=h)
        await c.get("/moved", headers={**h, "User-Agent": DESK})
        await c.get("/page", headers={"User-Agent": BOT})
        await c.head("/page", headers={"User-Agent": DESK})
        await c.post("/page", headers=h)
        await c.get("/client/poll", headers=h)
        await c.get("/mcp", headers=h)
WR._member = lambda scope: "ann" if WR._header(scope, b"cookie") else ""      # stands for the sign-in check (needs a members file): a request with a cookie is the member `ann`
run(drive(build(rq, ar)))
WR._member = orig_member
rq.close(); ar.close()
def ordered(rows):
    """The arrival lines in the order their requests were made. The file's order is not that order: each line is formed and written on a worker thread (web/requestlog.py `_write_arrival`), so two
    requests' lines land in either order. What identifies the request is in the line: the HEAD, the redirect (/moved), the bot, else the phone's GET. Stable, so equal keys keep the file's order."""
    return sorted(rows, key=lambda r: 3 if r.get("method") == "HEAD" else 1 if r.get("route") == "/moved" else 2 if r.get("dev") == "bot" else 0)
arr = lines(a1 / "requests-2026-11-22.jsonl"); req = lines(d1 / "requests-2026-11-22.jsonl")
check("one arrival line per page request (GET, HEAD), none for a POST, a client-API call or a GET of /mcp", len(arr) == 4 and len(req) == 7, (len(arr), len(req)))
check("the request log's own line keeps its keys", {k for r in req for k in r} == {"ts", "method", "route", "status", "ms", "bytes", "caller"}, req[0])
check("no cookie, token, authorization, password, fragment or port in the arrival log", not any(s in all_text(a1) for s in SECRETS), all_text(a1)[:1500])
check("the request log holds none of them either", not any(s in all_text(d1) for s in SECRETS))
arr = ordered(arr)        # the file's order is the threads' order, not the requests' (see `ordered`)
first = arr[0]
check("referer recorded without its secrets, keeping the host, path and board/item", first.get("ref") == "https://mail.example.com/u/0/{token}/inbox?board=main&item=7", first)
check("device class phone, member label and the real client address", first.get("dev") == "phone" and first.get("who") == "ann" and first.get("ip") == "203.0.113.9", first)
check("a forwarded header the caller sent is not the address", all("198.51.100.77" not in json.dumps(r) for r in arr))
red = arr[1]
check("a redirect's target is recorded, cleaned", red.get("status") == 302 and red.get("to") == "/items/12.html?board=main&item=12", red)
check("desktop class on a browser", red.get("dev") == "desktop" and "ua" not in red, red)
bot = arr[2]
check("a bot has its class and its short user agent, no member, no referer", bot.get("dev") == "bot" and bot.get("ua", "").startswith("Slackbot") and "who" not in bot and "ref" not in bot, bot)
check("a person's user agent string is not kept", all("Mozilla" not in json.dumps(r) for r in arr))
check("the line names the route and status", first.get("route") == "/page" and first.get("status") == 200 and arr[3].get("method") == "HEAD", first)

# ------------------------------------------------------------------ the file's order is not the requests' order
# Two requests, the first (a signed-in phone) with a member lookup that is held until the second (a bot) has been written: the worker threads then write the lines in the reverse order, on purpose.
ck11 = Clock(epoch("2026-11-22T09:36:53"))
a11 = RL.RequestLog(T / "arr11", clock=ck11, threaded=False); f11 = T / "arr11" / "requests-2026-11-22.jsonl"
hold = threading.Event()
def held_member(scope):
    if WR._header(scope, b"cookie"): hold.wait(10); return "ann"
    return ""
async def reversed_pair(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        await c.get("/page", headers={"User-Agent": PHONE, "Cookie": COOKIE})
        await c.get("/page", headers={"User-Agent": BOT})
        for _ in range(500):                                             # the second line is on disk while the first still waits for its lookup
            if f11.exists() and f11.stat().st_size > 0: break
            await asyncio.sleep(0.01)
        hold.set()
WR._member = held_member
try: run(reversed_pair(build(RL.RequestLog(T / "req11", clock=ck11, threaded=False), a11)))
finally: hold.set(); WR._member = orig_member; a11.close()
arr11 = lines(f11)
check("a line written by a worker thread can land after a later request's line (so the file's order is not the requests' order)", [r.get("dev") for r in arr11] == ["bot", "phone"], arr11)
check("read by what a line says, not by its place, the reversed pair is the phone's line, then the bot's", ordered(arr11)[0].get("dev") == "phone" and ordered(arr11)[1].get("dev") == "bot", arr11)

gone = ordered([r for r in arr if r.get("dev") != "bot"]); odd = ordered([{**r, "dev": "desktop"} if r.get("dev") == "bot" else r for r in arr])
check("the ordered reads still catch a missing line (3 left, none the bot) and a wrong one (the bot line no longer a bot)", len(gone) == 3 and gone[2].get("dev") != "bot" and odd[2].get("dev") != "bot", (gone, odd))

# ------------------------------------------------------------------ cleaning, by itself
cu = WR.clean_url
check("clean_url: query values of any other name are dropped, board and item kept", cu("/x?board=b1&item=3&token=ABC&a=1") == "/x?board=b1&item=3")
check("clean_url: a board or item value that would be masked as a path segment keeps its name only", cu("/x?board=a+b%2Fc") == "/x?board={token}" and cu("/x?item=" + "z" * 80) == "/x?item={token}"
      and cu("/x?board=" + "a" * 20) == "/x?board={token}" and cu("/x?item=a.b") == "/x?item={token}" and cu("/x?board=a&item=12") == "/x?board=a&item=12")
TOKEN_SHAPES = {"22 chars with digits": "Ab3dEf5hIj7lMn9pQr1tUv", "22 chars, no digit": "AbcdefghijklmnopqrstUV", "20 chars, no digit": "abcdefghijklmnopqrst", "with a dot": "abc.SECRETDOT9", "with a percent": "abc%2FSECRETPCT9",
                "with a plus": "abc+SECRETPLUS9", "with an equals": "abc=SECRETEQ9", "matrix parameter": "abc;key=SECRETMATRIX9", "url-safe base64 padding": "SECRETB64xyz=="}
for nm, seg in TOKEN_SHAPES.items():
    for where, got in (("referer", cu(f"https://h.example/a/{seg}/b")), ("redirect", cu(f"/a/{seg}/b"))):
        check(f"clean_url: a {nm} segment is masked ({where})", "SECRET" not in got and "{token}" in got and got.endswith("{token}/b"), got)
check("clean_url: the segment after files-up/ is masked whatever it looks like", cu("/items/k/files-up/ab") == "/items/k/files-up/{token}", cu("/items/k/files-up/ab"))
check("clean_url: ordinary short route words stay readable", cu("https://h.example/main/items/12.html?board=main&item=12") == "https://h.example/main/items/12.html?board=main&item=12", cu("https://h.example/main/items/12.html?board=main&item=12"))
check("clean_url: a 19 character slug stays", cu("/a/abcdefghijklmnopqrs/b") == "/a/abcdefghijklmnopqrs/b")
check("clean_url: a javascript or mailto target is empty", cu("javascript:alert(1)") == "" and cu("mailto:a@b.c") == "")
check("clean_url: the upload token path segment is masked", "{token}" in cu("/items/k/files-up/Abcdef0123456789Abcdef0123456789"), cu("/items/k/files-up/Abcdef0123456789Abcdef0123456789"))
CU_CASES = {"//user:pw@h": "//h", "//h/p": "//h/p", "http://u:p@h:80/p": "http://h/p", "//u:p@h:8080/p/q?board=b1&x=1": "//h/p/q?board=b1", "https://u@h/p": "https://h/p", "//h": "//h", "///p": "/p", "http://h": "http://h"}
for raw, want in CU_CASES.items():
    check(f"clean_url: {raw} is stored as {want}", cu(raw) == want, cu(raw))
check("clean_url: empty stays empty", cu("") == "" and cu(None) == "")
check("device: no user agent is a bot", WR.device("") == "bot")

check("the real member lookup: a request with no sign-in has no member", orig_member({"type": "http", "method": "GET", "path": "/", "headers": []}) == "")

# ------------------------------------------------------------------ a failure never fails the page
d2 = T / "req2"; ck2 = Clock(epoch("2026-11-22T09:36:53"))
rq2 = RL.RequestLog(d2, clock=ck2, threaded=False)
async def one(app, path="/page"):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True), base_url="http://t") as c:      # True: an exception that escaped the middleware would reach the test
        return await c.get(path, headers={"Referer": REF, "User-Agent": DESK})
r = run(one(build(rq2, Boom())))
check("a sink that cannot write: the page answers 200", r.status_code == 200 and r.text == "a page", r.status_code)
rq2.close(); recs = lines(d2 / "requests-2026-11-22.jsonl")
check("and the request log's line is still written", len(recs) == 1 and recs[0]["status"] == 200, recs)
orig_arrival = WR.arrival
def bad(*a, **k): raise ValueError("cannot form")
WR.arrival = bad
rq3 = RL.RequestLog(T / "req3", clock=ck2, threaded=False)
r = run(one(build(rq3, RL.RequestLog(T / "arr3", clock=ck2, threaded=False))))
WR.arrival = orig_arrival; rq3.close()
check("a line that cannot be formed: the page answers 200 and the request line stands", r.status_code == 200 and len(lines(T / "req3" / "requests-2026-11-22.jsonl")) == 1)
WR._member = lambda scope: (_ for _ in ()).throw(RuntimeError("no members"))
a4 = RL.RequestLog(T / "arr4", clock=ck2, threaded=False)
r = run(one(build(RL.RequestLog(T / "req4", clock=ck2, threaded=False), a4))); a4.close(); WR._member = orig_member
l4 = lines(T / "arr4" / "requests-2026-11-22.jsonl")
check("a member that cannot be read leaves a line without one", r.status_code == 200 and len(l4) == 1 and "who" not in l4[0], l4)

r = run(one(build(Boom(), RL.RequestLog(T / "arr6", clock=ck2, threaded=False))))
check("the request-line sink cannot write: the page answers 200 and no exception escapes", r.status_code == 200 and r.text == "a page", r.status_code)

# ------------------------------------------------------------------ the member lookup is off the response path
gate = threading.Event()
def slow_member(scope):
    gate.wait(5); return "ann"
a8 = RL.RequestLog(T / "arr8", clock=ck2, threaded=False)
async def timed(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        t0 = time.perf_counter(); r = await c.get("/page", headers={"User-Agent": DESK, "Cookie": COOKIE}); took = time.perf_counter() - t0
        still_waiting = not gate.is_set(); gate.set()                # the response came back while the lookup still waited
        return r, took, still_waiting
WR._member = slow_member
r, took, still_waiting = run(timed(build(RL.RequestLog(T / "req8", clock=ck2, threaded=False), a8)))
WR._member = orig_member; a8.close()
l8 = lines(T / "arr8" / "requests-2026-11-22.jsonl")
check("a slow member lookup does not hold the page up", r.status_code == 200 and took < 2.0 and still_waiting, (r.status_code, round(took, 2), still_waiting))
check("and the line is written with the member, in the same key order as before", len(l8) == 1 and l8[0].get("who") == "ann" and l8[0].get("route") == "/page"
      and list(l8[0])[:6] == ["ts", "method", "route", "status", "dev", "who"], l8)

# ------------------------------------------------------------------ a day file has a ceiling
check("the ceiling is 5 MiB a day file, and the process's arrival log has it", WR.ARRIVAL_DAY_MAX_BYTES == 5 * 1024 * 1024 and getattr(WR.arrivals(), "max_bytes", None) == WR.ARRIVAL_DAY_MAX_BYTES,
      (getattr(WR, "ARRIVAL_DAY_MAX_BYTES", None), getattr(WR.arrivals(), "max_bytes", None)))
CAP = 600
ck9 = Clock(epoch("2026-11-22T09:36:53")); d9 = T / "arr9"; f9 = d9 / "requests-2026-11-22.jsonl"
a9 = RL.RequestLog(d9, clock=ck9, threaded=False, max_bytes=CAP)
for i in range(30): a9.write({"route": "/page", "n": i})
a9.close(); n9 = len(lines(f9))
check("a day file never passes its ceiling: later lines are dropped", 0 < n9 < 30 and f9.stat().st_size <= CAP, (n9, f9.stat().st_size))
check("the lines kept are the first ones, whole", [x["n"] for x in lines(f9)] == list(range(n9)))
a9 = RL.RequestLog(d9, clock=ck9, threaded=False, max_bytes=CAP); a9.write({"route": "/page", "n": 99}); a9.close()
check("a restart counts what the file already holds", len(lines(f9)) == n9 and f9.stat().st_size <= CAP, (len(lines(f9)), f9.stat().st_size))
ck9.t = epoch("2026-11-23T00:00:30"); a9 = RL.RequestLog(d9, clock=ck9, threaded=False, max_bytes=CAP); a9.write({"route": "/page", "n": 100}); a9.close()
check("the next day writes again", len(lines(d9 / "requests-2026-11-23.jsonl")) == 1)
a10 = RL.RequestLog(T / "arr10", clock=ck2, threaded=False, max_bytes=1); rq10 = RL.RequestLog(T / "req10", clock=ck2, threaded=False)
r = run(one(build(rq10, a10))); a10.close(); rq10.close()
check("a full arrival file: the page answers 200, the request line is written, no arrival line", r.status_code == 200 and r.text == "a page" and len(lines(T / "req10" / "requests-2026-11-22.jsonl")) == 1
      and all(x.stat().st_size == 0 for x in (T / "arr10").glob("*.jsonl")), r.status_code)
check("a log made without a ceiling (the request log) has none", getattr(RL.RequestLog(T / "x", clock=ck2, threaded=False), "max_bytes", 0) is None)

# ------------------------------------------------------------------ a standby copy writes nothing
sb = T / "arr7"; sb_req = T / "req7"
RO._reload_for_test(True)
try:
    r = run(one(build(RL.RequestLog(sb_req, clock=ck2, threaded=False), RL.RequestLog(sb, clock=ck2, threaded=False))))
    r2 = run(one(WR.RequestLogMiddleware(Starlette(routes=routes))))        # the process's own arrival log, as the server builds it
finally:
    RO._reload_for_test(False)
left = [str(x) for x in (sb, pathlib.Path(tmp) / "state" / "arrivals") if x.exists() and any(x.rglob("*"))]
check("standby: the page is served and no arrival file is written, neither in a given folder nor in the process's own", r.status_code == 200 and r2.status_code == 200 and not left, left)

# ------------------------------------------------------------------ retention
check("the arrival log keeps 14 days, the request log 90", WR.ARRIVAL_KEEP_DAYS == 14 and RL.KEEP_DAYS == 90)
check("the process's arrival log is under <state>/arrivals with that retention", WR.arrivals().keep_days == 14 and WR.arrivals().dir == pathlib.Path(tmp) / "state" / "arrivals", (WR.arrivals().dir, WR.arrivals().keep_days))
WR.arrivals().close()
def seeded(name, days):
    d = T / name; d.mkdir()
    for day in days: (d / f"requests-{day}.jsonl.gz").write_bytes(gzip.compress(b'{"ts":"x"}\n'))
    return d
days = ["2026-11-01", "2026-11-07", "2026-11-08", "2026-11-20", "2026-11-21"]
ck5 = Clock(epoch("2026-11-22T00:00:30"))
ad = seeded("arr5", days); rd = seeded("req5", days + ["2026-08-25", "2026-08-20"])
RL.RequestLog(ad, clock=ck5, keep_days=WR.ARRIVAL_KEEP_DAYS, threaded=False).write({"route": "/page"})
RL.RequestLog(rd, clock=ck5, threaded=False).write({"route": "/page"})
left = sorted(p.name for p in ad.glob("*.gz"))
check("14 days: the files more than 14 days old are gone, the others stay", left == [f"requests-{x}.jsonl.gz" for x in ("2026-11-08", "2026-11-20", "2026-11-21")], left)
leftr = sorted(p.name for p in rd.glob("*.gz"))
check("the 90-day record is unchanged by it: 2026-11-01 and an 89 day old file stay, one 94 days old goes", "requests-2026-11-01.jsonl.gz" in leftr and "requests-2026-08-25.jsonl.gz" in leftr and "requests-2026-08-20.jsonl.gz" not in leftr, leftr)

# ------------------------------------------------------------------ who may read it
fd = pathlib.Path(a1 / "requests-2026-11-22.jsonl")
check("the folder is 0700 and the file 0600", (a1.stat().st_mode & 0o777) == 0o700 and (fd.stat().st_mode & 0o777) == 0o600, (oct(a1.stat().st_mode), oct(fd.stat().st_mode)))

# ------------------------------------------------------------------ the host and the app token of a page request
# Raw ASGI scopes, so a header can carry any bytes. The line holds `host` (lowercased name, capped) and `app` (an app's name/version, or a browser's family); never the user agent's text, a cookie or a query.
ROWS = [(b"Sala.Example.COM:8443", b"Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"),
        (b"sala.example.com", b"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
        (b"sala.example.com", b"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"),
        (b"sala.example.com", b"Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/AP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/120.0.0.0 Mobile Safari/537.36 salaapp/0.5.10"),
        (b"sala.example.com", b"StackshotSala/0.5.10"),
        (None, None),
        (b"evil.example/x?token=HOSTTOK55; cookie=HOSTCOOKIE55", b"Cookie: stackshot_ui=UACOOKIE55.sig; Authorization: Bearer UABEARER55"),
        (b"h" * 500 + b".example.com", b"Foo/1.0?token=UAQTOK55 " + b"x" * 5000),
        (b"sala.example.com", b"Name-" + b"n" * 200 + b"/1.0 Bar/" + b"9" * 60),
        (b"sala.example.com", b"Evil\x00\x01\x1b[31m/2.0\r\nSet-Cookie: UACTRL55=1 App/3.1.4\x7f"),
        (b"\xff\xfe.example.com", b"\xff\xfe\xfd")]
HS = ("HOSTTOK55", "HOSTCOOKIE55", "UACOOKIE55", "UABEARER55", "UAQTOK55", "UACTRL55", "SECRETCOOKIE9", "Mozilla", "Gecko", "AppleWebKit", "Linux", "Android", "Macintosh")
a21 = RL.RequestLog(T / "arr21", clock=Clock(epoch("2026-11-22T09:36:53")), keep_days=14, threaded=False)
app21 = build(RL.RequestLog(T / "req21", clock=Clock(epoch("2026-11-22T09:36:53")), threaded=False), a21)
async def raw_get(headers):
    async def receive(): return {"type": "http.request", "body": b"", "more_body": False}
    async def send(m): pass
    await app21({"type": "http", "method": "GET", "path": "/page", "raw_path": b"/page", "query_string": b"", "headers": headers, "client": ("203.0.113.9", 1), "scheme": "http", "server": ("t", 80), "http_version": "1.1"}, receive, send)
    for _ in range(500):
        await asyncio.sleep(0.01)
        if app21._pending == 0: break
async def drive_ua():
    for host, ua in ROWS:
        await raw_get(([] if host is None else [(b"host", host)]) + ([] if ua is None else [(b"user-agent", ua)]) + [(b"cookie", b"stackshot_ui=SECRETCOOKIE9.sig")])
WR._member = lambda scope: ""
try: run(drive_ua())
finally: WR._member = orig_member
a21.close()
r21 = lines(T / "arr21" / "requests-2026-11-22.jsonl")
check("one arrival line per request, the file in the requests' order", len(r21) == len(ROWS), len(r21))
g = lambda i: (r21[i].get("host", ""), r21[i].get("app", "")) if i < len(r21) else None
check("a Firefox browser: its family only, the host lowercased with no port", g(0) == ("sala.example.com", "Firefox"), g(0))
check("Chrome and Safari: the family only, no version", g(1) == ("sala.example.com", "Chrome") and g(2) == ("sala.example.com", "Safari"), (g(1), g(2)))
check("the app's web view agent: the app's name and version, not the browser's", g(3) == ("sala.example.com", "salaapp/0.5.10"), g(3))
check("an app agent alone: name and version", g(4) == ("sala.example.com", "StackshotSala/0.5.10"), g(4))
check("no Host and no User-Agent: no host and no app field", g(5) == ("", "") and "host" not in r21[5] and "app" not in r21[5], r21[5:6])
check("a cookie-like Host and User-Agent: the host's leading name only, no app", g(6) == ("evil.example", ""), g(6))
check("a very long Host is capped, a query in the agent is cut at the version, a long tail is not read", len(g(7)[0]) == WR.HOST_MAX and g(7)[1] == "Foo/1.0", (len(g(7)[0]), g(7)[1]))
check("a long name gives no token, a long version is cut to 16 characters", g(8)[1] == "Bar/" + "9" * 16, g(8))
check("control characters in the agent split tokens; the token is still only name/version", g(9)[1] in ("App/3.1.4", ""), g(9))
check("non-ASCII bytes do not raise and give no field of their own", g(10) == ("", "") or (re.fullmatch(r"[a-z0-9.\-]*", g(10)[0]) and g(10)[1] == ""), g(10))
body21 = all_text(T / "arr21") + all_text(T / "req21")
check("no user agent text, cookie, token or query reaches the files", not any(x in body21 for x in HS), [x for x in HS if x in body21])
check("every host and app value is made of name characters only", all(re.fullmatch(r"[a-z0-9.\-]{0,100}", r.get("host", "")) and re.fullmatch(r"[A-Za-z0-9._\-/]{0,48}", r.get("app", "")) for r in r21), r21)
check("the request log's own line keeps its keys (no host, no app)", not any(k in json.loads(x) for x in all_text(T / "req21").splitlines() if x.strip() for k in ("host", "app")))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
