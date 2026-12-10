"""Scenario test for anchor-hub and the release lookup across boards: a pull request bound to an item that lives only on a second board (stackshot-dev) was never polled, and a release
log said "no open item has a release step" for an item of that board. The boards here are real folders in a temp dir (each with its own stackshot.toml, store, state, anchors.json, projects.json, items);
GitHub is the only fake (an event is reported to the hub by hand), and the board servers the release lookup asks are two small local HTTP servers that record the token each was asked with.

Covers: a binding that only the second board holds is read and its notice goes to that board (its routing log, its queue), nothing to this board's; a binding of this board still goes to this
board alone; an anchor both boards hold is two bindings, each notified once to its own board, each with its own debounce; a board whose files cannot be read (a broken toml, no store) is skipped with one
log line and the others are read; a board that cannot be read once keeps the routes of its last good read; the release lookup finds the second board's item with its own token and names the board, and a board
that cannot be asked is one "skipped" line and never changes the answer.

    tests/run-suite anchor_boards        → exit 0 / 1"""
import contextlib, shutil, http.server, io, json, logging, os, re, sys, threading
import _scratch, _instance
from pathlib import Path
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
tmp = _scratch.mkdtemp(prefix="boardstest-"); T = Path(tmp)         # removed (and locked while this runs) by _scratch
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()          # nothing of the host's: not its panes' registry, not its boards folder
BASE = _instance.apply(_instance.base_toml())
BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in BASE


def toml_of(root: Path, extra: str = "") -> str:
    t = BASE
    for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    return t + extra


S, A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
for d in ("fleet/a",): (T / d).mkdir(parents=True)
(T / "fleet/a/sessions.json").write_text(json.dumps({S: {"name": "work-osprey", "machine": "a", "url": "", "seen": "x"}, A: {"name": "work-osprey-main", "machine": "a", "url": "", "seen": "x"},
                                                      B: {"name": "home-beta", "machine": "a", "url": "", "seen": "x"}}))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
page = lambda name, sess: {"title": name, "name": name, "org": "home", "tags": [], "type": "project", "name_line": sess, "agents": {sess + "-main": "talks"}, "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": f"https://example.invalid/{name}"}


