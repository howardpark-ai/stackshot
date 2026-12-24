"""Scenario test for the board's own event streams (`?live=1`, web/live.py) when the signed-in member is removed while one is open — made-up data, a temp folder, no live store, no network.

The streams: the home's (`/render-stamp`), a canvas's revision, the CI runners page's (`/runners.json`) and the landing page's (`/`, `/?board=…`). Each is opened through the ASGI app, held between
two looks, and then the member is removed as the server removes one (`invites.remove`; an admin, whom that refuses, by the edit of the members file it asks for) and what the stream shows is changed.
The removed reader's stream then ends with nothing more sent, or (the landing page of a person still on another board) sends nothing of this board; the stream of a member who stayed gets the change.
Each sign-in that opens a stream: the board's browser cookie, the session made for the sala app's sign-in, and, at `/`, the app's own cookie alone.

    tests/run-suite stream_removal        → exit 0 / 1"""
import asyncio, contextvars, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="stream-removal-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, DEE = "ada@example.invalid", "bea@example.invalid", "dee@example.invalid"
MEMBERS = T / "members.json"

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"

[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"

[[frontdoor.backends]]
name = "barn"
url = "http://127.0.0.1:8011/mcp"
token_file = "{tmp}/secrets/barn-token"
'''
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store", "fleet", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from starlette.responses import JSONResponse
from stackshot.core import invites as _invites
from stackshot.web import server, live as _live, stopping as _stopping, all_boards as _ab, app_root_session as _app_root, sala_owner as _sala
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import board_pages as _bp, canvas as _cv, my_boards as _mb, ui_api as _ui_api

_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on a live host
app = server.mcp.http_app()

# ------------------------------------------------------------------------------------------------ what the streams show, changeable
shown = {"rev": "one"}
_bp._board_home_stamp = lambda: shown["rev"]
_bp._board_home_version = lambda: shown["rev"]
_bp._board_home_dropped = lambda: False
_bp._board_home_kick = lambda: None
_bp._receivers_response = lambda: JSONResponse({"hook": {"ok": True, "error": shown["rev"]}})


async def _audit(_request):
    return JSONResponse({"enabled": True, "running": False, "running_since": shown["rev"], "last": None, "card": None})


async def _no_reads(*_a, **_kw):
    return []
_ui_api.audit_status = _audit
_cv._found = lambda _request: ({"number": 1}, None, {"sha256": shown["rev"]})
nmod = _ui_api._ui_mods()[2]
nmod.live_state = lambda _served: (shown["rev"], {"runners": shown["rev"]})
_ab.read_all = _no_reads
_mb.page = lambda *_a, **_kw: f'<meta name="stackshot-landing" content="{shown["rev"]}">'
_live.LOOK_S = 0.0

OPENED: "contextvars.ContextVar[object]" = contextvars.ContextVar("stream", default=None)      # which stream's request the code runs for
gates: "dict[object, asyncio.Event]" = {}      # the streams that wait for their next look


async def _held_pause(seconds):
    who = OPENED.get()
    if who is None:
        return await _real_pause(seconds)
    gates[who] = gate = asyncio.Event()
    await gate.wait()
_real_pause, _stopping.pause = _stopping.pause, _held_pause


def next_look():
    """Let every waiting stream look again, with nothing kept from the last look."""
    _live._CACHE.clear()
    while gates:
        gates.popitem()[1].set()


async def between_looks(*streams):
    """Returns once each of `streams` waits for its next look, so that no look is under way while the members change."""
    for _ in range(1000):
        if all(s in gates for s in streams):
            return
        await asyncio.sleep(0.01)
    check("the streams wait for their next look", False, [s in gates for s in streams])


class Stream:
    """One open `?live=1` request against the ASGI app, its body kept as it arrives."""

    def __init__(self, path, query, cookies):
        self.body, self.status, self.ended, self.news = "", None, False, asyncio.Event()
        head = [(b"host", b"board.example.invalid"), (b"accept", b"text/event-stream"), (b"sec-fetch-mode", b"cors")]
        if cookies:
            head.append((b"cookie", "; ".join(f"{k}={v}" for k, v in cookies.items()).encode()))
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "https", "path": path, "raw_path": path.encode(), "root_path": "",
                 "query_string": query.encode(), "headers": head, "client": ("127.0.0.1", 5000), "server": ("board.example.invalid", 443)}
        sent_request = False

        async def receive():
            nonlocal sent_request
            if not sent_request:
                sent_request = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await asyncio.Event().wait()

        async def send(message):
            if message["type"] == "http.response.start":
                self.status = message["status"]
            else:
                self.body += message.get("body", b"").decode()
                self.ended = not message.get("more_body")
            self.news.set()
        OPENED.set(self)      # the request's tasks take a copy of this context
        self.task = asyncio.ensure_future(app(scope, receive, send))
        OPENED.set(None)

    async def until(self, cond):
        async def waited():
            while not cond():
                self.news.clear()
                await self.news.wait()
        try:
            await asyncio.wait_for(waited(), 10)
        except asyncio.TimeoutError:
            return False
        return True

    def close(self):
        self.task.cancel()


def cookie(email, **extra):
    return {_signin._UI_COOKIE: _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600, **extra}))}


def invited(email, boards):
    return {"boards": boards, "emails": [email], _invites.KEY: {"by": ADA, "at": "2026-01-01T00:00:00+00:00", _invites.PIN: "account-" + email.split("@")[0]}}


def write_members(**members):
    fresh = T / "members.new"
    fresh.write_text(json.dumps(members), encoding="utf-8")
    os.replace(fresh, MEMBERS)      # whole or not at all: the server's own threads read it meanwhile


def remove(address):
    _invites.remove(address, _invites.Settings(on=True, admins=("ada",), board="main", members_file=str(MEMBERS)), "ada")


async def removal(name, path, query, gone, stays, took_away):
    """Open `path?query` with the cookies of the reader to be removed and of one who stays, take the first away and change what is shown."""
    shown["rev"] = "one"
    _live._CACHE.clear(); gates.clear()
    a, b = Stream(path, query, gone), Stream(path, query, stays)
    try:
        opened = await a.until(lambda: "one" in a.body) and await b.until(lambda: "one" in b.body)
        check(f"{name}: both streams open and send what is shown", opened and a.status == b.status == 200, (a.status, a.body, b.status, b.body))
        if not opened:
            return
        await between_looks(a, b)
        took_away()
        before = len(a.body)
        shown["rev"] = "two"
        next_look()
        check(f"{name}: a member who stayed gets the change", await b.until(lambda: "two" in b.body), b.body)
        ended = await a.until(lambda: a.ended)
        check(f"{name}: the removed reader's stream ends and sends nothing more", ended and a.body[before:] == "", (ended, a.body[before:]))
    finally:
        a.close(); b.close()


async def main():
    single = (("home", "/render-stamp", "live=1"), ("canvas revision", "/canvas/1/revision", "live=1"), ("runners", "/runners.json", "live=1"),
              ("landing, the board named", "/", "board=main&live=1"), ("landing, no board named", "/", "live=1"))
    # an ordinary member (the runners stream is the admin's alone), in the two ways a registration ends: the last board, and this board of two
    for where, boards in (("taken off their last board", ["main"]), ("taken off this board, still on another", ["main", "barn"])):
        for what, path, query in single:
            if what == "runners" or (what == "landing, no board named" and len(boards) > 1):
                continue
            write_members(ada={"boards": ["main", "barn"], "emails": [ADA]}, bea=invited(BEA, boards), dee={"boards": ["main"], "emails": [DEE]})
            await removal(f"{what}, {where}", path, query, cookie(BEA, sub="account-bea"), cookie(DEE), lambda: remove(BEA))

    # taken off this board, still on another, at `/`: the stream goes on for the other board, and carries nothing of this one
    for left, others in (("two members left", {"dee": {"boards": ["main"], "emails": [DEE]}}), ("one member left", {})):
        write_members(ada={"boards": ["main", "barn"], "emails": [ADA]}, bea=invited(BEA, ["main", "barn"]), **others)
        shown["rev"] = "one"; _live._CACHE.clear(); gates.clear()
        a = Stream("/", "live=1", cookie(BEA, sub="account-bea"))
        try:
            name = f"landing, no board named, taken off this board, {left}"
            opened = await a.until(lambda: "one" in a.body)
            check(f"{name}: the stream opens", opened and a.status == 200, (a.status, a.body))
            await between_looks(a)
            remove(BEA)
            before, shown["rev"] = len(a.body), "two"
            next_look()
            went_on = await a.until(lambda: "two" in a.body[before:])
            after = a.body[before:]
            check(f"{name}: it goes on for the other board", went_on and not a.ended, (a.ended, after))
            check(f"{name}: and sends neither this board's audit nor its receivers", '"audit"' not in after and '"rcv"' not in after and "hook" not in after, after)
        finally:
            a.close()

    # the admin (invites.remove refuses one: the entry is changed in the file), with each sign-in
    both = {"ada": {"boards": ["main", "barn"], "emails": [ADA]}, "dee": {"boards": ["main"], "emails": [DEE], "admin": True}}

    def drop_ada():
        write_members(dee=both["dee"])
    for how, signed in (("browser cookie", cookie(ADA)), ("app session", cookie(ADA, fix=1))):
        for what, path, query in single:
            if what == "runners":
                continue
            write_members(**both)
            await removal(f"{what}, admin, {how}", path, query, signed, cookie(DEE), drop_ada)

    # the runners stream: its reader must be the board's admin, who stops being that reader by being taken off; the one who stays is the next admin
    for how, extra in (("browser cookie", {}), ("app session", {"fix": 1})):
        write_members(ada={"boards": ["main"], "emails": [ADA, DEE]})
        await removal(f"runners, the admin's address taken off their entry, {how}", "/runners.json", "live=1", cookie(ADA, **extra), cookie(DEE),
                      lambda: write_members(ada={"boards": ["main"], "emails": [DEE]}))
        write_members(ada={"boards": ["main"], "emails": [ADA]}, dee={"boards": ["main"], "emails": [DEE]})
        shown["rev"] = "one"; _live._CACHE.clear(); gates.clear()
        a = Stream("/runners.json", "live=1", cookie(ADA, **extra))
        try:
            opened = await a.until(lambda: "one" in a.body)
            check(f"runners, the admin's entry removed, {how}: the stream opens", opened and a.status == 200, (a.status, a.body))
            await between_looks(a)
            write_members(dee={"boards": ["main"], "emails": [DEE]})
            before, shown["rev"] = len(a.body), "two"
            next_look()
            ended = await a.until(lambda: a.ended)
            check(f"runners, the admin's entry removed, {how}: it ends and sends nothing more", ended and a.body[before:] == "", (ended, a.body[before:]))
        finally:
            a.close()

    # the sala app's cookie alone opens `/?live=1`: the board makes its session for that one request
    async def vouch(_value):
        return _sala.Verdict("ok", ADA, int(time.time()) + 3600)
    real = (_sala.enabled, _sala.cookie_of, _sala.verify)
    _sala.enabled, _sala.cookie_of, _sala.verify = (lambda: True), (lambda request: "made-up" if "sala" in request.cookies else None), vouch
    try:
        for what, path, query in single[3:]:
            write_members(**both)
            await removal(f"{what}, admin, the app's cookie alone", path, query, {"sala": "made-up"}, cookie(DEE), drop_ada)
    finally:
        _sala.enabled, _sala.cookie_of, _sala.verify = real


asyncio.run(main())
print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
