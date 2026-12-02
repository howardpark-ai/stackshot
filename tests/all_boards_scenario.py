"""Scenario test for the all-boards view at `/` (stackshot/web/all_boards.py, all_boards_view.py, home_lists.py, routes/door_home.py, routes/my_boards.py) — made-up boards and people, a temp folder,
the page through Starlette's test client, the other boards as stand-in servers on the loopback that answer the read the real board answers (`GET /frontdoor/home-lists`, checked here under the same
two checks: the front door's credential and the member's signed identity). No network beyond the loopback.

Covers:
  * a person on several boards: one merged Your move list (oldest first, every row tagged with its board and linking to the item on that board's own address), one section per board in the members
    file's order with its On agent and Waiting counts and lists, the totals as the sums of what each board answered;
  * a board that is slow, errors, refuses, is closed, or cannot be asked from here is its own grey section with a short reason and no count or row: the page is 200 and the other sections are as read,
    and the totals add nothing for it;
  * a board the person is not on is never asked (no request reaches its stand-in) and never named;
  * one request holds each board's own credential and the member's identity (not another board's token, not another member's key), and no secret value is in the page;
  * the boards are read at once with a short limit: a board that never answers does not hold the page past the limit; a second load inside the cache time asks nobody again;
  * a person on one board: one section, the merged list is that board's Your move; the empty case says so; the list of boards keeps its links;
  * the page's structure: sections, tags, grey state, folds, click-to-open explanations (no hover-only text), collapsed past LIST_OPEN rows;
  * the route a board answers with (`/frontdoor/home-lists`): no identity or a wrong one is 403, a signed identity of a person the board does not list is 403, a member gets the lists in the shape
    `home_lists.valid` says, read only;
  * the answers make no write.

    tests/run-suite all_boards        → exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="all-boards-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, DEE, FOX, ZED = ("ada@example.invalid", "bea@example.invalid", "dee@example.invalid", "fox@example.invalid", "zed@example.invalid")
MEMBERS = T / "members.json"
SECRET = "identity-secret-" + "s" * 32
TOKENS = {n: f"token-{n}-" + "t" * 40 for n in ("side", "lag", "bad", "nope", "gone", "quiet", "hidden")}
STAND = ("side", "lag", "bad", "nope", "quiet", "hidden")      # boards a stand-in answers for; `gone` has a port nobody listens on, `ghost` no entry at all


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


PORTS = {n: free_port() for n in (*STAND, "gone")}
MEMBERS.write_text(json.dumps({
    "ada": {"boards": ["main", "side", "lag", "bad", "nope", "gone", "ghost"], "emails": [ADA]},
    "bea": {"boards": ["side"], "emails": [BEA]},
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
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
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
token_file = "{tmp}/secrets/side-token"
'''
for n in (*STAND, "gone"):
    toml += f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{PORTS[n]}/mcp"\ntoken_file = "{tmp}/secrets/{n}-token"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time(); H = 3600; D = 86400
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def item(i, subject, age, **meta):
    meta = {"owner": BUILD_S, "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


item(1, "[work] main agent job", 3 * H, mover="alpha-build", next="alpha-build: build it")
item(2, "[work] main decision", 6 * D, needs=["decision"], next="ada: decide the main thing")
item(3, "[work] main second decision", 1 * H, needs=["decision"], next="ada: decide the second thing")
item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
item(5, "[work] main dee decision", 4 * H, needs=["decision"], next="dee: decide the fifth thing")
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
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

from stackshot.web import server, all_boards as _ab, all_boards_view as _view, home_lists as _lists, i18n as _i18n, publish as _web_publish
from stackshot.core import behind_door_members as _dm, frontdoor_identity as _ident
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
with _writes.ITEM_LOCK:
    for k in ("1", "2", "3", "4", "5"):
        _writes.save(f"a{k}", _svcstore._load(f"a{k}"))


def rowdata(i, subject, age, path_id=None):
    return {"id": f"#{i}", "path": f"/items/{path_id or i}", "subject": subject, "since": int(now - age)}


# what each stand-in answers: the shape home_lists.read gives, counts that are the whole lists' (side's Your move is cut at two rows of three)
DATA = {
    "side": {"v": 1, "counts": {"your-move": 3, "agents": 7, "waiting": 1},
             "lists": {"your-move": [rowdata(11, "side oldest decision", 9 * D), rowdata(12, "side newer decision", 5 * H)],
                       "agents": [rowdata(20 + k, f"side agent job {k}", (k + 1) * H) for k in range(7)], "waiting": [rowdata(30, "side wait", 2 * D)]}},
    "quiet": {"v": 1, "counts": {"your-move": 0, "agents": 0, "waiting": 0}, "lists": {"your-move": [], "agents": [], "waiting": []}},
    "hidden": {"v": 1, "counts": {"your-move": 1, "agents": 0, "waiting": 0}, "lists": {"your-move": [rowdata(90, "the hidden board's secret item", H)], "agents": [], "waiting": []}},
}
MODE = {"side": "ok", "lag": "slow", "bad": "error", "nope": "refuse", "quiet": "ok", "hidden": "ok"}
HITS = {n: [] for n in STAND}      # per stand-in: one (member the identity names or None, whether the bearer is this board's own token) for each request


def stand_in(name):
    async def lists(request):
        who = _ident.verify(SECRET.encode(), request.headers.get(_ident.HEADER))
        HITS[name].append((who, request.headers.get("authorization") == "Bearer " + TOKENS[name]))
        if not who or request.headers.get("authorization") != "Bearer " + TOKENS[name]:
            return PlainTextResponse("refused", status_code=403)
        mode = MODE[name]
        if mode == "slow":
            await asyncio.sleep(8)
        if mode == "error":
            return PlainTextResponse("boom", status_code=500)
        if mode == "refuse":
            return JSONResponse({"error": "not_member"}, status_code=403)
        return JSONResponse(DATA[name])
    return Starlette(routes=[Route("/frontdoor/home-lists", lists)])


class Stand:
    def __init__(self, name):
        self.server = uvicorn.Server(uvicorn.Config(stand_in(name), log_level="critical", lifespan="off"))
        self.sock = socket.socket(); self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); self.sock.bind(("127.0.0.1", PORTS[name]))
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
_ab.TIMEOUT_SECONDS = 1.0


def text_of(t):
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t)
    return re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]*>", " ", t))


def section(page, name):
    m = re.search(rf'<section id="board-{name}" class="bsec[^"]*">.*?</section>', page, re.S)
    return m.group(0) if m else ""


def tot(page):
    return [int(n) for n in re.findall(r'<a class="btc[^"]*" href="#[a-z-]+"><b>(\d+)</b>', page)]


def merged(page):
    m = re.search(r'<section id="your-move" class="bsec">.*?</section>', page, re.S)
    return m.group(0) if m else ""


try:
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        def req(path, who=None, **kw):
            c.cookies.clear()
            if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.request("GET", path, follow_redirects=False, **kw)

        def hits(*names):
            return sum(len(HITS[n]) for n in names)

        # ============================================================ a person on seven boards
        _ab.clear()
        t0 = time.monotonic()
        r = req("/", ADA)
        took = time.monotonic() - t0
        page = r.text
        check("the page is 200 html and never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
        check("all boards are read at once: the slow one does not hold the page past the limit (1 s here)", took < 4.0, took)
        links = re.findall(r'<li><a href="([^"]*)">(.*?)</a></li>', page)
        check("the list of boards keeps its links, in the file's order, the board of this server at its home", links == [("/index.html", "main"), ("/side/", "side"), ("/lag/", "lag"), ("/bad/", "bad"), ("/nope/", "nope"), ("/gone/", "gone"), ("/ghost/", "ghost")], links)
        mv = merged(page)
        rowsm = re.findall(r'<li class="irow hrow"[^>]*>.*?</li>', mv, re.S)
        order = [re.search(r'class="ir-link"[^>]*>.*?</a>', x, re.S).group(0) for x in rowsm]
        subjects = [re.sub(r"<[^>]*>", "", re.search(r'<span class="hgoal">(.*?)</span>', x, re.S).group(1)) for x in rowsm]
        check("the merged Your move list holds this board's two decisions and the other board's two, oldest first across boards", subjects == ["side oldest decision", "main decision", "side newer decision", "main second decision"], subjects)
        h2_at, tip_at, last_row = mv.find("</h2>"), mv.find('class="xp"'), mv.rfind("</li>")
        check("the merged Your move's '?' sits on the heading's line, right after the heading and before the first row, not after the last row",
              mv.count('class="xp"') == 1 and mv.startswith('<section id="your-move" class="bsec"><div class="bhead-line"><h2>') and 0 < h2_at < tip_at < mv.find("<li") and tip_at < last_row and "<summary>" not in mv[:tip_at], mv[:400])
        hrefs = re.findall(r'<a class="ir-link" href="([^"]*)"', mv)
        check("each row links to the item on its own board's address: another board's at /<board>/items/<id>, this server's own board's at /items/<id>",
              sorted(hrefs) == sorted(["/side/items/11", "/side/items/12", "/items/a2", "/items/a3"]), hrefs)
        tags = re.findall(r'<div class="ir-proj"><a class="pjl" href="([^"]*)">(.*?)</a></div>', mv)
        check("each row is tagged with its board's name, a link to the board's home", sorted(tags) == sorted([("/side/", "side"), ("/side/", "side"), ("/index.html", "main"), ("/index.html", "main")]), tags)
        check("the merged heading's count is the sum of the boards' own Your move counts (side says 3 and shows 2 rows: the count is its own, never the rows')",
              re.search(r'<h2>Your move <span class="count">5</span></h2>', mv) is not None and _i18n.t("boards.cut", n=1) in mv, mv[:400])
        check("the totals are the sums of what the answering boards report: Your move 5, On agent 8, Waiting 3", tot(page) == [5, 8, 3], tot(page))
        main_s = section(page, "main")
        check("this server's own board is read in place: its On agent 1 and Waiting 1 are its own", re.search(r'On agent <span class="count">1</span>', main_s) and re.search(r'Waiting <span class="count">2</span>', main_s), main_s[:600])
        side_s = section(page, "side")
        check("a board's section holds its On agent and Waiting folds with their counts", re.search(r'On agent <span class="count">7</span>', side_s) and re.search(r'Waiting <span class="count">1</span>', side_s), side_s[:500])
        check("a list longer than five rows shows five and the rest behind a 'Show 2 more' fold, a click away", side_s.count('<li class="irow hrow"') == 8 and "Show 2 more" in side_s and side_s.count('<details class="more">') == 1, side_s.count("<li"))
        check("a list of up to five rows is open, the long one starts closed", re.search(r'<details class="fold sub" data-fold="board-side-waiting" open>', side_s) is not None and re.search(r'<details class="fold sub" data-fold="board-side-agents">', side_s) is not None)
        # the boards that did not answer
        for name, why in (("lag", "did not answer in time"), ("bad", "could not be read"), ("nope", "did not accept this read"), ("gone", "is not reachable"), ("ghost", "cannot be asked from here")):
            s = section(page, name)
            check(f"{name}: a grey section with its reason ({why}), no count, no row, no fold", 'class="bsec off"' in s and why in s and 'class="count"' not in s and "<li" not in s.replace('<li class="irow', "X") and "<details" not in s, s[:400])
        check("the page still renders the boards that answered while others failed", main_s and side_s and 'bsec off' in page)
        check("the list of boards is not a list of sections: the strip is a plain group of links", 'class="bstrip"' in page and "<nav" not in page.split("<main", 1)[-1].replace("</nav", "").replace('<nav class="hcards"', ""), None)
        # structure of the explanations: click-to-open, none inline, none hover only
        body = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", page.split("<main", 1)[-1])
        check("every explanation is a click-to-open '?' control (button, popup hidden until opened)", len(re.findall(r'<button type="button" class="xp-b"', body)) >= 9 and 'class="xp-pop"' in body and "hidden" in body, len(re.findall("xp-b", body)))
        check("the explanation text is not in a title attribute and not inline in the sections", 'title="' not in section(page, "side") + merged(page) + "".join(section(page, n) for n in ("lag", "bad", "nope", "gone", "ghost")), None)
        check("the explanation script is on the page", "xp-pop" in page and "<script>" in page)
        # the secrets and the other boards' answers
        for n, v in TOKENS.items():
            check(f"the token of {n} is nowhere in the page", v not in page)
        check("the signing secret is nowhere in the page", SECRET not in page and "127.0.0.1" not in page)
        check("a board the person is not on is not named and was never asked", "/hidden/" not in page and "board-hidden" not in page and "secret item" not in page and hits("hidden", "quiet") == 0, (HITS["hidden"], HITS["quiet"]))
        check("each asked board got the member's own key and its own bearer, and no other",
              all(h == ("ada", True) for n in ("side", "lag", "bad", "nope") for h in HITS[n]) and all(HITS[n] for n in ("side", "lag", "bad", "nope")), {n: HITS[n] for n in STAND})

        # ============================================================ the cache: a second load asks nobody
        before = hits(*STAND)
        t1 = time.monotonic(); r2 = req("/", ADA); t2 = time.monotonic() - t1
        check("a second load inside the cache time asks no board again and shows the same totals", hits(*STAND) == before and tot(r2.text) == [5, 8, 3], (hits(*STAND), before))
        check("... and is quick, the slow board's grey state kept with it", t2 < 2.0 and "did not answer in time" in r2.text, t2)
        _ab.clear()
        req("/", ADA)
        check("with the cache gone every board is asked again", hits("side") > len(HITS["side"]) - 1 and len(HITS["side"]) == 2, len(HITS["side"]))

        # ============================================================ one board, the person's own boards only
        for n in STAND: HITS[n].clear()
        _ab.clear()
        r = req("/", BEA)
        page = r.text
        check("a person on one board (not this server's): one section, no request to any board they are not on", r.status_code == 200 and re.findall(r'<section id="(board-[^"]*)"', page) == ["board-side"] and hits("lag", "bad", "nope", "quiet", "hidden") == 0, re.findall(r'<section id="([^"]*)"', page))
        check("... the merged list is that board's Your move, 2 rows, the heading count that board's own 3", len(re.findall(r'<li class="irow hrow"', merged(page))) == 2 and 'count">3</span></h2>' in merged(page), merged(page)[:300])
        for n in ("main", "lag", "ghost", "nope", "gone", "bad"):
            check(f"... and {n} is not named on their page", f"/{n}/" not in page and f'board-{n}' not in page and "/index.html" not in page, n)
        check("... the list of boards keeps its one link", re.findall(r'<li><a href="([^"]*)">(.*?)</a></li>', page) == [("/side/", "side")])
        _ab.clear()
        for n in STAND: HITS[n].clear()
        r = req("/", DEE)
        page = r.text
        mv = merged(page)
        check("a person on this server's own board only: one section, read in place, no outgoing request", re.findall(r'<section id="(board-[^"]*)"', page) == ["board-main"] and hits(*STAND) == 0, {n: HITS[n] for n in STAND})
        subj = [re.sub(r"<[^>]*>", "", re.search(r'<span class="hgoal">(.*?)</span>', x, re.S).group(1)) for x in re.findall(r'<li class="irow hrow"[^>]*>.*?</li>', mv, re.S)]
        check("... the merged list equals that board's Your move (oldest first)", subj == ["main dee decision"] and tot(page) == [1, 1, 3], (subj, tot(page)))
        check("... the board's own header (its count cards) is kept as every page of the board has it", 'class="hcards"' in page and '<header class="top">' in page)

        # ============================================================ the empty case
        _ab.clear()
        r = req("/", FOX)
        page = r.text
        check("a person whose boards have nothing waiting: the empty sentence and zero totals, sections with their empty lines",
              _i18n.t("home.empty.your_move") in merged(page) and tot(page) == [0, 0, 0] and _i18n.t("home.empty.agents") in section(page, "quiet") and _i18n.t("home.empty.waiting") in section(page, "quiet"), tot(page))
        r = req("/", ZED)
        check("a person on another board never sees a name or row of the boards of others", not re.search(r"/(side|lag|bad|nope|main|gone)/|board-(side|lag|main)", r.text) and "decision" not in r.text and "secret item" in r.text, re.findall(r'<section id="([^"]*)"', r.text))

        # ============================================================ the route a board answers with
        P = "/frontdoor/home-lists"
        sign = lambda who, secret=SECRET: {_ident.HEADER: _ident.sign(secret.encode(), who)}
        r = c.get(P)
        check("the board's route: no identity is 403", r.status_code == 403 and r.headers["cache-control"] == "no-store", r.status_code)
        r = c.get(P, headers=sign("ada", "wrong-secret-" + "w" * 40))
        check("... an identity signed with another secret is 403", r.status_code == 403, r.status_code)
        r = c.get(P, headers=sign("zed"))
        check("... an identity the board's members file does not list is 403 not_member, and holds nothing of the board", r.status_code == 403 and r.json() == {"error": "not_member"} and "decision" not in r.text, r.text[:200])
        r = c.get(P, headers=sign("ada"))
        got = r.json() if r.status_code == 200 else {}
        check("... a member gets the lists in the shape the reader checks", r.status_code == 200 and _lists.valid(got) and got["counts"] == {"your-move": 2, "agents": 1, "waiting": 2}, r.text[:300])
        check("... Your move holds the member's items oldest first, each with its path on this board", [x["subject"] for x in got["lists"]["your-move"]] == ["main decision", "main second decision"] and got["lists"]["your-move"][0]["path"].startswith("/items/"), got)
        check("... the route is read only: POST is not allowed", c.post(P, headers=sign("ada")).status_code in (404, 405))
        check("the shape check refuses a count that is smaller than its rows, a wrong version and junk",
              not _lists.valid({**got, "v": 2}) and not _lists.valid({"v": 1, "counts": {"your-move": 0, "agents": 0, "waiting": 0}, "lists": {"your-move": [got["lists"]["your-move"][0]], "agents": [], "waiting": []}}) and not _lists.valid("x") and not _lists.valid(None))

        # ============================================================ a member taken off a board while the cache holds it
        MEMBERS.write_text(json.dumps({**json.loads(MEMBERS.read_text()), "ada": {"boards": ["main"], "emails": [ADA]}}), encoding="utf-8")
        r = req("/", ADA)
        check("a person taken off a board in the file sees it gone at the next load, whatever the cache holds", "board-side" not in r.text and "/side/" not in r.text, re.findall(r'<section id="([^"]*)"', r.text))
finally:
    for s in stands:
        s.stop()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