def make_board(root: Path, keeper: str, owner: str, urls: list[str], toml_extra: str = "", n_items: int = 1) -> Path:
    """A board's folder: its stackshot.toml, store (projects.json, one open item per url, anchors.json), state."""
    for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo"): (root / d).mkdir(parents=True, exist_ok=True)
    (root / "stackshot.toml").write_text(toml_of(root, toml_extra), encoding="utf-8")
    (root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page("Alpha", keeper)}}))
    (root / "store/next-id").write_text("10")
    for i, _u in enumerate(urls, 1):
        (root / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "A thing. It lives here. Done when done.", "status": "open",
                                                              "metadata": {"owner": owner, "project": "projects/alpha"}, "updated": 1.0}))
    (root / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": None, "added": 1, "by": "t"} for u in urls]}))
    return root


PR = lambda n: f"https://github.com/acme/widgets/pull/{n}"
AN = lambda n: f"github:acme/widgets#{n}"
MAIN_ONLY, DEV_ONLY, BOTH = 1, 2, 3
main_root = make_board(T / "main", "work-osprey", A, [PR(MAIN_ONLY), PR(BOTH)], f'\n[board_create]\nboards_dir = "{T / "boards"}"\n')
dev_root = make_board(T / "boards/dev", "home-beta", B, [PR(DEV_ONLY), PR(BOTH)])
(T / "boards/nostore").mkdir(parents=True); (T / "boards/nostore/stackshot.toml").write_text(toml_of(T / "boards/nostore").replace(str(T / "boards/nostore/store"), str(T / "boards/nostore/missing")))
(T / "boards/garbled").mkdir(parents=True); (T / "boards/garbled/stackshot.toml").write_text("[paths\nstore = ")
(T / "boards/notaboard").mkdir(parents=True); (T / "boards/notaboard/notes.txt").write_text("no stackshot.toml here")
os.environ.update(STACKSHOT_CONFIG=str(main_root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"))
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS"): os.environ.pop(k, None)
sys.path.insert(0, STACK)

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


from stackshot.anchors.anchorhub import core
from stackshot.router import routing
logs: list[str] = []
class Grab(logging.Handler):
    def emit(self, r): logs.append(r.getMessage())
core.log.addHandler(Grab()); core.log.setLevel(logging.INFO)

hub = core.Hub(); hub.flush_queues = lambda: None
hub.rescan()
dev_state, main_state = dev_root / "state", main_root / "state"
queued = lambda st: sorted(p.name for p in (st / "anchor-hub/queue").glob("*.jsonl")) if (st / "anchor-hub/queue").is_dir() else []
rlog = lambda st, a: [json.loads(x) for f in (st / "routing").glob("*.jsonl") for x in f.read_text().splitlines() if f.is_file() and json.loads(x).get("anchor") == a and "kind" in json.loads(x)] if (st / "routing").is_dir() else []
def ev(n, text="pushed"): hub.event(AN(n), {"title": f"PR {n}", "who": "Dana", "text": text, "url": PR(n), "ts": "1"}, kind="github")

# ---- 1. the boards are read: this one and the second, the unreadable ones skipped with a line each
check("both boards' anchors are watched (the union)", {AN(MAIN_ONLY), AN(DEV_ONLY), AN(BOTH)} <= set(hub.bindings), sorted(hub.bindings))
check("the dev-only anchor is bound on the dev board and not on this board", AN(DEV_ONLY) in hub.board_bindings.get("dev", {}) and AN(DEV_ONLY) not in (hub.main_bindings or {}), (hub.board_bindings, hub.main_bindings))
check("this board's anchors are this board's", AN(MAIN_ONLY) in (hub.main_bindings or {}) and AN(MAIN_ONLY) not in hub.board_bindings.get("dev", {}), hub.main_bindings)
check("the board with no store is skipped with a log line naming it and why", any("board nostore skipped" in x and "missing" in x for x in logs), logs)
check("the board with a broken toml is skipped with a log line", any("board garbled skipped" in x for x in logs), logs)
check("a folder with no stackshot.toml is no board and is not mentioned", not any("notaboard" in x for x in logs) and set(hub.board_bindings) == {"dev"}, (logs, list(hub.board_bindings)))

# ---- 2. a dev-only binding is polled and its notice goes to the dev board
ev(DEV_ONLY)
check("dev-only: the notice is queued in the dev board's own state (its anchor-hub queue)", queued(dev_state) and not queued(main_state), (queued(dev_state), queued(main_state)))
check("dev-only: the notice is in the dev board's routing log, none in this board's", len(rlog(dev_state, AN(DEV_ONLY))) == 1 and not rlog(main_state, AN(DEV_ONLY)), (rlog(dev_state, AN(DEV_ONLY)), rlog(main_state, AN(DEV_ONLY))))
check("dev-only: the routing line is the dev project's, addressed to the dev keeper", rlog(dev_state, AN(DEV_ONLY))[0]["to"] == B or rlog(dev_state, AN(DEV_ONLY))[0]["to"] in hub.board_bindings["dev"][AN(DEV_ONLY)], rlog(dev_state, AN(DEV_ONLY)))
check("dev-only: the status says which board it went to", hub.status["last_notice"].get("board") == "dev", hub.status["last_notice"])

# ---- 3. a main binding still goes to main
q_dev = list(queued(dev_state))
ev(MAIN_ONLY)
check("main: the notice is in this board's routing log, none in the dev board's, and nothing new queued for the dev board", len(rlog(main_state, AN(MAIN_ONLY))) == 1 and not rlog(dev_state, AN(MAIN_ONLY)) and queued(dev_state) == q_dev, (rlog(main_state, AN(MAIN_ONLY)), queued(dev_state)))
check("main: it is ruled as ever (held for this board's live router: a board's keeper is never told twice)", rlog(main_state, AN(MAIN_ONLY))[0].get("live") is True and hub.status["last_notice"].get("board") == "dev", rlog(main_state, AN(MAIN_ONLY)))

# ---- 4. an anchor on both boards stays separate: one notice to each, each with its own debounce
ev(BOTH, "first")
check("both: one notice in each board's routing log", len(rlog(main_state, AN(BOTH))) == 1 and len(rlog(dev_state, AN(BOTH))) == 1, (rlog(main_state, AN(BOTH)), rlog(dev_state, AN(BOTH))))
check("both: each board's notice is for that board's keeper (they differ)", rlog(main_state, AN(BOTH))[0]["to"] != rlog(dev_state, AN(BOTH))[0]["to"], (rlog(main_state, AN(BOTH)), rlog(dev_state, AN(BOTH))))
keys = sorted(k for k in hub.pending if k[0] == AN(BOTH))
check("both: two pending entries, one per board (a second event folds into each, never into the other's)", len(keys) == 2 and {len(k) for k in keys} == {2, 3} and any(k[-1] == "dev" for k in keys), keys)
ev(BOTH, "second")
check("both: the second event counted once in each", sorted(p["count"] for k, p in hub.pending.items() if k[0] == AN(BOTH)) == [1, 1], {k: p["count"] for k, p in hub.pending.items()})
for k in list(hub.pending):
    hub.pending[k]["last_at"] = hub.pending[k]["first"] = 0.0            # the window is over
hub.tick()
check("both: the follow-up of each goes to its own board (two notices in each log: the first and the follow-up)", len(rlog(main_state, AN(BOTH))) == 2 and len(rlog(dev_state, AN(BOTH))) == 2, (len(rlog(main_state, AN(BOTH))), len(rlog(dev_state, AN(BOTH)))))

# ---- 5. a board that cannot be read keeps the routes of its last good read; the others go on
real_read = core._read_routes
def bad(b):
    if b.name == "dev": raise RuntimeError("the child failed")
    return real_read(b)
core._read_routes = bad; core._PULLED["dev"]["at"] = 0
logs.clear(); b2 = core.load_bindings()
check("a failed read of one board: its last bindings stay (a read position is not dropped for a minute's failure)", AN(DEV_ONLY) in b2 and AN(DEV_ONLY) in core._BOARD_BINDINGS["dev"], core._BOARD_BINDINGS)
check("…it is said once, naming the board and the reason, and this board is read as ever", any("board dev skipped" in x and "the child failed" in x for x in logs) and AN(MAIN_ONLY) in core._MAIN_BINDINGS, logs)
core._read_routes = real_read

# ---- 6. the release lookup: the dev board's item is found, with the dev board's own token, and named
class Srv(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); self.rfile.read(n)
        self.server.asked.append((self.path, self.headers.get("Authorization")))
        body = json.dumps(self.server.answer).encode()
        self.send_response(self.server.status); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
def serve(answer):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Srv); s.answer = answer; s.status = 200; s.asked = []
    threading.Thread(target=s.serve_forever, daemon=True).start(); return s
def give(root: Path, srv, token: str):
    (root / "secrets").mkdir(parents=True, exist_ok=True)
    (root / "secrets/client.token").write_text(token + "\n"); (root / "secrets/client.url").write_text(f"http://127.0.0.1:{srv.server_address[1]}\n")
main_srv = serve({"items": [], "pr": PR(7)})
dev_srv = serve({"items": [{"ref": "PR #7", "pr": 7, "item": "s9", "kind": "pr_live", "action": "closed", "reason": "released", "subject": "[home] ship it"}], "pr": PR(7)})
give(main_root, main_srv, "main-token")
pull = dev_root / "puller"; (pull).mkdir(exist_ok=True)
(pull / "stackshot.toml").write_text(f'[paths]\nsecrets = "{pull / "secrets"}"\nstate = "{pull / "state"}"\n[client]\nself_update = false\n')
give(pull, dev_srv, "dev-token")
from stackshot.fleet import client
def run_released():
    out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = client.released(["--pr", PR(7), "--sha", "abc"])
    return rc, out.getvalue()
rc, said = run_released()
check("release: the dev board's item is found and its line names the board", rc == 0 and "stackshot: [dev] PR #7: closed s9" in said and "no open item has a release step" not in said, (rc, said))
check("release: each board was asked once, with its own token (this board's never reaches the other)", main_srv.asked == [("/client/released", "Bearer main-token")] and dev_srv.asked == [("/client/released", "Bearer dev-token")], (main_srv.asked, dev_srv.asked))
check("release: the unreadable boards are lines, not failures", "board nostore skipped" in said and "board garbled skipped" in said, said)
dev_srv.answer = {"items": [], "pr": PR(7)}
rc, said = run_released()
check("release: no item on any board: the old line, and the boards it looked on", rc == 0 and f"no open item has a release step for PR {PR(7)} (looked on: main, dev)" in said, (rc, said))
refusal = f"Refused: --pr takes a pull request URL of this repository (example-org/board-tool) or of a repository in [released.repos] (none is configured): https://github.com/<owner>/<repo>/pull/<n>, got '{PR(7)}'"
dev_srv.status, dev_srv.answer = 400, {"error": refusal}
rc, said = run_released()
check("release: a board that refuses is skipped with its server's own reason, whole", rc == 0 and f"board dev skipped: [400] {refusal}" in said, (rc, said))
dev_srv.status, dev_srv.answer = 200, {"items": [], "pr": PR(7)}
# a board folder that holds only puller/stackshot.toml (the agents box: no stackshot.toml, no store) is asked by the release lookup and by nothing else
from stackshot.core import boards as _boards
(T / "boards/pullonly").mkdir(); po_srv = serve({"items": [{"ref": "PR #7", "pr": 7, "item": "s11", "kind": "pr_live", "action": "ticked", "reason": "released", "subject": "[home] pull only"}], "pr": PR(7)})
po_pull = T / "boards/pullonly/puller"; po_pull.mkdir()
(po_pull / "stackshot.toml").write_text(f'[paths]\nsecrets = "{po_pull / "secrets"}"\nstate = "{po_pull / "state"}"\n[client]\nself_update = false\n')
give(po_pull, po_srv, "po-token")
check("boards.listing: a folder with only puller/stackshot.toml is no board for the other readers (anchor-hub)", "pullonly" not in [b.name for b in _boards.listing()[0]] and "pullonly" not in [n for n, _ in _boards.listing()[1]], _boards.listing())
lb = {b.name: b for b in _boards.listing(client_only=True)[0]}
check("boards.listing(client_only=True): it is listed with its puller config and no store or state; the other boards are listed as before", "pullonly" in lb and lb["pullonly"].store is None and lb["pullonly"].state is None
      and lb["pullonly"].client_config == str(po_pull / "stackshot.toml") and lb["dev"].store is not None and [b.name for b in _boards.listing()[0]] == [b.name for b in _boards.listing(client_only=True)[0] if b.name != "pullonly"], lb.keys())
dev_srv.asked.clear()
rc, said = run_released()
check("release: the client-only board's item is found, its line names the board, it was asked with its own token", rc == 0 and "stackshot: [pullonly] PR #7: ticked the release step of s11" in said and po_srv.asked == [("/client/released", "Bearer po-token")], (rc, said, po_srv.asked))
bp = T / "boards/badpull/puller"; bp.mkdir(parents=True); (bp / "stackshot.toml").write_text("[client\nurl = ")
rc, said = run_released()
check("release: a board whose puller toml does not parse is one skipped line naming it, the other boards are still asked and the exit stays 0",
      rc == 0 and sum("board badpull skipped" in x for x in said.splitlines()) == 1 and "[pullonly] PR #7" in said, (rc, said))
shutil.rmtree(T / "boards/badpull")
po_srv.shutdown(); po_srv.server_close()
rc, said = run_released()
check("release: that board down is a skipped line, and the 'no item' line names it among the boards not asked", rc == 0 and "board pullonly skipped" in said and "(looked on: main, dev)" in said and "(not asked: " in said and "pullonly" in said.split("(not asked: ")[-1], (rc, said))
dev_srv.shutdown(); dev_srv.server_close()
rc, said = run_released()
check("release: a board that cannot be reached is one skipped line, the exit stays 0", rc == 0 and "board dev skipped" in said and "no open item has a release step" in said, (rc, said))
check("release: only main answered and boards were not asked: the line still says where it looked and what it did not ask", "(looked on: main)" in said and "dev" in said.split("(not asked: ")[-1] and "nostore" in said.split("(not asked: ")[-1], said)
main_srv.shutdown(); main_srv.server_close()

# ---- 7. a board that read fine and then breaks, or is removed: its routes go, nothing of its is delivered through this board (real folders, no patched reader)
import shutil
TMPA, TMPB = 4, 5
for nm, n in (("brk", TMPA), ("gone", TMPB)): make_board(T / f"boards/{nm}", "home-beta", B, [PR(n)])
hub.rescan()
check("a new board is read: its anchor is bound on it", AN(TMPA) in hub.board_bindings.get("brk", {}) and AN(TMPB) in hub.board_bindings.get("gone", {}), hub.board_bindings.keys())
(T / "boards/brk/stackshot.toml").write_text("[paths\nstore = ")        # its toml breaks after a good read
shutil.rmtree(T / "boards/gone")                                      # and the other's folder is removed
logs.clear(); hub.rescan()
check("a board whose toml broke or whose folder is gone: its routes are not kept in the bindings", AN(TMPA) not in hub.bindings and AN(TMPB) not in hub.bindings and "brk" not in hub.board_bindings and "gone" not in hub.board_bindings and not any(r.get("board") in ("brk", "gone") for v in core._ROUTES.values() for r in v), (sorted(hub.bindings), list(hub.board_bindings)))
check("…the broken one is said once and the removed one is not an error", sum("board brk skipped" in x for x in logs) == 1, logs)
logs.clear(); hub.rescan()
check("…still broken on the next rescan: not said again", not any("board brk skipped" in x for x in logs), logs)
snap = lambda st: sorted((str(p.relative_to(st)), p.stat().st_size) for p in st.rglob("*") if p.is_file() and p.name not in ("status.json", "unbound.log"))       # an unbound anchor is noted in unbound.log (as ever), and status.json is the hub's own
before_state, before_n = snap(main_state), hub.status["notices"]
ev(TMPA); ev(TMPB)
check("an event for the broken or removed board's anchor: nothing in this board's routing log, queue or inbox, nothing delivered", snap(main_state) == before_state and hub.status["notices"] == before_n and not any(k[0] in (AN(TMPA), AN(TMPB)) for k in hub.pending), (snap(main_state), hub.status["notices"], before_n))
# a notice that was already pending for the board (made before it broke) is refused by send and deliver, not sent through this board's own state
logs.clear()
hub.send(AN(TMPA), B, "notice for a board with no state", None, "x", "brk"); hub.deliver(AN(TMPA), B, "notice for a board with no state", "brk"); hub.deliver(AN(TMPA), B, "again", "brk")
check("send and deliver refuse a notice for a board with no state: nothing written to this board, nothing counted, one log line", snap(main_state) == before_state and hub.status["notices"] == before_n and sum("board brk" in x and "not delivered" in x for x in logs) == 1, (logs, hub.status["notices"]))
hub.pending.clear(); n_main = len(rlog(main_state, AN(MAIN_ONLY)))
ev(MAIN_ONLY, "after the others broke")
check("this board's own notices still go through in the same run", len(rlog(main_state, AN(MAIN_ONLY))) == n_main + 1 and AN(MAIN_ONLY) in hub.main_bindings, (n_main, len(rlog(main_state, AN(MAIN_ONLY)))))

print(("FAIL " + ", ".join(fails)) if fails else f"ok anchor_boards ({len(ran)} checks)"); sys.exit(1 if fails else 0)
