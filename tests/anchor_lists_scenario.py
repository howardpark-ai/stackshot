"""Anchors on a board: the lookup across boards, the offer a reply makes and the pull URL that becomes an anchor on its own.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite anchor_lists  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_anchor_boards():
    """Scenario test for anchor-hub and the release lookup across boards: a pull request bound to an item that lives only on a second board (stackshot-dev) was never polled, and a release
log said "no open item has a release step" for an item of that board. The boards here are real folders in a temp dir (each with its own stackshot.toml, store, state, anchors.json, projects.json, items);
GitHub is the only fake (an event is reported to the hub by hand), and the board servers the release lookup asks are two small local HTTP servers that record the token each was asked with.

Covers: a binding that only the second board holds is read and its notice goes to that board (its routing log, its queue), nothing to this board's; a binding of this board still goes to this
board alone; an anchor both boards hold is two bindings, each notified once to its own board, each with its own debounce; a board whose files cannot be read (a broken toml, no store) is skipped with one
log line and the others are read; a board that cannot be read once keeps the routes of its last good read; the release lookup finds the second board's item with its own token and names the board, and a board
that cannot be asked is one "skipped" line and never changes the answer.

    tests/run-suite anchor_lists        → exit 0 / 1"""
    import contextlib, shutil, http.server, io, json, logging, os, re, sys, threading, time
    import _scratch, _instance, _stored_roles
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
        _stored_roles.backfill(root / "store")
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

    # ---- 5b. a merge: the hub logs it for this board, and each other board's merge pass must get it, for the pull requests that board anchors and no other
    import subprocess
    from stackshot.anchors import merge_log
    def merged(n, at): hub.record(AN(n), {"title": f"PR {n}", "who": "Dana", "text": "merged it", "url": PR(n), "ts": "1", "etype": "pr_merged", "meta": {"refs": ["c1"]}}, kind="github-state", at=at)
    lines = lambda st: [merge_log.normal(r) for r in merge_log.read(0, st / "merges.jsonl")[0]]
    item = dev_root / "store/a/1.json"
    item.write_text(json.dumps({**json.loads(item.read_text()), "description": f"- Ships with {PR(DEV_ONLY)}"}))
    now = time.time()
    for n, at in ((DEV_ONLY, now), (MAIN_ONLY, now), (BOTH, now - 30 * 3600)): merged(n, at)
    hub.rescan()
    check("merge: this board's log holds every merge the hub saw, as before", [r["n"] for r in lines(main_state)] == [DEV_ONLY, MAIN_ONLY, BOTH], lines(main_state))
    check("merge: the other board's log gets the merge of a pull request it anchors, not one only this board anchors, and not one older than a day", [r["n"] for r in lines(dev_state)] == [DEV_ONLY], lines(dev_state))
    check("merge: …at the time it merged, without the body's ids (the hub reads them as this board's ids)", [(r["ts"], r["refs"]) for r in lines(dev_state)] == [(round(now, 3), [])], lines(dev_state))
    hub.rescan()
    check("merge: a second pass writes nothing twice", [r["n"] for r in lines(dev_state)] == [DEV_ONLY], lines(dev_state))
    tick = subprocess.run([sys.executable, "-c", "from stackshot.web import server\nfrom stackshot.service import merge_progress as m\nprint(m._merge_progress_tick())"], capture_output=True, text=True, cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(dev_root / "stackshot.toml")})
    got = json.loads(item.read_text())["metadata"]
    check("merge: the other board's merge pass records it on its item (merged_seen, merged_at)", tick.returncode == 0 and got.get("merged_seen") == [f"acme/widgets#{DEV_ONLY}"] and got.get("merged_at") == {f"acme/widgets#{DEV_ONLY}": round(now, 3)}, (tick.stdout[-300:], tick.stderr[-900:], got))

    # ---- 5c. the other events (event_log.py): each board's log gets those of the pull requests it anchors, and no other board's
    from stackshot.anchors import event_log
    def happened(n, etype, at): hub.record(AN(n), {"title": f"PR {n}", "who": "Dana", "text": "did it", "url": PR(n), "ts": at, "etype": etype, "vouched": "ci_failed+comment", "meta": {"refs": ["c1"]}}, merge_log=False)
    events = lambda st: [event_log.normal(r) for r in merge_log.read(0, st / "events.jsonl")[0]]
    seen = lambda st: sorted((r["n"], r["kind"]) for r in events(st))
    for st in (main_state, dev_state): (st / "events.jsonl").unlink(missing_ok=True)      # the lines of 5b
    now = time.time()
    for n, etype in ((DEV_ONLY, "ci_failed"), (MAIN_ONLY, "ci_failed"), (BOTH, "comment"), (BOTH, "pr_merged")): happened(n, etype, now)
    merge_log.append({"ts": now - 30 * 3600, "repo": "acme/widgets", "n": DEV_ONLY, "kind": "comment", "refs": []}, main_state / "events.jsonl")
    hub.rescan()
    check("events: this board's log holds every event the hub saw, as before", [r["n"] for r in events(main_state)] == [DEV_ONLY, MAIN_ONLY, BOTH, BOTH, DEV_ONLY], events(main_state))
    theirs = [(DEV_ONLY, "ci_failed"), (BOTH, "comment"), (BOTH, "merged")]
    check("events: the other board's log gets the events of the pull requests it anchors, not one only this board anchors, and not one older than a day", seen(dev_state) == sorted(theirs), events(dev_state))
    check("events: …without the body's ids", all(r["refs"] == [] for r in events(dev_state)), events(dev_state))
    happened(DEV_ONLY, "comment", now + 1); hub.rescan(); hub.rescan()
    check("events: a later event of the same pull request is copied, and nothing twice", seen(dev_state) == sorted([*theirs, (DEV_ONLY, "comment")]), events(dev_state))
    third, real_bindings, real_state = T / "third", hub.board_bindings, core._board_state
    core._board_state = lambda name: third if name == "third" else real_state(name)
    hub.board_bindings = {**real_bindings, "third": {AN(MAIN_ONLY): {B}}}
    hub.share_logs(time.time())
    hub.board_bindings, core._board_state = real_bindings, real_state
    check("events: of two other boards each gets its own pull requests' events alone", seen(third) == [(MAIN_ONLY, "ci_failed")] and all(n != MAIN_ONLY for n, _ in seen(dev_state)), (events(third), events(dev_state)))
    before = json.loads(item.read_text())["metadata"].get("last_activity")
    tick = subprocess.run([sys.executable, "-c", "from stackshot.web import server\nfrom stackshot.service import event_activity as m\nprint(m._event_activity_tick())"], capture_output=True, text=True, cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(dev_root / "stackshot.toml")})
    after = json.loads(item.read_text())["metadata"].get("last_activity")
    check("events: the other board's last-activity pass records one on its item", tick.returncode == 0 and after != before and f"#{DEV_ONLY}" in str(after), (tick.stdout[-300:], tick.stderr[-900:], before, after))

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
    refusal = f"Refused: this board does not release acme/widgets: --pr takes a pull request URL of example-org/board-tool or of a repository in [released.repos] (none is configured), got '{PR(7)}'"
    old = f"Refused: --pr takes a pull request URL of this repository (no origin remote) or of a repository in [released.repos] (none is configured): https://github.com/<owner>/<repo>/pull/<n>, got '{PR(7)}'"
    dev_srv.status, dev_srv.answer = 400, {"error": refusal}
    rc, said = run_released()
    check("release: a board that does not take this repository's PRs gets no line and is not among the boards not asked", rc == 0 and "board dev" not in said and "(looked on: main)" in said and "dev" not in said.split("(not asked: ")[-1] and "board nostore skipped" in said, (rc, said))
    for status, why in ((400, old), (403, refusal)):
        dev_srv.status, dev_srv.answer = status, {"error": why}
        rc, said = run_released()
        check(f"release: a board that refuses otherwise [{status}] is skipped with its server's own reason, whole", rc == 0 and f"board dev skipped: [{status}] {why}" in said and "dev" in said.split("(not asked: ")[-1], (rc, said))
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


def part_anchor_offers():
    """Scenario test for the anchor offers (stackshot/service/anchor_offers.py) — fixture data, no live store, no network, no server socket.

