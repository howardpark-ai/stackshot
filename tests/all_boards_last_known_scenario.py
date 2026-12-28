"""The last known rows and counts of a board that is late or unreachable, on the all-boards page (web/all_boards.py, web/kept_rows.py, web/last_counts.py, web/all_boards_view.py). Made-up people and boards in a
temporary folder, with a real members file; the other board's HTTP call is replaced by one that answers, is late, is refused or has no connection, and everything else is the real `read_all` and the real page.
A restart is a reload of web/all_boards.py: the module starts with nothing in memory, as the server does after a release.

    tests/run-suite all_boards_last_known        -> exit 0 / 1"""
import asyncio, importlib, json, logging, os, pathlib, re, stat, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="lastknown-"); T = pathlib.Path(tmp)
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^emails = \[[^\]]*\]', 'emails = ["ada@example.invalid"]', toml); assert n == 1
MEMBERS = T / "members.json"
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"
'''
for i, n in enumerate(("main", "barn")):
    toml += f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{i + 1}/mcp"\ntoken_file = "{tmp}/secrets/{n}-token"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
for n in ("identity", "main-token", "barn-token"):
    (T / "secrets" / n).write_text("made-up-" + "x" * 40); (T / "secrets" / n).chmod(0o600)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.CRITICAL)
from stackshot.web import all_boards as _ab, home_rows as _rows
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


WHO, BO = "ada@example.invalid", "bo@example.invalid"      # ada runs the instance (the config's member), bo does not
ROW_WORD = "row-of"
MODE = ["ok"]
COUNTS = {"your-move": 7, "agents": 3, "release": 2, "waiting": 1, "closed": 4}
DASH = chr(0x2013)


async def over_http(settings, backend, member, page=1, lang="en", lean=False, cards=True):
    mode = MODE[0]
    if mode == "late":
        await asyncio.sleep(5)
    if mode == "down":
        raise ConnectionRefusedError("down")
    if mode == "refused":
        return _ab.Read(backend.name, "", _ab.REFUSED)
    if mode == "error":
        return _ab.Read(backend.name, "", _ab.ERROR)
    # as a board does: each member gets rows of their own, and the admin of the instance a session link in them
    link = '<a href="/s/alpha">session</a>' if member == "ada" else ""
    row = f'<li class="irow hrow"><span class="hgoal">{ROW_WORD}-{member}</span>{link}</li>'
    return _ab.Read(backend.name, "", _ab.OK, {"v": _rows.VERSION, "prefix": "", "new": 1, "counts": dict(COUNTS), "closed_page": 1,
                                              "lists": {**{k: [row] if cards else [] for k in _rows.LISTS}, "closed": [], "landed": []}})


def members(ada=("barn",), bo=("barn",), **bo_more):
    """Write the members file: each account, the boards it is on and its sign-in address."""
    MEMBERS.write_text(json.dumps({"ada": {"boards": list(ada), "emails": [WHO]}, "bo": {"boards": list(bo), "emails": [BO], **bo_more}}), encoding="utf-8")


def wire():
    """The stand-ins, put back after each restart (a reload defines the module's own again)."""
    _ab._over_http = over_http
    _ab.TIMEOUT_SECONDS = 0.2
    _ab.SOFT_SECONDS = 0.05


def restart():
    importlib.reload(_ab)
    wire()


def kept_files():
    return sorted((T / "state/tmp/all-boards-rows").glob("*/*.json"))


def age(seconds):
    """Every copy, on disk and in memory, was sent `seconds` ago."""
    then = time.time() - seconds
    for f in kept_files():
        os.utime(f, (then, then))
    for k, v in list(_ab._last.items()):
        _ab._last[k] = (v[0], then, *v[2:])
    _ab._dropped = 0.0      # ... and no answer has been recorded since


def read(mode, who=WHO, drop=True, **kw):
    MODE[0] = mode
    if drop:
        _ab.drop()
    else:
        _ab._cache.clear()
    return asyncio.run(_ab.read_all(who, **kw))


def drawn(reads, closed=False):
    _mb.enabled = _mbl.enabled = lambda: True
    _mb._own = lambda name: name == "main"
    return _mb.page(tuple((r.id, r.name) for r in reads), member=True, reads=reads, closed=closed)


def cards(page):
    return re.findall(r'<a class="hcard[^"]*"[^>]*><b>([^<]*)</b>', page)


def marked(page):
    return "Last known" in page or "Showing what it sent at" in page


KEPT = T / "state/all-boards-counts.json"
FULL = ["7", "3", "2", "1", "4"]

members()
wire()
good = drawn(read("ok"))
check("a good read draws the counts and no last-known mark", cards(good) == FULL and not marked(good), (cards(good), marked(good)))
check("the counts are kept in the state folder, for the owner alone", KEPT.is_file() and stat.S_IMODE(KEPT.stat().st_mode) == 0o600, KEPT.is_file() and oct(KEPT.stat().st_mode))
text = KEPT.read_text(encoding="utf-8") if KEPT.is_file() else ""
check("what is kept of the counts is counts and a time: no row text", text and ROW_WORD not in text and "<" not in text, text)
check("the rows are kept in the state folder, in files for the owner alone", kept_files() and all(stat.S_IMODE(f.stat().st_mode) == 0o600 and stat.S_IMODE(f.parent.stat().st_mode) == 0o700 for f in kept_files()), [oct(f.stat().st_mode) for f in kept_files()])
check("... and no temporary file is left beside them", not list((T / "state/tmp/all-boards-rows").glob("*/.*")))
check("no temporary file is left beside it", not list((T / "state").glob(".all-boards-counts.json.*")))

for mode in ("late", "down", "error"):
    age(120)
    restart()
    reads = read(mode)
    page = drawn(reads)
    check(f"{mode} after a restart: the cards keep the counts, none blank", cards(page) == FULL, cards(page))
    check(f"{mode} after a restart: the board is marked as last known, with a time", marked(page) and re.search(r"Last known, [^<]*\d\d:\d\d", page), re.findall(r"Last known[^<]*", page))
    check(f"{mode} after a restart: the rows of the last good answer stay, the late line above them", 'class="bsec off"' not in page and f"{ROW_WORD}-ada" in page and page.index("Last known, ") < page.index(f"{ROW_WORD}-ada"), page.count(ROW_WORD))

read("ok")
page = drawn(read("down"))
check("with no restart, a board that goes down keeps its rows too, marked with the time", ROW_WORD in page and "Last known, " in page and cards(page) == FULL, (cards(page), marked(page)))
COUNTS["your-move"] = 9
read("ok", closed_rows=False, cards=False)      # another page's read counts again, with no rows
page = drawn(read("late"))
check("a later count with no rows does not take the rows away: they stay with their own counts", cards(page) == FULL and ROW_WORD in page, cards(page))
COUNTS["your-move"] = 7
read("ok")

# a copy only seconds old, the case of a short restart
for label, restarted in (("after a restart", True), ("with no restart", False)):
    read("ok")
    age(20)
    if restarted:
        restart()
    page = drawn(read("late", drop=False))
    check(f"a copy seconds old {label}: rows and counts, and no late line", ROW_WORD in page and cards(page) == FULL and not marked(page), (cards(page), marked(page)))
    age(getattr(_ab, "QUIET_SECONDS", 60.0) + 1)
    page = drawn(read("late", drop=False))
    check(f"... an older one {label} is marked", ROW_WORD in page and marked(page))
read("ok")
age(20)
page = drawn(read("late"))      # an answer was recorded since (drop)
check("a copy sent before an answer was recorded is marked, however young", ROW_WORD in page and marked(page))
read("ok")
page = drawn(read("late", drop=False, fresh=True))
check("... and so is one for a page that asks past what is kept", ROW_WORD in page and marked(page))
page = drawn(read("ok"))
check("the board answers again: the same page is drawn with no late line", ROW_WORD in page and not marked(page))

# two accounts of different rights
kept_word = lambda page: sorted(set(re.findall(ROW_WORD + r"-(\w+)", page)))
read("ok")
age(120)
restart()
page = drawn(read("down", BO))
check("an account that has not read the board gets none of another account's rows", kept_word(page) == [] and "/s/alpha" not in page, kept_word(page))
read("ok", BO)
age(120)
restart()
ada, bo = drawn(read("down")), drawn(read("down", BO))
check("each account gets the rows made for it: the admin's with its session link", kept_word(ada) == ["ada"] and "/s/alpha" in ada, kept_word(ada))
check("... the other account's with no row and no link of the admin's", kept_word(bo) == ["bo"] and "/s/alpha" not in bo, kept_word(bo))
for label, restarted in (("after a restart", True), ("in the same process", False)):
    members(); read("ok", BO)
    members(bo=("barn",), admin=True)      # any change to what the members file says of them
    if restarted:
        restart()
    page = drawn(read("down", BO, drop=False))
    check(f"rights changed {label}: the rows made under the old ones are not shown", kept_word(page) == [], kept_word(page))
members()
read("ok"); read("ok", BO)
members(bo=())
restart()
page_bo, ada = read("down", BO), drawn(read("down"))
check("an account taken off the board sees nothing of it", page_bo == [], page_bo)
check("... its copy is removed, and the other account's stays", len(kept_files()) >= 1 and not any(f"{ROW_WORD}-bo" in f.read_text(encoding="utf-8") for f in kept_files()) and kept_word(ada) == ["ada"], [f.name for f in kept_files()])
members()

restart()
page = drawn(read("late", closed_rows=True, cards=False), closed=True)
check("the Closed review after a restart keeps the counts and marks them", cards(page) == FULL and marked(page), (cards(page), marked(page)))
restart()
part = _mb._counts(read("late"))
check("the cards an item page asks for keep the counts and say they are last known", cards(part) == FULL and marked(part), part)
part = _mb._counts(read("ok"))
check("... and say nothing when the board answers", not marked(part), part)

restart()
reads = read("refused")
page = drawn(reads)
check("a refused board shows no kept count", cards(page) == [DASH] * 5 and not marked(page), (cards(page), marked(page)))
check("... and its copy is dropped", "barn" not in json.loads(KEPT.read_text(encoding="utf-8"))["members"].get("ada", {}) and not any(f"{ROW_WORD}-ada" in f.read_text(encoding="utf-8") for f in kept_files()), [f.name for f in kept_files()])
restart()
check("... so nothing comes back when it is late after another restart", cards(drawn(read("late"))) == [DASH] * 5)

read("ok")
members(ada=())
restart()
reads = read("late")
check("a member taken off the board sees nothing of it", reads == [] and "7" not in cards(drawn(reads)), reads)
check("... and its copy is removed", "barn" not in json.loads(KEPT.read_text(encoding="utf-8"))["members"].get("ada", {}) and not any(f"{ROW_WORD}-ada" in f.read_text(encoding="utf-8") for f in kept_files()), KEPT.read_text(encoding="utf-8"))
members()
restart()
check("... so it is not there for them again", cards(drawn(read("late"))) == [DASH] * 5)

read("ok")
d = json.loads(KEPT.read_text(encoding="utf-8"))
d["members"]["ada"]["barn"]["at"] = time.time() - 25 * 3600
KEPT.write_text(json.dumps(d), encoding="utf-8")
age(25 * 3600)
restart()
check("a copy over a day old is not shown", cards(drawn(read("late"))) == [DASH] * 5)

KEPT.write_text("{not json", encoding="utf-8")
for f in kept_files():
    f.write_text("{not json", encoding="utf-8")
restart()
check("a damaged file reads as nothing kept", cards(drawn(read("late"))) == [DASH] * 5)
check("... and the next good read writes it again", cards(drawn(read("ok"))) == FULL and json.loads(KEPT.read_text(encoding="utf-8"))["members"]["ada"]["barn"]["counts"] == COUNTS)

# where the rows lie: out of the standby copy and of a backup that leaves tmp/ out
from stackshot.tools import standby_copy as _sc
from stackshot.web import kept_rows as _kr

ROWS = T / "state/tmp/all-boards-rows"
members(); restart(); read("ok"); read("ok", BO)
check("the rows folder and each address folder are the owner's alone, as are the files", kept_files() and stat.S_IMODE(ROWS.stat().st_mode) == 0o700 and all(stat.S_IMODE(f.parent.stat().st_mode) == 0o700 and stat.S_IMODE(f.stat().st_mode) == 0o600 for f in kept_files()))
top = kept_files()[0].relative_to(T / "state").parts[0]
check("the standby copy leaves their folder out of the state folder", top == "tmp" and _sc.left_out("state")(top, top, True))
check("... and out of a hosted board's state folder", _sc.left_out("settings", "boards")("boards/x/state/tmp", "tmp", True))
_kr.clear()
(T / "board.id").write_text("0" * 32, encoding="utf-8")
read("ok")
check("a hosted board, whose folder a backup takes whole, keeps no row on disk", kept_files() == [], [f.name for f in kept_files()])
(T / "board.id").unlink()

# sign-out
from stackshot.web.auth import signin as _si


class Req:
    headers: dict = {}


def sign_out(who):
    keep = _si._ui_opened_as_page, _si._ui_signed_address
    _si._ui_opened_as_page, _si._ui_signed_address = lambda r: True, lambda r: who
    try:
        asyncio.run(_si.ui_logout(Req()))
    finally:
        _si._ui_opened_as_page, _si._ui_signed_address = keep


of = lambda word: [f for f in kept_files() if f"{ROW_WORD}-{word}" in f.read_text(encoding="utf-8", errors="replace")]
members(); restart(); read("ok"); read("ok", BO)
sign_out(BO)
check("sign-out deletes that account's saved rows and leaves the other's", of("bo") == [] and of("ada") != [], [f.name for f in kept_files()])
restart()
check("... so none comes back after a restart", kept_word(drawn(read("down", BO))) == [])

# another person's sign-in over a session ends it, so its saved rows go too
from starlette.responses import Response


class Held:
    headers: dict = {}
    cookies = {_si._UI_COOKIE: _si._ui_sign(json.dumps({"email": BO}))}


members(); restart(); read("ok"); read("ok", BO)
had = of("bo")
_si._ui_set_session(Response(), WHO, request=Held())
check("another person signing in over a session deletes the first one's saved rows", had and of("bo") == [] and of("ada") != [], [f.name for f in kept_files()])

# a tab left open: its stream still holds the signed cookie of the session that was ended
from starlette.requests import Request
from stackshot.web import live as _push
from stackshot.web.routes import board_pages as _bp


async def no_panel(request):
    return "", {}


def request_of(who, issued):
    value = _si._ui_sign(json.dumps({"email": who, "exp": time.time() + 3600, "iat": issued}))
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "headers": [(b"cookie", f"{_si._UI_COOKIE}={value}".encode())]})


def look(request):
    """One look of the home page's live stream, as `request` holds it: whether it was let through."""
    got, keep = [], (_push.stream, _bp.panel_state)
    _push.stream, _bp.panel_state = got.append, no_panel
    _push._CACHE.clear()
    _ab._cache.clear()
    MODE[0] = "ok"
    try:
        _mb._stream(request, closed=False)
        return asyncio.run(got[0]()) is not None
    finally:
        _push.stream, _bp.panel_state = keep


def open_page(request):
    keep = _si._ui_opened_as_page
    _si._ui_opened_as_page = lambda r: True
    try:
        asyncio.run(_si.ui_logout(request))
    finally:
        _si._ui_opened_as_page = keep


members(); restart()
tab, elsewhere = request_of(BO, 1000.0), request_of(BO, 2000.0)
check("an open tab's look keeps the rows", look(tab) and of("bo") != [])
open_page(tab)
check("after sign-out, the open tab's next look writes no row back", look(tab) and of("bo") == [] and not any(k[0] == BO for k in _ab._last), [f.name for f in of("bo")])
asyncio.run(_ab.read_all(BO, session=1000.0, closed_rows=True, cards=False))
check("... nor does its Closed page", of("bo") == [], [f.name for f in of("bo")])
check("a later sign-in keeps rows again", look(request_of(BO, 3000.0)) and of("bo") != [])
_ab.forget(BO)
check("... and so does the same person's session in another browser", look(elsewhere) and of("bo") != [])
members(); restart()
tab = request_of(BO, 1000.0)
look(tab)
_si._ui_set_session(Response(), WHO, request=tab)
check("after another person signed in over the session, its open tab writes no row back", look(tab) and of("bo") == [], [f.name for f in of("bo")])

# removal, with no read by the person removed
for label, left in (("from one board", ("main",)), ("from every board", ())):
    members(); restart(); read("ok"); read("ok", BO)
    barn = _kr._path(BO, "barn", "en 11").parent.glob(_kr._digest("barn") + ".*")
    had = list(barn)
    members(bo=left)
    restart()
    _kr.purge()
    check(f"a removal {label} deletes the saved rows at the next purge, with nobody reading", had and of("bo") == [] and of("ada") != [], [f.name for f in kept_files()])
    members()
    restart()
    check(f"... and they are not there if the person is put back ({label})", kept_word(drawn(read("down", BO))) == [])
members(); restart(); read("ok", BO)
members(bo=())
_mb._ended(BO)
check("the page's refusal of an address on no board deletes what was kept for it", of("bo") == [])

# the purge: age, a broken file, the thread
members(); restart(); read("ok")
age(25 * 3600)
_kr.purge()
check("a copy over a day old is deleted with no write and no read", kept_files() == [], [f.name for f in kept_files()])
read("ok")
for f in kept_files():
    f.write_bytes(bytes([0xFF, 0xFE, 0x00]))
restart()
check("a file that is not text is read as nothing, and the next good read writes it again", cards(drawn(read("ok"))) == FULL and of("ada") != [])
for f in kept_files():
    f.write_bytes(bytes([0xFF, 0xFE, 0x00]))
_kr.purge()
check("... and the purge deletes one", kept_files() == [])

# a row from disk is checked like a row from a board
read("ok")
for f in kept_files():
    f.write_text(f.read_text(encoding="utf-8").replace(f"{ROW_WORD}-ada", f"<script>x()</script>{ROW_WORD}-ada"), encoding="utf-8")
restart()
page = drawn(read("down"))
check("a row changed on disk goes through the row check", "<script>x()" not in page and ROW_WORD in page)

# rights narrowed while the read is under way
_kr.clear()
members(); restart()
plain = _ab._over_http


async def narrowed(*a, **kw):
    got = await plain(*a, **kw)
    members(bo=("barn",), admin=True)
    return got


_ab._over_http = narrowed
read("ok", BO)
wire(); restart()
check("rows read while the rights changed are not shown under the new ones", kept_word(drawn(read("down", BO))) == [])

members(); restart(); read("ok")
age(25 * 3600)
_kr.PURGE_SECONDS = 0.05


class Routes:
    def custom_route(self, *a, **kw):
        return lambda f: f


_mb.register(Routes())
check("adding the routes starts no thread: the server's start does that", not any(t.name == "kept-rows-purge" for t in threading.enumerate()))
_kr.start()
for _ in range(100):
    if not kept_files():
        break
    time.sleep(0.05)
check("the purge runs on its own once started", kept_files() == [])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
