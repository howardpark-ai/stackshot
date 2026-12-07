"""Scenario test for an item whose own next line says it waits (model/said_wait.py): the board counts it under Waiting, with the line as the wait's name, and never on an agent; and an item whose
release runs is under Queued for release whether it read on an agent or waiting (ui/render_home.py home_lists, state_kind). Fixture items in a temporary store, a fixed clock, no network, no message sent.

  1  the reading (said_wait.said / overlay): a next line that waits for, waits on, is waiting on or for, or is until a thing merges or after one releases reads as a wait and is named by the line (the `<name>: `
     opener cut, long lines shortened); a negation, a code span, a plain action and a line for the owner pass; the first next line decides
  2  the home page: such an item is under Waiting, not On agent, the wait is named on its row, the count follows; a plain item stays On agent; an item on the owner's move is not touched; nothing is written to the item
  3  the model line, board.md and the items sheet's list word (client_reads._item_list) say waiting for it too
  4  Queued for release: an item whose release runs and reads on an agent, or reads waiting (its next line says so), is in that list only, and its row names its mover; an item that is not in the queue stays where it was;
     the state kind of its row is the release's; an item on another member's move is not taken out of Waiting

    tests/run-suite said_wait        → exit 0 / 1"""
import datetime, json, os, re, sys, pathlib, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="saidwait-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
ZONE = datetime.timezone(datetime.timedelta(hours=9))
NOW = datetime.datetime(2026, 11, 12, 11, 48, tzinfo=ZONE); now = NOW.timestamp()
H = 3600.0
S1, S2 = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({S1: {"name": "front-a", "machine": "a", "seen": now, "url": ""}, S2: {"name": "worker-a", "machine": "a", "seen": now, "url": ""}}))
PAGES = {"projects/demo": {"title": "Demo", "name": "Demo", "org": "work", "tags": [], "type": "project", "session": S1, "status": "active", "board": [], "board_open": 0, "agents": {"front-a": "builds"}}}
(T / "store/projects.json").write_text(json.dumps({"pages": PAGES}))
(T / "brain/projects/demo.md").write_text("---\ntitle: demo\n---\n\n# demo\n")
(T / "store/next-id").write_text("900")
ASK = "Decide: ship the thing? · Recommend: yes · Stakes: low · By: Fri"


def item(i, nxt, **meta):
    """An open item on worker-a (the mover), idle for three hours."""
    meta = {"owner": S2, "next": nxt, "needs": ["worker-a"], "project": "projects/demo", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item {i}", "description": "A fixture item.", "status": "open", "updated": now - 3 * H,
                                                    "state_updated": now - 3 * H, "confirmed": now - 3 * H, "metadata": meta}))


item(1, "worker-a: build the thing")                                                         # plain work: stays on an agent
item(2, "worker-a: waiting for the release of PR 12")                                        # waits
item(3, "worker-a: this item waits for the freeze to end")                                   # waits (waits for)
item(4, "worker-a: merge it after PR 12 releases")                                         # waits (after … releases)
item(5, "worker-a: hold it until the PR merges")                                             # waits (until … merges)
item(6, "worker-a: no need to wait for CI, merge now")                                       # a negation: work
item(7, "worker-a: run `waits for` in the test")                                             # a code span: work
item(8, "Oliver: waiting for the vendor's answer", needs=["decision"], ask=ASK, owner=S1)    # the owner's move: not the board's reading to change
item(9, "worker-a: waiting for the release of PR 12", wait_kind="event", wait_event="pr_released #12", until="2026-11-20", hold=True)      # a stored wait: as it was
item(10, "worker-a: build the thing")                                                        # plain work, its release runs
item(11, "worker-a: waiting for the release of PR 13")                                       # waits, and its release runs
item(12, "worker-a: waiting for the release of PR 14, " + "a very long line " * 12)          # a long line: shortened
item(14, "worker-a: waiting for the release of PR 16", owner="", needs=[], wait_kind="event", wait_event="pr_released #16", until="2026-11-20", hold=True)      # a stored wait with no mover, its release runs
item(13, "worker-a: build the thing\nworker-a: waiting for the release of PR 15")      # the second line is not the immediate step
BEFORE = {p.name: p.read_bytes() for p in (T / "store/a").glob("*.json")}

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
logging.disable(logging.INFO)
from stackshot.web import server, home, wiring, i18n      # noqa: F401  (the server installs the hooks the items sheet reads)
from stackshot.web import render as MD
from stackshot.web.ui import render as UI
from stackshot.model import said_wait as SW, model as MODEL
from stackshot.service import client_reads as client_reads_svc