A create or update reply that meets a moment where an anchor would catch the news an item waits on carries one `(anchor offer: …)` line with the ready `anchors` call; the answer of `post project` for a new page
carries one sentence of the same kind. An offer never refuses a write. Covered:

  * a relay wait with no anchor scoped to the item, set by a create or an update: the line says no anchor watches the thread and carries the call (project and item id filled in); the call carries the link of
    a thread the item's text holds, else a Gmail query on an address in it, else a placeholder for the thread; a different party offers again, an unchanged relay wait does not;
  * no relay offer when an anchor is scoped to the item, or when every link the item's text holds is watched already;
  * a source link (Slack, Gmail, Drive, Notion) in a description that no anchor watches for the item: a create, or an update whose description holds a link the old one did not; one call adds up to 3 links; a link already
    held project-wide on the item's page or scoped to it on any page, a pull request link and a link that is no anchor shape are not offered; the same update sent twice offers once;
  * at most one offer line to a reply (the relay offer first); none for a closed item;
  * a new project's page: one sentence naming the project's own key; none for a project made with no page;
  * `[anchors] offers = false` turns every offer off, live; a value that is not true or false reads as true and is named in the config notes;
  * every reply still starts as it always did and the item is stored: an offer is a note, never a refusal.

    tests/run-suite anchor_lists        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="ao3-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), gbrain=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/ao3","brain/projects", "secrets", "transcripts/-scratch-t"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}},
                                                              "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                                "session": "", "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, status="open", project="projects/alpha", desc=DESC, **meta):
        su = now0 - 10 * DAY
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": desc, "status": status,
                                                           "updated": su, "state_updated": su, "confirmed": su,
                                                           "metadata": {"owner": U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server
    from stackshot.service import update as _update_svc
    from stackshot.service import projects as _psvc
    from stackshot.service import anchor_offers as _offers
    from stackshot.core import config as _cfg
    from stackshot.anchors import anchors as _anc
    from stackshot.github import ghsync as _gh
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    _cfg.CFG.setdefault("model", {}).update(guards=False, watchers=True, pause=False)       # the write guards have their own suite
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, FRONT = "team-back", "home-front"
    SL1, SL2 = "https://example-team.slack.com/archives/C0AAAA1111/p1700000000000100", "https://example-team.slack.com/archives/C0BBBB2222"
    GM1 = "https://mail.google.com/mail/u/0/#inbox/18c0ffee12345678"
    DR1 = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
    NO1 = "https://www.notion.so/Some-page-0123456789abcdef0123456789abcdef"
    PR1 = "https://github.com/example-org/example-repo/pull/7"
    def anchors(**pages): _anc.save({k.replace("_", "/", 1): v for k, v in pages.items()})
    def entry(url, items=None): return {"url": url, "items": items, "added": now0, "by": "x"}
    OFFER = "(anchor offer:"
    def count(s): return s.count(OFFER)
    def create(subject, desc=DESC, **kw):
        return _wt_create._create(subject=f"[home] {subject}", description=desc, project="projects/alpha", owner=FRONT, next="team-back: do it", needs=[BACK], **kw)
    def gid_of(reply): return re.search(r"created (\S+) —", reply).group(1)
    def stored(g): return json.loads(next(T.glob(f"store/*/{re.sub(r'[^0-9]', '', g)}.json")).read_text())
    def relay(gid, event="the countersigned NDA from the lawyer", **kw):
        return _update_svc._update(gid, sender=FRONT, wait_kind="relay", wait_event=event, ask_by=day(6), mover=BACK, **kw)
    def call(gid, *adds, project="projects/alpha"):
        return f'anchors(project="{project}", add=[' + ", ".join(f'"{a}"' for a in adds) + f'], items=["{_gh.shown(gid)}"])'

    # ================================================================ a relay wait, set by an update
    item(60, needs=[BACK])
    r = relay("a60")
    check("relay update: the reply still starts as an update's does and the wait is stored (an offer is no refusal)", r.startswith("updated ") and rd(60)["metadata"].get("wait_kind") == "relay", r[:200])
    check("relay update: one offer line, naming the item and that no anchor watches the thread", count(r) == 1 and _gh.shown("a60") in r.split(OFFER)[1] and "no anchor watches their thread" in r, r)
    check("relay update: …with the ready call, the thread a placeholder", call("a60", "<their Slack thread or Drive file link, or gmail:q:from:<their address>>") in r, r)
    r2 = _update_svc._update("a60", sender=FRONT, ask_by=day(9))
    check("relay update: a later write that leaves the wait as it is offers nothing", count(r2) == 0, r2)
    r3 = relay("a60", event="the lawyer's reply on the amendment")
    check("relay update: a different party is offered again", count(r3) == 1 and "the lawyer's reply on the amendment" in r3, r3)

    item(61, needs=[BACK])
    r = relay("a61", event="Pat Example (pat@example.invalid) sends the signed form")
    check("relay update: an address in the party's words becomes a Gmail query on it", count(r) == 1 and call("a61", "gmail:q:from:pat@example.invalid") in r, r)
    LONG = "x" * 1001 + "@example.invalid"     # an address whose Gmail query the matcher refuses (a query is at most 1000 characters)
    item(67, desc=DESC + f"\n- Contacts: {LONG}, kim@example.invalid", needs=[BACK])
    r = relay("a67")
    check("relay update: an address whose query the matcher refuses is passed over for the next one", count(r) == 1 and call("a67", "gmail:q:from:kim@example.invalid") in r and "x" * 50 not in r.split(OFFER)[1], r[-600:])
    anchors(projects_alpha=[entry("gmail:q:from:kim@example.invalid")])
    item(68, needs=[BACK])
    r = relay("a68", event="Kim (kim@example.invalid) or Lee (lee@example.invalid)")
    check("relay update: an address whose query is anchored already is passed over for the next one", count(r) == 1 and call("a68", "gmail:q:from:lee@example.invalid") in r and "kim@" not in r.split("To watch it:")[1], r[-600:])
    item(69, needs=[BACK])
    r = relay("a69", event="Kim (kim@example.invalid)")
    check("relay update: …and with no other address, the placeholder stands", count(r) == 1 and "<their Slack thread or Drive file link" in r, r[-600:])
    anchors()
    item(77, desc=DESC + f"\n- {SL1}\n- {GM1}\n- {DR1}\n- {NO1}", needs=[BACK])
    r = relay("a77")
    check("relay update: at most 3 links go into the call", count(r) == 1 and call("a77", SL1, GM1, DR1) in r and NO1 not in r.split(OFFER)[1], r[-700:])
    item(62, desc=DESC + f"\n- The thread: {SL1}.", needs=[BACK])
    r = relay("a62")
    check("relay update: a link the description holds is the call's anchor (trailing full stop cut)", count(r) == 1 and call("a62", SL1) in r, r)
    anchors(projects_alpha=[entry(SL2)])
    item(63, desc=DESC + f"\n- The thread: {SL2}", needs=[BACK])
    r = relay("a63")
    check("relay update: a thread that is anchored project-wide already is no offer", count(r) == 0, r)
    anchors(projects_alpha=[entry(PR1, ["a64"])])
    item(64, needs=[BACK])
    r = relay("a64")
    check("relay update: an anchor scoped to the item (on its page) is no offer", count(r) == 0, r)
    anchors(projects_beta=[entry(PR1, ["a65"])])
    item(65, needs=[BACK])
    r = relay("a65")
    check("relay update: …nor one scoped to it on another project's page", count(r) == 0, r)
    anchors(projects_alpha=[entry(PR1)])
    item(66, needs=[BACK])
    r = relay("a66")
    check("relay update: a project-wide anchor of its page is no thread of this item's party, so the offer stands", count(r) == 1, r)
    anchors()

    # ================================================================ a relay wait, set by a create
    r = create("created with a relay wait", wait_kind="relay", wait_event="the signed form from Kim", ask_by=day(6), mover=BACK)
    g = gid_of(r)
    check("relay create: the reply starts as a create's and carries one offer line with the ready call", r.startswith("created ") and count(r) == 1 and call(g, "<their Slack thread or Drive file link, or gmail:q:from:<their address>>") in r, r)
    check("relay create: …and the item is stored", stored(g)["metadata"].get("wait_kind") == "relay", stored(g)["metadata"])
    r = create("created with no wait and no link")
    check("relay create: an item with no relay wait and no source link is offered nothing", r.startswith("created ") and count(r) == 0, r)

    # ================================================================ a source link in a description
    r = create("one slack link", desc=DESC + f"\n- Thread: {SL1}")
    g = gid_of(r)
    check("link create: a Slack link no anchor watches is offered, with the ready call for this item", count(r) == 1 and call(g, SL1) in r and "Slack link" in r, r)
    r = create("two links", desc=DESC + f"\n- Thread: {SL1}\n- Mail: {GM1}")
    g = gid_of(r)
    check("link create: two links are one call that adds both, scoped to the item", count(r) == 1 and call(g, SL1, GM1) in r and "Slack, Gmail links" in r, r)
    r = create("four links", desc=DESC + f"\n- {SL1}\n- {GM1}\n- {DR1}\n- {NO1}")
    g = gid_of(r)
    check("link create: at most 3 links go into the call", count(r) == 1 and call(g, SL1, GM1, DR1) in r and NO1 not in r.split(OFFER)[1], r)
    r = create("pull request link", desc=DESC + f"\n- Review: {PR1}\n- Notes: https://example.invalid/some/page")
    check("link create: a pull request link and a link that is no anchor shape are not offered", count(r) == 0, r)
    r = create("repository links", desc=DESC + "\n- Releases: https://github.com/example-org/example-repo/releases\n- Repo: https://github.com/example-org/example-repo")
    check("link create: a repository's release or root link is no source link either (a GitHub anchor is never offered)", count(r) == 0, r)
    anchors(projects_alpha=[entry(SL1)])
    r = create("slack held project-wide", desc=DESC + f"\n- Thread: {SL2.replace('C0BBBB2222', 'C0AAAA1111')}")
    check("link create: a link whose anchor the item's page holds project-wide is not offered (the channel is the anchor)", count(r) == 0, r)
    anchors(projects_beta=[entry(GM1, ["a70"])])
    item(70, desc=DESC + f"\n- Mail: {GM1}", needs=[BACK])
    r = _update_svc._update("a70", sender=FRONT, subject="[home] item 70, renamed")
    check("link update: a write that does not touch the description offers nothing, links or not", count(r) == 0, r)
    anchors()
    item(71, needs=[BACK])
    r = _update_svc._update("a71", sender=FRONT, description=DESC + f"\n- The file: {DR1}")
    check("link update: a description that gains a link is offered it, with the ready call", r.startswith("updated ") and count(r) == 1 and call("a71", DR1) in r and "Drive link" in r, r)
    r = _update_svc._update("a71", sender=FRONT, description=DESC + f"\n- The file: {DR1}\n- More words")
    check("link update: the same link sent again is not new, so no second offer", count(r) == 0, r)
    r = _update_svc._update("a71", sender=FRONT, description=DESC + f"\n- The file: {DR1}\n- The page: {NO1}")
    check("link update: a second, new link is offered alone", count(r) == 1 and call("a71", NO1) in r and DR1 not in r.split(OFFER)[1], r)
    anchors(projects_beta=[entry(NO1, ["a72"])])
    item(72, needs=[BACK])
    r = _update_svc._update("a72", sender=FRONT, description=DESC + f"\n- The page: {NO1}")
    check("link update: a link anchored on another page and scoped to the item is not offered", count(r) == 0, r)
    anchors()

    # ================================================================ one line a reply; a closed item
    item(73, needs=[BACK])
    r = relay("a73", description=DESC + f"\n- Thread: {SL1}")
    check("one line: a relay wait and a new link in one write make one offer line, the relay's, naming the link", count(r) == 1 and "waits on" in r and call("a73", SL1) in r, r)
    closed = {**rd(60), "status": "completed"}
    check("closed: an item that is closed is offered nothing", _offers.item_line("a60", closed) == "" and _offers.item_line("a60", {**closed, "status": "open", "metadata": {**closed["metadata"], "project": ""}}) == "", None)
    check("closed: an offer asked for no item id is none", _offers.item_line("", rd(60)) == "", None)

    # ================================================================ a new project's page
    class FakeIO:
        def __init__(s): s.pages = {}; s.creates = []
        def get(s, slug): return (s.pages[slug], "r1") if slug in s.pages else (None, None)
        def create(s, slug, content): s.creates.append(slug); s.pages[slug] = content; return "ok", "{}"
        def put(s, slug, content, rev): s.pages[slug] = content; return "ok", ""
        def add_timeline(s, slug, date, summary, detail, source, request_id=""): return ""
    class RefusingIO(FakeIO):
        def create(s, slug, content): return "refused", "the store says no"
    _psvc.PAGE_IO = FakeIO()
    def mk(key, **kw): return _psvc._new_project("box-c", {"key": key, "scope": "home", "title": "T", "sender": "fleet-web", **kw})
    st, out = mk("projects/fresh")
    check("new project: made, and its note carries the offer naming the project's own key", st == 200 and out["page"]["state"] == "ok" and out["note"].count("Anchor offer:") == 1
          and 'anchors(project="projects/fresh", add=["https://github.com/<owner>/<repo>/releases", "<the project\'s Slack channel link>"])' in out["note"], (st, out.get("note")))
    check("new project: …after the sentence that asks for the first agent", out["note"].index("Add the first agent") < out["note"].index("Anchor offer:"), out.get("note"))
    _psvc.PAGE_IO = RefusingIO()
    st, out = mk("projects/refused")
    check("new project: a page the store refused is no project, so no offer either", st != 200 and "Anchor offer" not in json.dumps(out), (st, out))
    _psvc.PAGE_IO = FakeIO()
    _real_answer = _psvc._verbs.new_project_answer       # a shared brain's page is not made and the project is (state "retired"): the answer is a 200 whose page is not there
    def _retired(*a, **k):
        status, answer = _real_answer(*a, **k); answer["page"]["state"] = "retired"; return status, answer
    _psvc._verbs.new_project_answer = _retired
    st, out = mk("projects/shared-page")
    _psvc._verbs.new_project_answer = _real_answer
    check("new project: a 200 whose page was not made is offered nothing (the anchors tool refuses a project with no page)", st == 200 and out["page"]["state"] == "retired" and "Anchor offer" not in out["note"], (st, out.get("note")))
    check("new project: no key, no sentence", _offers.project_line("") == "" and _offers.project_line("projects/x").startswith(" Anchor offer:"), None)
    st, out = _psvc._new_project("box-c", {"name": "Pageless", "scope": "home", "sender": "fleet-web"})
    check("new project: a project made with no page is offered nothing (the anchors tool needs a page)", st == 200 and "Anchor offer" not in out["note"], (st, out.get("note")))

    # ================================================================ the switch, live; a value that is no boolean
    _cfg.CFG["anchors"] = {"offers": False}
    item(74, needs=[BACK]); item(75, needs=[BACK])
    r_up = relay("a74"); r_cr = create("switched off", desc=DESC + f"\n- Thread: {SL1}", wait_kind="relay", wait_event="Kim", ask_by=day(6), mover=BACK)
    r_up2 = _update_svc._update("a75", sender=FRONT, description=DESC + f"\n- File: {DR1}")
    st, out = mk("projects/switched-off")
    check("off: [anchors] offers = false ends every offer: a relay update, a create, a link update and a new project", count(r_up) == 0 and count(r_cr) == 0 and count(r_up2) == 0 and "Anchor offer" not in out["note"]
          and not _offers.enabled() and r_cr.startswith("created ") and rd(74)["metadata"].get("wait_kind") == "relay", (r_up, r_cr, r_up2, out.get("note")))
    check("off: no config note while the key is a boolean", not [n for n in _cfg.notes({**_cfg.CFG}) if n.startswith("[anchors]")], _cfg.notes({**_cfg.CFG}))
    _cfg.CFG["anchors"] = {"offers": True}
    item(76, needs=[BACK])
    check("on: the same switch back on (live, no restart) offers again", count(relay("a76")) == 1 and _offers.enabled(), None)
    for bad in ("no", 0, "false", [True]):
        _cfg.CFG["anchors"] = {"offers": bad}
        notes = [n for n in _cfg.notes({**_cfg.CFG}) if n.startswith("[anchors]")]
        check(f"malformed {bad!r}: reads as true (offers stay on) and the config notes name the key", _offers.enabled() is True and len(notes) == 1 and "offers" in notes[0] and "true or false" in notes[0], (notes, _offers.enabled()))
    _cfg.CFG.pop("anchors", None)
    check("no [anchors] table: offers are on, and the config notes say nothing", _offers.enabled() is True and not [n for n in _cfg.notes({**_cfg.CFG}) if n.startswith("[anchors]")], None)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_pr_anchor_auto():
    """Scenario test for the automatic anchor of a pull URL (service/pr_anchor_auto.py) — fixture data, no live store, no network, no server socket.

A create or an update that leaves a full GitHub pull URL in an open step or in its work line, with no anchor listed for it, adds one scoped to the item on its project page and says so in the reply. Covered:

  * a URL in an update's next text is registered once, scoped to the item, with the reply line `anchor added: <url> (scope: this item)`; the same update again adds nothing (idempotent).
  * a URL in the work line of an open step is registered too; a create registers one as well.
  * a URL already listed (scoped to the item, or project-wide on its project page, in another spelling) adds nothing and says nothing.
  * an issue URL and a non-GitHub URL add nothing.
  * the shorthand `PR 4242` with no URL adds nothing and prints one hint line; a URL for the same number silences it; the hint is said once per number.
  * a closed item registers nothing; a URL in a done step registers nothing.
  * an add that fails does not refuse the write: the reply says `no anchor added for <url>: <reason>`; an item with no project page the same.
  * a step with no URL leaves the reply and the anchors untouched.

    tests/run-suite anchor_lists        → exit 0 / 1"""
    import contextlib, io, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="pranchor-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-scratch-t"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}},
                                                              "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                                "session": "", "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, project="projects/alpha", **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="a"): return rd(i, letter)["metadata"]
    def raw(i, letter="a"): return (T / f"store/{letter}/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    def accepted(name, f):
        try:
            f(); check(name, True)
        except Exception as e:
            check(name, False, str(e))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server
    from stackshot.service import wait_gates as wait_gates_svc
    from stackshot.service import update as _update_svc
    from stackshot.core import config as _cfg
    from stackshot.anchors import anchors as _anc
    from stackshot.github import ghsync as _gh
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    CFG = _cfg.CFG.setdefault("model", {})
    CFG.update(guards=False, watchers=True, pause=False)       # the write guards have their own suite
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, FRONT = "team-back", "home-front"
    A1, A2, A3, A4, A5 = (f"https://github.com/o/r/pull/{n}" for n in (101, 102, 103, 104, 105))
    def anchors(**pages): _anc.save({k.replace("_", "/", 1): v for k, v in pages.items()})
    def entry(url, items=None): return {"url": url, "items": items, "added": now0, "by": "x"}
    def wait(gid, url, **kw):
        return _update_svc._update(gid, sender=FRONT, wait_kind="anchor", wait_anchor=url, wait_event="PR merged", ask_by=day(6), mover=BACK, **kw)


    P = lambda n, repo="example/repo": f"https://github.com/{repo}/pull/{n}"
    def store(): return _anc.load()
    def listed(page="projects/alpha"): return [(e["url"], e.get("items")) for e in store().get(page, [])]
    def nxt(gid, text, **kw): return _update_svc._update(gid, sender=FRONT, next=text, **kw)
    def create(next_text, project="projects/alpha"):
        return _wt_create._create(subject="[home] new item with a pull URL", description=DESC, project=project, owner=FRONT, next=next_text, needs=[BACK], mover=BACK)

    # ================================================================ a URL in the next text
    anchors(projects_alpha=[])
    item(40, subject="[home] reads a release log", needs=[BACK])
    r = nxt("a40", f"team-back: read the release log of {P(4242)}")
    check("next: the reply says the anchor was added scoped to this item", f"anchor added: {P(4242)} (scope: this item)" in r, r)
    check("next: …it is listed once, scoped to the item, on the project page", listed() == [(P(4242), ["a40"])], listed())
    r = nxt("a40", f"team-back: read the release log of {P(4242)}, then reply")
    check("next: the same URL again adds nothing and says nothing", "anchor added" not in r and "no anchor" not in r and listed() == [(P(4242), ["a40"])], (r, listed()))
    r = nxt("a40", f"team-back: read {P(4242)} and {P(4243)}/files?x=1#c, then reply")
    check("next: a second URL (a path and fragment after the number cut off) is added, the first is not", f"anchor added: {P(4243)} (scope: this item)" in r and f"anchor added: {P(4242)}" not in r
          and listed() == [(P(4242), ["a40"]), (P(4243), ["a40"])], (r, listed()))
    r = nxt("a40", f"team-back: compare {P(4244)} with {P(4244)}")
    check("next: a URL written twice is one line", r.count(f"anchor added: {P(4244)}") == 1, r)
    check("next: the write itself went through", P(4244) in mt(40)["next"], mt(40))

    # ================================================================ already listed
    item(41, subject="[home] listed item-scoped", needs=[BACK]); item(42, subject="[home] listed project-wide", needs=[BACK])
    anchors(projects_alpha=[entry(P(4250), ["a41"]), entry(P(4251))])
    r = nxt("a41", f"team-back: read {P(4250)}#issuecomment-9")
    check("listed: an item-scoped anchor (another spelling, with a fragment) adds nothing", "anchor" not in r.replace("anchors", "") and listed() == [(P(4250), ["a41"]), (P(4251), None)], (r, listed()))
    r = nxt("a42", f"team-back: read {P(4251)}")
    check("listed: a project-wide anchor of the item's page adds nothing", "anchor added" not in r and listed() == [(P(4250), ["a41"]), (P(4251), None)], (r, listed()))
    anchors(projects_beta=[entry(P(4252), ["a42"])])
    r = nxt("a42", f"team-back: read {P(4252)}")
    check("listed: an anchor scoped to the item on another page adds nothing", "anchor added" not in r and listed("projects/beta") == [(P(4252), ["a42"])] and not listed(), (r, store()))
    anchors(projects_beta=[entry(P(4253))])
    r = nxt("a42", f"team-back: read {P(4253)}")
    check("listed: a project-wide anchor of another project's page does not count", f"anchor added: {P(4253)}" in r and listed() == [(P(4253), ["a42"])], (r, store()))

    # ================================================================ not a pull URL
    anchors(projects_alpha=[])
    item(43, subject="[home] issue and other links", needs=[BACK])
    r = nxt("a43", "team-back: read https://github.com/example/repo/issues/4242 and https://example.com/example/repo/pull/4242 and https://gitlab.com/o/r/pull/4242")
    check("other links: an issue URL and non-GitHub links add nothing, say nothing", "anchor added" not in r and "no anchor" not in r and listed() == [], (r, listed()))

    # ================================================================ the shorthand
    item(44, subject="[home] shorthand", needs=[BACK])
    r = nxt("a44", "team-back: read PR 4242's release log and PR #4243, PR 4242 again")
    check("shorthand: nothing is added", listed() == [], listed())
    check("shorthand: one hint line per number", r.count('no anchor for "PR 4242": write its full pull URL in the step to get one') == 1 and r.count('no anchor for "PR 4243": write its full pull URL in the step to get one') == 1, r)
    r = nxt("a44", f"team-back: read PR 4242 ({P(4242)})")
    check("shorthand: a URL for the same number takes the hint away and is added", 'no anchor for "PR 4242"' not in r and f"anchor added: {P(4242)}" in r, r)
    r = nxt("a44", "team-back: read the notes")
    check("shorthand: no PR words, no hint", "no anchor" not in r, r)

    # ================================================================ the work line (a work line holds at most 40 characters, so only a short repository path fits a full URL)
    anchors(projects_alpha=[])
    item(45, subject="[home] work line", needs=[BACK])
    r = nxt("a45", "team-back: go through the review")
    r = _update_svc._update("a45", sender=BACK, work={"text": f"see {P(4260, 'o/r')}", "state": "in progress"})
    check("work: a URL in the work line is added scoped to the item", f"anchor added: {P(4260, 'o/r')} (scope: this item)" in r and listed() == [(P(4260, "o/r"), ["a45"])], (r, listed()))

    # ================================================================ closed items, done steps
    item(46, subject="[home] done step", needs=[BACK], next=f"team-back: read {P(4270)}\nteam-back: second line")
    r = _update_svc._update("a46", sender=BACK, done=[1])
    check("done: a step ticked done in this write registers nothing", "anchor added" not in r and all(u != P(4270) for u, _ in listed()), (r, listed()))
    item(47, subject="[home] closed", status="completed", needs=[], next=f"team-back: read {P(4271)}")
    from stackshot.service import pr_anchor_auto as _pr
    check("closed: an item that is completed registers nothing and says nothing", _pr.note("a47", rd(47), lambda *a: 1 / 0) == "", rd(47))

    # ================================================================ a failing add, no project page
    anchors(projects_alpha=[])
    item(48, subject="[home] add fails", needs=[BACK])
    real_add = _wt_anchors._anchors
    def boom(*a, **k): raise _wt_anchors.ToolError("Refused: the store is shut")
    _wt_anchors._anchors = boom
    try:
        r = nxt("a48", f"team-back: read {P(4280)}")
    finally:
        _wt_anchors._anchors = real_add
    check("failure: the write went through", P(4280) in mt(48)["next"], mt(48))
    check("failure: the reply says why no anchor was added", f"no anchor added for {P(4280)}: the store is shut" in r and listed() == [], (r, listed()))
    # a write to an item whose project has no page is refused by the project gate before this runs, so the two branches are read through note() on the stored item
    item(49, subject="[home] no project page", project="projects/nowhere", needs=[BACK], next=f"team-back: read {P(4281)}")
    r = _pr.note("a49", rd(49), lambda p, u, i: _wt_anchors._anchors(p, u, i, None, "x"))
    check("no page: the reply says no anchor was added and why", f"no anchor added for {P(4281)}: " in r and "names no page" in r and not listed(), (r, listed()))
    item(50, subject="[home] no project", project="", needs=[BACK], next=f"team-back: read {P(4282)}")
    r = _pr.note("a50", rd(50), lambda p, u, i: _wt_anchors._anchors(p, u, i, None, "x"))
    check("no project: the reply says the item has no project page", f"no anchor added for {P(4282)}: the item has no project page" in r, r)

    # ================================================================ a create
    anchors(projects_alpha=[])
    out = create(f"team-back: read {P(4290)}")
    out = out[1] if isinstance(out, tuple) else out
    check("create: the reply says the anchor was added scoped to the item", f"anchor added: {P(4290)} (scope: this item)" in out, out)
    check("create: …and it is stored, scoped to the created item", len(listed()) == 1 and listed()[0][0] == P(4290) and len(listed()[0][1]) == 1, listed())

    # ================================================================ no URL: the reply is as before
    anchors(projects_alpha=[])
    item(51, subject="[home] plain", needs=[BACK])
    r = nxt("a51", "team-back: do the thing")
    check("plain: a step with no URL adds nothing and says nothing", "anchor added" not in r and "no anchor" not in r and listed() == [], (r, listed()))

    # ================================================================ a work line cut mid-URL
    from stackshot.model import steps as _st, work as _wk
    def _reg(step_text, spec=None):
        st = _wk.apply(_st._step(step_text), spec or {})
        return _st.tag_of(st)["text"], _pr.pull_urls(_pr.open_texts({"owner": U["home-front"], "next": step_text, "steps": [st]}))
    _W = "https://github.com/ab/stack/pull/1051"
    for _name, _t in (("plain", f"team-back: check {_W} log"), ("bold", f"team-back: check **{_W}** log"), ("double space", f"team-back:  check  {_W} log"),
                      ("tab", f"team-back: check\t{_W} log"), ("cut at 40 inside the number", f"team-back: see {_W} log")):
        _line, _got = _reg(_t)
        check(f"cut line ({_name}): only pull/1051 registers, never the number the cut leaves", len(_line) == 40 and _got == [_W], (_line, _got))
    _short = "team-back: check the release log"
    _given = _wk.apply(_st._step(_short), {"text": "https://github.com/a/b/pull/7", "state": "in progress"})
    _m = {"owner": U["home-front"], "next": _short, "steps": [_given]}
    check("given line: a writer-supplied short line naming a short full URL still registers", _pr.pull_urls(_pr.open_texts(_m)) == ["https://github.com/a/b/pull/7"], _pr.open_texts(_m))
    _t = "team-back: check the long release review notes PR 1051 log"
    _line, _ = _reg(_t)
    _p = [(_t, False), (_line, True)]
    check("shorthand: PR 1051 cut to PR 1 in a derived line gives no hint for 1, the step's own PR 1051 is read", _line.endswith("PR 1") and len(_line) == 40 and _pr.shorthands(_p, []) == ["1051"], (_line, _pr.shorthands(_p, [])))
    _line = "x" * 20 + " " + _W + " and more"
    check("followed: a full-length line whose URL is followed by text is still read", len(_line) >= 40 and _pr.pull_urls([(_line, True)]) == [_W], _line)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "anchor_lists", [("anchor_boards", part_anchor_boards, []), ("anchor_offers", part_anchor_offers, []), ("pr_anchor_auto", part_pr_anchor_auto, [])])
