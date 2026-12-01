"""Probe and check for what the home panel's fetch (GET /items/<key>/brief with Sec-Fetch-Dest: empty) reads from the store's git.

The panel draws the item's article alone: the History and Comments of the item page are never in it. The page they come from (Board.item_html) built them for the panel too, and
reading them is `git log --follow` over the whole store plus `git cat-file --batch` of every version of the item, for an item not read since the server started (a second over about 40,000
commits). This suite builds a store of 1,000 items in a git repository with 3,000 commits and checks, on the panel route:

  1. the panel reads nothing from the store's git: no whole-history read (item_history.CALLS) and no call of Board.item_log;
  2. the panel's HTML for 24 items (decisions, plain items, a closed one) is byte-identical to the HTML drawn with Board.PANEL_READS_LOG on (the History read first, as the page drew it before): the read has no say in the article;
  3. the first view of 40 items answers within the bound below (median, each item's first view, the server's history cache empty). The bound is derived, not guessed: the same probe on the tree before
     this change measured a median of 144 ms per first view on the fixture here (p95 180 ms; git log --follow over 3,000 commits) against 26 ms after (p95 46 ms), in the same kind of run, so 70 ms
     sits between the two with 2.7 times the margin over the after median. Run the probe with PROBE=1 to print the numbers.

    tests/run-suite panel_history_check        → exit 0 / 1"""
import json, os, pathlib, random, re, statistics, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="panelhist-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
EMAIL = "oliver@example.org"
N_ITEMS, N_VERSIONS, N_TIMED, N_SAME = 1000, 3, 40, 24
BOUND_MS = 70.0

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml = _instance.set_emails(toml, [EMAIL])
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: whether to ship the change · Recommend: yes, it is small · Stakes: a week of delay · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]


def item(i: int, v: int) -> dict:
    """Version v of item i (the last one is the file on disk): the same fields, a different `next` and `updated`."""
    meta = {"owner": OWNER, "project": "projects/alpha", "next": f"nextword step {v} of item {i}"}
    status = "open"
    if i % 2 == 0: meta.update(needs=["decision"], ask=ASK, options=OPTS)
    if i % 10 == 0 and v == N_VERSIONS - 1: status = "completed"
    return {"id": str(i), "subject": f"[home] item number {i}", "description": "\n".join(f"- point {k} of the background" for k in range(6)), "status": status,
            "updated": now - 3600 + v, "state_updated": now - 3600 + v, "confirmed": now - 3600 + v, "metadata": meta}


def git(*a, inp=None):
    return subprocess.run(["git", "-C", tmp, *a], input=inp, capture_output=True, check=True)


git("init", "-q", "-b", "main")
stream = []
for v in range(N_VERSIONS):
    for i in range(1, N_ITEMS + 1):
        body = json.dumps(item(i, v), indent=1).encode()
        stream += [b"commit refs/heads/main\ncommitter t <t@example.org> %d +0000\ndata 1\nc\n" % (int(now) - 10000 + v * N_ITEMS + i),
                   b"M 100644 inline store/a/%d.json\ndata %d\n" % (i, len(body)), body, b"\n"]
git("fast-import", "--quiet", inp=b"".join(stream))
for i in range(1, N_ITEMS + 1): (T / f"store/a/{i}.json").write_text(json.dumps(item(i, N_VERSIONS - 1), indent=1))
(T / "store/next-id").write_text(str(N_ITEMS + 1)); (T / "store/anchors.json").write_text("{}")
git("add", "-A"); git("-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "-m", "files", "--allow-empty")

import logging
logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.web import server, item_history as ihist
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import render as ui_render
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
cookie = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
fails = []
PANEL = {"Sec-Fetch-Dest": "empty"}


def check(ok, what):
    if not ok: fails.append(what)


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path, headers=None):
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookie)
        return c.get(path, headers=headers or {}, follow_redirects=False)
    mode = _signin._auth_mode; _signin._auth_mode = lambda: "oauth"
    rng = random.Random(2156)
    ids = rng.sample(range(1, N_ITEMS + 1), N_TIMED + N_SAME)
    timed, same = ids[:N_TIMED], ids[N_TIMED:]
    same[:3] = [2, 3, 10]                                      # a decision, a plain item, a closed one

    # 1 + 3: the first view of each item, the history cache empty
    ihist._CACHE.clear(); ihist.CALLS["log"] = 0
    item_log_calls = []; real_log = ui_render.Board.item_log
    ui_render.Board.item_log = lambda self, *a, **k: (item_log_calls.append(1), real_log(self, *a, **k))[1]
    ms = []
    for i in timed:
        t0 = time.perf_counter(); r = get(f"/items/a{i}/brief", PANEL); ms.append((time.perf_counter() - t0) * 1000)
        check(r.status_code == 200 and "<article" in r.text and "<html" not in r.text, f"item a{i}: the panel did not draw ({r.status_code})")
    check(ihist.CALLS["log"] == 0 and not item_log_calls, f"the panel read the store's git: {ihist.CALLS['log']} whole-history reads, {len(item_log_calls)} item_log calls")
    med = statistics.median(ms)
    if os.environ.get("PROBE"): print(f"first view of {N_TIMED} items: median {med:.1f} ms, p95 {sorted(ms)[int(N_TIMED * .95)]:.1f} ms, max {max(ms):.1f} ms; bound {BOUND_MS} ms; log reads {ihist.CALLS['log']}")
    check(med <= BOUND_MS, f"first view of an item: median {med:.1f} ms, over the bound {BOUND_MS} ms")
    ui_render.Board.item_log = real_log

    # 2: the article with the History read first, as the page drew it before, against the panel as it is now
    for i in same:
        new = get(f"/items/a{i}/brief", PANEL).text
        ui_render.Board.PANEL_READS_LOG = True      # the panel as the page drew it before: the History read, then everything else
        try: old = get(f"/items/a{i}/brief", PANEL).text
        finally: ui_render.Board.PANEL_READS_LOG = False
        check(new == old, f"item a{i}: the panel's HTML is not the one drawn with the History read")
    check(get("/items/a2/brief", PANEL).text.count("<article") == 1, "the panel is not one article")
    _signin._auth_mode = mode

for f in fails: print("FAIL " + f)
print("ok: panel history check" if not fails else "FAILED: panel history check"); sys.stdout.flush(); os._exit(1 if fails else 0)