def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def board(md=False, rel=()):
    b = (MD if md else UI).Board(str(T / "store"), now=NOW)
    b.provision = [("home-box", True)]
    b._rel_ids = {f"a{i}" for i in rel}
    return b
def lists_of(b): return {w: sorted(int(r["gid"][1:]) for r, _m in ps) for w, ps in (b.home_lists() if hasattr(b, "home_lists") else b.home_pairs()).items()}

# ================================================================ 1. the reading
def said(i): return SW.said({**rd(i), "gid": f"a{i}"})
check("1 a next line that waits is read and named by the line without its `<name>: ` opener", said(2) == "waiting for the release of PR 12" and said(3) == "this item waits for the freeze to end", (said(2), said(3)))
check("1 …until … merges and after … releases", said(4) == "merge it after PR 12 releases" and said(5) == "hold it until the PR merges", (said(4), said(5)))
check("1 a negation, a code span and a plain action pass", said(1) == said(6) == said(7) == "", (said(1), said(6), said(7)))
check("1 a long line is shortened", 0 < len(said(12)) <= SW.NAME_MAX and said(12).endswith("…") and said(12).startswith("waiting for the release of PR 14"), said(12))
check("1 the first next line decides: a later line that waits does not", said(13) == "", said(13))
check("1 an item with no next and no step is not read", SW.said({"gid": "a99", "metadata": {}}) == "" and SW.said({"gid": "a99"}) == "", None)
LINES = ("waits for PR 12", "this item waits for the freeze", "PR 12 waits for the freeze", "waiting on Robin", "waiting for CI", "until the PR merges", "after PR 12 releases", "after the PR is released", "until the release releases", "after PR 12 merges", "until PR 12 merges", "blocked on the release", "waits for the PR", "waiting on PR 12 to merge", "once it lands", "until acme/widget#12 is merged")
check("1 the phrases the board and the save check share", all(SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}}) for x in LINES), [x for x in LINES if not SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}})])
NOT = ("ship the fix", "check whether the test waits for the lock", "the job waits for a lock", "merge it and release it", "run the release script", "no waiting for a slot", "after review, merge", "until true is a shell loop",
       "fix the loop that waits for input", "add a test that waits for the timer", "make sure it waits for the lock", "after the refactor make sure the mutex releases on error", "run the job until the lock releases")
check("1 plain steps and look-alikes pass", not any(SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}}) for x in NOT), [x for x in NOT if SW.said({"gid": "a99", "metadata": {"next": f"worker-a: {x}"}})])

# ================================================================ 2. the home page
b = board()
L = lists_of(b)
WAITS, PLAIN = {2, 3, 4, 5, 12}, {1, 6, 7, 10, 13}
check("2 every item whose line waits is under Waiting and none is on an agent", WAITS <= set(L["waiting"]) and not (WAITS & set(L["agents"])), L)
check("2 a plain item, a negation and a code span stay on an agent", PLAIN <= set(L["agents"]), L)
check("2 an item on the owner's move is not moved, and a stored wait stays a wait", 8 in L["your-move"] and 9 in L["waiting"] and 9 not in L["agents"], L)
pair = {int(r["gid"][1:]): (r, m) for ps in b.home_lists().values() for r, m in ps}
r2, m2 = pair[2]
check("2 the wait is named on the row", "waiting for the release of PR 12" in b.home_wait(r2, m2) and "waiting for the release of PR 12" in b.home_row(r2, m2, "waiting", named=True), b.home_wait(r2, m2))
check("2 the mover is kept for when the wait ends", m2.state == MODEL.WAITING and m2.wait.said and m2.wait.mover == "worker-a" and m2.wait.event == "waiting for the release of PR 12", m2)
check("2 the count cards follow", len(b.home_lists()["agents"]) == len(PLAIN) and len(b.home_lists()["waiting"]) == len(WAITS) + 3, {k: len(v) for k, v in b.home_lists().items()})
check("2 nothing is written to an item", {p.name: p.read_bytes() for p in (T / "store/a").glob("*.json")} == BEFORE, None)

