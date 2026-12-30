"""Scenario test for the all-boards view at `/` (stackshot/web/all_boards.py, all_boards_view.py, home_rows.py, routes/door_home.py, routes/my_boards.py) — made-up boards and people, a temp folder,
the page through Starlette's test client, the other boards as stand-in servers on the loopback that answer the read the real board answers (`GET /frontdoor/home-rows`, checked here under the same
two checks: the front door's credential and the member's signed identity). No network beyond the loopback.

Covers:
  * a person on several boards: one section per board in the members file's order under a sticky header with the board's name and four counts, each row the board's own (decision cards, note box with
    Send, Done chip, item link), the header cards the sums of what each board counted, the chips row of plain links, the logo to `/`;
  * an action on a row of another board posts to that board's own address and names its board; ids are the board's own; this server's own board keeps its addresses;
  * a board that is slow, errors, refuses, is closed, or cannot be asked from here is its own grey section with a short reason and no count or row, and the cards add nothing for it;
  * a board the person is not on is never asked (no request reaches its stand-in) and never named;
  * one request holds each board's own credential and the member's identity, and no secret value is in the page;
  * the boards are read at once with a short limit; a second load inside the cache time asks nobody again;
  * the empty board keeps a muted header; a person on one board gets that board alone;
  * the route a board answers with (`/frontdoor/home-rows`): no identity or a wrong one is 403, a person the board does not list is 403, a member gets rows in the shape `home_rows.valid` says, which refuses
    a row that carries script; the answers make no write.

    tests/run-suite all_boards        → exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, socket, subprocess, sys, threading, time, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance, _stored_roles, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="all-boards-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, DEE, FOX, ZED = ("ada@example.invalid", "bea@example.invalid", "dee@example.invalid", "fox@example.invalid", "zed@example.invalid")
MEMBERS = T / "members.json"
SECRET = "identity-secret-" + "s" * 32
TOKENS = {n: f"token-{n}-" + "t" * 40 for n in ("barn", "lag", "bad", "nope", "gone", "quiet", "hidden")}
STAND = ("barn", "lag", "bad", "nope", "quiet", "hidden")      # boards a stand-in answers for; `gone` has a port nobody listens on, `ghost` no entry at all


def bound_socket():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); return s


# Each port stays bound from the pick to the end of the run, so no two boards share one and no other process is handed one. `gone`'s socket never listens: a connect to it is refused.
SOCKS = {n: bound_socket() for n in (*STAND, "gone")}
PORTS = {n: s.getsockname()[1] for n, s in SOCKS.items()}
MEMBERS.write_text(json.dumps({
    "ada": {"boards": ["main", "barn", "lag", "bad", "nope", "gone", "ghost"], "emails": [ADA]},
    "bea": {"boards": ["barn"], "emails": [BEA]},
    "dee": {"boards": ["main"], "emails": [DEE]},
    "fox": {"boards": ["quiet"], "emails": [FOX]},
    "zed": {"boards": ["hidden"], "emails": [ZED]}}), encoding="utf-8")
(T / "secrets").mkdir()
(T / "secrets/identity").write_text(SECRET)
for n, v in TOKENS.items():
    (T / f"secrets/{n}-token").write_text(v)
for f in (T / "secrets").iterdir():
    f.chmod(0o600)

toml = _instance.apply(_instance.base_toml())
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/barn-token"
'''
for n in (*STAND, "gone"):
    toml += f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{PORTS[n]}/mcp"\ntoken_file = "{tmp}/secrets/{n}-token"\n'
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time(); H = 3600; D = 86400
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
_stored_roles.backfill(T / "store")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def item(i, subject, age, **meta):
    meta = {"owner": BUILD_S, "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


item(1, "[work] main agent job", 3 * H, mover="alpha-build", next="alpha-build: build it", last_activity={"at": now - 300, "kind": "audit", "what": "fix commit on PR 124"})      # the On agent row carries the last-activity age and pill
item(2, "[work] main decision", 6 * D, needs=["decision"], ask="Decide: decide the main thing? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide the main thing")
item(3, "[work] main second decision", 1 * H, needs=["decision"], ask="Decide: decide the second thing? · Recommend: no · Stakes: low · By: Tue", next="ada: decide the second thing")
item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
item(5, "[work] main dee decision", 4 * H, needs=["decision"], ask="Decide: decide the fifth thing? · Recommend: yes · Stakes: low · By: Mon", next="dee: decide the fifth thing")
item(6, "[work] main step", 5 * H, state="your-step", step="ada: run the deploy command", owner_step="ada: run the deploy command", next="ada: run the deploy command")
(T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] main shipped", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                              "confirmed": now - 2 * D, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
(T / "store/a/8.json").write_text(json.dumps({"id": "8", "subject": "[work] main older", "description": "- A fixture item.", "status": "completed", "updated": now - 6 * D, "state_updated": now - 6 * D,
                                              "confirmed": now - 6 * D, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "an older close", "needs": []}}))      # closed six days ago and never recorded as landed: in the Last 14 days, not in New
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
TITLE_RE = re.compile(r'<title>My boards - stackshot</title>')
ACCT_RE = re.compile(r'<p class="site acct-n"><a href="/"><img class="logo"[^>]*>stackshot</a></p>')
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient
import uvicorn

from stackshot.web import server, all_boards as _ab, all_boards_view as _view, home_rows as _rows, i18n as _i18n, publish as _web_publish
_rows.ASKED_SECONDS = 0      # this suite counts the draws and Boards of its requests: no key is redrawn on its own (home_rows_scenario.py, part_home_rows_newest)
from stackshot.web.answers import _answer_token
from stackshot.core import behind_door_members as _dm, frontdoor_identity as _ident
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.model.ids import _ITEM_KEY
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_env.no_publish()
_env.client_id()
_env.sign_in("google")
with _writes.ITEM_LOCK:
    for k in ("1", "2", "3", "4", "5", "6", "7", "8"):
        _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
from stackshot.service import landed as _ldsvc
_ldsvc.record("a7", now - 2 * D, "done", by="alpha-build", project="projects/alpha")      # an agent's close that he has not cleared: the Closed card's "1 new"


def real_rows(viewer):
    """The rows this board draws for `viewer`, copied: what the real route answers, which the stand-ins answer as another board's."""
    return json.loads(json.dumps(_rows.read(viewer)))


def as_board(name, agents=0, subject=None):
    """The rows as another board's server draws them: the same renderer, its own words in the rows (`agents` > 0: that many On agent rows, a long list)."""
    text = json.dumps(real_rows(_rows.viewer_of(ADA))).replace("main decision", subject or name + " decision").replace("main ", name + " ")
    d = json.loads(text)
    if agents:
        d["lists"]["agents"] = (d["lists"]["agents"] * agents)[:agents]; d["counts"]["agents"] = agents
    return d


DATA = {"barn": lambda: as_board("barn", agents=14), "quiet": lambda: {"v": 2, "prefix": "", "new": 0, "counts": {k: 0 for k in _rows.LISTS + (_rows.CLOSED,)}, "lists": {k: [] for k in _rows.LISTS + (_rows.CLOSED,)}},
        "hidden": lambda: as_board("hidden", subject="the hidden board's secret item")}
MODE = {"barn": "ok", "lag": "slow", "bad": "error", "nope": "refuse", "quiet": "ok", "hidden": "ok"}
HITS = {n: [] for n in STAND}      # per stand-in: one (member the identity names or None, whether the bearer is this board's own token) for each request
LANGS = {n: [] for n in STAND}      # per stand-in: the `lang` query of each request (None when it carried none)
CLOSEDQ = {n: [] for n in STAND}      # per stand-in: the `closed` query of each request ("0": no Closed page row is asked for)
CARDSQ = {n: [] for n in STAND}      # per stand-in: the `cards` query of each request ("0": no row of the four home lists is asked for)


def stand_in(name):
    async def lists(request):
        who = _ident.verify(SECRET.encode(), request.headers.get(_ident.HEADER))
        HITS[name].append((who, request.headers.get("authorization") == "Bearer " + TOKENS[name]))
        LANGS[name].append(request.query_params.get("lang"))
        CLOSEDQ[name].append(request.query_params.get("closed"))
        CARDSQ[name].append(request.query_params.get("cards"))
        if not who or request.headers.get("authorization") != "Bearer " + TOKENS[name]:
            return PlainTextResponse("refused", status_code=403)
        mode = MODE[name]
        if mode == "slow":
            await asyncio.sleep(30)
        if mode == "late":
            await asyncio.sleep(3)
        if mode == "error":
            return PlainTextResponse("boom", status_code=500)
        if mode == "refuse":
            return JSONResponse({"error": "not_member"}, status_code=403)
        with _i18n.use(_i18n.norm(request.query_params.get("lang", ""))):      # a board draws its rows in the language it is asked for, as door_home does
            return JSONResponse(DATA[name]())
    return Starlette(routes=[Route("/frontdoor/home-rows", lists)])


class Stand:
    def __init__(self, name):
        self.server = uvicorn.Server(uvicorn.Config(stand_in(name), log_level="critical", lifespan="off"))
        self.sock = SOCKS[name]
        self.thread = threading.Thread(target=lambda: self.server.run(sockets=[self.sock]), daemon=True)

    def start(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return
            time.sleep(0.05)
        raise SystemExit("a stand-in board did not start")

    def stop(self):
        self.server.should_exit = True; self.server.force_exit = True; self.thread.join(5); self.sock.close()


stands = [Stand(n) for n in STAND]
for s in stands:
    s.start()

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA, DEE, FOX, ZED)}
app = server.mcp.http_app()
_ab.TIMEOUT_SECONDS = 60.0      # every board's own limit is generous: a cold read or a connect on a loaded runner never outlasts it, so no board reads as not answering for want of speed
_ab.CACHE_SECONDS = 3600.0      # a cached read stays for the whole run (checks that want a fresh read call _ab.clear()): five seconds of cache is a speed a loaded runner can pass between two requests
_ab.SOFT_SECONDS = 60.0      # the same for the Closed page's shorter wait: only the checks of it set it low
_one_real = _ab._one
LAG_LIMIT = 3.0      # the slow board's own limit; its stand-in sleeps 30 s


def _one_limited(limit):
    """The module's own `_one` and `_over_http`, the very code, run with `limit` as their TIMEOUT_SECONDS (the wait_for around the read and the transport's timeout both read it): a copy of the two functions over a copy of the module's globals, so no other board's read sees it."""
    g = dict(_ab.__dict__)
    g["TIMEOUT_SECONDS"] = limit
    g["_over_http"] = types.FunctionType(_ab._over_http.__code__, g, "_over_http", _ab._over_http.__defaults__)
    return types.FunctionType(_one_real.__code__, g, "_one", _one_real.__defaults__)


_one_lag = _one_limited(LAG_LIMIT)


async def _one_routed(bid, *a, **kw):
    return await (_one_lag if bid == "lag" else _one_real)(bid, *a, **kw)


_ab._one = _one_routed


def text_of(t):
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]*>", " ", t))


def section(page, name):
    m = re.search(rf'<section id="board-{name}" class="bsec[^"]*">.*?</section>', page, re.S)
    return m.group(0) if m else ""


def closed_sections(page):
    """The two sections of a review page of several boards (`/closed?board=a,b`): ([(board, count, markup)] of New, the same of Last 14 days), a board's markup running to the next board's sub-section or the section's end."""
    out = []
    for sid in ("new", "completed"):
        m = re.search(rf'<section id="{sid}" class="[^"]*">(.*?)</section>', page, re.S)
        subs = re.finditer(r'<details class="fold sfold hscope" data-fold="closed\.[a-z]+\.([^"]+)"[^>]*><summary><h3 class="iscope">.*? <span class="count">(\d+)</span></h3></summary>(.*?)(?=<details class="fold sfold hscope"|\Z)', m.group(1) if m else "", re.S)
        out.append([(b.group(1), int(b.group(2)), b.group(3)) for b in subs])
    return out[0], out[1]


STATE_IDS = ["your-move", "agents-at-work", "queued-release", "waiting-list"]
SUB = r'<details class="fold sfold hscope" data-fold="home\.([a-z-]+)\.([^"]+)"'


DASH = chr(0x2013)


def boards_html(page):
    """What the page draws between the header and its script: the four state sections, then the grey sections."""
    m = re.search(r'<div id="boards">(.*?)</div><script>\(function\(\)\{function go', page, re.S)
    return m.group(1) if m else ""


def part(page, name):
    """The rows of board `name`: its sub-sections of every state (each runs to the next sub-section or the end of its state's section); on a page of one board, which has no sub-section, the whole list."""
    h = boards_html(page)
    out = [m.group(0) for m in re.finditer(rf'<details class="fold sfold hscope" data-fold="home\.[a-z-]+\.{re.escape(name)}".*?(?=<details class="fold sfold hscope"|</section>)', h, re.S)]
    return "".join(out) if out else (h if not re.search(SUB, h) else "")


def boards_in(page):
    """The boards the page names, in the chips' order: those with a sub-section in some state, and the grey ones."""
    names = {m.group(2) for m in re.finditer(SUB, boards_html(page))} | set(re.findall(r'<section id="board-([^"]*)" class="bsec off"', page))
    order = [n for _h, n in re.findall(r'<a class="bchip" href="([^"]*)"[^>]*>(.*?)</a>', page) if n != "all"]
    return [n for n in order if n in names]


def marked(page):
    """The boards whose chip is marked: a page of one board has no sub-section to name it by."""
    return re.findall(r'<a class="bchip" href="/\?board=([^"]*)"[^>]*aria-current', page)


def states_of(page):
    """[(section id, count, [(board, count)])] for each state section of the page, in order."""
    out = []
    for m in re.finditer(r'<section id="(your-move|agents-at-work|queued-release|waiting-list)"><details class="fold" data-fold="[^"]*"[^>]*><summary><h2>(.*?) <span class="count">(\d+|' + DASH + r')</span></h2></summary>(.*?)</details>(?=<span|<div|</section>)', boards_html(page), re.S):
        out.append((m.group(1), num(m.group(3)), [(b.group(1), int(b.group(2))) for b in re.finditer(r'<summary><h3 class="iscope">(.*?) <span class="count">(\d+)</span></h3></summary>', m.group(4))]))
    return out


def num(s):
    """A drawn count: the dash of a sum a board with no data leaves unknown reads as the 0 the other boards add up to."""
    return 0 if s == DASH else int(s)


def cards(page):
    return [num(n) for n in re.findall(r'<a class="hcard[^"]*" href="[^"]*"[^>]*><b>(\d+|' + DASH + r')</b>', page)]


def tiles(page):
    return re.findall(r'<a class="hcard[^"]*" href="([^"]*)"', page)


def forms(markup):
    return re.findall(r'<form [^>]*class="hanswer[^>]*>|<form class="hanswer[^>]*>', markup)


def actions(markup):
    return re.findall(r'<form [^>]*?action="([^"]*)"', markup)


