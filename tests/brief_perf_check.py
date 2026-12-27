"""Probe for what the item's brief costs the panel (docs/board-ui.md): the server-side build of the panel for one item, and the home page's build, on a built store of 1,500 items, 300 of
them decisions with a brief of 2,000 characters. Fixture data in a scratch folder (made, locked while the probe runs and removed when it ends by tests/_scratch.py), the HTTP routes through
Starlette's test client, no live store, no network.

It prints, in milliseconds: the median and p95 of GET /items/<key>/brief for 50 random decisions (the panel's own page: one board read, one item drawn), the median of the board read alone
(Board(store)), the median of the drawing alone (brief.article on a board already read), the median of the home page's build (GET /, five times), and the store files opened by one drawing.
It fails (exit 1) on a page or panel request not answered 200, a panel that does not draw, or no drawn panel holding a brief block. The limits the numbers are judged by are the plan's: the median panel render at most
20 ms plus 10 percent over the same store on the branch the panel was stacked on, the home build at most 5 percent over, and no more store files opened by one drawing. Run it on that branch's tree
too: the same fixture, a brief the code there ignores, is the baseline.

    tests/run-suite brief_perf_check        → exit 0 / 1"""
import builtins, json, os, pathlib, random, re, statistics, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="briefperf-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
EMAIL = "oliver@example.org"
N_ITEMS, N_BRIEF, N_PANEL, N_HOME = 1500, 300, 50, 5

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_emails(_instance.set_person(toml), [EMAIL])
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: whether to ship the change · Recommend: yes, it is small · Stakes: a week of delay · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
PARTS = (("Question", "whether to ship the change"), ("Recommendation", "yes"), ("Now", "today the nightly run takes 9 minutes"), ("After", "it ends in 40 seconds"),
         ("Risk", "a slow first night"), ("How to check", "open the page"), ("First said", "in his message"))


def brief_text(i):
    """About 2,000 characters in the seven labeled parts, the same text for each item bar its number."""
    lines = [f"{label}: {said} for item {i}. " + ("word " * 60).strip() for label, said in PARTS]
    return "\n".join(lines)[:2000]


rng = random.Random(1780)
decisions = []
for i in range(1, N_ITEMS + 1):
    deciding = i % 2 == 0                                   # 750 decisions, 750 plain work items
    meta = {"owner": OWNER, "project": "projects/alpha", "next": "nextword step"}
    if deciding: meta.update(needs=["decision"], ask=ASK, options=OPTS)
    if deciding and len(decisions) < N_BRIEF: meta["brief"] = brief_text(i)
    if deciding: decisions.append(f"a{i}")
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item number {i}", "description": "\n".join(f"- point {k} of the background" for k in range(6)),
                                                     "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": meta}))
(T / "store/next-id").write_text(str(N_ITEMS + 1)); (T / "store/anchors.json").write_text("{}")

import logging
logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import render as ui_render
try: from stackshot.web.ui import brief as ui_brief      # a tree before the panel has none: only the home build is measured there
except ImportError: ui_brief = None
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""
STORE = T / "store"
cookie = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
fails = []


def ms(f, n=1):
    out = []
    for _ in range(n):
        t0 = time.perf_counter(); f(); out.append((time.perf_counter() - t0) * 1000)
    return out


def opened(f):
    """The files under the store that f opens."""
    seen = []; real = builtins.open
    def spy(file, *a, **k):
        if str(file).startswith(str(STORE)): seen.append(str(file))
        return real(file, *a, **k)
    builtins.open = spy
    try: f()
    finally: builtins.open = real
    return len(seen)


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookie)
        r = c.get(path, follow_redirects=False)
        if r.status_code != 200: fails.append(f"GET {path}: {r.status_code}")      # every request, the timed ones too: a refusal's time is not the page's
        return r
    restore_mode = _env.sign_in("oauth")
    home = ms(lambda: get("/"), N_HOME)      # first, so the first run is the page built from the store as the server finds it
    shown = rng.sample(decisions, N_PANEL)
    if ui_brief is None:
        print(f"home build (GET /, {N_HOME} runs): first (cold) {home[0]:.1f} ms, then median {statistics.median(home[1:]):.1f} ms (no panel in this tree)")
        for f in fails: print("FAIL " + f)
        sys.stdout.flush(); os._exit(1 if fails else 0)
    r = get(f"/items/{decisions[0]}/brief")
    if r.status_code != 200 or "<article" not in r.text: fails.append(f"the panel did not draw: {r.status_code}")
    with_brief = sum(1 for g in shown if 'class="bbrief"' in get(f"/items/{g}/brief").text)
    if not with_brief: fails.append(f"none of {N_PANEL} panels drew a brief block")
    panel = sorted(ms(lambda g=g: get(f"/items/{g}/brief"))[0] for g in shown)
    board = ms(lambda: ui_render.Board(str(STORE)), 5)
    b = ui_render.Board(str(STORE))
    draw = sorted(ms(lambda g=g: ui_brief.article(b, g, None), 1)[0] for g in shown)
    files = opened(lambda: ui_brief.article(b, shown[0], None))
    restore_mode()
p95 = panel[min(len(panel) - 1, int(len(panel) * 0.95))]
print(f"items {N_ITEMS}, decisions {len(decisions)}, with a brief {N_BRIEF}; panels drawn {N_PANEL}, of them with a brief block {with_brief}")
print(f"panel route (GET /items/<key>/brief): median {statistics.median(panel):.1f} ms, p95 {p95:.1f} ms")
print(f"  board read alone (Board(store)): median {statistics.median(board):.1f} ms; drawing alone (article on a read board): median {statistics.median(draw):.2f} ms, p95 {draw[min(len(draw) - 1, int(len(draw) * 0.95))]:.2f} ms")
print(f"home build (GET /, {N_HOME} runs): first (cold) {home[0]:.1f} ms, then median {statistics.median(home[1:]):.1f} ms (the page is cached after the first)")
print(f"store files opened by one drawing on a read board: {files}")
for f in fails: print("FAIL " + f)
print("ok: brief perf probe" if not fails else "FAILED: brief perf probe"); sys.stdout.flush(); os._exit(1 if fails else 0)