# ================================================================ 3. the other readers
check("3 the model line says it", MODEL.words(m2).startswith("model: waiting on what its next line says (waiting for the release of PR 12)") and "mover worker-a" in MODEL.words(m2), MODEL.words(m2))
check("3 the wait's words (board.md, the brief) are the line", home.wait_words(m2) == "waiting for the release of PR 12" and home.wait_phrase(m2, "on") == "on waiting for the release of PR 12", (home.wait_words(m2), home.wait_phrase(m2, "on")))
bm = board(md=True)
Lm = lists_of(bm)
check("3 board.md lists it under waiting too", WAITS <= set(Lm["waiting"]) and PLAIN <= set(Lm["agents"]), Lm)
check("3 the items sheet's list word is waiting for it and agents for a plain item", client_reads_svc._item_list({**rd(2), "gid": "a2"}) == home.WAITING and client_reads_svc._item_list({**rd(1), "gid": "a1"}) == home.AGENTS
      and client_reads_svc._item_list({**rd(8), "gid": "a8"}) == home.YOUR_MOVE, (client_reads_svc._item_list({**rd(2), "gid": "a2"}),))

# ================================================================ 4. Queued for release
bq = board(rel=(10, 11, 8, 14))
Lq = lists_of(bq)
check("4 an item on an agent whose release runs is Queued for release only", 10 in Lq["release"] and 10 not in Lq["agents"] and 10 not in Lq["waiting"], Lq)
check("4 an item that read waiting and whose release runs is Queued for release only, never Waiting nor On agent", 11 in Lq["release"] and 11 not in Lq["waiting"] and 11 not in Lq["agents"], Lq)
check("4 an item that is not in the queue stays where it was", 2 in Lq["waiting"] and 1 in Lq["agents"] and 9 in Lq["waiting"], Lq)
check("4 the owner's move is not taken into the queue", 8 in Lq["your-move"] and 8 not in Lq["release"], Lq)
pq = {int(r["gid"][1:]): (r, m) for ps in bq.home_lists().values() for r, m in ps}
r11, m11 = pq[11]
html = bq.home_row(r11, m11, "release", named=True)
check("4 the row of a waiting item in the queue names its mover", "worker-a" in html and "no mover" not in html.lower(), html[:600])
r14, m14 = pq[14]
h14 = bq.home_row(r14, m14, "release", named=True)
check("4 an item with no mover in the queue is under Queued for release and its row is not blank (its project's front agent, or the dim no-mover word)", 14 in Lq["release"] and 14 not in Lq["waiting"] and re.search(r'class="ir-who"><span class="hwho[^"]*">[^<]+<', h14), h14[:600])
check("4 the state kind of such an item is the release's, of a plain waiting one the wait's", bq.state_kind(rd(11) | {"gid": "a11"}) == bq.state_kind(rd(10) | {"gid": "a10"}) and bq.state_kind(rd(2) | {"gid": "a2"}) != bq.state_kind(rd(11) | {"gid": "a11"}), (bq.state_kind(rd(11) | {"gid": "a11"}), bq.state_kind(rd(2) | {"gid": "a2"})))
check("4 with no release running the lists are the same as without the rule", lists_of(board())["release"] == [], lists_of(board())["release"])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