try:
    with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
        def sent_req(path, who=None, **kw):
            c.cookies.clear()
            if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.request("GET", path, follow_redirects=False, **kw)

        def req(path, who=None, **kw):
            """`sent_req`, with the rows of the closed states put where the page's script puts them (`?part=rows`), so the checks below read the page as it looks with every fold open."""
            r = sent_req(path, who, **kw)
            if r.status_code == 200 and 'class="lazy"' in r.text:
                def rows(m):
                    return sent_req(path + ("&" if "?" in path else "?") + "part=rows&list=" + m.group(1), who, **kw).text
                r._content = re.sub(r'<div class="lazy" data-part="([a-z]+)"(?:(?!</div>).)*</div>', rows, r.text, flags=re.S).encode()
                r.__dict__.pop("_text", None)
            return r

        def hits(*names):
            return sum(len(HITS[n]) for n in names)

        # ============================================================ a person on seven boards
        req("/", ADA)      # a warm-up: the first request imports what the page draws with, which on a loaded machine outlasts the 1 s a board is given, and every board then reads as not answering
        _ab.clear(); _rows.clear()
        MAIN = real_rows(_rows.viewer_of(ADA))["counts"]      # what the board counts for ada: the numbers every check below is made of
        SIDE = {**MAIN, "agents": 14}
        KEYS = ("your-move", "agents", "release", "waiting", "closed")
        SUM = [MAIN[k] + SIDE[k] for k in KEYS]
        DEE_C = real_rows(_rows.viewer_of(DEE))["counts"]

        # `/` shows the four home lists only: it draws no row of the Closed page (dee is on this board alone, so no stand-in draws beside it)
        from stackshot.web.ui import render as _R
        closed_drawn, _real = [], {n: getattr(_R.Board, n) for n in ("done_row", "landed_line", "home_row")}
        for _n, _f in _real.items():
            setattr(_R.Board, _n, lambda self, *a, _f=_f, _n=_n, **k: (closed_drawn.append(_n), _f(self, *a, **k))[1])
        try:
            _ab.clear(); _rows.clear()
            home_page = req("/", DEE)
            at_home = closed_drawn.count("done_row") + closed_drawn.count("landed_line")
            seen = len(closed_drawn)
            review = req("/closed", DEE)      # straight after `/`, inside the kept read's time: it must not be served the rows `/` left out
        finally:
            for _n, _f in _real.items(): setattr(_R.Board, _n, _f)
            _ab.clear(); _rows.clear()
        check("`/` draws no row of the Closed page (its Last 14 days and New lists)", home_page.status_code == 200 and at_home == 0, (home_page.status_code, at_home))
        check("... and /closed straight after it draws both", {"done_row", "landed_line"} <= set(closed_drawn[seen:]) and "main shipped" in review.text, sorted(set(closed_drawn[seen:])))
        check("... and draws no card of the four home lists, which it shows as counts only", "home_row" in closed_drawn[:seen] and "home_row" not in closed_drawn[seen:], (closed_drawn[:seen].count("home_row"), closed_drawn[seen:].count("home_row")))
        check("the fixture has a decision, a step, an agent's item and a waiting one for ada", MAIN["your-move"] == 3 and MAIN["agents"] >= 1 and MAIN["waiting"] >= 1 and MAIN["release"] == 0, MAIN)
        class _SlowCap(logging.Handler):
            def __init__(self): super().__init__(); self.lines = []
            def emit(self, rec): self.lines.append(rec.getMessage())
        _slowcap = _SlowCap(); _abl = logging.getLogger("stackshot.all_boards"); _abl.addHandler(_slowcap)
        try:
            t0 = time.monotonic()
            r = req("/", ADA)
            took = time.monotonic() - t0
        finally:
            _abl.removeHandler(_slowcap)
        page = r.text
        check("a board that did not answer in time leaves a line: its id, the language and the seconds it took", any(re.fullmatch(r"home rows of board lag: slow \(language \w+, \d+\.\d\d s\)", ln) for ln in _slowcap.lines), _slowcap.lines)
        check("the page is 200 html and never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
        check("all boards are read at once: the slow one does not hold the page past the limit (its own limit is 3 s here; it would answer after 30 s)", took < 15.0, took)
        # ---- the rows of the closed states are not in the page: they come by `?part=rows`, under the page's own access rules
        sent = sent_req("/", ADA).text
        check("the page as sent holds no row of a closed state, a stand-in for each, and the same header counts", not re.search(r'data-fold="home\.(agents-at-work|waiting-list)\.', sent) and 'data-part="agents"' in sent and 'data-part="waiting"' in sent
              and "main blocked" not in sent and cards(sent) == cards(page), (cards(sent), cards(page)))
        got = sent_req("/?part=rows&list=waiting", ADA)
        check("... the rows part is that state's rows, never cached, and no page", got.status_code == 200 and got.headers["cache-control"] == "no-store" and "main blocked" in got.text and "<html" not in got.text and "main decision" not in got.text, (got.status_code, got.text[:200]))
        one = sent_req("/?board=main&part=rows&list=waiting", ADA)
        check("... a scoped page's part holds that board's rows alone", one.status_code == 200 and "main blocked" in one.text and "barn" not in one.text, one.text[:300])
        dee = sent_req("/?part=rows&list=waiting", DEE).text + sent_req("/?part=rows&list=agents", DEE).text
        check("... a member gets only the boards they are on", "barn" not in dee, dee[:300])
        refused = [sent_req(q, ADA).status_code for q in ("/?board=hidden&part=rows&list=waiting", "/?board=nonesuch&part=rows&list=waiting", "/?part=rows&list=your-move", "/?part=rows&list=closed", "/?part=rows")]
        check("... a board that is not theirs, or none, and a list the page does not leave out are the one 404", refused == [404] * 5, refused)
        out = sent_req("/?part=rows&list=waiting", headers={"Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors"})
        check("... signed out it is refused with no row", out.status_code == 401 and "main blocked" not in out.text, (out.status_code, out.text[:200]))
        found = sent_req("/search?board=main&q=blocked", ADA)
        check("search finds an item whose row the page was sent without", found.status_code == 200 and "main blocked" in re.sub(r"<[^>]+>", "", found.text), (found.status_code, found.headers.get("location")))

        chips = re.search(r'<nav class="bchips".*?</nav>', page, re.S).group(0)
        links = re.findall(r'<a class="bchip" href="([^"]*)"(?: aria-current="page")?>(.*?)</a>', chips)
        check("the chips are plain links: an all chip to / (the current scope), then each board in the file's order at /?board=<name>, this server's own too",
              links == [("/", "all")] + [(f"/?board={n}", n) for n in ("main", "barn", "lag", "bad", "nope", "gone", "ghost")] and 'href="/" aria-current="page">all' in chips and chips.count("aria-current") == 1, chips[:500])
        links_only = re.sub(r'<span class="xp".*?</span></span>', "", chips, flags=re.S)
        check("the chips row is not a form, and its one button is the `?` of the totals", "<button" not in links_only and "<form" not in chips and "data-" not in links_only and chips.count("<button") == 1 and 'data-xp="totals"' in chips)
        check("the stackshot logo links to /", re.search(r'<a href="/"><img class="logo"', page) is not None, re.findall(r'<a href="[^"]*"[^>]*><img class="logo"', page))
        order = boards_in(page)
        check("the boards the page names are the file's, in its order (a board with rows in some state, and each grey one)", order == ["main", "barn", "lag", "bad", "nope", "gone", "ghost"], order)
        main_s, side_s = part(page, "main"), part(page, "barn")
        st = states_of(page)
        check("the top level is the four states, in the home page's order, each with the sum of its boards' counts; inside each, one sub-section per board that has rows in it, the board's count",
              [x[0] for x in st] == STATE_IDS and [x[1] for x in st] == [MAIN[k] + SIDE[k] for k in KEYS[:4]]
              and [x[2] for x in st] == [[(n, c[k]) for n, c in (("main", MAIN), ("barn", SIDE)) if c[k]] for k in KEYS[:4]], st)
        check("a board with 0 in a state has no sub-section there (main has none queued for release)", all(n != "main" for n, _c in st[2][2]) and MAIN["release"] == 0, st[2])
        folds_all = re.findall(r'<details class="fold[^"]*"[^>]*><summary>(.*?)</summary>', boards_html(page), re.S)
        check("every fold summary of the page holds a heading like the home page's: an h2 (a state) or an h3.iscope (a board), never bare text", folds_all and all(x.startswith(("<h2>", '<h3 class="iscope">')) and x.endswith(("</h2>", "</h3>")) for x in folds_all), folds_all[:4])
        from stackshot.web.routes import my_boards as _mbx
        _was = _mbx.needs_board
        _mbx.needs_board = lambda request: None      # the board's own home, as `/<name>/` draws it (the bare `/index.html` names no board and goes to `/`: tests/no_board_picked_scenario.py)
        try:
            home = req("/index.html", ADA).text
        finally:
            _mbx.needs_board = _was
        shape = lambda t: re.sub(r'<span class="count">(?:\d+|' + DASH + r')</span>', '<span class="count">N</span>', t)
        head = lambda t, sid: (re.search(rf'<section id="{sid}"><details class="fold" data-fold="{sid}"(?: open)?><summary><h2>.*?</h2></summary>', t, re.S) or [""])[0]
        check("the state headings are the home page's own, byte for byte once the count is taken out (same section id, fold key, open default, h2 and title)", all(head(page, i) and shape(head(page, i)) == shape(head(home, i)) for i in STATE_IDS), [(head(page, i)[:140], head(home, i)[:140]) for i in STATE_IDS[:1]])
        subtag = lambda t: re.sub(r'data-fold="[^"]*"|>[^<>]*? <span class="count">\d+</span>', "", (re.search(r'<details class="fold sfold hscope" data-fold="[^"]*"[^>]*><summary><h3 class="iscope">.*?</h3></summary>', t, re.S) or [""])[0])
        check("a board's sub-heading is the markup of a scope group of the home page (the same details, summary and h3.iscope)", subtag(page) and subtag(page) == subtag(home), (subtag(page), subtag(home)))
        check("a state no board holds anything in draws no empty-state line next to its 0 (the page has no p.empty), and no sign-out control of the page's own (the sala app's account popup holds it), none at the bottom", 'class="empty"' not in boards_html(page) and page.count('action="/ui/logout"') == 0 and 'href="/ui/logout"' not in page, (page.count('action="/ui/logout"'), page.count('href="/ui/logout"')))
        check("the board is a scope-like group, not a section: no board section or sticky board header for a board that answered", not re.search(r'<section id="board-(main|barn)"', page) and not re.search(r'<h2 class="bname">(main|barn)<', page), None)
        check("the chips row centres its items on the line (align-items:center), so the 44 px `?` of a touch screen never stretches the chips, and its margin keeps the row at the chips' height; the header leaves 12 px, not the shell's 32, above the first board", "header.top{margin-bottom:12px}" in _view.CSS and "nav.bchips{display:flex;flex-wrap:wrap;align-items:center" in _view.CSS and "nav.bchips .xp{align-self:center;margin:-8px 0}" in _view.CSS)
        check("the header cards add up every board that answered (main and side) and open their list on this page", cards(page) == SUM and 'href="#your-move"' in page and 'href="#queued-release"' in page, cards(page))
        ALLB = ["main", "barn", "lag", "bad", "nope", "gone", "ghost"]
        tile = tiles(page)[4]
        check("the fifth card is Closed: it counts the closes of every board and shows the new ones", MAIN["closed"] == 2 and cards(page)[4] == SUM[4] == 2 + 2 and 'class="hnew' in page, cards(page))
        check("... and it opens the review page, never an in-page anchor: plain /closed, with no `board=` when the page shows all of the person's boards (one shell, no per-board address)", not tile.startswith("#") and tile == "/closed" and "board=" not in tile and "closed-list" not in page, tiles(page))
        check("the page has no Closed section: no closed rows, no list fold, no 'more on the Closed page' line", 'data-list="closed-list"' not in page and "main shipped" not in page and _i18n.t("boards.closed_more", n=1)[2:] not in page, main_s[:300])
        rv = req(tile, ADA)
        rp = rv.text
        NEWS, DONES = closed_sections(rp)
        SECS = ["your-move", "agents-at-work", "queued-release", "waiting-list"]
        check("the Closed review's four section cards go to `/` at their section (plain `/` for all boards, `/#<section id>`: the home page opens the section a hash names), the Closed card stays on /closed", tiles(rp) == [f"/#{i}" for i in SECS] + ["/closed"], tiles(rp))
        check("the tile's address is the review page: 200 html, never cached, the Closed page's two sections once each, New then the Last 14 days", rv.status_code == 200 and rv.headers["content-type"].startswith("text/html") and rv.headers["cache-control"] == "no-store" and rp.count('<section id="new" class="lnew">') == 1 and rp.count('<section id="completed" class="lcompleted">') == 1 and rp.index('id="new"') < rp.index('id="completed"'), (rv.status_code, re.findall(r'<section id="([^"]*)"', rp)))
        check("... the headings are the board page's own (the h2, its count and its `?`), the counts the sum over the boards that answered: 2 new, 4 in the last 14 days", re.search(r'<h2 class="lsec">New <span class="count">2</span></h2>', rp) is not None and re.search(r'<h2 class="lsec">Last 14 days <span class="count">4</span></h2>', rp) is not None and 'data-xp="closed-new"' in rp and 'data-xp="closed-last14"' in rp, re.findall(r'<h2 class="lsec">.*?</h2>', rp))
        check("... each section holds one sub-section per board that has rows there, in the file's order, the board's name and its count (the markup of a scope group, fold key `closed.new.<board>`, `closed.completed.<board>`)", [(n, c) for n, c, _b in NEWS] == [("main", 1), ("barn", 1)] and [(n, c) for n, c, _b in DONES] == [("main", 2), ("barn", 2)] and re.findall(r'data-fold="(closed\.[^"]*)"', rp) == ["closed.new.main", "closed.new.barn", "closed.completed.main", "closed.completed.barn"], (NEWS[:1], DONES[:1]))
        NB, DB = {n: b for n, _c, b in NEWS}, {n: b for n, _c, b in DONES}
        check("... New holds each board's own close and Completed its closes of the last 14 days, the newest first, never another board's", "main shipped" in NB["main"] and "barn shipped" not in NB["main"] and "barn shipped" in NB["barn"] and "main shipped" not in NB["barn"]
              and "main shipped" in DB["main"] and "main older" in DB["main"] and DB["main"].index("main shipped") < DB["main"].index("main older") and "barn older" in DB["barn"] and "barn older" not in DB["main"] and "main older" not in DB["barn"], (NB["main"][:200], DB["barn"][:200]))
        check("... a New row has the New edge, the close's age, its reason and a Clear form of its own; a Completed row has neither the edge nor a form", all('data-st="new"' in b and b.count('class="lclear"') == 1 and 'class="tip ir-age lago"' in b for b in NB.values()) and all("<form" not in b and 'data-st="new"' not in b for b in DB.values()) and "the thing shipped" in NB["main"] and "an older close" in DB["main"], NB["main"][:300])
        mk = re.findall(r'data-key="([^"]*)"', NB["main"])
        sk = re.findall(r'data-key="([^"]*)"', NB["barn"])
        check("... each Clear form posts to ITS board and carries that close's key: this server's board its own /landed/clear, side's at the edge /barn/landed/clear", len(mk) == 1 == len(sk) and mk == sk and re.findall(r'class="lclear" method="post"[^>]*action="([^"]*)"><input type="hidden" name="keys" value="([^"]*)"', NB["main"]) == [("/landed/clear", mk[0])] and re.findall(r'class="lclear" method="post"[^>]*action="([^"]*)"><input type="hidden" name="keys" value="([^"]*)"', NB["barn"]) == [("/barn/landed/clear", sk[0])], (NB["main"][:300], NB["barn"][:300]))
        check("... Clear all is each board's own, inside its sub-section: it carries that board's keys only and posts to that board", re.findall(r'class="lmark" method="post" action="([^"]*)"><input type="hidden" name="keys" value="([^"]*)">', NB["main"]) == [("/landed/clear", mk[0])] and re.findall(r'class="lmark" method="post" action="([^"]*)"><input type="hidden" name="keys" value="([^"]*)">', NB["barn"]) == [("/barn/landed/clear", sk[0])] and rp.count('class="lmark"') == 2, rp.count('class="lmark"'))
        check("... no answering board is a link-only entry: no `Open this board's Closed page` line and no board section of its own for main or side, and nothing of a board the person is not on", _i18n.t("boards.closed.open") not in NB["main"] + NB["barn"] + DB["main"] + DB["barn"] and not re.search(r'<section id="board-(main|barn)"', rp) and "board-hidden" not in rp and "/hidden/" not in rp, None)
        check("... the page carries the Closed page's script (Clear, Clear all and Undo in place), and a rows script for the rows' own controls", "form.lclear,form.lundo,form.lmark" in rp and "/landed/unclear" in rp, None)
        # a title on the Closed review opens the side panel in place, like a home row's: the click handler reads one row selector (`ROW`), and every list row that draws an item link must match it (the browser check, all_boards_check, clicks them)
        sel = re.search(r"var ROW='([^']+)'", rp)
        want = sel.group(1).split(".")[1:] if sel and sel.group(1).startswith("li.") else None
        rows_of = lambda html_: re.findall(r'<li class="([^"]*)"[^>]*>(?:(?!</li>).)*?<a class="ir-link"', html_, re.S)
        every = [c for b in (*NB.values(), *DB.values()) for c in rows_of(b)]
        # the document-level list click handler's own text (up to the panel's own click handler): its row lookup, not any other use of ROW in the script
        h0 = rp.find("document.addEventListener('click',function(e){if(e.defaultPrevented")
        h1 = rp.find("P.addEventListener('click'", h0)
        handler = rp[h0:h1] if h0 >= 0 and h1 > h0 else ""
        check("... the panel's click handler and its row helpers read one row selector (ROW), and every New and Last 14 days row with an item link, this board's and another's, matches it: its title opens the panel on this page, never a page of its own",
              want is not None and "a.closest(ROW)" in handler and "li.irow.hrow" not in handler and len(every) == 6 and all(set(want) <= set(c.split()) for c in every), (sel and sel.group(1), every))
        check("... a board that did not answer is grey with its reason and still a link to its own Closed page", 'class="bsec off"' in section(rp, "lag") and 'href="/closed?board=lag"' in section(rp, "lag") and 'href="/closed?board=gone"' in section(rp, "gone") and 'href="/closed?board=bad"' in section(rp, "bad") and "board-lag" in rp and "lag" not in NB and "lag" not in DB, section(rp, "lag")[:300])
        # a board of an older release sends no New rows: its New close is a link to its own page, never a Clear that cannot work
        _was = DATA["barn"]
        DATA["barn"] = lambda: {k: v for k, v in _was().items() if k != "lists"} | {"lists": {k: v for k, v in _was()["lists"].items() if k != "landed"}}
        _ab.clear(); _rows.clear()
        old_ns, _old_ds = closed_sections(req(tile, ADA).text)
        check("... a board that sends no New rows (an older release) keeps its count and a link to its own Closed page, and no Clear form is drawn for it", [(n, c) for n, c, _b in old_ns] == [("main", 1), ("barn", 1)] and 'href="/closed?board=barn"' in dict((n, b) for n, _c, b in old_ns)["barn"] and "/barn/landed/clear" not in req(tile, ADA).text, old_ns[1][2][:300])
        DATA["barn"] = _was
        _ab.clear(); _rows.clear()
        # this server's own board: its Clear form works from this page, and Undo puts the close back
        post = lambda path, keys: c.post(path, data={"keys": keys}, headers={"Origin": BOARD, "Accept": "application/json"}, follow_redirects=False)
        _frozen = _was(); DATA["barn"] = lambda: _frozen      # side's stand-in copies main's rows, so freeze its answer: clearing main's close must not change side's
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
        gone = post(re.findall(r'class="lclear" method="post"[^>]*action="([^"]*)"', NB["main"])[0], mk[0])
        _ab.clear(); _rows.clear()
        after = req(tile, ADA).text
        check("... Clear on a row of this server's board clears it: the board answers, and the page then holds no New close of main (side's stays)", gone.status_code == 200 and gone.json() == {"ok": True, "changed": 1} and [(n, c_) for n, c_, _b in closed_sections(after)[0]] == [("barn", 1)] and re.search(r'<h2 class="lsec">New <span class="count">1</span>', after) is not None, (gone.status_code, gone.text[:200]))
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
        back = post("/landed/unclear", mk[0])
        _ab.clear(); _rows.clear()
        check("... and Undo (the same board's own /landed/unclear) puts it back", back.status_code == 200 and back.json() == {"ok": True, "changed": 1} and [(n, c_) for n, c_, _b in closed_sections(req(tile, ADA).text)[0]] == [("main", 1), ("barn", 1)], (back.status_code, back.text[:200]))
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
        plain = c.post("/landed/clear", data={"keys": ""}, headers={"Origin": BOARD}, follow_redirects=False)
        check("... a Clear form post with no script gets a 303 back to the shell's plain /closed, never a /<board>/ address", (plain.status_code, plain.headers.get("location")) == (303, "/closed"), (plain.status_code, plain.headers.get("location")))
        DATA["barn"] = _was
        _ab.clear(); _rows.clear()
        # a board with a long list of closes: the review shows every close of the last 14 days (no "Show N more" fold), and the address answers a page, never a 500
        def long_closed():
            d = _was(); d["lists"]["closed"] = (d["lists"]["closed"] * 7)[:14]; d["counts"]["closed"] = 14
            return d
        DATA["barn"] = long_closed
        _ab.clear(); _rows.clear()
        for addr in ("/closed?board=main,barn", "/closed?board=barn,main"):
            lp = req(addr, ADA)
            _lns, lds = closed_sections(lp.text)
            check(f"the review of two boards ({addr}) answers 200 with the closes of both: main's two and all 14 of side's, in no fold", lp.status_code == 200 and dict((n, c_) for n, c_, _b in lds) == {"main": 2, "barn": 14} and "main shipped" in lp.text and lp.text.count("barn shipped") + lp.text.count("barn older") >= 14 and 'details class="more"' not in lp.text, (addr, lp.status_code, [(n, c_) for n, c_, _b in lds]))
        one_main, one_side = req("/closed?board=main", ADA), req("/closed?board=barn", ADA)
        check("... a subset keeps its boards in the query the way `/` does: `/?board=<names>#<section id>` for four cards, the Closed card stays on the review of the same boards",
              tiles(req("/closed?board=main,barn", ADA).text) == [f"/?board=main,barn#{i}" for i in SECS] + ["/closed?board=main,barn"] and tiles(one_main.text) == [f"/?board=main#{i}" for i in SECS] + ["/closed?board=main"], (tiles(req("/closed?board=main,barn", ADA).text), tiles(one_main.text)))
        check("one board and an unknown board answer a page too: the shell's own Closed page of that board with no redirect, the one 404", one_main.status_code == 200 and one_side.status_code == 200 and "location" not in one_main.headers and "location" not in one_side.headers
              and [n for n, _c, _b in closed_sections(one_main.text)[0]] == ["main"] and [n for n, _c, _b in closed_sections(one_side.text)[0]] == ["barn"] and req("/closed?board=nonesuch", ADA).status_code == 404, (one_main.status_code, one_side.status_code))
        # a board with more closes than one page holds (`_rows.CLOSED_ROWS` = 50): the shell's page of that board pages its Last 14 days rows, and each link leads to the rows it names
        bulk = [T / f"store/a/{40 + i}.json" for i in range(52)]
        try:
            for i, f in enumerate(bulk):
                f.write_text(json.dumps({"id": str(40 + i), "subject": f"[work] main bulk {i:02d}", "description": "- A fixture item.", "status": "completed", "updated": now - 3 * D - i * 60, "state_updated": now - 3 * D - i * 60,
                                         "confirmed": now - 3 * D - i * 60, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "a bulk close", "needs": []}}))
            _ab.clear(); _rows.clear()
            p1, p2 = req("/closed?board=main", ADA), req("/closed?board=main&page=2", ADA)
            _n1, d1 = closed_sections(p1.text)
            _n2, d2 = closed_sections(p2.text)
            nav1, nav2 = re.findall(r'<nav class="lpager".*?</nav>', p1.text, re.S), re.findall(r'<nav class="lpager".*?</nav>', p2.text, re.S)
            check("a board with 54 closes: page 1 of its shell page holds the newest 50 (the shipped one, bulk 00 to 48), not the older ones, with the count of all 54", p1.status_code == 200 and d1 and d1[0][:2] == ("main", 54) and "main shipped" in p1.text and "main bulk 48" in p1.text and "main bulk 49" not in p1.text and "main older" not in p1.text, (p1.status_code, [d[:2] for d in d1]))
            check("... its Older link goes to /closed?board=main&page=2 and Newer is plain text; following it, page 2 holds the four older closes (bulk 49 to 51 and the one from six days ago) and none of page 1's", len(nav1) == 1 and 'rel="next" href="/closed?board=main&amp;page=2#completed"' in nav1[0] and 'rel="prev"' not in nav1[0] and p2.status_code == 200
                  and d2 and all(f"main bulk {i}" in d2[0][2] for i in (49, 50, 51)) and "main older" in d2[0][2] and "main shipped" not in d2[0][2] and "main bulk 48" not in d2[0][2], (p2.status_code, re.findall(r"main (?:bulk \d+|older|shipped)", d2[0][2] if d2 else "")))      # the New section above is not paged: it holds the shipped close on every page
            check("... page 2's Newer goes back to /closed?board=main (page 1), Older is plain text, and the page says which page it is", len(nav2) == 1 and 'rel="prev" href="/closed?board=main#completed"' in nav2[0] and 'rel="next"' not in nav2[0] and _i18n.t("closed.page_of", page=2, pages=2) in nav2[0], nav2)
            check("... a page past the last is the last, and a page that is no number is the first, never an error", "main older" in closed_sections(req("/closed?board=main&page=9", ADA).text)[1][0][2] and "main bulk 00" in closed_sections(req("/closed?board=main&page=x", ADA).text)[1][0][2] and req("/closed?board=main&page=0", ADA).status_code == 200)
            pm = req("/closed?board=main,barn", ADA)
            check("... a combination does not page: main's section keeps its first 50 closes and its link to the board's own page, /closed?board=main, which is the paged page", 'href="/closed?board=main"' in pm.text and "main bulk 48" in pm.text and "main bulk 49" not in pm.text and 'class="lpager"' not in pm.text, pm.status_code)
            dp1, dp2 = req("/closed", DEE), req("/closed?page=2", DEE)      # a person on one board: that board is all of theirs, so its pager stays on plain /closed
            dn1, dn2 = re.findall(r'<nav class="lpager".*?</nav>', dp1.text, re.S), re.findall(r'<nav class="lpager".*?</nav>', dp2.text, re.S)
            check("... for a person whose one board is all of theirs the pager stays plain: Older is /closed?page=2, Newer on page 2 is /closed, and no link or Clear target of the page carries `board=`", dp1.status_code == dp2.status_code == 200 and len(dn1) == len(dn2) == 1
                  and 'rel="next" href="/closed?page=2#completed"' in dn1[0] and 'rel="prev" href="/closed#completed"' in dn2[0] and "board=" not in dn1[0] + dn2[0] and "main older" in dp2.text and tiles(dp1.text)[4] == "/closed", (dn1, dn2))
            P, sign = "/frontdoor/home-rows", lambda who: {_ident.HEADER: _ident.sign(SECRET.encode(), who)}
            two = c.get(P + "?page=2", headers=sign("ada")).json()
            check("... the board's own route takes the page too: `/frontdoor/home-rows?page=2` answers rows 51 to 54 of the closed list and says it is page 2", two["closed_page"] == 2 and len(two["lists"]["closed"]) == 4 and two["counts"]["closed"] == 54 and _rows.valid(two) and len(c.get(P, headers=sign("ada")).json()["lists"]["closed"]) == 50 and c.get(P + "?page=zz", headers=sign("ada")).json()["closed_page"] == 1, two.get("closed_page"))
            old = req("/closed?board=barn&page=2", ADA)
            check("... another board of an older release (its answer has no `closed_page`, whatever page was asked) draws its first rows and no pager, never a link to a page it would not draw", old.status_code == 200 and 'class="lpager"' not in old.text and "barn shipped" in old.text, old.status_code)
            check("... the Closed page asks another board for its Closed page rows", CLOSEDQ["barn"][-1] is None, CLOSEDQ["barn"][-3:])
            check("... and for no card of its four home lists", CARDSQ["barn"][-1] == "0", CARDSQ["barn"][-3:])
            bare = c.get(P + "?closed=0", headers=sign("ada")).json()
            check("... `/frontdoor/home-rows?closed=0` draws no row of the Closed page and keeps every count and the four home lists",
                  bare["lists"]["closed"] == [] and bare["lists"]["landed"] == [] and _rows.valid(bare) and bare["counts"] == two["counts"] and len(c.get(P, headers=sign("ada")).json()["lists"]["closed"]) == 50, bare["counts"])
            flat, full = c.get(P + "?cards=0", headers=sign("ada")).json(), c.get(P, headers=sign("ada")).json()
            check("... `?cards=0` draws no card of the four home lists and keeps every count and the Closed page rows",
                  all(flat["lists"][n] == [] for n in _rows.LISTS) and _rows.valid(flat) and flat["counts"] == full["counts"] and flat["lists"]["closed"] == full["lists"]["closed"] and any(full["lists"][n] for n in _rows.LISTS), flat["counts"])
            import contextlib, gc, io
            from stackshot.core import config as _cfg
            from stackshot.core import timing as _timing
            from stackshot.web.ui import render as R
            # a slow answer of the board's own route says where its time went, the collection in it included
            limit, _timing.SLOW_MS, drawn_lists, said = _timing.SLOW_MS, 0.0, R.Board.home_lists, io.StringIO()
            from stackshot.web.ui import releasing as _rel
            run = _rel._run      # one release runs, so the lists ask systemctl and read its stage
            def collecting(self, *a, **k):
                gc.collect()
                return drawn_lists(self, *a, **k)
            try:
                R.Board.home_lists = collecting
                _rel._run = lambda argv: "stackshot-release-7.service loaded active running\n" if "list-units" in argv else ""
                _rows.clear()
                with contextlib.redirect_stderr(said):
                    got = c.get(P + "?closed=0", headers=sign("ada"))
            finally:
                _timing.SLOW_MS, R.Board.home_lists, _rel._run = limit, drawn_lists, run
            line = [x for x in said.getvalue().splitlines() if x.startswith("slow page: ")]
            check("... a slow answer of `/frontdoor/home-rows` leaves one line of names and times (load, lists, cards, gc), and no header", got.status_code == 200 and "server-timing" not in got.headers and len(line) == 1
                  and re.fullmatch(r"slow page: page=home_rows status=200(( openrows=\d+)|( [a-z]+=\d+ms))+", line[0]) is not None and all(f" {k}=" in line[0] for k in ("load", "lists", "cards", "gc", "cpu", "total")), said.getvalue())
            check("... and the parts of `lists`: the sorting into lists, the final sort, the release stages with their systemctl call, and the number of open rows", len(line) == 1
                  and all(f" {k}=" in line[0] for k in ("classify", "sort", "scoped", "stages", "prlinks", "releaselog", "releases", "systemctl")) and re.search(r" openrows=[1-9]\d* ", line[0]) is not None, said.getvalue())
            queued_was = _cfg.model_queued_behind
            said = io.StringIO()
            try:
                _timing.SLOW_MS, _cfg.model_queued_behind = 0.0, lambda: True
                _rows.clear()
                with contextlib.redirect_stderr(said):
                    c.get(P + "?closed=0", headers=sign("ada"))
            finally:
                _timing.SLOW_MS, _cfg.model_queued_behind = limit, queued_was
            line = [x for x in said.getvalue().splitlines() if x.startswith("slow page: ")]
            check("... with the queued-behind rule on, the line times the queue map and, inside it, the front-agent check and the session names", len(line) == 1 and all(f" {k}=" in line[0] for k in ("behind", "front", "names")), said.getvalue())
            _ab.clear()
            req("/", ADA)
            check("... the home page, which shows no Closed page row, asks another board for none", CLOSEDQ["barn"][-1] == "0" and CARDSQ["barn"][-1] is None, (CLOSEDQ["barn"][-3:], CARDSQ["barn"][-3:]))
            # what the Clear form's 303 keeps of the page it came from
            from_ = lambda ref: c.post("/landed/clear", data={"keys": ""}, headers={"Origin": BOARD, **({"Referer": ref} if ref else {})}, follow_redirects=False).headers.get("location")
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
            got303 = [from_(r) for r in (BOARD + "/closed?board=main,barn", BOARD + "/closed?board=main&page=2", BOARD + "/closed?board=main&page=1", BOARD + "/closed?board=main&board=barn", None, BOARD + "/?board=main,barn", "https://evil.example/x?board=a,b", "https://evil.example/closed?board=a,b", BOARD + "/closed?board=", BOARD + "/closed?board=a%0d%0aX:1", BOARD + "/closed?board=" + ",".join(ALLB), BOARD + "/closed?page=2", BOARD + "/closed?board=" + ",".join(ALLB) + "&page=3")]
            check("... a Clear form's 303 returns to the page it came from with its query kept: /closed?board=main,barn for a combination, page 2 of one board, and plain /closed when nothing says (`main,barn` is a subset of this person's boards here, so it keeps its chips)", got303[:5] == ["/closed?board=main,barn", "/closed?board=main&page=2", "/closed?board=main", "/closed?board=main,barn", "/closed"], got303)
            check("... and the target is always /closed with names only: another page, a blank board list, a foreign address or a name with a line break never makes it anything else", got303[5:8] == ["/closed", "/closed", "/closed?board=a,b"] and got303[8] == "/closed" and all(g_.startswith("/closed") and "\r" not in g_ and "\n" not in g_ for g_ in got303), got303)
            check("... a Clear form's 303 from all of the person's boards drops the query, as the Closed card does: /closed (the boards named in full, or none) and /closed?page=N for a page", got303[10:] == ["/closed", "/closed?page=2", "/closed?page=3"], got303[10:])
            check("... the Closed page does not leak its address to another site: same-origin Referrer-Policy, where the other pages keep no-referrer", p1.headers.get("referrer-policy") == "same-origin" and req("/", ADA).headers.get("referrer-policy") == "no-referrer", p1.headers.get("referrer-policy"))
        finally:
            for f in bulk:
                f.unlink(missing_ok=True)
            _ab.clear(); _rows.clear()
        blank = req("/closed?board=", ADA)
        k404 = lambda x: (x.status_code, x.text)
        check("a blank `board=` names no board: the shell and the redirect rule agree (plain /closed, every board, no Location), `board=,` names one that is none (the one 404)", blank.status_code == 200 and "location" not in blank.headers and req("/closed?board=&board=", ADA).status_code == 200 and k404(req("/closed?board=,", ADA)) == (404, "not found"), blank.status_code)
        from stackshot.web import legacy_redirect as _lr
        check("... one rule for both: `names_boards` is false for no query, `board=` and `board=&board=`, true for `board=a`, `board=a,b` and `board=&board=a`", [_lr.names_boards(q) for q in ("", "board=", "board=&board=", "x=1", "board=a", "board=a,b", "board=&board=a")] == [False, False, False, False, True, True, True])
        DATA["barn"] = _was
        _ab.clear(); _rows.clear()
        req("/", ADA)      # the boards' answers are kept again, as the checks below find them
        own = req("/closed", ADA)
        check("this board's own review page stays: New with a Clear form per close and Clear all, and the Last 14 days", own.status_code == 200 and 'class="lclear"' in own.text and 'action="/landed/clear"' in own.text and 'class="lmark"' in own.text and "main shipped" in own.text and 'id="completed"' in own.text, own.status_code)
        mv = req("/closed?board=barn,main", ADA)
        check("the old addresses keep working: /closed, /landed (a redirect that keeps its query), and a combination in any order", req("/landed", ADA).status_code == 301 and req("/landed", ADA).headers["location"] == "/closed" and req("/landed?board=barn,main", ADA).headers["location"] == "/closed?board=barn,main" and mv.status_code == 200 and [n for n, _c, _b in closed_sections(mv.text)[0]] == ["main", "barn"], (mv.status_code,))
        check("one board in ?board= stays in the shell: no Location for this server's board or another's, never an address under /<name>/", all("location" not in req(f"/closed?board={b}", ADA).headers for b in ("main", "barn")), None)
        k404 = lambda x: (x.status_code, x.text)
        check("a board of someone else's, or none, is the one 404 here too; signed out the page is behind the sign-in", k404(req("/closed?board=main,hidden", ADA)) == (404, "not found") and k404(req("/closed?board=nonesuch,main", ADA)) == (404, "not found")
              and req("/closed?board=main,barn").status_code in (302, 401, 403) and "barn" not in req("/closed?board=main,barn").text and req("/closed", None).status_code in (302, 401, 403), (req("/closed?board=main,barn").status_code,))
        # ---- one shell, no per-board address: plain /closed is every board of the person's; a chip or card moves the selection and never the view
        from html import unescape as _unesc
        from urllib.parse import parse_qs as _pq, urlsplit as _us
        allc = req("/closed", ADA)
        _ns_all, ds_all = closed_sections(allc.text)
        check("plain /closed is every board of the person's: 200 with no Location, the closes of main and side, the boards that did not answer as grey sections, no `board=` in its Closed card", allc.status_code == 200 and "location" not in allc.headers
              and {"main", "barn"} <= {n for n, _c, _b in ds_all} and 'class="bsec off"' in allc.text and tiles(allc.text)[4] == "/closed", (allc.status_code, [n for n, _c, _b in ds_all], tiles(allc.text)))
        sub = req("/closed?board=main,barn", ADA)
        check("a subset keeps its chips as `/` does (in the query): /closed?board=main,barn shows those two boards only and its Closed card keeps them, /closed?board=main one", [n for n, _c, _b in closed_sections(sub.text)[1]] == ["main", "barn"] and tiles(sub.text)[4] == "/closed?board=main,barn" and tiles(req("/closed?board=main", ADA).text)[4] == "/closed?board=main"
              and tiles(req("/?board=main,barn", ADA).text)[4] == "/closed?board=main,barn", (tiles(sub.text), [n for n, _c, _b in closed_sections(sub.text)[1]]))

        def settle(addr, who):
            """Follow an address through its redirects (at most four hops): (the final address, its response, the hops)."""
            seen = []
            for _ in range(4):
                r = req(addr, who)
                seen.append((addr, r.status_code))
                if r.status_code not in (301, 302, 303, 307): return addr, r, seen
                addr = r.headers["location"]
            return addr, r, seen + ["loop"]

        def walk_view(addr, who):
            """Every link of the shell's view `addr` that moves within the shell (the chips, the Closed card): where it ends. A chip of a view must end on that view's own path with its selection (all: no query; a board: `?board=<name>`) and the Closed card on /closed;
            nothing may end on another path, `/` least of all when the view is /closed. Returns the list of what is wrong."""
            view = _us(addr).path
            pg_ = req(addr, who)
            bad = [] if pg_.status_code == 200 else [(addr, "status", pg_.status_code)]
            for href, label in re.findall(r'<a class="bchip" href="([^"]*)"[^>]*>([^<]*)</a>', pg_.text):
                end, r, hops = settle(_unesc(href), who)
                q = _pq(_us(end).query).get("board", [])
                want = [] if label == _i18n.t("boards.all") else [label]
                if r.status_code != 200 or _us(end).path != view or ",".join(q).split(",") != (want or [""]): bad.append((addr, "chip", label, href, hops))
            card = tiles(pg_.text)[4:5]
            for href in card:
                end, r, hops = settle(_unesc(href), who)
                if r.status_code != 200 or _us(end).path != "/closed": bad.append((addr, "closed card", href, hops))
            return bad
        wv = {a: walk_view(a, ADA) for a in ("/", "/?board=main", "/?board=main,barn", "/closed", "/closed?board=main", "/closed?board=main,barn", "/closed?board=barn&page=2")}
        check("every chip and the Closed card of every shell view ends on that view's own path with the selection it names (the all chip of /closed is plain /closed, never `/`), from / and from /closed, all boards and a subset", all(not b for b in wv.values()), {a: b[:3] for a, b in wv.items() if b})
        check("... the same for a person on one board (a chip and the card stay on their view)", not walk_view("/closed", DEE) and not walk_view("/", DEE) and not walk_view("/closed?board=main", DEE), (walk_view("/closed", DEE)[:2], walk_view("/", DEE)[:2]))
        # the links inside the Closed page itself that move within it (a board's own page, Newer, Older, the grey sections' link) stay on /closed too
        inside = [_unesc(h) for h in re.findall(r'<a [^>]*href="(/closed[^"#]*)', req("/closed?board=main,barn", ADA).text + allc.text)]
        check("... and every link of the Closed pages that names /closed answers a Closed page (no hop to `/`)", inside and all(settle(h, ADA)[1].status_code == 200 and _us(settle(h, ADA)[0]).path == "/closed" for h in inside), inside[:6])
        keys = re.findall(SUB, boards_html(page))
        check("the state sections carry the home page's own ids, which the cards open, and a sub-section's fold key is `home.<state id>.<board>`", [x[0] for x in st] == STATE_IDS and keys and all(a in STATE_IDS and b in ("main", "barn") for a, b in keys), keys)
        # each row kind, drawn by the board
        check("a decision row is drawn by the board's own renderer: decision cards, a note box with Send, the question",
              'class="hanswer" data-cards' in main_s and 'class="abox"' in main_s and 'name="act" value="answer"' in main_s and "decide the main thing" in main_s, main_s[:300])
        # every item title link on the home names its board, whose row it is: `/<board>/items/<id>`, the item's one address (two boards each have a `7`). One pass over every row kind (Your move, On agent, Waiting, a decision, a step),
        # this server's own board's and a placed board's, the all-boards page and its one-board view, and the Closed review's New and Last 14 days
        item_urls = lambda html: re.findall(r'href="/([a-z][a-z0-9-]{1,31})/items/(?:[a-z][0-9]+|[1-9][0-9]*|board-tmp-[a-z0-9-]*[a-z0-9]-[1-9][0-9]*)"', html)
        other_form = lambda html: re.findall(r'href="(?:/items/[^"/]*|/\?(?:[^"]*&amp;|[^"]*&)?item=[^"]*)"', html)
        every_page = {"/": page, "/?board=main": req("/?board=main", ADA).text, "/?board=barn": req("/?board=barn", ADA).text, "/closed": req("/closed", ADA).text, "/closed?board=main": req("/closed?board=main", ADA).text}
        check("every item title link on every list is the item's one address, `/<board>/items/<id>`, on every row kind and tab, own board or placed", all(item_urls(h) and not other_form(h) for h in every_page.values()) and {"main", "barn"} <= {m for h in every_page.values() for m in item_urls(h)},
              {k: other_form(h)[:3] for k, h in every_page.items() if other_form(h)} or {k: len(item_urls(h)) for k, h in every_page.items()})
        page_shell = '<aside id="brief" role="dialog" tabindex="-1" hidden></aside><a href="/items/a2">x</a>'
        named = _view.item_links(page_shell, "main", "")
        check("a whole page run through item_links tells its side panel the board its links name (a search page's panel reads `main/a2` as its own item)", 'id="brief" role="dialog" tabindex="-1" data-own="main" hidden>' in named and 'href="/main/items/a2"' in named and named.count("data-own=") == 1, named)
        check("... and a panel that already names its board keeps it, and a fragment without a panel is untouched", _view.item_links(named, "main", "").count("data-own=") == 1 and "data-own" not in _view.item_links('<a href="/items/a2">x</a>', "main", ""))
        check("a step row carries the note box with its Send and the Done chip", 'class="hanswer hstep"' in main_s and 'name="act" value="done"' in main_s and 'name="act" value="note"' in main_s, "hstep" in main_s)
        check("an On agent row and a Waiting row are drawn (their words are the board's)", "main agent job" in main_s and "main blocked" in main_s and 'data-st="agent"' in main_s and 'data-st="wait"' in main_s, None)
        # the row keeps its board's own addresses on this server
        check("this server's own board: its forms keep their addresses (/items/<id>/answer), its item link is the item's one address (/main/items/<id>), no data-base, and the id reads main#<n>",
              'action="/items/a2/answer"' in main_s and 'href="/main/items/a2"' in main_s and 'item=' not in main_s and 'href="/items/a2"' not in main_s and "data-base" not in main_s and 'class="ir-id">main#a2<' in main_s, re.findall(r'action="[^"]*"', main_s))
        # a row of another board: addresses at /barn/...
        check("another board's rows: the item link is /barn/items/<id>, the id reads barn#<n>", 'href="/barn/items/a2"' in side_s and 'item=' not in side_s and 'class="ir-id">barn#a2<' in side_s and 'href="/items/' not in side_s, re.findall(r'href="[^"]*"', side_s)[:6])
        sa = actions(side_s)
        check("an action on a row of another board posts to its own board: every form's address is /barn/items/<id>/answer and names its board, none is this server's",
              sa and all(re.fullmatch(r"/barn/items/a\d+/answer", x) for x in sa) and forms(side_s) and all('data-base="/barn"' in f and 'data-board="barn"' in f for f in forms(side_s)) and all("data-base" not in f for f in forms(main_s)), (sa, forms(side_s)[:1]))
        check("... and no form of the other boards' sections, and none of the page, posts anywhere but its own board",
              all(a.startswith("/barn/") for a in sa) and not any(a.startswith("/barn/") for a in actions(main_s)) and all(a.startswith("/items/") for a in actions(main_s)), (actions(main_s), sa))
        check("... the ids of another board's row are its own (barn--...): a row of main and a row of side with the same number never share an id", 'id="barn--' in side_s and 'id="atext-' not in side_s and 'id="atext-' in main_s, None)
        ids = re.findall(r'(?<![\w-])id="([^"]*)"', page)
        dup = {i for i in ids if ids.count(i) > 1 and not i.startswith("barn--")}
        check("... no id is on the page twice except a board's own copies (side's long list repeats one row)", not dup, sorted(dup)[:6])
        agents_side = re.search(r'<details class="fold sfold hscope" data-fold="home\.agents-at-work\.barn".*?(?=<details class="fold sfold hscope"|</section>)', page, re.S)
        agents_side = agents_side.group(0) if agents_side else ""
        check("a board with 14 On agent items shows all 14 rows and no 'Show N more' fold",
              agents_side.count('<li class="irow') == 14 and '<details class="more">' not in page and "Show 2 more" not in page and re.search(r'<h3 class="iscope">barn <span class="count">14</span></h3></summary>', side_s) is not None, agents_side.count('<li class="irow'))
        check("an explanation is a click-to-open '?', never inline", 'class="xp-b"' in page and "<summary>" in page)
        # the boards that did not answer
        for name, why in (("lag", "did not answer in time"), ("bad", "could not be read"), ("nope", "did not accept this read"), ("gone", "is not reachable"), ("ghost", "cannot be asked from here")):
            s = section(page, name)
            check(f"{name}: a grey section with its reason ({why}), no count, no row, no fold", 'class="bsec off"' in s and why in s and 'class="count"' not in s and "<li" not in s and "<details" not in s and "<form" not in s, s[:400])
        check("the page still renders the boards that answered while others failed", main_s and side_s and 'bsec off' in page)
        # the scripts a row needs on this page
        check("the row scripts are on the page: the answer, the cards, the note box, the Done, the token fetch by board", all(x in page for x in ("answer-tokens", "ssCards", "form.hanswer", "data-base", "stackshot:swapped")), None)
        check("the answer's return keeps the person on this page: a board's form is sent back to /", "bb&&m2?location.pathname" in page, None)
        # the secrets and the other boards' answers
        for n, v in TOKENS.items():
            check(f"the token of {n} is nowhere in the page", v not in page)
        check("the signing secret is nowhere in the page", SECRET not in page and "127.0.0.1" not in page)
        check("a board the person is not on is not named and was never asked", "/hidden/" not in page and "board-hidden" not in page and "secret item" not in page and hits("hidden", "quiet") == 0, (HITS["hidden"], HITS["quiet"]))
        check("each asked board got the member's own key and its own bearer, and no other",
              all(h == ("ada", True) for n in ("barn", "lag", "bad", "nope") for h in HITS[n]) and all(HITS[n] for n in ("barn", "lag", "bad", "nope")), {n: HITS[n] for n in STAND})

        # ============================================================ the cache: a second load asks nobody
        before = hits(*STAND)
        t1 = time.monotonic(); r2 = req("/", ADA); t2 = time.monotonic() - t1
        check("a second load inside the cache time asks no board again and shows the same cards", hits(*STAND) == before and cards(r2.text) == SUM, (hits(*STAND), before))
        check("... and is quick, the slow board's grey state kept with it", "did not answer in time" in r2.text, t2)
        asked_before = len(HITS["barn"])
        _ab.clear()
        req("/", ADA)
        check("with the cache gone every board is asked again", len(HITS["barn"]) == asked_before + 1, (asked_before, len(HITS["barn"])))

        # ============================================================ one board, the person's own boards only
        for n in STAND: HITS[n].clear()
        _ab.clear()
        r = req("/", BEA)
        page = r.text
        check("a person on one board (not this server's): the states with the rows flat under each heading (no board sub-section), no request to any board they are not on", r.status_code == 200 and [x[0] for x in states_of(page)] == STATE_IDS and not re.search(SUB, page) and "barn#" in boards_html(page) and hits("lag", "bad", "nope", "quiet", "hidden") == 0, re.findall(r'<section id="([^"]*)"', page))
        check("... its rows post to /barn, and the cards count that board alone", all(a.startswith("/barn/") for a in actions(page)) and actions(page) and cards(page) == [SIDE[k] for k in KEYS], (actions(page)[:2], cards(page)))
        for n in ("main", "lag", "ghost", "nope", "gone", "bad"):
            check(f"... and {n} is not named on their page", f"/{n}/" not in page and f'board-{n}' not in page and "/index.html" not in page and f">{n}<" not in page, n)
        check("... the Closed card of a person on one board (all of theirs) is plain /closed", tiles(page)[4] == "/closed", tiles(page))
        check("... the chips row has all and their one board", re.findall(r'<a class="bchip" href="([^"]*)"', page) == ["/", "/?board=barn"])
        _ab.clear()
        for n in STAND: HITS[n].clear()
        r = req("/", DEE)
        page = r.text
        check("a person on this server's own board only: the states, rows flat, read in place, no outgoing request", [x[0] for x in states_of(page)] == STATE_IDS and not re.search(SUB, page) and "main#" in boards_html(page) and hits(*STAND) == 0, {n: HITS[n] for n in STAND})
        check("... one board, nothing to add up: no repeated count line under the cards, no `?` for totals, no empty row, and the header's title is the instance's", 'class="bhead"' not in page and 'data-xp="totals"' not in page and '<div class="bnote">' not in page and 'class="btag"' not in page and TITLE_RE.search(page) is not None, None)
        check("... the Closed card of a person on one board is plain /closed, the shell's one address", tiles(page)[4] == "/closed", tiles(page))
        check("... the cards are that board's, and the board's own header is kept as every page of the board has it", cards(page) == [DEE_C[k] for k in KEYS] and 'class="hcards"' in page and '<header class="top">' in page, cards(page))
        check("... its Your move row is dee's decision, drawn with its form", "decide the fifth thing" in page and 'action="/items/a5/answer"' in page, None)

        # ============================================================ the empty case
        _ab.clear()
        r = req("/", FOX)
        page = r.text
        q = boards_html(page)
        check("a person whose board has nothing open: the cards are zero and the page draws the four state headings with the count 0, no board sub-section, no empty-state line and no row", cards(page) == [0, 0, 0, 0, 0] and states_of(page) == [(i, 0, []) for i in STATE_IDS] and 'class="empty"' not in q and "<li" not in q and "bhead" not in q, q[:400])
        r = req("/", ZED)
        check("a person on another board never sees a name or row of the boards of others", not re.search(r"/(barn|lag|bad|nope|main|gone)/|board-(barn|lag|main)", r.text) and "barn decision" not in r.text and "main decision" not in r.text and "secret item" in r.text, re.findall(r'<section id="([^"]*)"', r.text))

        # ============================================================ the route a board answers with
        P = "/frontdoor/home-rows"
        sign = lambda who, secret=SECRET: {_ident.HEADER: _ident.sign(secret.encode(), who)}
        r = c.get(P)
        check("the board's route: no identity is 403", r.status_code == 403 and r.headers["cache-control"] == "no-store", r.status_code)
        r = c.get(P, headers=sign("ada", "wrong-secret-" + "w" * 40))
        check("... an identity signed with another secret is 403", r.status_code == 403, r.status_code)
        r = c.get(P, headers=sign("zed"))
        check("... an identity the board's members file does not list is 403 not_member, and holds nothing of the board", r.status_code == 403 and r.json() == {"error": "not_member"} and "decision" not in r.text, r.text[:200])
        r = c.get(P, headers=sign("ada"))
        got = r.json() if r.status_code == 200 else {}
        check("... a member gets the rows in the shape the reader checks, the counts the board's own", r.status_code == 200 and _rows.valid(got) and got["counts"] == MAIN, r.text[:300])
        check("... Your move holds the member's two decisions and a step, oldest first, drawn with their forms, with the board's prefix told", "decide the main thing" in got["lists"]["your-move"][0] and "decide the second thing" in got["lists"]["your-move"][2] and 'hstep' in got["lists"]["your-move"][1] and len(got["lists"]["your-move"]) == 3 and all('class="hanswer' in y for y in got["lists"]["your-move"]) and got["prefix"] == "", got["lists"]["your-move"][:1])
        check("... the Closed list is the board's closed rows, the count the whole list's, and the number of new closes is told", got["counts"]["closed"] == 2 and len(got["lists"]["closed"]) == 2 and "main shipped" in got["lists"]["closed"][0] and "main older" in got["lists"]["closed"][1] and type(got["new"]) is int, got.get("counts"))
        check("... the route is read only: POST is not allowed", c.post(P, headers=sign("ada")).status_code in (404, 405))
        # the board's answer to the front door's question of which board an id or a recipient belongs to (routes/door_owns.py; the door's side is tests/door_names_scenario.py)
        from stackshot.web.routes import door_owns as _owns
        from stackshot.github import ghsync as _ghs
        Q = "/frontdoor/owns"
        letter = _ghs.letter(); other = "s" if letter != "s" else "t"
        r = c.get(Q + f"?item={letter}7&to=nobody-here", headers=sign("ada"))
        check("owns: a member is told an id in this board's letter form is its own, and a recipient it has not is not", r.status_code == 200 and r.json() == {"item": True, "to": False} and r.headers["cache-control"] == "no-store", r.text[:200])
        r = c.get(Q + f"?item={other}12", headers=sign("ada"))
        check("... an id in another letter form is not claimed, and the asked-for parameter alone is answered (the other is null)", r.json() == {"item": False, "to": None}, r.text[:200])
        r = c.get(Q + "?item=7", headers=sign("ada"))
        check("... a bare number fits every board and is claimed by none", r.json() == {"item": False, "to": None}, r.text[:200])
        r = c.get(Q, headers=sign("ada"))
        check("... no question is no answer (both null)", r.json() == {"item": None, "to": None}, r.text[:200])
        check("... no identity is 403, a person the board does not list is 403, a longer value than a name is 400, POST is not allowed",
              c.get(Q).status_code == 403 and c.get(Q, headers=sign("zed")).status_code == 403 and c.get(Q + "?to=" + "x" * 300, headers=sign("ada")).status_code == 400 and c.post(Q, headers=sign("ada")).status_code in (404, 405))
        _reg, _res = _owns._anc.registry, _owns._sr.resolve
        try:
            _owns._anc.registry = lambda: {"projects/alpha": {}}; _owns._sr.resolve = lambda x: "perm-1" if x == "sparrow" else None
            check("owns: a recipient is a project page of the registry (by its key, with or without .md) or a session of the sessions registry, nothing else",
                  _owns.owns_recipient("projects/alpha") and _owns.owns_recipient("projects/alpha.md") and _owns.owns_recipient("sparrow") and not _owns.owns_recipient("projects/beta") and not _owns.owns_recipient("robin") and not _owns.owns_recipient(""))
        finally:
            _owns._anc.registry, _owns._sr.resolve = _reg, _res
        ALL5 = _rows.LISTS + (_rows.CLOSED,)
        good = {"v": 2, "prefix": "", "new": 0, "counts": {k: 0 for k in ALL5}, "lists": {k: [] for k in ALL5}}
        one = {**good, "counts": {**good["counts"], "waiting": 1}}
        check("the shape check takes a plain row and refuses a wrong version, a count smaller than its rows, a script, an event attribute, a javascript address and junk",
              _rows.valid({**one, "lists": {**one["lists"], "waiting": ["<li>ok</li>"]}}) and not _rows.valid({**got, "v": 1}) and not _rows.valid({**good, "lists": {**good["lists"], "waiting": ["<li>x</li>"]}})
              and not _rows.valid({**one, "lists": {**one["lists"], "waiting": ["<li><script>1</script></li>"]}}) and not _rows.valid({**one, "lists": {**one["lists"], "waiting": ['<li onclick="x()">x</li>']}})
              and not _rows.valid({**one, "lists": {**one["lists"], "waiting": ['<li><a href=" JavaScript:x()">x</a></li>']}}) and not _rows.valid({**one, "prefix": "http://x"}) and not _rows.valid("x") and not _rows.valid(None))
        # one row that fails its check is never hidden: it stays in its list as plain text, the counts stay the board's own, and the refusal is logged with its item
        class _Cap(logging.Handler):
            def __init__(self): super().__init__(); self.lines = []
            def emit(self, rec): self.lines.append(rec.getMessage())
        _cap = _Cap(); _hl = logging.getLogger("stackshot.home_rows"); _hl.addHandler(_cap)
        try:
            ok_a = '<li class="irow hrow"><a class="ir-link" href="/items/3"><span class="ir-id">#3</span> <span class="hgoal">first</span></a></li>'
            ok_b = '<li class="irow hrow"><a class="ir-link" href="/items/9"><span class="ir-id">#9</span> <span class="hgoal">last</span></a></li>'
            off = '<li class="irow hrow"><a class="ir-link" href="/items/7"><span class="ir-id">#7</span> <span class="hgoal">decide <a href="https://other.example/x" target="_self">this</a> now</span></a></li>'
            mix = {**good, "counts": {**good["counts"], "your-move": 3}, "lists": {**good["lists"], "your-move": [ok_a, off, ok_b]}}
            got_c = _rows.checked(mix, "barn")
            ym = got_c["lists"]["your-move"] if got_c else []
            check("a row with an other-host link fails the strict check, but the answer is taken: the row stays in its place, the good rows are unchanged, the counts are the board's own",
                  not _rows.valid(mix) and got_c is not None and len(ym) == 3 and ym[0] == ok_a and ym[2] == ok_b and got_c["counts"] == mix["counts"] and got_c["new"] == mix["new"], ym)
            check("... the refused row reads as plain text (the link is gone, its words and item number stay) and passes the check", _rows.valid(got_c) and "other.example" not in ym[1] and "decide" in ym[1] and "this" in ym[1] and "#7" in ym[1], ym[1])
            check("... and the refusal is logged once with the board, the list and the item id", len(_cap.lines) == 1 and "barn" in _cap.lines[0] and "your-move" in _cap.lines[0] and "item 7" in _cap.lines[0], _cap.lines)
            hostile = '<li><script>alert(1)</script><a href=" JavaScript:x()">q & "z" <b>w</b></a><a class="ir-link" href="/items/12">go</a></li>'
            got_h = _rows.checked({**one, "lists": {**one["lists"], "waiting": [hostile]}}, "barn")
            hr = got_h["lists"]["waiting"][0] if got_h else ""
            check("a row with several refused tags is repaired: no script tag and no bad address, its words stay, in its section, counted", got_h is not None and got_h["counts"] == one["counts"] and _rows.valid(got_h) and "<script" not in hr and "JavaScript" not in hr and "alert(1)" in hr and "go</a>" in hr, hr)
            _cap.lines.clear()
            odd = _rows.checked({**one, "lists": {**one["lists"], "waiting": [5]}}, "barn")
            check("a row that is not even text is a one-line row that says it could not be drawn, kept in its section, and logged with an unknown item", odd is not None and _rows.valid(odd) and "could not be drawn" in odd["lists"]["waiting"][0] and odd["counts"] == one["counts"] and "item unknown" in _cap.lines[0], (odd, _cap.lines))
            big = '<li><a class="ir-link" href="/items/21">x</a>' + "y" * (_rows.ROW_BYTES_MAX + 1) + "</li>"
            got_b = _rows.checked({**one, "lists": {**one["lists"], "waiting": [big]}}, "barn")
            br = got_b["lists"]["waiting"][0] if got_b else ""
            check("an oversize row is a one-line row that links the item", got_b is not None and _rows.valid(got_b) and 'href="/items/21"' in br and "could not be drawn" in br and len(br) < 400, br[:300])
            check("the placed fallback rows still name their board and keep their words", "decide" in _view.place(ym[1], "zz", "", True) and 'href="/zz/items/7"' in _view.place(br.replace("21", "7"), "zz", "", True), _view.place(ym[1], "zz", "", True))
            check("an answer whose whole shape is wrong is still None (unread): a wrong version, a count smaller than its rows, a prefix off the board, a missing list, not a dict",
                  _rows.checked({**mix, "v": 1}) is None and _rows.checked({**mix, "counts": {**mix["counts"], "your-move": 1}}) is None and _rows.checked({**mix, "prefix": "http://x"}) is None
                  and _rows.checked({**mix, "lists": {k: v for k, v in mix["lists"].items() if k != "waiting"}}) is None and _rows.checked("x") is None and _rows.checked(None) is None)
            more = {**mix, "new": 4, "counts": {**mix["counts"], "your-move": 5, "waiting": 9}, "lists": {**mix["lists"], "landed": [ok_a]}}
            got_m = _rows.checked(more, "barn")
            check("the counts and `new` come back exactly as sent when they are above the rows kept (never made from the rows), a refused row among them", got_m is not None and got_m["counts"] == more["counts"] and got_m["new"] == 4 and len(got_m["lists"]["your-move"]) == 3 and got_m["lists"]["landed"] == [ok_a], got_m and (got_m["counts"], got_m["new"]))
            check("a list the reader does not know is not passed on", _rows.checked({**mix, "lists": {**mix["lists"], "extra": ["<script>x</script>"]}}, "barn")["lists"].keys() == mix["lists"].keys(), None)
            check("the one-line row is itself a row the reader takes, and place writes its words in the page's language (a catalog key), after the board's id", _rows.parse(br) is not None and _rows.parse(odd["lists"]["waiting"][0]) is not None
                  and _i18n.t("boards.row.undrawn") in _view.place(br, "zz", "", True) and "zz#21" in _view.place(br, "zz", "", True) and _rows.UNDRAWN in br, _view.place(br, "zz", "", True))
            # the board's answer through the stand-in board and the real read: one refused row keeps the board readable
            _was_side = DATA["barn"]
            try:
                DATA["barn"] = lambda: mix
                _ab.clear(); _rows.clear()
                _mem = _ab._members.member_key_of(ADA)
                got_r = asyncio.run(_ab._one("barn", "barn", ADA, _mem, _ab._door.settings().board))
                check("a board whose answer holds one refused row is read as ok through the real read, with its 3 Your move rows and its counts as sent",
                      got_r.state == _ab.OK and got_r.data is not None and len(got_r.data["lists"]["your-move"]) == 3 and got_r.data["counts"]["your-move"] == 3 and got_r.data["lists"]["your-move"][0] == ok_a, (got_r.state, got_r.data and got_r.data["counts"]))
            finally:
                DATA["barn"] = _was_side
                _ab.clear(); _rows.clear()
        finally:
            _hl.removeHandler(_cap)
        # a board's markup is placed, never trusted whole
        placed = _view.place('<li><a class="ir-link" href="/items/7"><span class="ir-id">#7</span></a><form class="hanswer" method="post" action="/items/7/answer"><textarea id="atext-7"></textarea></form><a href="#task-7">x</a></li>', "zz", "", True)
        check("place: a foreign row's item link, form and anchors name its board, with unique ids", 'href="/zz/items/7"' in placed and 'action="/zz/items/7/answer"' in placed and 'id="zz--atext-7"' in placed and 'href="#zz--task-7"' in placed and "zz#7" in placed and 'data-base="/zz"' in placed, placed)
        _li = '<li class="irow hrow"><a class="ir-link" href="/items/7" target="_blank" rel="noopener"><span class="ir-id">#7</span></a><a href="https://example.com/x" target="_blank" rel="noopener">x</a></li>'
        placed = _view.place(_li, "zz", "", True)
        check("place: a foreign row names its board for the side panel (data-bd), its item title opens in place (no target, no rel) and a link off this host keeps its tab",
              placed.startswith('<li class="irow hrow" data-bd="zz">')and '<a class="ir-link" href="/zz/items/7">' in placed and placed.count('target="_blank"') == 1 and 'href="https://example.com/x" target="_blank"' in placed
              and _view.place(_li.replace("<li ", '<li data-bd="main" '), "zz", "", True) == "" and _view.place(_li, "zz", "", False) == _li.replace("#7", "zz#7").replace('href="/items/7"', 'href="/zz/items/7"'), placed)
        def _idrow(text): return f'<li><a class="ir-link" href="/items/7"><span class="ir-id">{text}</span> <span class="hgoal">t</span></a></li>'
        for _name in ("alpha", "zz"):      # a board with a name of its own draws alpha#7, a board with none #7 (the id as the board drew it); the page writes the name once either way
            for _foreign in (False, True):
                _got = {t: _view.place(_idrow(t), _name, "", _foreign) for t in (f"#7", f"{_name}#7", "7")}
                check(f"place: {'a foreign' if _foreign else 'this'} board's id reads {_name}#7 once, whether the row drew #7, {_name}#7 or 7", all(f'<span class="ir-id">{_name}#7</span>' in v and f"{_name}#{_name}#" not in v for v in _got.values()), _got)
        placed = _view.place('<li><a href="/zz/items/7">x</a></li>', "zz", "/zz", True) + _view.place('<li><a href="//evil.invalid/x">y</a></li>', "zz", "/zz", True)
        check("place: a prefixed board's own prefix is not doubled, and a row with a protocol-relative address is not placed", 'href="/zz/items/7"' in placed and "//evil" not in placed and "y</a>" not in placed, placed)
        placed = _view.place('<li><form class="hanswer" action="/items/1/answer"></form><form action="/items/2/answer"></form></li>', "zz", "", True)
        check("place: every form is told its board by the server, ahead of whatever a row said, and a row that says one itself is not placed",
              placed.count('<form data-base="/zz" data-board="zz" ') == 2 and _view.place('<li><form data-base="/other" class="hanswer" action="/items/1/answer"></form></li>', "zz", "", True) == "", placed)

        # ============================================================ a row is checked against what the board's own renderer writes
        def _row(inner): return {**one, "lists": {**one["lists"], "waiting": [inner]}}
        refused = [
            "<li><!--><script>1</script>--></li>", '<li><noscript><p title="</noscript><img src=x onerror=alert(1)>"></li>', "<li><xmp><img src=x onerror=1></li>", "<li><plaintext><script>1</li>",
            "<li><textarea></textarea><title>x</title></li>", "<li><template><img src=x></template></li>", "<li><![CDATA[x]]></li>", "<!doctype html><li>x</li>", "<li><?php x ?></li>",
            '<li><form class="hanswer" action="//evil.example/x" data-gid="1"></form></li>', '<li><form data-base="/other" class="hanswer" action="/items/1/answer"></form></li>',
            '<li><form data-board="x" action="/items/1/answer"></form></li>', '<li><form action="https://evil.example/x"></form></li>', '<li><form action="/\\evil/items/1/answer"></form></li>',
            '<li><button formaction="//evil.example/x">x</button></li>', '<li><a href="//evil.example/x">x</a></li>', '<li><a href="/\\evil.example">x</a></li>', '<li><a href="&#47;/evil.example">x</a></li>',
            '<li><a href="&#106;avascript:x()">x</a></li>', '<li><a href="jav&#x09;ascript:x()">x</a></li>', '<li><a href="java\tscript:x()">x</a></li>', '<li><a href="java\x00script:x()">x</a></li>',
            '<li><a href="data:text/html,x">x</a></li>', '<li><a href="&#100;ata:text/html,x">x</a></li>', '<li><img src="//evil.example/x"></li>', '<li><img src="/x"></li>',
            '<li><span style="background:url(//evil.example/x)">x</span></li>', '<li><iframe src="/x"></iframe></li>', '<li><object data="/x"></object></li>', '<li><base href="//evil.example/"></li>',
            '<li><meta http-equiv="refresh" content="0;url=//evil.example"></li>', '<li><style>x{}</style></li>', '<li><svg onload="x()"></svg></li>', '<li><svg><script>1</script></svg></li>',
            '<li><a href=/x>x</a></li>', "<li><a href='/x'>x</a></li>", "<li>x", "<li>x</li><li>y</li>", "<li>x</li><script>1</script>"]
        still = [x for x in refused if _rows.valid(_row(x))]
        check("the shape check refuses every row that is not the board's own markup: a comment, noscript, xmp, plaintext, a foreign form or link address, a spoofed data-base, entity and tab variants, an iframe, object, base, meta, style, svg onload", not still, still)
        form = '<li><form class="hanswer" data-gid="1" action="/items/7/answer"><input type="hidden" name="token" value=""></form><a href="/items/7">x</a></li>'
        ws = ["\t", "\n", "\r", "\x0c", "  ", "/", "\x0b"]
        hostile = ['<li><FORM class="hanswer" data-gid="1" ACTION="/items/7/answer"><input type="hidden" name="token" value=""></FORM></li>', form.replace("action=", "ACTION="), form.replace("action=", "Action="),
                   form.replace('href=', "HREF="), form.replace("href=", "Href="), form.replace("<form ", "<Form "), form.replace("</form>", "</FORM>"), form.replace("</form>", "</form >"),
                   form.replace("<form ", '<form DATA-BASE="/other" '), form.replace("<form ", '<form Data-Board="x" '), form.replace('class="hanswer"', "class='hanswer'"), form.replace('class="hanswer"', "class=hanswer"),
                   form.replace("<li>", "<LI>"), form.replace("<a ", "<A "), form.replace('type="hidden"', 'TYPE="hidden"')]
        hostile += [form.replace("<form ", "<form" + w) for w in ws] + [form.replace('" action', '"' + w + "action") for w in ws] + [form.replace("<a href", "<a" + w + "href") for w in ws] + [form.replace("</form>", "</form" + w + ">") for w in ws]
        ents = ["&#47;", "&#x2f;", "&#X2F;", "&sol;", "&#47", "&#x2f", "&sol", "&amp;#47;", "&amp;sol;", "&#0047;", "&#35;", "&num;", "&Tab;", "&NewLine;", "&colon;", "&#58;", "&#x3a;", "&#9;", "&#10;", "&#38;", "&amp;"]
        for e in ents:
            hostile += [form.replace('action="/items', f'action="{e}items').replace('href="/items', 'href="/items'), form.replace('href="/items', f'href="{e}items'), form.replace('action="/items', f'action="/{e}items'),
                        form.replace('class="hanswer"', f'class="h{e}answer"'), form.replace('<a href', f'<a id="a{e}1" href'), form.replace('data-gid="1"', f'data-gid="{e}1"'), form.replace('href="/items/7"', f'href="{e}/items/7"')]
        for e in ents:
            hostile += [form.replace("<form ", f'<form data-base="{e}other" '), form.replace("<form ", f'<form data-board="{e}other" '), form.replace("<form ", f'<form id="f{e}1" ')]
        hostile += ["<li><li></li></li>", "<li>x<li>y</li></li>"]
        took = [x for x in hostile if _rows.valid(_row(x))]
        check("the shape check holds a row to the one written form of a start tag: upper or mixed case, a tab, newline, return, form feed, two spaces, `<form/`, a single-quoted or bare value, in any tag or attribute name, are refused", not took, took[:3])
        ext = '<li><a href="https://example.com/x" target="_blank" rel="noopener">x</a></li>'
        check("... a link off this host is taken only with target _blank and rel noopener", _rows.valid(_row(ext)) and not _rows.valid(_row(ext.replace(' rel="noopener"', ""))) and not _rows.valid(_row(ext.replace(' target="_blank"', ""))) and not _rows.valid(_row(ext.replace('"noopener"', '"opener"'))), None)
        own_a = f'<li><a href="{BOARD}/barn/projects/p/page">mockup</a></li>'      # the renderer writes a link to this host as a same-tab link, with no target or rel
        check("... a link to this server's own host is taken in the same-tab form the renderer writes, and a link to another host in that form is not", _rows.valid(_row(own_a)) and not _rows.valid(_row(own_a.replace(BOARD, "https://example.com"))) and not _rows.valid(_row(own_a.replace(BOARD, "https://board.example.invalid.evil.example"))), None)
        look = [own_a.replace(BOARD, "https://evil" + BOARD[len("https://"):]), own_a.replace(BOARD, BOARD + "@evil.example"), own_a.replace(BOARD, "https://" + BOARD[len("https://"):] + ".evil.example"), own_a.replace(BOARD, "https://evil.example/" + BOARD)]
        check("... a look-alike of the own host (evil and the host as one name, the host with userinfo before an evil host, the host as a prefix of another name, the host in another host's path) is refused",
              _rows.valid(_row(own_a)) and not any(_rows.valid(_row(x)) for x in look), [x for x in look if _rows.valid(_row(x))])
        check("... an own-host http:// link is taken as a same-tab link, as the page renderer writes it", _rows.valid(_row(own_a.replace("https://", "http://", 1))), None)
        from stackshot.core import config as _cfgm
        _was = _cfgm.CFG["instance"].get("board_url")
        try:
            _cfgm.CFG["instance"]["board_url"] = ""
            check("... with no [instance] board_url set the own-host form takes nothing", not _rows.valid(_row(own_a)) and not _rows.valid(_row(own_a.replace("https://", "http://", 1))), None)
        finally:
            _cfgm.CFG["instance"]["board_url"] = _was
        corpus = [x for x in refused + hostile + [form, ext] if _rows.valid(_row(x))]
        check("an entity in free text (a title) is still taken, and one in an address or a name is not", _rows.valid(_row('<li><span title="a &amp; b">x &amp; y</span></li>')) and not _rows.valid(_row('<li><a href="&#47;items/7">x</a></li>')), None)
        cv = '<li><span class="askcanvas"><a class="askcanvas-link" href="/?board=zz&amp;canvas=3">c</a></span></li>'      # the canvas line, as a server with the shell writes it
        off_host = [cv.replace('href="/', f'href="{lead}') for lead in ("//evil.example/", "/&amp;/../", "javascript:/", "https://evil.example/")] + [cv.replace("&amp;canvas=3", "&amp;canvas=3&amp;x=1"), cv.replace("/?", "/x?")]
        check("... the canvas line's address, the one path of this host with an `&amp;`, is taken, and nothing that only looks like it",
              _rows.valid(_row(cv)) and not any(_rows.valid(_row(x)) for x in off_host), [x for x in off_host if _rows.valid(_row(x))])
        check("... and placed for another board it stays the root's shell address, while that board's own canvas pages stay under its name",
              'href="/?board=zz&amp;canvas=3"' in _view.place(cv, "zz", "", True) and 'href="/zz/canvas/3"' in _view.place(cv.replace("/?board=zz&amp;canvas=3", "/canvas/3"), "zz", "", True), _view.place(cv, "zz", "", True))
        from html.parser import HTMLParser as _HP
        class _Dec(_HP):
            def __init__(s): super().__init__(convert_charrefs=True); s.t = []
            def handle_starttag(s, tag, attrs): s.t.append((tag, dict(attrs)))
        def _decoded(h):
            d = _Dec(); d.feed(h); return d.t
        bad = []
        for x in corpus:
            y = _view.place(x, "zz", "", True)
            for tg, at in _decoded(y):      # what a browser reads of the placed row, entities undone
                if tg == "form" and not (at.get("data-base") == "/zz" and at.get("action", "").startswith("/zz/") and not at["action"].startswith("//")):
                    bad.append((tg, at))
                if tg == "a" and not re.match(r"(/zz/|#|https?://)", at.get("href", "")):      # an item's page link is the shell's address
                    bad.append((tg, at))
            forms = re.findall(r"<form\b[^>]*>", y)
            bad += [t for t in forms if 'data-base="/zz"' not in t or not re.search(r'action="/zz/', t)]
            bad += [t for t in re.findall(r"<a\b[^>]*>", y) if not re.search(r'href="(/zz/|#|https?://)', t)]
        check("placing every row the check takes leaves each form told its board with an address under it, and each link under it too", len(corpus) >= 2 and not bad, bad[:3])
        real = [x for k in ALL5 for x in got["lists"][k]]
        check("... and takes every row the board's real renderer drew (decision cards, note box, step, Done chip)", len(real) >= 4 and all(_rows.valid(_row(x)) for x in real) and any("<textarea" in x for x in real), len(real))

        pill_rows = [x for x in got["lists"]["agents"] if 'class="ir-pill"' in x]
        pill_attrs = ("data-at=", "data-b=", "data-w-ok=", "data-w-warn=", "data-w-bad=")
        check("an On agent row with the last-activity pill, as the real renderer draws it, is taken, and so is the board that holds it (not state=error)",
              pill_rows and all(a in pill_rows[0] for a in pill_attrs) and all(_rows.valid(_row(x)) for x in pill_rows) and _rows.valid({**one, "counts": {**one["counts"], "agents": len(pill_rows)}, "lists": {**one["lists"], "agents": pill_rows}}), pill_rows[:1])
        check("... and place keeps the pill's five attributes on it", all(all(a in _view.place(x, "zz", "", True) for a in pill_attrs) for x in pill_rows), None)
        if pill_rows:
            pr = pill_rows[0]
            tampered = [pr.replace('class="ir-pill"', 'class="ir-pill" data-evil="1"', 1), pr.replace('class="ir-pill"', 'class="ir-pill" onclick="x()"', 1), pr.replace(' data-b="ok"', ' data-b="red"', 1),
                        re.sub(r'data-at="\d+"', 'data-at="1e9"', pr, count=1), re.sub(r'data-w-ok="[^"]*"', 'data-w-ok="a<b"', pr, count=1)]
            check("a row whose pill carries an unknown attribute, an event attribute, a band that is not ok, warn or bad, a time that is not digits or a word with `<` is still refused",
                  all(x != pr for x in tampered) and not any(_rows.valid(_row(x)) for x in tampered), [x for x in tampered if _rows.valid(_row(x))][:1])

        # ============================================================ the check and place read a row once (home_rows.parse), and an HTML reader reads the tags they read
        import html as _html, random
        from stackshot.web.ui import render as _R
        class _Tags(_HP):      # another reader of HTML: each start tag and its attributes as an HTML tokenizer reads them (names in lower case, values decoded)
            def __init__(s): super().__init__(convert_charrefs=True); s.t = []
            def handle_starttag(s, tag, attrs): s.t.append((tag, _srt(attrs)))
        def _srt(at): return sorted(at, key=lambda a: (a[0], a[1] is None, a[1] or ""))
        def read_tags(h):
            d = _Tags(); d.feed(h); d.close(); return d.t
        def as_read(toks):      # the tokens the check passed, as that reader has them
            return [(t.tag.lower(), _srt([(k.lower(), None if v is None else _html.unescape(v)) for k, v in t.attrs])) for t in toks if isinstance(t, _rows.Start)]
        IDREF = ("id", "for", "aria-controls", "aria-describedby", "aria-labelledby", "data-xp")
        def moved(tags, nm="zz"):      # the tags as place writes them for a board this server does not serve (prefix ""): forms told their board, addresses under /zz, ids under zz--
            out = []
            for tg, at in tags:
                new = [("data-base", "/" + nm), ("data-board", nm)] if tg == "form" else []
                if tg == "li" and any(k == "class" and (v or "").split()[:1] == ["irow"] for k, v in at): new.append(("data-bd", nm))      # a row names its board for the side panel
                title = tg == "a" and ("class", "ir-link") in at      # an item's title opens in the panel, so it carries no target and no rel
                for k, v in at:
                    if title and k in ("target", "rel"): continue
                    if v is not None and k in ("href", "action") and v[:1] == "#": v = f"#{nm}--{v[1:]}"
                    elif v is not None and k == "href" and tg == "a" and re.fullmatch(r"/items/[A-Za-z0-9_.-]+", v) and re.fullmatch(_ITEM_KEY, v[7:]): v = f"/{nm}/items/{v[7:]}"      # a link to an item's page is its one address
                    elif v is not None and k in ("href", "action") and v[:1] == "/" and not _view._SHARED.match(v): v = f"/{nm}{v}"
                    elif v is not None and k in IDREF: v = f"{nm}--{v}"
                    new.append((k, v))
                out.append((tg, _srt(new)))
            return out
        icon_rows = [x for x in real if _R._SEND_ICON in x]
        placed = [_view.place(x, "zz", "", True) for x in icon_rows]
        check("a real row with the home page's Send icon is placed with the icon byte for byte, its viewBox=\"0 0 24 24\" kept",
              icon_rows and 'viewBox="0 0 24 24"' in _R._SEND_ICON and all(p.count(_R._SEND_ICON) == x.count(_R._SEND_ICON) for x, p in zip(icon_rows, placed)), [re.findall(r"<svg[^>]*>", p)[:1] for p in placed[:1]])
        check("... and every real row is placed with the tags and attributes it was drawn with, moved to its board and nothing else", all(read_tags(_view.place(x, "zz", "", True)) == moved(read_tags(x)) for x in real), None)
        evil = ['<li><a viewBox="0 0 href=" class="x" href="/ok">x</a></li>', '<li><form viewBox="0 action=" method="post" class="hanswer" action="/items/7/answer"></form></li>',
                '<li><a viewBox="0 0 onclick onfocus=" id="x" href="/ok">x</a></li>', '<li><span viewBox="0 0 onclick=" class="x">x</span></li>',
                '<li><button viewBox="0 formaction=" type="submit" name="n">x</button></li>', '<li><svg viewBox="&#47;&#47;x"></svg></li>',
                '<li><svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M12 20V4"/></svg></li>']
        wrong = []
        for x in evil:
            toks, y = _rows.parse(x), _view.place(x, "zz", "", True)
            names = {k for _, at in read_tags(y) for k, _ in at}
            if not (toks is None and y == "" and not _rows.valid(_row(x)) or toks is not None and _rows.valid(_row(x)) and as_read(toks) == read_tags(x) and read_tags(y) == moved(as_read(toks))
                    and not names & {"onclick", "onfocus", "formaction", "view"} and all(v.startswith(("/zz/", "#zz--")) for _, at in read_tags(y) for k, v in at if k in ("href", "action"))):
                wrong.append((x, y))
        check("a value that holds attribute-like words (viewBox=\"0 0 href=\", \"0 action=\", \"0 0 onclick onfocus=\", \"0 formaction=\") is one value to the check, to place and to an HTML reader: "
              "no attribute is added, none taken from inside it, and every address still moves to its board", not wrong, wrong[:2])
        check("... and an entity in such a value (viewBox=\"&#47;&#47;x\") is refused, by the check and by place", not _rows.valid(_row(evil[5])) and _view.place(evil[5], "zz", "", True) == "" and _rows.parse(evil[-1]) is not None)
        nl = ['<li><a href="/x\n">x</a></li>', '<li><form method="post\n" action="/items/7/answer"></form></li>', '<li><input type="hidden\n" name="n" value=""></li>',
              '<li><form method="post" action="/items/7/answer\n"></form></li>', '<li><span id="x\n">x</span></li>', '<li><span data-ts="12\n">x</span></li>']
        check("a value held to a pattern is held whole: one that ends in a newline is refused, and the same row without the newline taken",
              not any(_rows.valid(_row(x)) for x in nl) and all(_rows.valid(_row(x.replace("\n", ""))) for x in nl), [x for x in nl if _rows.valid(_row(x))])
        one_form = ['<li><a href="/x" href="/y">x</a></li>', '<li><a href="/x" onclick>x</a></li>', '<li><a href>x</a></li>', '<li><span hidden="">x</span></li>', '<li><span class="x" hidden="hidden">x</span></li>',
                    '<li><svg viewbox="0 0 24 24"></svg></li>', '<li><svg VIEWBOX="0 0 24 24"></svg></li>', '<li><svg view="0 0 24 24"></svg></li>', '<li><svg view Box="0 0 24 24"></svg></li>',
                    '<li><a class="x"href="/y">x</a></li>', '<li><a class="x" href="/y" >x</a></li>', '<li><span class="x" hidden >x</span></li>', '<li><br /></li>', '<li><div/></li>',
                    '<li><a xlink:href="/y">x</a></li>', '<li><a-b class="x">x</a-b></li>', '<li><span class=" x">x</span ></li>',
                    '<li><textarea><b></b></textarea></li>', '<li><textarea><form action="/items/7/answer"></form></textarea></li>', '<li><textarea><br></textarea></li>']
        took = [x for x in one_form if _rows.valid(_row(x)) or _view.place(x, "zz", "", True)]
        check("one written form: a duplicate attribute, a bare one that is not a flag, a flag with a value, viewBox spelled any other way, two attributes with no space between, a space before `>` or `/>`, "
              "`/>` on a tag that is not void, a name with `:` or a tag with `-`, a tag inside a textarea (a browser reads it as text), are refused by the check and by place",
              not took and all(_rows.valid(_row(x)) for x in ('<li><span class="x" hidden>x</span></li>', '<li><svg viewBox="0 0 24 24"><path d="M1 2"/></svg></li>', "<li><br/><br></li>")), took[:3])
        amp = ['<li><a href="/x&amp;y">x</a></li>', '<li><span id="a&#47;b">x</span></li>', '<li><span class="a&amp;b">x</span></li>', '<li><form method="post" action="/items/7&#47;answer"></form></li>',
               '<li><label for="a&#58;b">x</label></li>', '<li><li>x</li></li>', '<li><div><li>x</li></div></li>']
        check("place writes no row with an entity in an address, an id or a class, nor one with a nested <li>; an entity in free text is placed as written",
              all(_view.place(x, "zz", "", True) == "" for x in amp) and 'title="a &amp; b"' in _view.place('<li><span title="a &amp; b">x &amp; y</span></li>', "zz", "", True), [x for x in amp if _view.place(x, "zz", "", True)])
        dots = ["/../x", "/%2e%2e/x", "/favicon/../logout", "/./x", "/a/%2E/x", "/a/.%2e/x", "/a/%2e./x", "/a/%2E%2e", "/a/..?q=1", "/a/..#f", "/a%2Fb", "/a%5cb", "/a/%2f../b"]
        plain = ["/x", "/..x/y", "/a.b/c", "/.well-known/x", "/a/b..c", "/a?next=/../x", "/a#/../x", "/a/...", "/%2ex"]
        dot_row = lambda h: f'<li><a href="{h}">x</a></li>'
        check("a link whose path has a . or .. segment (plain or percent-encoded) or an encoded slash refuses the whole row, in parse, valid and place",
              all(_rows.parse(dot_row(h)) is None and not _rows.valid(_row(dot_row(h))) and _view.place(dot_row(h), "zz", "", True) == "" for h in dots), [h for h in dots if _rows.parse(dot_row(h)) is not None or _view.place(dot_row(h), "zz", "", True)])
        check("the same links with plain segments (and dots only in a query, a fragment or a longer name) are accepted and placed under the board",
              all(_rows.parse(dot_row(h)) is not None and _rows.valid(_row(dot_row(h))) and f'href="/zz{h}"' in _view.place(dot_row(h), "zz", "", True) for h in plain), [h for h in plain if _rows.parse(dot_row(h)) is None])
        check("a shared file is left unprefixed by its whole path: /favicon.svg, /manifest.webmanifest, /apple-touch-icon.png, /fonts/x.woff2 are; /faviconX/y, /fontsX/y, /manifestX and /fonts/a/b.woff2 are placed under the board",
              all(f'href="{h}"' in _view.place(dot_row(h), "zz", "", True) for h in ("/favicon.svg", "/favicon.svg?v=1", "/manifest.webmanifest", "/apple-touch-icon.png", "/fonts/x.woff2", "/fonts/D2Coding-Regular.woff2?v=3"))
              and all(f'href="/zz{h}"' in _view.place(dot_row(h), "zz", "", True) for h in ("/faviconX/y", "/fontsX/y", "/manifestX", "/fonts/a/b.woff2", "/favicon.svgx/y")), None)
        names = ("icons", "favicon", "manifest", "apple-touch", "favicon-x", "manifest-x", "apple-touch-x", "icons-x")
        from stackshot.core import board_names as _bn
        bad_links = ["/favicon/x", "/favicon-x/items/1", "/manifest-x/items/1", "/apple-touch-x/items/1", "/icons/x", "/icons/items/1", "/icons-x/items/1", "/manifest/items/1"]
        got = {h: _view.place(dot_row(h), "zz", "", True) for h in bad_links}
        check("a link whose first segment is a legal board name (icons, favicon-x, ...) is placed under the board or refused, never unprefixed", all(_bn.valid(n) is None for n in names) and all(f'href="/zz{h}"' in g or g == "" for h, g in got.items()), got)
        acts = ["/icons/items/1/answer", "/favicon-x/items/1/answer", "/manifest/items/1/answer", "/favicon.svg", "/fonts/x.woff2"]
        form_row = lambda a: f'<li><form class="hanswer" method="post" action="{a}"><textarea id="atext-1"></textarea></form></li>'
        gotf = {a: _view.place(form_row(a), "zz", "", True) for a in acts}
        check("a form action is refused or placed under the board, whatever its path (a shared file is never one)", all(f'action="{a}"' not in g for a, g in gotf.items()), gotf)
        # A property: rows made by changing real rows (and the ones above) a few characters at a time, mostly inside a tag. Whenever the check takes one, an HTML reader reads the row's tags as the
        # check's tokens, and reads place's output as those tokens moved to the board; whenever it refuses one, place writes nothing.
        rng = random.Random(809)
        PIECES = ('"', "'", "<", ">", " ", "/", "=", "&", "#", ";", "&#47;", "&#x2f;", "&amp;", "&quot;", "&lt;", "&gt;", "href", "action", "formaction", "onclick", "id", "class", "viewBox", "view", "Box",
                  "data-base", "hidden", "disabled", "value", ' x="', '="', '" ', "</", "/>", "<a ", "<li>", "\n", "\t", "A", "/../", "/./", "%2e%2e", "%2E", "%2f", "/..")
        seeds = real + [x for x in evil if _rows.parse(x)] + [form, ext]
        def mutate(x):
            for _ in range(rng.randint(1, 3)):
                spans = [m.span() for m in re.finditer(r"<[^<>]*>", x)]
                if spans and rng.random() < 0.7:
                    a, b = rng.choice(spans); i = rng.randrange(a, b + 1)
                else:
                    i = rng.randrange(len(x) + 1)
                op = rng.randrange(3)
                x = x[:i] + rng.choice(PIECES) + x[i:] if op == 0 else x[:i] + x[i + rng.randint(1, 4):] if op == 1 else x[:i] + rng.choice(PIECES) + x[i + 1:]
            return x
        took_n, new_tags, wrong, t0 = 0, 0, [], time.monotonic()
        for _ in range(N := 50000):
            seed = rng.choice(seeds)
            x = mutate(seed)
            toks, y = _rows.parse(x), _view.place(x, "zz", "", True)
            if _rows.valid(_row(x)) != (toks is not None):
                wrong.append(("valid and parse disagree", x))
            elif toks is None:
                if y != "": wrong.append(("a refused row placed", x))
            else:
                took_n += 1
                new_tags += as_read(toks) != as_read(_rows.parse(seed))
                if as_read(toks) != read_tags(x) or read_tags(y) != moved(as_read(toks)):
                    wrong.append(("a taken row read or placed another way", x))
        print(f"property: {N} rows, {took_n} taken ({new_tags} with a tag or attribute changed), {N - took_n} refused, {time.monotonic() - t0:.1f}s", flush=True)
        check("for 50,000 rows changed from real ones (seed 809), the check, place and an HTML reader agree on every tag and attribute of every row the check takes, and place writes nothing for a row it refuses",
              not wrong and took_n >= 2500 and new_tags >= 500, (took_n, new_tags, wrong[:2]))
        from starlette.applications import Starlette
        from starlette.routing import Route
        from stackshot.web.routes import door_home as _dh
        class _NoAuth:
            async def verify_token(self, token): return None
        class _Mcp: auth = _NoAuth()
        with _page_files.whole(TestClient(Starlette(routes=[Route(P, _dh.make(_Mcp()))]))) as c2:
            r = c2.get(P, headers=sign("ada"))
            check("the board's route with a sign-in on: no bearer is 401 invalid_token and holds nothing of the board", r.status_code == 401 and r.json() == {"error": "invalid_token"} and "decision" not in r.text, r.text[:200])
            r = c2.get(P, headers={**sign("ada"), "Authorization": "Bearer not-a-token"})
            check("... a bearer the board does not take is 401 too", r.status_code == 401, r.status_code)

        # ============================================================ one page, one renderer: `/?board=<board>` and `/?board=a,b` are the landing page with a scope
        from stackshot.web import app as _webapp, ui as _ui
        _ab.clear(); _rows.clear()
        for n in STAND: HITS[n].clear()
        _ui.PREFIX = "/main"      # this server's board named: its page is /main (and /main/), as in production
        try:
            with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as pc:
                def preq(path, who=None, **kw):
                    pc.cookies.clear()
                    if who: pc.cookies.set(_signin._UI_COOKIE, COOKIE[who])
                    return pc.get(path, follow_redirects=False, **kw)

                def links_of(page):
                    return re.findall(r'<a class="bchip" href="([^"]*)"(?: aria-current="(?:page|true)")?>(.*?)</a>', re.search(r'<nav class="bchips".*?</nav>', page, re.S).group(0))

                r = preq("/main", ADA)
                check("/main is a redirect to /?board=main, signed in and a member: never a page of its own", r.status_code == 302 and r.headers["location"] == "/?board=main" and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
                check("... and /main/ the same", preq("/main/", ADA).status_code == 302 and preq("/main/", ADA).headers["location"] == "/?board=main")
                r = preq("/?board=main", ADA)
                one = r.text
                check("/?board=main is the landing page filtered to this board, in place: 200 html, never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
                check("... the header title is `stackshot` and the tab `<board> - stackshot`, no board name in the header: no tag, no repeated heading line, no empty row under the chips", ACCT_RE.search(one) is not None and '<title>main - stackshot</title>' in one
                      and 'class="btag"' not in one and 'class="bhead"' not in one and '<div class="bnote">' not in one and 'data-xp="totals"' not in one and '<h1 class="sr">main</h1>' in one, re.findall(r"<title>.*?</title>|<p class=\"site\">.*?</p>", one))
                check("... one section, this board's, drawn by the same renderer: its rows, decision cards, note box, Done chip", [x[0] for x in states_of(one)] == STATE_IDS and not re.search(SUB, one) and "main#" in boards_html(one) and 'class="hanswer" data-cards' in one and 'name="act" value="done"' in one and 'class="abox"' in one, re.findall(r'<section id="([^"]*)"', one))
                check("... the cards count this board alone", cards(one) == [MAIN[k] for k in KEYS], cards(one))
                check("... no other board's rows are drawn or named in the body, and no other board was asked", not re.search(r"board-(barn|lag|bad|nope|gone|ghost)\b|barn decision|/barn/items", one) and hits(*STAND) == 0, {n: HITS[n] for n in STAND})
                check("... the cards count this board alone, and the cards' one-board header line is not drawn: a board's own counts are the cards", 'class="bhead"' not in one and cards(one) == [MAIN[k] for k in KEYS])
                check("... the chips are plain links to /?board=<board> for each board the person is on, this one marked, and `all` links to /", links_of(one) == [("/", "all")] + [(f"/?board={n}", n) for n in ("main", "barn", "lag", "bad", "nope", "gone", "ghost")]
                      and 'href="/?board=main" aria-current="page">main' in one and one.count('class="bchip"') == 8 and one.count("aria-current") >= 1, links_of(one))
                check("... and none for a board the person is not on", "/hidden" not in one and ">hidden<" not in one and "/quiet" not in one and ">quiet<" not in one)
                check("... its item links open the item in the shell and its posts stay under /main/: an item at /main/items/<id>, a form posting to /main/items/<id>/answer, no data-base, nothing under another board",
                      'href="/main/items/a2"' in one and 'href="/?item=' not in one and [a for a in actions(one) if "/items/" in a] and all(re.fullmatch(r"/main/items/a\d+/answer", a) for a in actions(one) if "/items/" in a) and 'data-base="/' not in one and not re.search(r'(?:href|action)="/(?:side|lag|bad|nope|gone|ghost)/items', one), actions(one)[:4])
                check("... an answer from it comes back to this page (the row script returns to location.pathname, and the combination it was showing)", "bb&&m2?location.pathname" in one and "pageScope(" in one and "answer-tokens" in one)
                from stackshot.web.ui import render as _R
                _js = _R._ANSWER_JS; _sub = _js[_js.index("fetch(F.action"):]
                _hook = _sub.index("ssBrief.row(F,j.sent))return"); _repl = _sub.index("location.replace(to)")
                check("... a row's answer is handed to the brief's script before any navigation: the in-place hook comes ahead of the one location.replace, is taken for every form.hanswer whenever the page has ssBrief.row, and the reload stays only behind it (a page without the brief script)",
                      _hook < _repl and "if(F.matches('form.hanswer')&&window.ssBrief&&ssBrief.row){" in _sub[:_hook] and _sub.count("location.replace(") == 1 and "ssBrief.row" in one and "row:function(f,code)" in one, (_hook, _repl))
                _row = one[one.index("row:function(f,code)"):one.index("takes:function(a)")]
                check("... ssBrief.row takes every row in place: it answers true both for a row whose link names no item it reads (dimmed as Sent) and for one it does (never `return false`), so the reload cannot run on a page that has the script", "return false" not in _row and _row.count("return true") == 2 and "rowDim(li" in _row, _row[:300])
                # the page of `/`, the same renderer
                r = preq("/", ADA); allp = r.text
                tips = re.search(r'<nav class="bchips".*?</nav>', preq("/", ADA).text, re.S).group(0)
                check("/ with several boards: the one `?` that explains the totals sits in the chips row (a click opens it, Esc closes it), and no empty row of its own is drawn", tips.count('data-xp="totals"') == 1 and tips.count("<button") == 1 and 'aria-expanded="false"' in tips and '<div class="bnote">' not in preq("/", ADA).text and preq("/", ADA).text.count('class="bhead"') >= 2)
                check("/ is the same page for every board: `My boards - stackshot` as its title, no tag, every board's section, the chips as plain links to /<board>",
                      TITLE_RE.search(allp) is not None and 'class="btag"' not in allp and ACCT_RE.search(allp) is not None and boards_in(allp)[:2] == ["main", "barn"]
                      and links_of(allp)[:3] == [("/", "all"), ("/?board=main", "main"), ("/?board=barn", "barn")] and 'href="/" aria-current="page">all' in allp, links_of(allp)[:3])
                # a combination
                for n in STAND: HITS[n].clear()
                _ab.clear()
                r = preq("/?board=barn,main", ADA); two = r.text
                check("?board=a,b is a combination: those boards only, in the file's order, `My boards - stackshot`, no tag", r.status_code == 200 and boards_in(two) == ["main", "barn"] and TITLE_RE.search(two) is not None and 'class="btag"' not in two, re.findall(r'<section id="([^"]*)"', two))
                check("... the header's title is the same for a combination, with no board name in it", ACCT_RE.search(two) is not None and '<h1 class="sr">main, barn</h1>' in two, re.findall(r'<p class="site">.*?</p>', two))
                for label, pg_ in (("/", allp), ("/?board=barn,main", two), ("/?board=main", one)):
                    check(f"{label}: one control, the chips: no ▾ menu at all (the page draws no Log out icon either), no board row and no check mark, so the page shows one selection (the chips'), which the title names",
                          re.search(r'<nav class="bchips"', pg_) is not None and 'class="bmi cur"' not in pg_ and 'class="bmi" role="menuitem" href' not in pg_ and "&#10003;" not in pg_ and 'class="bmi' not in pg_ and pg_.count('id="logout-open"') == 0, label)
                check("... the Closed card of the all-boards page is plain /closed; a subset (two of the boards, or /?board=main) keeps its chips as `/` does", tiles(two)[4] == "/closed?board=main,barn" and tiles(one)[4] == "/closed?board=main" and tiles(allp)[4] == "/closed", (tiles(two), tiles(one), tiles(allp)))
                check("... the review page of the combination is served at the root, whatever the prefix: each board's close cleared at that board's own address", preq("/closed?board=main,barn", ADA).status_code == 200 and re.findall(r'class="lclear" method="post"[^>]*action="([^"]*)"', preq("/closed?board=main,barn", ADA).text) == ["/main/landed/clear", "/barn/landed/clear"])
                check("... the cards add up those two boards, and no other board is asked, drawn or sent a request", cards(two) == SUM and hits("lag", "bad", "nope", "quiet", "hidden") == 0 and "board-lag" not in two, (cards(two), {n: len(HITS[n]) for n in STAND}))
                rd1 = preq("/main/closed", ADA)
                check("... `/main/closed` is a 302 to /closed?board=main, and that address answers 200 with no Location, so the two never loop (the legacy redirect leaves it alone too)", (rd1.status_code, rd1.headers.get("location")) == (302, "/closed?board=main") and (lambda r: r.status_code == 200 and "location" not in r.headers)(preq("/closed?board=main", ADA)), (rd1.status_code, rd1.headers.get("location")))
                check("... `/main/closed?board=main,barn` keeps its combination on the way to the shell", (lambda r: (r.status_code, r.headers.get("location")))(preq("/main/closed?board=main,barn", ADA)) == (302, "/closed?board=main,barn"))
                pc.cookies.clear(); pc.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
                clr = [pc.post(p, data={"keys": ""}, headers={"Origin": BOARD}, follow_redirects=False) for p in ("/landed/clear", "/main/landed/clear")]
                def walk(path, hops=6):
                    seen = []
                    for _ in range(hops):
                        r = preq(path, ADA)
                        seen.append((path, r.status_code))
                        if r.status_code not in (301, 302):
                            return seen
                        path = r.headers["location"]
                    return seen + ["loop"]
                check("... no address loops: /closed?board= (a blank list names none: the plain shell address, answers at once) and /main/closed?board= end at /closed?board=main in at most two hops, as /main/closed and /main/closed?board=main,barn do; the shell's own address answers at once", walk("/closed?board=")[-1] == ("/closed?board=", 200) and walk("/main/closed?board=")[-1] == ("/closed?board=main", 200) and walk("/main/closed")[-1] == ("/closed?board=main", 200) and walk("/main/closed?board=main,barn")[-1] == ("/closed?board=main,barn", 200) and walk("/closed?board=main") == [("/closed?board=main", 200)] and all("loop" not in w for w in (walk("/closed?board="), walk("/main/closed?board="))), [walk("/closed?board="), walk("/main/closed?board=")])
                check("... a Clear form's 303 goes back to plain /closed (all boards), never to /main/closed, from the root address and from the board's", [(r.status_code, r.headers.get("location")) for r in clr] == [(303, "/closed")] * 2, [(r.status_code, r.headers.get("location")) for r in clr])
                check("... each chip of the two is marked, `all` is not, and the links are the same plain ones", 'href="/?board=main" aria-current="true">main' in two and 'href="/?board=barn" aria-current="true">barn' in two and 'href="/" aria-current' not in two and 'href="/?board=lag" aria-current' not in two, links_of(two)[:4])
                check("... a board's form posts to its own board: /barn/ for side, /main/ for main, and no form of one under the other", all(a.startswith("/barn/") for a in actions(part(two, "barn"))) and all(a.startswith("/main/") for a in actions(part(two, "main"))) and actions(part(two, "barn")) and actions(part(two, "main")))
                check("... the same combination in another order, or a name twice, is the same page", boards_in(preq("/?board=main,barn", ADA).text) == ["main", "barn"] and boards_in(preq("/?board=main,barn,main", ADA).text) == ["main", "barn"])
                check("... a combination with a board of the person's that is down shows it grey, as `/` does", 'class="bsec off"' in preq("/?board=main,lag", ADA).text)
                r = preq("/?board=barn", ADA)
                check("one board in ?board= is that board's page, drawn in place at /: no redirect, a name twice is the one board", r.status_code == 200 and marked(r.text) == ["barn"] and not re.search(SUB, boards_html(r.text)) and marked(preq("/?board=main,main", ADA).text) == ["main"], (r.status_code, dict(r.headers)))
                check("... ?board= with nothing is every board, and the marker of a sent answer (`?sent=..&item=..&board=barn`) is no scope", len(boards_in(preq("/?board=", ADA).text)) == 7 and len(boards_in(preq("/?sent=ok&item=a2&board=barn", ADA).text)) == 7)
                secs = lambda t: boards_in(t)
                check("?board=a&board=b (the key repeated) is the same combination as ?board=a,b: merged with comma lists, de-duplicated, in the file's order; an unknown name among them is the one 404",
                      secs(preq("/?board=barn&board=main", ADA).text) == secs(preq("/?board=barn,main", ADA).text) == ["main", "barn"]
                      and secs(preq("/?board=barn,main&board=main", ADA).text) == ["main", "barn"] and preq("/?board=main&board=barn", ADA).headers.get("location") is None
                      and preq("/?board=main&board=main", ADA).status_code == 200 and preq("/?board=main&board=hidden", ADA).status_code == 404, secs(preq("/?board=barn&board=main", ADA).text))
                nav = {"sec-fetch-mode": "navigate"}
                check("a signed-out /?board=a,b keeps its query through sign-in (the way back is that path, and only a path of this origin comes back)",
                      preq("/?board=barn,main", None, headers=nav).headers.get("location") == "/ui/login?next=/%3Fboard%3Dbarn%2Cmain" and preq("/", None, headers=nav).headers.get("location") == "/ui/login?next=/"
                      and _signin._safe_next("/?board=barn,main") == "/?board=barn,main" and _signin._safe_next("//evil.example/?board=a") == "/" and _signin._safe_next("/?board=a%0d%0ax") == "/" and _signin._safe_next("/\\evil.example") == "/",
                      preq("/?board=barn,main", None, headers=nav).headers.get("location"))
                r = preq("/?sent=ok&item=a2&board=barn&scope=barn,main", ADA)
                check("the page an answer is sent back to keeps its combination: `scope` beside the sent marker is the boards of the page, read as ?board= is",
                      secs(r.text) == ["main", "barn"] and preq("/?sent=ok&item=a2&scope=main,hidden", ADA).status_code == 404, secs(r.text))
                # a board that is unknown and a board the person is not on: one answer, the one `/<name>` gives
                for n in STAND: HITS[n].clear()
                not_on = preq("/hidden", ADA)      # a board that exists, ada is not on it
                none = preq("/nonesuch", ADA)       # a board nobody has
                combos = {"unknown": preq("/?board=nonesuch", ADA), "not on it": preq("/?board=hidden", ADA), "both": preq("/?board=main,hidden", ADA), "unknown among boards of hers": preq("/?board=main,nonesuch,side", ADA), "empty name": preq("/?board=main,", ADA)}
                keep = lambda x: (x.status_code, x.text, {k: v for k, v in x.headers.items() if k not in ("date", "set-cookie", "x-frame-options", "content-security-policy")})
                check("/<name> of a board the person is not on and of one there is none of is the one 404", keep(not_on) == keep(none) and not_on.status_code == 404 and not_on.text == "not found", (keep(not_on), keep(none)))
                check("?board= with an unknown board and with a board the person is not on is that same 404, byte for byte, headers included", all(keep(x) == keep(none) for x in combos.values()), (keep(none), {k: keep(v) for k, v in combos.items() if keep(v) != keep(none)}))
                check("... and nothing about the unlisted board was asked or drawn", hits("hidden", "quiet") == 0 and "hidden" not in "".join(x.text for x in combos.values()))
                check("a person on another board gets that 404 at /main and /main/ too, the same as at a board there is none of", keep(preq("/main", BEA)) == keep(none) and keep(preq("/main/", BEA)) == keep(none))
                check("a person who is not signed in is sent to sign in at /main, as at any other board's address", preq("/main", None, headers={"sec-fetch-mode": "navigate"}).status_code == 302 and preq("/main", None, headers={"sec-fetch-mode": "navigate"}).headers["location"].startswith("/ui/login?next="))
                # every existing address under the board stays
                for path in ("/main/items/a2", "/main/index.html"):
                    r = preq(path, ADA)
                    check(f"{path} is still served as it was (200, or the board's own redirect for /index.html)", r.status_code in (200, 302) and (path != "/main/index.html" or r.headers["location"] == "/main/"), (path, r.status_code))
        finally:
            _ui.PREFIX = ""

        # ============================================================ the viewer's language reaches every board
        from stackshot.core import config as _cfg
        LOCD = T / "locales"; LOCD.mkdir(exist_ok=True)
        MK = lambda v: f"[x:{v}]"      # the test locale: every English word wrapped, so a word left bare in a row is a word that did not follow the language
        (LOCD / "ko.json").write_text(json.dumps({k: MK(v) for k, v in _i18n.EN.items() if not k.startswith(("date.", "age.now", "age.min", "age.hour", "age.day", "age.span"))}), encoding="utf-8")
        _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(LOCD); _i18n._WARNED.clear(); _i18n._LOADED.clear()
        try:
            BOTH = frozenset({"main", "barn"})
            def rows_in(lang):
                with _i18n.use(lang):
                    reads = asyncio.run(_ab.read_all(ADA, BOTH))
                return {r.id: " ".join(m for k in ("your-move", "agents") for m in r.data["lists"][k]) for r in reads if r.ok}
            _ab.clear(); _rows.clear(); LANGS["barn"].clear()
            ko = rows_in("ko")
            check("a Korean viewer: the other board is asked for `lang=ko` and answers with its rows in it", LANGS["barn"] == ["ko"] and set(ko) == {"main", "barn"}, (LANGS["barn"], set(ko)))
            en = rows_in("en")
            check("... the cache does not serve the Korean read to an English viewer: the board is asked again, with no language", LANGS["barn"] == ["ko", None], LANGS["barn"])
            check("... and the Korean read is kept: a second Korean read asks nobody again", (rows_in("ko") == ko) and LANGS["barn"] == ["ko", None], LANGS["barn"])
            for b in ("main", "barn"):
                check(f"{b}: every UI word of its rows follows the viewer's language (Confirm on a decision, Done on a step, the recommended badge, the age line, the send arrow's label)",
                      all(MK(_i18n.EN[k]) in ko[b] for k in ("home.confirm", "home.step_done", "home.recommended", "home.send")) and "[x:your move for" in ko[b], ko[b][:300])
                bare = [w for w in (">Confirm<", ">Done<", ">Send<", ">recommended<", 'aria-label="Send"', ">your move for") if w in ko[b]]
                check(f"{b}: no English UI word is left in its Korean rows", not bare, bare)
                check(f"{b}: in English a decision's button is Confirm and a step's is Done, and nothing is in the test language", ">Confirm<" in en[b] and ">Done<" in en[b] and "[x:" not in en[b], en[b][:200])
            P2, sign2 = "/frontdoor/home-rows", lambda who: {_ident.HEADER: _ident.sign(SECRET.encode(), who)}
            kd, ed, bd = (c.get(P2 + q, headers=sign2("ada")).text for q in ("?lang=ko", "", "?lang=xx"))
            check("the board's own route: `lang=ko` draws in Korean, no language or a code it has no catalog for in English", MK(_i18n.EN["home.confirm"]) in kd and ">Confirm<" in ed and ">Confirm<" in bd and "[x:" not in ed + bd, (kd[:100], ed[:100]))
        finally:
            _cfg.CFG.get("ui", {}).pop("locale_dir", None); _i18n._WARNED.clear(); _i18n._LOADED.clear(); _ab.clear(); _rows.clear()

        # ============================================================ an answer while the lists are being read (web/all_boards.py drop)
        LIST = {"Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors"}      # the page's own fetch of the lists
        asks = lambda t, gid: f'action="/items/{gid}/answer"' in t      # the row of `gid` with its answer form
        _ab.clear()
        drawn_, go_, real_draw, limit_, got_ = threading.Event(), threading.Event(), _rows._draw, _ab.TIMEOUT_SECONDS, []

        def held_draw(*a):
            out = real_draw(*a)
            if not drawn_.is_set():
                drawn_.set(); go_.wait(20)
            return out

        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
        _rows._draw, _ab.TIMEOUT_SECONDS = held_draw, 30
        try:
            listing = threading.Thread(target=lambda: got_.append(c.get("/", headers=LIST).text), daemon=True); listing.start()
            check("the list request reaches the server and reads the rows before the answer", drawn_.wait(20))
            sent = c.post("/items/a3/answer", data={"act": "answer", "text": "yes, do it", "token": _answer_token(ADA, "a3")}, headers={"Origin": BOARD, "Accept": "application/json"})
            check("an answer while that read is under way is recorded", sent.status_code == 200 and sent.json().get("sent") != "empty", (sent.status_code, sent.text[:200]))
        finally:
            go_.set(); listing.join(20); _rows._draw, _ab.TIMEOUT_SECONDS = real_draw, limit_
        check("... the read begun before it holds the row as it was", bool(got_) and asks(got_[0], "a3"), len(got_))
        after = req("/", ADA, headers=LIST).text
        check("... the next read is made anew: the answered row takes no second answer", not asks(after, "a3") and asks(after, "a2"), (asks(after, "a3"), asks(after, "a2")))
        # another board records its own answer, which this server does not see: the page that sent it asks past the kept read
        barn_was = DATA["barn"]
        _ab.clear(); check("barn's row is read and kept", "barn decision" in req("/", ADA, headers=LIST).text)
        DATA["barn"] = lambda: as_board("barn", subject="barn answered")
        try:
            check("... a plain read within the cache's seconds asks barn nothing", "barn answered" not in req("/", ADA, headers=LIST).text)
            check("... a read by a page that has sent an answer asks barn again", "barn answered" in req("/", ADA, headers={**LIST, "X-Stackshot-Fresh": "1"}).text)
        finally:
            DATA["barn"] = barn_was; _ab.clear()

        # ============================================================ what the page costs: built off the event loop, and what every row asks for is read once
        from stackshot.core import members as _members
        from stackshot.web.routes import my_boards as _mb
        req("/", ADA)      # the boards' rows are kept now, so the next load asks no stand-in (which would draw its rows in this process and count here)
        on_loop, inputs_, in_page, in_draw, owns = [], [], [], [], []
        real_body, real_inputs, real_page, real_own = _view.body, _members._inputs, _mb.page, _mb._own

        def body_(*a, **kw):
            try:
                asyncio.get_running_loop(); on_loop.append(True)
            except RuntimeError:
                on_loop.append(False)
            return real_body(*a, **kw)

        def counted(into, fn):      # the reads of the thread that draws: the arrival line of an earlier request reads the members on its own thread, at any moment
            def run(*a, **kw):
                me = threading.get_ident()
                before = inputs_.count(me)
                out = fn(*a, **kw)
                into.append(inputs_.count(me) - before)
                return out
            return run

        _view.body, _mb.page = body_, counted(in_page, real_page)
        _members._inputs = lambda *a: (inputs_.append(threading.get_ident()), real_inputs(*a))[1]
        _mb._own = lambda n: (owns.append(n), real_own(n))[1]
        try:
            shown = sent_req("/", ADA)      # the page alone: the rows parts are requests of their own
            counted(in_draw, _rows._draw)(_rows.viewer_of(ADA))
        finally:
            _view.body, _members._inputs, _mb.page, _mb._own = real_body, real_inputs, real_page, real_own
        check("the page is built off the event loop, so the server answers other requests meanwhile", shown.status_code == 200 and on_loop == [False], (shown.status_code, on_loop))
        check("... it reads the members once for the whole page", in_page == [1], in_page)
        check("... and each board's own address once, not once for each row", bool(owns) and len(owns) == len(set(owns)), (len(owns), sorted(set(owns))))
        check("the board's own rows are drawn with one read of the members", in_draw == [1], in_draw)

        # ---- `/` loads the store once: the Board the shared rows are drawn from draws the page around them (web/home_rows.py keep_board)
        from stackshot.web.ui import render as _R
        real_init, real_viewer, real_kept, real_barn, made = _R.Board.__init__, _rows.viewer_of, _rows.kept_board, DATA["barn"], []
        def counting_init(self, *a, **k):
            made.append(k.get("open_only", False)); real_init(self, *a, **k)
        def drawn_once(where="/"):
            made.clear(); _ab.clear(); _rows.clear()
            page = req(where, ADA).text
            for rx, kept in _R._VOLATILE:      # the ages, which tick between two draws: the text the board's own block fingerprints leave out
                page = rx.sub(kept, page)
            return re.sub(r"data-ts=\"\d+\"|\d\d:\d\d", "T", page), len(made)
        _R.Board.__init__, _rows.viewer_of = counting_init, lambda address: ""      # the shared page: what a board of one member draws
        try:
            barn = DATA["barn"]()
            DATA["barn"] = lambda: barn      # drawn beforehand: the stand-in runs in this process, so a read of its own would count here and could take this board's kept copy before the request draws its own
            reused, n_reused = drawn_once()
            closed, n_closed = drawn_once("/closed")
            _rows.kept_board = lambda: None
            again, n_again = drawn_once()
            closed_again, n_closed_again = drawn_once("/closed")
        finally:
            _R.Board.__init__, _rows.viewer_of, _rows.kept_board, DATA["barn"] = real_init, real_viewer, real_kept, real_barn
        check("`/` builds one Board less (the header's), and the page is the same", n_again == n_reused + 1 and reused == again,
              (n_reused, n_again, [(x, y) for x, y in zip(reused.split("<"), again.split("<")) if x != y][:3]))
        check("`/closed` builds one Board less too, and the page is the same", n_closed_again == n_closed + 1 and closed == closed_again,
              (n_closed, n_closed_again, [(x, y) for x, y in zip(closed.split("<"), closed_again.split("<")) if x != y][:3]))

        # ============================================================ the landing page inside the app shell (web/ui/fragment.py SHELL_SAFE)
        frag = req("/", ADA, headers={**LIST, "X-Sala-Shell": "1"}).text
        own = re.findall(r"fetch\((?:SSI_url\(\)|SSI_loc\(\)\.|location\.).*?\)\s*\.then", frag)      # each fetch of the page's own address: the live update and the brief's row refresh
        check("the landing fragment's live update and row refresh both ask for the fragment", 'data-ss-fragment="1"' in frag and len(own) == 2 and all(f.startswith("fetch(SSI_url()") and "X-Sala-Shell" in f for f in own), own)
        check("... and look the parts they swap up inside the fragment, not in the host's document", "var o=(q.charAt(0)==='#'?SSI_in():document).querySelector(q)" in frag, re.findall(r"var o=.{0,80}", frag))
        check("... and still ask past the kept reads once an answer was sent", all("X-Stackshot-Fresh" in f for f in own), own)

        # ============================================================ a member taken off a board while the cache holds it
        MEMBERS.write_text(json.dumps({**json.loads(MEMBERS.read_text()), "ada": {"boards": ["main"], "emails": [ADA]}}), encoding="utf-8")
        r = req("/", ADA)
        check("a person taken off a board in the file sees it gone at the next load, whatever the cache holds", "board-barn" not in r.text and "/barn/" not in r.text, re.findall(r'<section id="([^"]*)"', r.text))

        # ============================================================ an item's page on three boards with a brain each: its chips and count cards are `/`'s
        # none of the brains is a backend or in `[behind_frontdoor] brains`, as for a brain made after this board's config was written
        three = ["main", "barn", "quiet"]
        NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
        MEMBERS.write_text(json.dumps({**json.loads(MEMBERS.read_text()), "ada": {"boards": [n for b in three for n in (b, b + "-brain")], "emails": [ADA]}}), encoding="utf-8")
        _ab.clear(); _rows.clear()

        def chip_names(page):
            return re.findall(r'<a class="bchip" href="[^"]*"[^>]*>([^<]*)</a>', page)

        for where in ("/", "/closed", "/main/items/a1", "/projects?board=main", "/projects/alpha?board=main", "/search?q=main&board=main", "/open?board=main"):
            r = req(where, ADA, headers=NAV)
            check(f"{where}: the chip row names the three boards and no brain", r.status_code == 200 and chip_names(r.text)[1:] == three, (r.status_code, chip_names(r.text)))
        item_page = req("/main/items/a1", ADA, headers=NAV).text
        check("the item's page asks `/` for the cards of the boards its marked chips name", "fetch('/?part=counts'+(b?'&board='+b:'')" in item_page and "nav.bchips a.bchip[aria-current]" in item_page, re.findall(r"fetch\([^)]*\)", item_page))
        for chip, query in (("all", ""), ("barn", "board=barn"), ("main", "board=main"), ("main and barn", "board=main,barn")):
            home, got = req("/?" + query, ADA, headers=NAV), req("/?part=counts" + ("&" + query if query else ""), ADA)
            check(f"{chip} marked: the item's cards are the ones `/` shows", got.status_code == 200 and got.text.startswith('<nav class="hcards" id="counts"') and len(cards(got.text)) == 5 and cards(got.text) == cards(home.text), (got.status_code, cards(got.text), cards(home.text)))
        check("... and `all` adds every board up, more than one board's", cards(req("/?part=counts", ADA).text)[1] > cards(req("/?part=counts&board=main", ADA).text)[1], cards(req("/?part=counts", ADA).text))
        r = req("/?part=counts&board=hidden", ADA)
        check("the cards of a board that is not theirs are not given", r.status_code == 404 and "hcard" not in r.text, (r.status_code, r.text[:80]))

        # ============================================================ the Closed page does not wait for a slow board it holds a read of
        def closed_timed(**kw):
            t0 = time.monotonic()
            got = req("/closed", ADA, headers={**NAV, **kw})
            return got, time.monotonic() - t0

        said = "Slow to answer: barn. Showing what it sent at "
        _ab.clear(); _rows.clear()
        first, _took = closed_timed()
        def closed_lines():
            return [x for f in (T / "state" / "requests").glob("requests-*.jsonl") for x in map(json.loads, f.read_text(encoding="utf-8").splitlines()) if x.get("route") == "/closed" and x.get("status") == 200]
        for _ in range(100):
            if closed_lines() and "times" in closed_lines()[-1]:
                break
            time.sleep(0.05)
        times = (closed_lines() or [{}])[-1].get("times") or {}
        check("the Closed page's line in the request log says where its draw's time went, names and whole milliseconds", {"boards", "draw"} <= set(times) and all(type(v) is int for v in times.values()), times)

        _ab.drop()
        MODE["barn"], _ab.SOFT_SECONDS = "late", 0.5
        try:
            r, took = closed_timed()
            check("a slow board is not waited for: the page draws its last rows and says it is slow and when it sent them", r.status_code == 200 and took < 2.5 and said in r.text and said not in first.text and cards(r.text) == cards(first.text), (took, said in r.text, cards(r.text), cards(first.text)))
            time.sleep(3.5)
            _ab.drop()
            r, took = closed_timed(**{"sec-fetch-mode": "cors"})
            check("... and the page's own live fetch waits for the board, so it swaps the fresh rows in", took >= 2.5 and said not in r.text, (took, said in r.text))
            _ab.drop()
            closed_timed()
            time.sleep(3.5)
            r, took = closed_timed()
            check("... and the read it stopped waiting for is the next page's", took < 2.5 and said not in r.text, (took, said in r.text))
            r, took = closed_timed(**{"X-Stackshot-Fresh": "1"})
            check("... a page that just sent an answer waits for the board", took >= 2.5 and said not in r.text, (took, said in r.text))
            _ab.clear(); _rows.clear()
            r, took = closed_timed()
            check("... as does a page with no read of the board yet", took >= 2.5 and said not in r.text, (took, said in r.text))
        finally:
            MODE["barn"], _ab.SOFT_SECONDS = "ok", 60.0
        from stackshot.web import all_boards_view as _view
        says = _view.notice([_ab.Read("a", "attic", _ab.SLOW, {}, 0.0), _ab.Read("b", "barn", _ab.SLOW), _ab.Read("c", "cellar", _ab.CLOSED)], lambda at: "noon")
        check("a board that is only slow is never said to be unreachable", "Slow to answer: attic. Showing what it sent at noon." in says and "Slow to answer: barn. Numbers are unknown until it answers." in says and re.findall(r"Cannot reach: ([a-z]+)", says) == ["cellar"], says)
        # ============================================================ reads that end out of order, a read in flight, and whose rows are kept
        async def in_flight():
            gates, real_http, real_soft = [], _ab._over_http, _ab.SOFT_SECONDS

            async def held(settings, backend, member, page=1, lang="en", lean=False, cards=True):
                gate = asyncio.get_running_loop().create_future(); gates.append((member, gate))
                state, mark = await gate
                return _ab.Read(backend.name, "", state, None if mark is None else {"mark": mark, "new": 0, "counts": dict.fromkeys(_rows.LISTS + (_rows.CLOSED,), 0), "lists": {}})

            async def begun(n):
                while len(gates) < n:
                    await asyncio.sleep(0.005)

            def ask(address=ADA, **kw):
                return asyncio.ensure_future(_ab.read_all(address, frozenset({"barn"}), **kw))

            async def answered(n, state, mark=None):
                gates[n][1].set_result((state, mark))
                for _ in range(20):
                    await asyncio.sleep(0.005)

            def seen(reads):
                return (reads[0].state, (reads[0].data or {}).get("mark"))

            async def now(state=_ab.CLOSED):      # what a board that cannot be reached now leaves on the page
                _ab.drop(); n = len(gates); t = ask(); await begun(n + 1); await answered(n, state)
                return seen(await t)

            _ab._over_http, _ab.SOFT_SECONDS = held, 0.05
            try:
                _ab.clear()
                older = ask(fresh=True); await begun(1); newer = ask(fresh=True); await begun(2)
                await answered(1, _ab.OK, "new"); await answered(0, _ab.OK, "old")
                await older; await newer
                cached = seen(await ask())
                check("a read that began earlier and ends later replaces neither the cached read nor the last good one", cached == (_ab.OK, "new") and len(gates) == 2 and await now() == (_ab.CLOSED, "new"), (cached, len(gates)))

                _ab.drop(); n = len(gates)
                a, b = ask(soft=True), ask(soft=True)
                got = [seen(await a), seen(await b)]
                c = ask(); await asyncio.sleep(0.05)
                check("callers asking while a board is being read share that read", len(gates) == n + 1 and got == [(_ab.SLOW, "new")] * 2, (len(gates) - n, got))
                await answered(n, _ab.REFUSED)
                await c
                after = await now()
                check("a 403 that comes after the page stopped waiting drops the kept rows", after == (_ab.CLOSED, None), after)

                _ab.clear(); n = len(gates)
                older = ask(fresh=True); await begun(n + 1); newer = ask(fresh=True); await begun(n + 2)
                await answered(n + 1, _ab.REFUSED); await answered(n, _ab.OK, "old")
                await older; await newer
                after = await now()
                check("... and a read begun before the refusal brings nothing back", after == (_ab.CLOSED, None), after)

                _ab.drop(); n = len(gates); t = ask(); await begun(n + 1); await answered(n, _ab.OK, "ada"); await t
                _ab.drop(); n = len(gates)
                mine, theirs = ask(soft=True), ask(BEA)
                await begun(n + 2)
                check("another member's read is never shared", gates[n][0] != gates[n + 1][0], [m for m, _g in gates[n:]])
                check("... the member who holds a read sees it", seen(await mine) == (_ab.SLOW, "ada"), None)
                await answered(n, _ab.CLOSED); await answered(n + 1, _ab.CLOSED)
                got = seen(await theirs)
                check("kept rows never cross members", got == (_ab.CLOSED, None), got)
            finally:
                _ab._over_http, _ab.SOFT_SECONDS = real_http, real_soft
                _ab.clear()

        MEMBERS.write_text(json.dumps({**json.loads(MEMBERS.read_text()), "bea": {"boards": ["main", "barn"], "emails": [BEA]}}), encoding="utf-8")
        asyncio.run(in_flight())
finally:
    for s in stands:
        s.stop()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
