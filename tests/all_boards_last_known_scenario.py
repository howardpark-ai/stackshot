"""The last known counts of a board that is late or unreachable, on the all-boards page (web/all_boards.py, web/last_counts.py, web/all_boards_view.py). Made-up people and boards in a temporary folder; the
other board's HTTP call is replaced by one that answers, is late, is refused or has no connection, and everything else is the real `read_all` and the real page. A restart is a reload of web/all_boards.py:
the module starts with nothing in memory, as the server does after a release.

    tests/run-suite all_boards_last_known        -> exit 0 / 1"""
import asyncio, importlib, json, logging, os, pathlib, re, stat, sys, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="lastknown-"); T = pathlib.Path(tmp)
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.CRITICAL)
from stackshot.web import all_boards as _ab, home_rows as _rows
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


WHO = "ada@example.invalid"
SECRET_WORD = "row-text-that-must-never-be-kept"
MINE = [("side", "side")]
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
    row = f'<li class="irow hrow"><span class="hgoal">{SECRET_WORD}</span></li>'
    return _ab.Read(backend.name, "", _ab.OK, {"v": _rows.VERSION, "prefix": "", "new": 1, "counts": dict(COUNTS),
                                              "lists": {**{k: [row] if cards else [] for k in _rows.LISTS}, "closed": [], "landed": []}})


def wire():
    """The stand-ins, put back after each restart (a reload defines the module's own again)."""
    _ab._over_http = over_http
    _ab.TIMEOUT_SECONDS = 0.2
    _ab.SOFT_SECONDS = 0.05
    _ab._members = types.SimpleNamespace(board_ids_of=lambda w, cfg=None: tuple(MINE), member_key_of=lambda w, cfg=None: "ada")
    _ab._door = types.SimpleNamespace(settings=lambda cfg=None: types.SimpleNamespace(board="main"))
    backend = type("B", (), {"name": "side", "kind": "board", "url": "http://127.0.0.1:1/mcp"})()
    settings = type("F", (), {"backends": [backend], "identity_secret_file": "x"})()
    _ab._fc = types.SimpleNamespace(parse=lambda cfg=None: (settings,))


def restart():
    importlib.reload(_ab)
    wire()


def read(mode, **kw):
    MODE[0] = mode
    _ab.drop()
    return asyncio.run(_ab.read_all(WHO, **kw))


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

wire()
good = drawn(read("ok"))
check("a good read draws the counts and no last-known mark", cards(good) == FULL and not marked(good), (cards(good), marked(good)))
check("the counts are kept in the state folder, for the owner alone", KEPT.is_file() and stat.S_IMODE(KEPT.stat().st_mode) == 0o600, KEPT.is_file() and oct(KEPT.stat().st_mode))
text = KEPT.read_text(encoding="utf-8") if KEPT.is_file() else ""
check("what is kept is counts and a time: no row text", text and SECRET_WORD not in text and "<" not in text, text)
check("no temporary file is left beside it", not list((T / "state").glob(".all-boards-counts.json.*")))

for mode in ("late", "down", "error"):
    restart()
    reads = read(mode)
    page = drawn(reads)
    check(f"{mode} after a restart: the cards keep the counts, none blank", cards(page) == FULL, cards(page))
    check(f"{mode} after a restart: the board is marked as last known, with a time", marked(page) and re.search(r"Last known, [^<]*\d\d:\d\d", page), re.findall(r"Last known[^<]*", page))
    check(f"{mode} after a restart: no grey section and no row from before", 'class="bsec off"' not in page and SECRET_WORD not in page)

read("ok")
page = drawn(read("down"))
check("with no restart, a board that goes down keeps its rows too, marked with the time", SECRET_WORD in page and "Last known, " in page and cards(page) == FULL, (cards(page), marked(page)))
COUNTS["your-move"] = 9
read("ok", closed_rows=False, cards=False)      # another page's read counts again, with no rows
page = drawn(read("late"))
check("counts newer than the rows held win over them", cards(page) == ["9", "3", "2", "1", "4"] and SECRET_WORD not in page, cards(page))
COUNTS["your-move"] = 7
read("ok")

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
check("... and its copy is dropped", "side" not in KEPT.read_text(encoding="utf-8"), KEPT.read_text(encoding="utf-8"))
restart()
check("... so nothing comes back when it is late after another restart", cards(drawn(read("late"))) == [DASH] * 5)

read("ok")
MINE[:] = []
restart()
reads = read("late")
check("a member taken off the board sees nothing of it", reads == [] and "7" not in cards(drawn(reads)), reads)
check("... and its copy is removed", "side" not in KEPT.read_text(encoding="utf-8"), KEPT.read_text(encoding="utf-8"))
MINE[:] = [("side", "side")]
restart()
check("... so it is not there for them again", cards(drawn(read("late"))) == [DASH] * 5)

read("ok")
d = json.loads(KEPT.read_text(encoding="utf-8"))
d["members"]["ada"]["side"]["at"] = time.time() - 25 * 3600
KEPT.write_text(json.dumps(d), encoding="utf-8")
restart()
check("a copy over a day old is not shown", cards(drawn(read("late"))) == [DASH] * 5)

KEPT.write_text("{not json", encoding="utf-8")
restart()
check("a damaged file reads as nothing kept", cards(drawn(read("late"))) == [DASH] * 5)
check("... and the next good read writes it again", cards(drawn(read("ok"))) == FULL and json.loads(KEPT.read_text(encoding="utf-8"))["members"]["ada"]["side"]["counts"] == COUNTS)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
