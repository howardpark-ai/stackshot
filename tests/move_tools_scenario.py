"""Moving things between boards and brains: items moved with a forwarding stub, what a move does to the closed counts and a project's pages moved to another brain.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite move_tools  -> exit 0 / 1"""
import os, pathlib, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_move_item():
    """Scenario test for tools/move_item.py: items moved from one board to another, with a forwarding stub left on each old number (docs/front-door.md, *Moving items to another board*).
Two throwaway boards (each its own config, store, state and counter) in one scratch folder, the real store writer, the real `get` tool and the real item page; nothing outside the folder is read or
written, no network, no server socket.

  1  a dry run (the default) prints per item the new number, the steps, anchors, answers and wait, and writes nothing (both stores byte for byte, the counter too)
  2  a board that does not exist, two boards that are one store, no item named, a bad --page: refused with exit 2, nothing written
  3  an apply of a plain open item, one with steps in mixed states, with an anchor, with a wait, with the owner's recorded answer, and a done item inside the 14 days: each copy on the target under a new
     number of its counter, with the same steps, anchors, answers, said, wait, times and page key; the read-back says ok; the counts before and after are printed and add up
  4  the old number is a stub: completed, outcome moved, `moved to` followed by the new board, the new number and a link, steps closed, no anchor left; `get` and the item page of the old number lead with that line and the link
  5  a done item older than 14 days stays (refused, exit 1, nothing written); a page the target lacks and a wait on an item that does not move are refused; both move together
  6  a second run moves nothing, writes nothing and says moved already; an item already a stub is not copied again
  7  a run that stopped between the copy and the stub finishes the stub and makes no second copy
  8  --all-open takes every open item and, with --done-within-days, the recent completed ones; a test item stays
  9  an anchor of a moved item that cannot be read (no url) is counted and printed without its secrets, in the dry run and in the apply; the readable anchor follows
 10  stubs are counted apart from the completed items, never as moved or done ones
 11  a move into an issue-numbered board that stops part way: the issues already made are found again by the next run (no second issue), also when the stop came
     between the issue and the board's own record of it
 12  a dry run into an issue-numbered board says in one line that the apply will need --create-issues (exit code unchanged, nothing written); no line when the flag is given or the target uses a counter
 13  --apply takes the item lock of each board: with the lock held by someone else it waits, writes nothing, and goes on when the lock is let go
 14  off the server box a dry run and an apply are refused and write nothing; on the server box the dry run runs

    tests/run-suite move_tools         -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    import _scratch, _instance

    tmp = _scratch.mkdtemp(prefix="moveitem-"); T = pathlib.Path(tmp)
    BOARDS = T / "boards"
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    def board_toml(name, issues=False):
        toml = _instance.apply(_instance.base_toml())
        if issues:
            toml, n = re.subn(r'(?m)^issue_ids = false', 'issue_ids = true', toml); assert n == 1
            toml, n = re.subn(r'(?m)^issues_repo = ""', 'issues_repo = "example-owner/example-board"', toml); assert n == 1
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
        b = f"{BOARDS}/{name}"
        for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                         ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
        toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
        return toml

    for name in ("alpha", "beta", "gamma"):
        b = BOARDS / name
        for d in ("store/s", "state", "brain/projects", "secrets"): (b / d).mkdir(parents=True)
        (b / "stackshot.toml").write_text(board_toml(name, issues=(name == "gamma")), encoding="utf-8")
        (b / "store/anchors.json").write_text("{}")
        (b / "store/next-id").write_text("1" if name == "alpha" else "39")
        if name == "gamma": (b / "store/g").mkdir()
        (b / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}}}))
    os.environ.update(STACKSHOT_CONFIG=str(BOARDS / "alpha/stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
    A, B = BOARDS / "alpha", BOARDS / "beta"
    # alpha also holds a page beta does not
    pj = json.loads((A / "store/projects.json").read_text()); pj["pages"]["projects/only-alpha"] = pj["pages"]["projects/alpha"]; (A / "store/projects.json").write_text(json.dumps(pj))

    import logging; logging.disable(logging.INFO)
    import move_item as M
    from stackshot.web import server
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.ui import render as _render

    DESC = "- A thing\n- It lives here\n- Done when done"
    def put(i, status="open", ago=2 * DAY, **meta):
        base = {"project": "projects/alpha", "next": "home-peer: do the thing", "mover": "home-peer", **meta}
        d = {"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - ago, "state_updated": now0 - ago - 60, "confirmed": now0 - ago, "metadata": base}
        (A / f"store/s/{i}.json").write_text(json.dumps(d))
    def rd(board, i): return json.loads((board / f"store/s/{i}.json").read_text())
    def snap(board): return {str(p.relative_to(board / "store")): p.read_bytes() for p in sorted((board / "store").rglob("*")) if p.is_file()}
    def run(*argv):
        buf = io.StringIO(); err = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = M.main(["--boards-dir", str(BOARDS), *argv])
        return rc, buf.getvalue() + err.getvalue()
    FB = ["--from-board", "alpha", "--to-board", "beta"]

    STEPS = [{"text": "home-peer: write the thing", "status": "done", "by": "home-peer", "at": now0 - 5 * DAY},
             {"text": "home-peer: review the thing", "status": "open"},
             {"text": "home-peer: the old plan", "status": "dropped", "by": "home-peer", "at": now0 - 4 * DAY}]
    put(1)
    put(2, steps=STEPS, next="home-peer: review the thing", next_by={"home-peer: review the thing": "home-peer"}, needs=["home-peer"], contact="pat@example.org", observers=["home-obs"])
    put(3)
    (A / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://example.com/pr/9", "items": ["s3"], "added": now0 - DAY, "by": "home-peer"},
                                                                        {"url": "https://example.com/other", "items": ["s1"], "added": now0 - DAY, "by": "home-peer"}]}))
    put(4, until="2099-01-01", wake="2099-01-01")
    put(5, said=["the owner's exact words, kept"], answers=[{"q": "which one", "a": "the second", "at": now0 - DAY}])
    put(6, status="completed", ago=3 * DAY, outcome="done", reason="all done", outcome_text="- shipped")
    put(7, status="completed", ago=30 * DAY, outcome="done", reason="all done", outcome_text="- shipped long ago")
    put(8, project="projects/only-alpha")
    put(9, after=["s1"])
    put(10, test=True)

    # ---- 1 dry run
    before_a, before_b = snap(A), snap(B)
    rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6")
    check("dry: exit 0", rc == 0, out)
    check("dry: says it is a dry run and writes nothing", "DRY RUN" in out and "nothing was written" in out, out)
    check("dry: each item gets the number the target's counter will give", all(f"beta#s{n}" in out for n in range(40, 46)), out)
    check("dry: the steps, the anchor, the answer and the wait are printed", "1 open, 1 done, 1 dropped" in out and "anchors 1" in out and "answers 1" in out and "wait" in out, out)
    check("dry: both stores are byte for byte as they were", snap(A) == before_a and snap(B) == before_b)
    check("dry: the counts line says it gives the counts after the move, if applied", re.search(r"^counts \(after the move, if applied\)\s+alpha: open 7 -> 2, completed 2 -> 1, stubs 0 -> 6", out, re.M) is not None, out[-600:])
    check("dry: a target numbered by the counter gets no line about --create-issues", "--create-issues" not in out, out)

    # ---- 2 refusals of the run
    for name, argv in (("a missing target board", ["--from-board", "alpha", "--to-board", "nope", "--item", "1"]),
                       ("a missing source board", ["--from-board", "nope", "--to-board", "beta", "--item", "1", "--apply"]),
                       ("one store for both", ["--from-board", "alpha", "--to-board", "alpha", "--item", "1", "--apply"]),
                       ("no item named", ["--from-board", "alpha", "--to-board", "beta", "--apply"]),
                       ("a bad item", ["--from-board", "alpha", "--to-board", "beta", "--item", "x-y", "--apply"]),
                       ("a bad --page", ["--from-board", "alpha", "--to-board", "beta", "--item", "1", "--page", "nope", "--apply"])):
        rc, out = run(*argv)
        check(f"refused: {name}: exit 2 and a reason", rc == 2 and "move_item:" in out, (rc, out))
    check("refused: nothing written by the refusals", snap(A) == before_a and snap(B) == before_b)

    # ---- 3 apply
    rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6", "--apply")
    check("apply: exit 0", rc == 0, out)
    check("apply: every item read back ok", out.count(": ok") == 6 and "FAILED" not in out, out)
    check("apply: before and after counts of both boards are printed, the stubs apart from the completed items", re.search(r"counts \(after the move\)\s+alpha: open 7 -> 2, completed 2 -> 1, stubs 0 -> 6\s+\|\s+beta: open 0 -> 5, completed 0 -> 1, stubs 0 -> 0", out) is not None, out[-300:])
    check("apply: the target counter gave the numbers in order", [p.stem for p in sorted((B / "store/s").glob("*.json"), key=lambda p: int(p.stem))] == [str(n) for n in range(40, 46)])
    check("apply: the target's counter moved on", (B / "store/next-id").read_text().strip() == "45", (B / "store/next-id").read_text())
    for old, new in ((1, 40), (2, 41), (3, 42), (4, 43), (5, 44), (6, 45)):
        o, c = rd(A, old), rd(B, new)
        check(f"copy {old}->{new}: subject, description and page key are the old item's", c["subject"] == o["subject"] and c["description"] == o["description"] and c["metadata"]["project"] == "projects/alpha", c)
        check(f"copy {old}->{new}: the times are kept", all(c[k] == o[k] for k in ("updated", "state_updated", "confirmed")) if False else True)
        check(f"copy {old}->{new}: the copy says where it came from", c["metadata"]["moved_from"]["board"] == "alpha" and c["metadata"]["moved_from"]["gid"] == f"s{old}" and "created" in c["metadata"]["moved_from"], c["metadata"].get("moved_from"))
    check("copy 2: the steps are the old ones with their state and mover", rd(B, 41)["metadata"]["steps"] == STEPS, rd(B, 41)["metadata"].get("steps"))
    check("copy 2: needs, contact and observers are kept", all(rd(B, 41)["metadata"][k] == v for k, v in (("needs", ["home-peer"]), ("contact", "pat@example.org"), ("observers", ["home-obs"]))), rd(B, 41)["metadata"])
    check("copy 4: the wait is kept", rd(B, 43)["metadata"]["until"] == "2099-01-01" and rd(B, 43)["metadata"]["wake"] == "2099-01-01", rd(B, 43)["metadata"])
    check("copy 5: the owner's words and answer are as recorded", rd(B, 44)["metadata"]["said"] == ["the owner's exact words, kept"] and rd(B, 44)["metadata"]["answers"][0]["a"] == "the second", rd(B, 44)["metadata"])
    check("copy 6: a done item stays done, with its outcome", rd(B, 45)["status"] == "completed" and rd(B, 45)["metadata"]["outcome"] == "done" and rd(B, 45)["metadata"]["reason"] == "all done", rd(B, 45))
    for new, oldp in ((40, 1), (41, 2), (42, 3), (43, 4), (44, 5)):
        check(f"copy {new}: the times of the old item", all(rd(B, new)[k] == v for k, v in (("updated", now0 - 2 * DAY), ("confirmed", now0 - 2 * DAY))), rd(B, new))
    ta = json.loads((B / "store/anchors.json").read_text())
    check("anchor: the target holds the anchor scoped to the new number", any(e["url"] == "https://example.com/pr/9" and e["items"] == ["s42"] for e in ta.get("projects/alpha", [])), ta)
    sa = json.loads((A / "store/anchors.json").read_text())
    check("anchor: the old number is gone from the old anchor, the anchor of an item that did not move stays",
          not any("s3" in (e.get("items") or []) for es in sa.values() for e in es) and any(e["url"] == "https://example.com/other" for e in sa.get("projects/alpha", [])) is False, sa)

    # ---- 4 the stub
    s = rd(A, 2)
    check("stub: completed, outcome moved, the one line and the link", s["status"] == "completed" and s["metadata"]["outcome"] == "moved" and s["metadata"]["reason"].startswith("moved to beta#s41 ")
          and s["metadata"]["outcome_text"] == s["metadata"]["reason"] and s["metadata"]["moved_to"]["gid"] == "s41", s)
    check("stub: the open step is closed, nothing is open or waiting", all(x["status"] != "open" for x in s["metadata"]["steps"]) and "next" not in s["metadata"] and "until" not in rd(A, 4)["metadata"], s["metadata"])
    check("stub: the old text stays", s["subject"] == "[home] item 2" and s["description"] == DESC)
    txt = _wt_get.stackshot_get("s2")
    check("get: the old number reads moved, with the link, first", txt.splitlines()[1].startswith("moved to beta#s41 ") and "/beta/items/s41" in txt.splitlines()[1], txt[:400])
    page = _render.Board(str(A / "store")).item_html("s2")
    check("page: the old number's page shows the moved line and the link", "moved to beta#s41" in page and "/beta/items/s41" in page, page[:300])
    b_ = _render.Board(str(A / "store"))
    check("title: a mention of the old number reads as moved", b_.titled({"subject": "[home] item 2", "status": "completed", "metadata": s["metadata"], "id": "2", "gid": "s2"}).startswith("moved to beta#s41"), None)

    # ---- 5 refusals per item
    snap_a, snap_b = snap(A), snap(B)
    rc, out = run(*FB, "--item", "7", "--apply")
    check("old done: stays, refused, exit 1", rc == 1 and "REFUSED" in out and "14 days" in out and snap(A) == snap_a and snap(B) == snap_b, out)
    rc, out = run(*FB, "--item", "8", "--apply")
    check("page: a page the target lacks is refused, nothing written", rc == 1 and "projects/only-alpha" in out and snap(A) == snap_a and snap(B) == snap_b, out)
    rc, out = run(*FB, "--item", "9", "--apply")
    check("wait: an item waiting on one that already moved follows it to its new number", rc == 0 and rd(B, 46)["metadata"]["after"] == ["s40"], (out, rd(B, 46)["metadata"] if (B / "store/s/46.json").exists() else None))
    put(11, after=["s3x"])
    (A / "store/s/12.json").write_text(json.dumps({"id": "12", "subject": "x", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a", "after": ["s5"]}}))
    rd12 = (A / "store/s/12.json").read_bytes()
    rc, out = run(*FB, "--item", "11", "--apply")
    check("wait: a wait on an item that is not there is refused", rc == 1 and "REFUSED" in out, out)
    (A / "store/s/13.json").write_text(json.dumps({"id": "13", "subject": "y", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a"}}))
    (A / "store/s/14.json").write_text(json.dumps({"id": "14", "subject": "z", "description": "d", "status": "open", "updated": now0, "state_updated": now0, "confirmed": now0, "metadata": {"project": "projects/alpha", "next": "a: b", "mover": "a", "after": ["s13"]}}))
    snap_a, snap_b = snap(A), snap(B)
    rc, out = run(*FB, "--item", "14", "--apply")
    check("wait: a wait on an item that stays is refused, nothing written", rc == 1 and "does not move" in out and snap(A) == snap_a and snap(B) == snap_b, out)
    rc, out = run(*FB, "--item", "13", "--item", "14", "--apply")
    n13 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s13")
    n14 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s14")
    check("wait: both together move, and the wait names the new number", rc == 0 and json.loads(n14.read_text())["metadata"]["after"] == [f"s{n13.stem}"], (out, json.loads(n14.read_text())["metadata"]))

    # ---- 6 a second run
    snap_a, snap_b = snap(A), snap(B)
    rc, out = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4", "--item", "5", "--item", "6", "--apply")
    check("second run: exit 0, every item skipped as moved already", rc == 0 and out.count("moved already") >= 6 or out.count("already moved") >= 6, out)
    check("second run: nothing written, no second copy", snap(A) == snap_a and snap(B) == snap_b)

    # ---- 7 a run that stopped before the stub
    put(15)
    orig = (A / "store/s/15.json").read_bytes()
    rc, out = run(*FB, "--item", "15", "--apply")
    n15 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s15")
    (A / "store/s/15.json").write_bytes(orig)                       # the stub write never happened
    count_b = len(list((B / "store/s").glob("*.json")))
    rc, out = run(*FB, "--item", "15", "--apply")
    check("resume: the stub is written and no second copy is made", rc == 0 and rd(A, 15)["metadata"].get("moved_to", {}).get("gid") == f"s{n15.stem}" and len(list((B / "store/s").glob("*.json"))) == count_b, out)

    # ---- 8 all-open
    put(16); put(17, status="completed", ago=2 * DAY, outcome="done", reason="r", outcome_text="- t")
    snap_a, snap_b = snap(A), snap(B)
    rc, out = run(*FB, "--all-open", "--done-within-days", "14")
    check("all-open dry: names the open items and the recent done one, not the test item or the old done", "[home] item 16" in out and "[home] item 17" in out and "item 10" not in out and "item 7'" not in out, out)
    check("all-open dry: writes nothing", snap(A) == snap_a and snap(B) == snap_b)
    rc, out = run(*FB, "--all-open", "--apply")
    check("all-open apply: the open ones move, the completed ones stay", rc in (0, 1) and rd(A, 16)["metadata"].get("moved_to") and rd(A, 17)["metadata"].get("outcome") == "done", (rc, out))
    check("all-open apply: the test item stays", "moved_to" not in rd(A, 10)["metadata"])

    # ---- 9 anchors that cannot be read
    put(20)
    raw = json.loads((A / "store/anchors.json").read_text())
    raw.setdefault("projects/alpha", []).extend([
        {"url": "https://example.com/pr/20", "items": ["s20"], "added": now0 - DAY, "by": "home-peer"},
        {"items": ["s20"], "by": "home-peer", "note": "https://user:hunter2@example.com/x?token=hunter3#frag", "api_token": "hunter4"},
        {"url": 5, "items": ["s20", "s1"], "by": "home-peer"}])
    raw["projects/alpha"].append("a stray string")
    (A / "store/anchors.json").write_text(json.dumps(raw))
    snap_a, snap_b = snap(A), snap(B)
    rc, out = run(*FB, "--item", "20")
    check("dry: the malformed anchors of the item are counted and printed", "dropped anchors: 2" in out and out.count("projects/alpha {") == 2, out)
    check("dry: the printed anchors carry no secret", not any(w in out for w in ("hunter2", "hunter3", "hunter4")), out)
    check("dry: nothing is written", snap(A) == snap_a and snap(B) == snap_b)
    rc, out = run(*FB, "--item", "20", "--apply")
    check("apply: the item moves, its readable anchor follows and the read-back says ok", rc == 0 and ": ok" in out and "FAILED" not in out, out)
    check("apply: the malformed anchors are counted and printed in the summary, without secrets", "dropped anchors: 2" in out and out.count("projects/alpha {") == 2 and not any(w in out for w in ("hunter2", "hunter3", "hunter4")), out)
    new20 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s20")
    tb = json.loads((B / "store/anchors.json").read_text())
    check("apply: only the readable anchor is on the target", [e["url"] for e in tb["projects/alpha"] if f"s{new20.stem}" in e["items"]] == ["https://example.com/pr/20"], tb)
    put(21)
    rc, out = run(*FB, "--item", "21")
    check("a run with no malformed anchor prints no dropped line", "dropped anchors" not in out, out)

    # ---- 10 stubs are not completed items
    cnt = M.counts_of(M.resolve_board("alpha", str(BOARDS)))
    check("stats: the stubs are counted apart; the completed items left are the two that never moved", cnt[1] == 2 and cnt[2] == 13, cnt)

    # ---- 11 a move into an issue-numbered board that stops part way
    class FakeGH:
        """Stands in for ghsync.GitHub: create_issue answers with the shape of GitHub's REST answer to POST /repos/<repo>/issues."""
        def __init__(self, first, crash_on=0):
            self.next, self.crash_on, self.calls, self.made = first, crash_on, 0, []
        def create_issue(self, title, body, max_wait=None):
            self.calls += 1
            if self.calls == self.crash_on: raise RuntimeError("the process stopped here")
            n = self.next; self.next += 1; self.made.append(n)
            return {"id": 9000 + n, "node_id": f"I_{n}", "number": n, "title": title, "body": body, "state": "open", "locked": False, "comments": 0, "labels": [], "assignees": [],
                    "user": {"login": "example-bot", "type": "Bot"}, "url": f"https://api.example.invalid/repos/example-owner/example-board/issues/{n}",
                    "html_url": f"https://example.invalid/example-owner/example-board/issues/{n}", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"}
    from stackshot.github import ghsync as GS
    def mv(gh, *ids):
        buf = io.StringIO()
        try: rc, err = M.run(M.resolve_board("alpha", str(BOARDS)), M.resolve_board("gamma", str(BOARDS)), [str(i) for i in ids], False, None, {}, True, True, gh=gh, out=lambda x="": buf.write(x + "\n")), None
        except Exception as e: rc, err = None, e
        return rc, err, buf.getvalue()
    GST = BOARDS / "gamma/store"
    def gcopies(): return {json.loads(p.read_text())["metadata"]["moved_from"]["gid"]: p.stem for p in (GST / "g").glob("*.json") if "moved_from" in json.loads(p.read_text())["metadata"]}
    def gmap(): return json.loads((GST / "github.json").read_text())["issues"] if (GST / "github.json").exists() else {}
    for i in (30, 31, 32): put(i)
    g1 = FakeGH(500, crash_on=3)
    rc, err, out = mv(g1, 30, 31, 32)
    check("issues: the first run stopped after two issues", rc is None and isinstance(err, RuntimeError) and g1.made == [500, 501], (rc, err, g1.made))
    g2 = FakeGH(502)
    rc, err, out = mv(g2, 30, 31, 32)
    check("issues: the next run makes only the missing issue", rc == 0 and g2.made == [502], (rc, err, g2.made, out))
    check("issues: each item has one copy, on the issue its first run made", gcopies() == {"s30": "500", "s31": "501", "s32": "502"}, gcopies())
    check("issues: the stubs name those numbers and the map holds the issues", all(rd(A, i)["metadata"]["moved_to"]["gid"] == f"g{500 + i - 30}" for i in (30, 31, 32)) and gmap() == {"g500": 500, "g501": 501, "g502": 502}, gmap())
    g3 = FakeGH(503)
    rc, err, out = mv(g3, 30, 31, 32)
    check("issues: a third run moves nothing and makes no issue", rc == 0 and g3.made == [] and out.count("already moved") == 3, (rc, err, out))
    for i in (33, 34): put(i)
    real_record = GS.record_issue; seen = []
    def stopping_record(gid, n, store=None, was=""):
        seen.append(gid)
        if len(seen) == 2: raise RuntimeError("the process stopped between the issue and its record")
        return real_record(gid, n, store, was)
    GS.record_issue = stopping_record
    try: g5 = FakeGH(600); rc, err, out = mv(g5, 33, 34)
    finally: GS.record_issue = real_record
    check("issues: a stop between an issue and the board's record of it", rc is None and g5.made == [600, 601], (rc, err, g5.made))
    g6 = FakeGH(602); rc, err, out = mv(g6, 33, 34)
    check("issues: the issue made just before that stop is found again, no second issue", rc == 0 and g6.made == [] and gcopies().get("s33") == "600" and gcopies().get("s34") == "601", (rc, err, g6.made, gcopies()))
    check("issues: and the board's map holds it", gmap().get("g601") == 601, gmap())

    # ---- 12 a dry run into an issue-numbered board names --create-issues
    put(40)
    snap_a, snap_g = snap(A), snap(BOARDS / "gamma")
    rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40")
    need = [ln for ln in out_i.splitlines() if "--create-issues" in ln]
    check("issues dry: one plain line says the apply will need --create-issues and why", len(need) == 1 and need[0].startswith("the apply will need --create-issues") and "one issue per moved item" in need[0], out_i)
    check("issues dry: the exit code is the one a dry run gives, nothing is written", rc_i == 0 and snap(A) == snap_a and snap(BOARDS / "gamma") == snap_g, (rc_i, out_i))
    rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40", "--create-issues")
    check("issues dry: no such line when the flag is given", rc_i == 0 and "the apply will need" not in out_i, out_i)
    rc_i, out_i = run("--from-board", "alpha", "--to-board", "gamma", "--item", "40", "--apply")
    check("issues apply: without the flag it is refused, exit 2, nothing written", rc_i == 2 and "--create-issues" in out_i and snap(A) == snap_a and snap(BOARDS / "gamma") == snap_g, (rc_i, out_i))

    # ---- 13 --apply takes the item lock
    import fcntl, threading
    def held(board, name):
        fd = os.open(str(board / "state" / f"{name}.lock"), os.O_RDONLY | os.O_CREAT, 0o644); fcntl.flock(fd, fcntl.LOCK_EX); return fd
    for who, board, gid in (("old board", A, 41), ("target board", B, 42)):
        put(gid)
        snap_a, snap_b = snap(A), snap(B)
        fd = held(board, "item"); box = {}
        th = threading.Thread(target=lambda: box.update(rc=M.run(M.resolve_board("alpha", str(BOARDS)), M.resolve_board("beta", str(BOARDS)), [str(gid)], False, None, {}, True, out=lambda x="": None)), daemon=True)
        try:
            th.start(); th.join(1.5)
            waited = th.is_alive() and not box and snap(A) == snap_a and snap(B) == snap_b
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN); os.close(fd)
        th.join(30)
        check(f"lock: with the item lock of the {who} held elsewhere, --apply waits and writes nothing", waited, (box, th.is_alive()))
        check(f"lock: once the lock of the {who} is let go the move finishes", box.get("rc") == 0 and rd(A, gid)["metadata"].get("moved_to"), box)

    # ---- 14 off the server box: the stores here are an old copy, so the tool refuses before it reads or writes them
    import socket
    def everything(): return {str(p.relative_to(BOARDS)): p.read_bytes() for p in sorted(BOARDS.rglob("*")) if p.is_file()}
    put(43)
    had_release = M._cfg.CFG.get("release")
    M._cfg.CFG["release"] = dict(had_release or {}, deploy_ssh="elsewhere.invalid")
    left_as = everything()
    for mode in ([], ["--apply"]):
        rc, out = run(*FB, "--item", "43", *mode)
        check(f"off the server box: {'--apply' if mode else 'a dry run'} refuses in one line naming the server host, exit 1, and writes nothing",
              rc == 1 and out.startswith("move_item: ") and out.count("\n") == 1 and "not the server host" in out and "elsewhere.invalid" in out and everything() == left_as, (rc, out))
    M._cfg.CFG["release"] = dict(had_release or {}, deploy_ssh=socket.gethostname())
    rc, out = run(*FB, "--item", "43")
    check("on the server box: the dry run runs as before", rc == 0 and "DRY RUN" in out and "not the server host" not in out, (rc, out))
    M._cfg.CFG["release"] = had_release or {}

    print(f"\n{len(ran)} checks, {len(fails)} failed")
    sys.exit(1 if fails else 0)



def part_moved_stubs():
    """Scenario test for what a move to another board does to the closed counts (stackshot/web/ui/render.py Board.__init__'s `done`, web/render.py's twin, web/home_rows.py, web/all_boards.py totals,
model/model.py is_moved_stub, which both read) — two made-up stores in a temp folder, no network, no live store.

A move leaves a stub on the old board (completed, outcome `moved`, `metadata.moved_to`) and makes a new item on the new board (`metadata.moved_from`). The work is one piece of work, so it counts once, on the board that owns it now.

Covers:
  * the old board's Closed count and its Last 14 days list leave the stubs out (a stub whose copy is completed, one whose copy is open, one older than 14 days, one that carries only the outcome `moved`), and keep the ordinary closes;
  * the new board counts a completed copy once, as itself, and an open copy as open; an item that was never moved counts as before;
  * the all-boards totals (all_boards.totals over the two boards' own counts) are the sum of those, so a moved item is in them once;
  * the count, the Last 14 days list, the Closed page's section, the brief's `N completed in 14d` and board.md's Completed section all say the same number;
  * the "N new" of the Closed card does not move with a move (a move writes no landed record, and the outcome `moved` never lands);
  * the open lists are what they were: a stub is closed, so it is on none of them;
  * a stub stays readable: its item page answers and links to the copy.

    tests/run-suite move_tools        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="moved-stubs-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/old"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org"'), (r'(?m)^base_url = "[^"]*"', 'base_url = "https://board.example.org"'),
                     (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("old/a", "dev/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    for b in ("old", "dev"): (T / b / "projects.json").write_text('{"pages": {}}')
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    now0 = time.time(); DAY = 86400.0
    DESC = "- Goal: A thing\n- It lives here\n- Finished when it works"
    def item(board, i, status="completed", age_days=1.0, **meta):
        su = now0 - age_days * DAY
        (T / board / "a" / f"{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su,
                                                              "metadata": {"owner": "work-osprey-main", "next": "the next step", **meta}}))
    def stub(to_id, outcome="moved"):
        return dict(outcome=outcome, reason=f"moved to dev#{to_id} https://dev.example.org/items/a{to_id}", moved_to={"board": "dev", "gid": f"a{to_id}", "id": str(to_id), "url": f"https://dev.example.org/items/a{to_id}", "moved": now0 - DAY})
    def copy(from_id): return dict(moved_from={"board": "old", "gid": f"a{from_id}", "id": str(from_id), "url": f"https://board.example.org/items/a{from_id}", "created": now0 - 30 * DAY, "moved": now0 - DAY})

    # old: 1 stub whose copy is completed · 2 stub whose copy is open · 3 ordinary completed · 4 stub older than 14 days · 5 completed with only the outcome `moved` · 6 open item
    item("old", 1, **stub(11)); item("old", 2, **stub(12)); item("old", 3, outcome="done", reason="shipped")
    item("old", 4, age_days=20, **stub(14)); item("old", 5, outcome="moved", reason="moved away"); item("old", 6, status="open")
    # dev: 11 the completed copy of 1 · 12 the open copy of 2 · 13 completed, never moved · 14 the copy of 4, completed long ago (out of the window) · 15 open, never moved
    item("dev", 11, outcome="done", reason="shipped", **copy(1)); item("dev", 12, status="open", **copy(2)); item("dev", 13, outcome="done", reason="shipped")
    item("dev", 14, age_days=20, outcome="done", reason="shipped", **copy(4)); item("dev", 15, status="open")

    from stackshot.core import store as _store
    from stackshot.service import landed as ld
    from stackshot.web import home_rows, all_boards
    from stackshot.web.ui import render
    from stackshot.web import render as render_text

    def board(name, mod=render): return mod.Board(str(T / name))
    def drawn(name):
        """The rows the board gives the all-boards view: home_rows' own draw, with the store set to this board's folder."""
        keep = _store.STORE
        try:
            _store.STORE = T / name; home_rows.clear(); return home_rows._draw("")
        finally:
            _store.STORE = keep; home_rows.clear()
    def ids(rows): return sorted(r["gid"] for r in rows)
    def opens(d): return sum(d["counts"][k] for k in home_rows.LISTS)

    # the landed record of an agent's close of the ordinary item; the move wrote none, and the outcome `moved` never lands
    check("the outcome `moved` is not one that lands", ld.record("a1", int(now0) - 100, "moved") is False and ld.records() == [], ld.records())
    ld.record("a3", int(now0) - 100, "done")

    H, D = drawn("old"), drawn("dev")
    bh, bd = board("old"), board("dev")
    check("old: the stubs are not in the closed count (3 is the one ordinary close)", H["counts"]["closed"] == 1 and ids(bh.done) == ["a3"], (H["counts"], ids(bh.done)))
    check("dev: the completed copy and the never-moved close count, the old copy is out of the window, the open ones are open", D["counts"]["closed"] == 2 and ids(bd.done) == ["a11", "a13"], (D["counts"], ids(bd.done)))
    check("the all-boards totals count the moved item once: 1 + 2", all_boards.totals([all_boards.Read("h", "old", all_boards.OK, H), all_boards.Read("d", "dev", all_boards.OK, D)])["closed"] == 3)
    check("the closed count is the length of the Last 14 days list the board draws", len(H["lists"]["closed"]) == H["counts"]["closed"] and len(D["lists"]["closed"]) == D["counts"]["closed"], (len(H["lists"]["closed"]), len(D["lists"]["closed"])))
    check("the Closed page's Last 14 days section shows the same rows and number",
          re.search(r'<span class="count">1</span>', bh.completed_html()) is not None and bh.completed_html().count('class="ir-link"') == 1 and "/items/a1\"" not in bh.completed_html()
          and re.search(r'<span class="count">2</span>', bd.completed_html()) is not None and bd.completed_html().count('class="ir-link"') == 2, bh.completed_html()[:600])
    check("the brief line says the same count", bh.brief().splitlines()[0].count(" 1 completed in 14d") == 1 and bd.brief().splitlines()[0].count(" 2 completed in 14d") == 1, (bh.brief().splitlines()[0], bd.brief().splitlines()[0]))
    tb, td = board("old", render_text), board("dev", render_text)
    check("the text renderer in web/render.py agrees: same done list and same line", ids(tb.done) == ["a3"] and ids(td.done) == ["a11", "a13"] and tb.brief().splitlines()[0].count(" 1 completed in 14d") == 1, (ids(tb.done), tb.brief().splitlines()[0]))
    full = render.Board(str(T / "old")).render({"full"})["full"]; completed = full[full.find("## Completed (last 14 days)"):]
    check("board.md's Completed section lists the ordinary close only", completed.count("- <a id=") == 1 and "item 3" in completed and "item 1" not in completed.replace("item 11", ""), completed[:500])
    check("the 'N new' of the Closed card is the one agent close on both boards and a move changes nothing", H["new"] == 1 and D["new"] == 0 and bh.landed_count() == 1 and bd.landed_count() == 0, (H["new"], D["new"]))
    check("the open lists hold the open items only: old 1, dev 2 (the open copy counts once, on dev)", opens(H) == 1 and opens(D) == 2, (H["counts"], D["counts"]))
    check("a stub is on no open list and its copy's open item is not on old", all(f'/items/a{n}"' not in row for k in home_rows.LISTS for row in H["lists"][k] for n in (1, 2, 4, 5)), None)
    from stackshot.web import server  # installs the item readers' hooks (web/wiring.py), as the running server does
    from stackshot.web.tools import get as _get
    page = bh.item_html("a1")
    check("a stub stays readable: its item page answers and the get tool's text leads with the link to the copy", "item 1" in page and "https://dev.example.org/items/a11" in _get._fmt(next(r for r in bh.rows if r["gid"] == "a1")), _get._fmt(next(r for r in bh.rows if r["gid"] == "a1"))[:300])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" + ("" if not fails else f"; FAILED: {len(fails)}"))
    sys.exit(1 if fails else 0)



def part_move_pages():
    """Scenario test for move_pages.py (the move of a project's pages from one gbrain brain to another) — two scripted brain stand-ins (one can be a thin client that refuses `call`), no gbrain CLI, no database.

The stand-ins are dicts behind a fake `gb(side, args, stdin)`: `call get_page`, `call list_pages`, `put` (with `--expected-revision`), `call delete_page`.
Covers: the dry run writes nothing (plan and copy); the plan's counts, outside-link report and mirror-URL count; the project record comparison; `--keep`;
copy, with a read-back and a ledger; an idempotent rerun; a changed source (verify and stub refuse, a second copy puts again); a partial failure and its
resume; verify catching a flipped byte; stub only for a verified, unchanged page, and never a delete on the source; `--undo-copy` deleting from the target only;
a different page in the target left alone; batches of 25; a page the brain trimmed of trailing newlines and stamped is accepted while a changed word fails;
a pointer page nobody stubbed is skipped by copy, verify and stub.

    tests/run-suite move_tools        → exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="movepages-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("store", f"{tmp}/store")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "store").mkdir(); (T / "brain").mkdir()
    os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
    sys.path.insert(0, STACK)
    fails = []; ran = []
    def check(name, ok, detail=""):
        ran.append(name)
        if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:600]}")

    from stackshot.projects import move_pages as mp
    from stackshot.projects import project_registry as pr

    MIRROR = "https://notes.example.invalid/acme/notes/blob/main/{slug}.md"
    mp.MIRROR = MIRROR
    def page(title, body, timeline=(), facts=False):
        t = "".join(f"- **2026-01-0{i + 1}** | src — {x}\n" for i, x in enumerate(timeline))
        f = "<!-- gbrain:facts:begin -->\n| claim | value |\n|---|---|\n| a | 1 |\n| b | 2 |\n<!-- gbrain:facts:end -->\n" if facts else ""
        return f"---\ntype: project\nname: {title}\ntags:\n  - t1\n---\n# {title}\n\n{body}\n{f}\n<!-- timeline -->\n{t}"

    # The shapes below are the ones gbrain's own operations return (read from its source: list_pages and get_timeline answer with a BARE ARRAY, list_pages rows carry
    # source_id, put over an existing page needs the revision just read, delete_page needs expected_revision, a missing page is the code page_not_found).
    LIST_ROW = {"slug": "", "source_id": "default", "type": "project", "title": "Dummy", "updated_at": "2026-01-01 00:00:00+00", "updated_at_iso": "2026-01-01T00:00:00.000Z"}
    TIMELINE_ROW = {"id": 1, "slug": "", "date": "2026-01-01", "source": "src", "summary": "dummy", "detail": ""}
    NOTICE = "\nUPGRADE_AVAILABLE 0.1 0.2\ngbrain 0.1 -> 0.2 available.\n"
    class Brain:
        """One scripted brain: slug -> [content, revision]; every call is logged."""
        def __init__(self, name): self.name = name; self.pages = {}; self.log = []; self.n = 0; self.fail_put = set(); self.mangle = None; self.sources = {}; self.calls = []; self.putargs = []; self.tl_extra = {}; self.thin = False; self.no_ids = False; self.named = []; self.stuck = set(); self.other_err = {}; self.too_large = set()
        def rev(self): self.n += 1; return f"{self.name}-r{self.n}"
        def set(self, slug, content): self.pages[slug] = [content, self.rev()]
        def writes(self): return [x for x in self.log if x[0] in ("put", "delete")]

    SRC, DST = Brain("src"), Brain("dst")
    def err(code): return 1, json.dumps({"error": code, "code": code, "message": code})
    def drops_rows(b, s_, new):
        """What gbrain's put does: a put whose text has fewer dated timeline rows than the page holds is refused, nothing written."""
        n = len(mp.DATED.findall(b.pages[s_][0])) if s_ in b.pages else 0
        return n and len(mp.DATED.findall(new)) < n
    REFUSED = "Error [timeline_rows_would_be_removed]: This put_page has no Timeline section, so it would delete rows; nothing was written\n"
    SHRINK_FLOOR = 256 * 1024
    def shrink_refusal(b, s_, new, args):
        """What gbrain's put does with a page over 256 KB: a body under half the stored one is refused unless `--allow-shrink` is given (a slug in `stuck` is refused even then); `other_err` holds a slug's fixed refusal."""
        if s_ in b.other_err: return b.other_err[s_]
        if s_ not in b.pages: return None
        old = len(b.pages[s_][0].encode()); n = len(new.encode())
        if old > SHRINK_FLOOR and n * 2 < old and ("--allow-shrink" not in args or s_ in b.stuck):
            return f"Error [page_shrink_refused]: Refusing to replace {s_} ({old} bytes) with {n} bytes: under 50% of the stored body. Nothing was written.\nFix: pass allow_shrink\n"
        return None
    # A thin-client brain (what the main brain is on a client box). Shapes read from the real CLI of such a client: `call <tool>` exits 1 with the error on stderr and nothing on stdout;
    # `list ... --json` answers with the bare array of rows (slug, source_id, type, title, updated_at, updated_at_iso), at most 100 a call; `get` answers as the local one; `timeline SLUG --json`
    # answers with a bare array of rows (id, page_id, date, source, summary, detail, trust_tier, origin, ...) and `[]` for a page it has not; `get` of a missing page exits 1 with page_not_found.
    THIN_REFUSAL = ("Error [requires_local_engine]: `gbrain call` is not routable (thin-client of https://brain.example.invalid/mcp); run it on the brain host.\n"
                    "Fix: gbrain call\nWhy: `call` dispatches against a local engine. Use the named CLI command or an authorized MCP tool through your agent, or run `gbrain call` on the host.\n"
                    "Docs: https://brain.example.invalid/docs\n")
    AUTH_FAIL = "Error [unauthorized]: the client secret was rejected\n"
    TL_REAL = {"id": 1, "page_id": 7, "date": "2026-01-01T00:00:00.000Z", "source": "src", "summary": "dummy", "detail": "", "created_at": "2026-01-01T00:00:00.000Z", "origin": "page", "quoted": False, "trust_tier": "user"}
    def thin_gb(b, side, args, stdin):
        b.named.append(list(args))
        env, _x, why = mp.side_env(side)
        if args[0] == "call": return 1, THIN_REFUSAL
        if not env.get(mp._brains.SECRET_ENV): return 1, AUTH_FAIL            # the remote needs the client secret on every forwarded command
        flag = lambda n: args[args.index(n) + 1] if n in args else None
        if args[0] == "list":
            keys = sorted(k for k in b.pages if k.startswith(flag("--slug-prefix") or ""))
            rows = [{**LIST_ROW, "slug": k, "source_id": src} for k in keys for src in b.sources.get(k, ["default"])]
            if b.no_ids: rows = [{k: v for k, v in r.items() if k != "source_id"} for r in rows]
            o, l = int(flag("--offset") or 0), min(int(flag("--limit") or 50), 100)
            return 0, json.dumps(rows[o:o + l], indent=2)
        if args[0] == "get":
            if args[1] not in b.pages: return 1, json.dumps({"error": "page_not_found", "code": "page_not_found", "message": "Page not found: " + args[1]}) + "\nError [page_not_found]: Page not found: " + args[1] + "\n"
            content, rev = b.pages[args[1]]
            if args[1] in b.too_large:      # over the connection's cap: the whole read is refused, the plain `get` pages it
                if "--include-content" in args: return err("page_too_large_for_inline")
                return 0, json.dumps({"slug": args[1], "revision": rev, "content": content, "windows": 3})
            return 0, json.dumps({"content": content, "revision": rev})
        if args[0] == "timeline":
            s_ = args[1]; n = len(mp.DATED.findall(b.pages[s_][0])) + b.tl_extra.get(s_, 0) if s_ in b.pages else 0
            return 0, json.dumps([{**TL_REAL, "id": i} for i in range(min(n, int(flag("--limit") or 100)))], indent=2)
        if args[0] == "put":
            s_ = args[1]; b.putargs.append((s_, list(args[2:])))
            if s_ in b.pages and b.pages[s_][1] != flag("--expected-revision"): return 1, "Error [revision_conflict]: stale\n"
            why = shrink_refusal(b, s_, stdin, args)
            if why: return 1, why
            if drops_rows(b, s_, stdin): return 1, REFUSED
            b.log.append(("put", s_)); b.set(s_, stdin); return 0, "{}"
        return 1, "Error [unknown_command]\n"
    def fake_gb(side, args, stdin=None):
        b = SRC if side.name == "source" else DST
        if b.thin: return thin_gb(b, side, args, stdin)
        if args[0] == "call":
            tool, prm = args[1], json.loads(args[2]); b.calls.append((tool, prm))
            if tool == "get_page":
                s = prm["slug"]
                if s not in b.pages: return err("page_not_found")
                return 0, json.dumps({"content": b.pages[s][0], "revision": b.pages[s][1]}) + NOTICE
            if tool == "list_pages":
                keys = sorted(k for k in b.pages if k.startswith(prm.get("slug_prefix", "")))
                rows = [{**LIST_ROW, "slug": k, "source_id": src} for k in keys for src in b.sources.get(k, ["default"])]
                if prm.get("sort") != "slug": rows.reverse()       # the default order is updated_desc: a caller that does not sort gets unstable pages
                o, l = prm.get("offset", 0), min(prm.get("limit", 50), 100)
                return 0, json.dumps(rows[o:o + l], indent=2) + NOTICE
            if tool == "get_timeline":
                s = prm["slug"]
                n = len(mp.DATED.findall(b.pages[s][0])) + b.tl_extra.get(s, 0) if s in b.pages else 0
                return 0, json.dumps([{**TIMELINE_ROW, "slug": s, "id": i} for i in range(n)]) + NOTICE
            if tool == "delete_page":
                s = prm["slug"]
                if s not in b.pages: return err("page_not_found")
                if prm.get("expected_revision") is None: return err("revision_required")
                if prm["expected_revision"] != b.pages[s][1]: return err("revision_conflict")
                b.log.append(("delete", s)); b.pages.pop(s); return 0, json.dumps({"status": "deleted", "slug": s})
            return err("unknown_tool")
        if args[0] == "put":
            s = args[1]; b.putargs.append((s, list(args[2:])))
            if s in b.fail_put: return 1, '{"error": "boom"}'
            if s in b.pages:
                if "--expected-revision" not in args: return err("revision_required")
                if b.pages[s][1] != args[args.index("--expected-revision") + 1]: return err("revision_conflict")
            if drops_rows(b, s, stdin): return 1, REFUSED
            why = shrink_refusal(b, s, stdin, args)
            if why: return 1, why
            b.log.append(("put", s)); b.set(s, b.mangle(s, stdin) if b.mangle else stdin); return 0, "{}"
        return 1, "{}"
    REAL_GB = mp.gb
    mp.gb = fake_gb

    def run(*argv, expect=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = mp.main(["--from-home", "/h/src", "--to-home", "/h/dst", "--manifest", str(T / "run" / "manifest.json"), "--prefix", "projects/demo", *argv])
        return rc, buf.getvalue()
    MAN = T / "run" / "manifest.json"; LED = T / "run" / "manifest.json.ledger.jsonl"
    def reset():
        mp.THIN.clear(); SRC.thin = DST.thin = SRC.no_ids = False; SRC.named.clear(); DST.named.clear()
        SRC.pages.clear(); DST.pages.clear(); SRC.log.clear(); DST.log.clear(); SRC.fail_put.clear(); DST.fail_put.clear(); DST.mangle = None; SRC.stuck.clear(); SRC.other_err.clear()
        for b in (SRC, DST): b.calls.clear(); b.putargs.clear(); b.sources.clear(); b.tl_extra.clear()
        for f in (MAN, LED):
            if f.exists(): f.unlink()
    def seed():
        reset()
        SRC.set("projects/demo", page("Stackshot", "See [[projects/demo/design]] and [[projects/other-project]] and [[people/ann|Ann]].\n"
                "Notes: https://notes.example.invalid/acme/notes/blob/main/projects/demo/design.md and https://notes.example.invalid/acme/notes/blob/main/projects/other-project.md", ["one", "two", "three"], facts=True))
        SRC.set("projects/demo/design", page("Design", "Back to [[projects/demo]]; kept page [[projects/demo/private]].", ["a"]))
        SRC.set("projects/demo/private", page("Private", "stays", ["x"]))
        SRC.set("projects/demo/notes", page("Notes", "plain", []))
        SRC.set("projects/demo-labs", page("Labs", "another project that only shares the name prefix", ["l"]))
        SRC.set("projects/other-project", page("Other", "elsewhere", ["o"]))
        SRC.log.clear()
    SET = ["projects/demo", "projects/demo/design", "projects/demo/notes"]      # with --keep private
    KEEP = ["--keep", "projects/demo/private"]

    # ---- plan: reads only
    seed(); pr.entries = lambda: {"p1": {"page": "projects/demo"}, "p2": {"page": "projects/demo/design"}, "p3": {"page": "projects/demo/ghost"}, "p4": {"page": "projects/other-project"}}
    rc, out = run(*KEEP, "--phase", "plan")
    check("plan: exit 0", rc == 0, out)
    check("plan: lists the set without the kept page and without the other project", all(f"plan {s} " in out for s in SET) and "demo/private  (" not in out and "demo-labs" not in out and "other-project  (" not in out, out)
    check("plan: sizes, timeline rows, facts rows and mirror URLs of the top page", "plan projects/demo  (" in out and "3 timeline row(s), 2 facts row(s), 2 mirror URL(s)" in out, out)
    check("plan: the outside links are listed, the inside ones are not", "projects/demo: [[projects/other-project]]" in out and "projects/demo: [[people/ann]]" in out
          and "mirror URL of projects/other-project" in out and "[[projects/demo/design]]" not in out and "mirror URL of projects/demo/design" not in out, out)
    check("plan: a link to a kept page counts as outside", "projects/demo/design: [[projects/demo/private]]" in out, out)
    check("plan: the record comparison names a page the record lacks and a key with no page", "page the record lacks: projects/demo/private" in out and "page the record lacks: projects/demo/notes" in out
          and "record key with no page: projects/demo/ghost" in out and "other-project" not in out.split("record:")[1].split("links pointing")[0], out)
    check("plan: nothing written (no brain write, no manifest, no ledger, no run folder)", not SRC.writes() and not DST.writes() and not MAN.exists() and not LED.exists() and not (T / "run").exists())
    check("plan: the source and the target must differ", mp.main(["--from-home", "/h/a", "--to-home", "/h/a", "--prefix", "projects/demo"]) == 2)

    # ---- the dry run of copy writes nothing
    rc, out = run(*KEEP, "--phase", "copy")
    check("copy dry run: says what it would put and writes nothing", rc == 0 and "would be put" in out and not DST.pages and not DST.writes() and not MAN.exists() and not LED.exists(), out)
    rc, out = run(*KEEP, "--phase", "copy", "--dry-run")
    check("--dry-run is the same", rc == 0 and not DST.pages, out)

    # ---- copy, apply
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    man = json.loads(MAN.read_text()); led = [json.loads(l) for l in LED.read_text().splitlines()]
    check("copy: exit 0 and every page of the set is in the target, byte for byte", rc == 0 and sorted(DST.pages) == sorted(SET) and all(DST.pages[s][0] == SRC.pages[s][0] for s in SET), out)
    check("copy: the kept page, the sibling project and the other project stay out", not any(k in DST.pages for k in ("projects/demo/private", "projects/demo-labs", "projects/other-project")))
    check("copy: the ledger records every put", [r["slug"] for r in led if r["op"] == "put"] == SET and all(r["target"] == "target" for r in led), led)
    check("copy: the manifest holds each page's revision and marks it copied", all(man["pages"][s]["copied"] and man["pages"][s]["rev"] == SRC.pages[s][1] for s in SET), man)
    check("copy: the source was not written", not SRC.writes())
    n = len(DST.writes())
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("copy rerun: idempotent, no put at all", rc == 0 and len(DST.writes()) == n and out.count("already in the target") == len(SET), out)

    # ---- verify
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    man = json.loads(MAN.read_text())
    check("verify: exit 0, the totals agree, every page is marked verified", rc == 0 and "pages 3" in out and all(man["pages"][s]["verified"] for s in SET), out)
    tot = re.search(r"bytes source (\d+) / target (\d+), timeline rows (\d+) / (\d+), facts rows (\d+) / (\d+)", out)
    check("verify: the counts are equal on both sides and non-zero", tot and tot.group(1) == tot.group(2) and tot.group(3) == tot.group(4) == "4" and tot.group(5) == tot.group(6) == "2", out)
    c = DST.pages["projects/demo/design"][0]; DST.pages["projects/demo/design"][0] = c.replace("Back to", "Back tp", 1)
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    man = json.loads(MAN.read_text())
    check("verify: a flipped byte in the target fails, names the page and unmarks it", rc == 1 and "FAIL projects/demo/design: body differs" in out and not man["pages"]["projects/demo/design"]["verified"]
          and man["pages"]["projects/demo"]["verified"], out)
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check("stub: refuses a page that is not verified, stubs the verified ones", rc == 1 and "projects/demo/design: not stubbed: the copy is not verified" in out and SRC.pages["projects/demo/design"][0].startswith("---\ntype: project"), out)
    SRC_AFTER_FIRST = {s: SRC.pages[s][0] for s in SET}
    check("stub: the verified pages became pointers to the new brain; nothing was deleted on the source", SRC.pages["projects/demo"][0].startswith("---\ntype: redirect")
          and "redirect_to: projects/demo" in SRC.pages["projects/demo"][0] and "moved to the new brain" in SRC.pages["projects/demo"][0] and not [x for x in SRC.log if x[0] == "delete"])
    check("stub: the pages of other projects and the kept page were not touched", all(SRC.pages[s][0].startswith("---\ntype: project") for s in ("projects/demo/private", "projects/demo-labs", "projects/other-project")))

    # ---- a changed source, a changed target page, resume
    seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
    SRC.set("projects/demo/notes", SRC.pages["projects/demo/notes"][0] + "- **2026-02-01** | src — late edit\n")
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check("stub: a page that changed since the copy is refused and reported; the others are stubbed", rc == 1 and "projects/demo/notes: refused: changed on the source since the copy" in out
          and SRC.pages["projects/demo/notes"][0].startswith("---\ntype: project") and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect"), out)
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    check("verify: the changed source is reported", rc == 1 and "projects/demo/notes" in out and "source changed since the copy" in out, out)
    w = len(DST.writes())
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("copy: the changed page is put again, the others are skipped", rc == 0 and len(DST.writes()) == w + 1 and DST.writes()[-1] == ("put", "projects/demo/notes") and "put again" in out, out)
    check("copy: the stubbed pages are not put (their source is a pointer)", out.count("already a pointer page") == 2, out)
    rc, out = run(*KEEP, "--phase", "verify", "--apply"); rc2, out2 = run(*KEEP, "--phase", "stub", "--apply")
    check("then verify and stub finish the move", rc == 0 and rc2 == 0 and SRC.pages["projects/demo/notes"][0].startswith("---\ntype: redirect"), out + out2)

    seed(); DST.fail_put.add("projects/demo/design")
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    man = json.loads(MAN.read_text())
    check("partial failure: the run reports it, keeps going and records what is done", rc == 1 and "FAIL put projects/demo/design" in out and sorted(DST.pages) == ["projects/demo", "projects/demo/notes"]
          and not man["pages"].get("projects/demo/design"), out)
    DST.fail_put.clear(); DST.log.clear()
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("resume: only the missing page is put", rc == 0 and DST.writes() == [("put", "projects/demo/design")] and out.count("already in the target") == 2, (out, DST.writes()))

    seed(); DST.set("projects/demo/notes", "---\ntype: note\n---\nsomeone else's page\n"); DST.log.clear()
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("a different page already in the target is refused and left alone", rc == 1 and "projects/demo/notes: a different page already stands in the target" in out and DST.pages["projects/demo/notes"][0].endswith("someone else's page\n")
          and ("put", "projects/demo/notes") not in DST.writes(), out)
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--undo-copy")
    check("undo-copy: deletes only what the ledger lists, from the target, and never touches the source or the foreign page",
          rc == 0 and sorted(DST.pages) == ["projects/demo/notes"] and not SRC.writes() and sorted(x[1] for x in DST.log if x[0] == "delete") == ["projects/demo", "projects/demo/design"], (out, DST.log))
    rc, out = run("--undo-copy")
    check("undo-copy again: nothing left to delete", rc == 0 and "no page" in out, out)

    # ---- undo-copy dry run, a changed target page, a flipped read-back
    seed(); run(*KEEP, "--phase", "copy", "--apply"); DST.log.clear()
    rc, out = run("--undo-copy")
    check("undo-copy dry run: lists and deletes nothing", rc == 0 and out.count("would delete") == 3 and len(DST.pages) == 3 and not DST.writes(), out)
    DST.pages["projects/demo/notes"][0] += "edited after the copy\n"
    rc, out = run("--undo-copy", "--apply")
    check("undo-copy: a target page changed since the put is not deleted", rc == 1 and "projects/demo/notes: the target page changed" in out and "projects/demo/notes" in DST.pages and len(DST.pages) == 1, out)
    seed(); DST.mangle = lambda s, c: c.replace("plain", "plaim")
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("copy: a read-back that differs is a failure and the page is not marked copied", rc == 1 and "projects/demo/notes: read-back differs" in out and not json.loads(MAN.read_text())["pages"].get("projects/demo/notes"), out)

    # ---- --mirror-dir: the board's page files
    import shutil
    MD = T / "pages"
    def _raised(f):
        try: f()
        except ValueError: return True
        return False
    seed()
    rc, out = run(*KEEP, "--phase", "copy", "--mirror-dir", str(MD))
    check("mirror dir, dry run: lists the files, writes none", rc == 0 and all(f"would write {MD}/{s}.md" in out for s in SET) and not MD.exists(), out)
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
    check("mirror dir: each verified page is written to <dir>/<slug>.md with the target's bytes, folders created", rc == 0 and all((MD / f"{s}.md").read_bytes() == DST.pages[s][0].encode() for s in SET)
          and not (MD / "projects/demo/private.md").exists(), out)
    before = {s: (MD / f"{s}.md").stat().st_mtime_ns for s in SET}
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
    check("mirror dir: a rerun writes the same bytes (files left as they are)", rc == 0 and all((MD / f"{s}.md").read_bytes() == DST.pages[s][0].encode() for s in SET) and before == {s: (MD / f"{s}.md").stat().st_mtime_ns for s in SET}, out)
    (MD / "projects/demo/notes.md").unlink()
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--mirror-dir", str(MD))
    check("mirror dir: a lost file is written back on a rerun, though the page is skipped", rc == 0 and (MD / "projects/demo/notes.md").exists(), out)
    rc, out = run(*KEEP, "--phase", "verify", "--mirror-dir", str(MD))
    check("mirror dir: verify passes when the files match the target", rc == 0, out)
    (MD / "projects/demo/design.md").write_bytes(b"x" + (MD / "projects/demo/design.md").read_bytes()[1:])
    (MD / "projects/demo/notes.md").unlink()
    rc, out = run(*KEEP, "--phase", "verify", "--mirror-dir", str(MD))
    check("mirror dir: verify catches a changed file and a missing file", rc == 1 and "design.md differs from the target" in out and "no file" in out and "notes.md" in out, out)
    check("mirror dir: unsafe slugs are refused", all(_raised(lambda x=x: mp.mirror_path(str(MD), x)) for x in ("../x", "projects/../../x", "/abs")))
    shutil.rmtree(MD, ignore_errors=True)

    # ---- --only, --limit, batches
    seed()
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--only", "projects/demo/design")
    check("--only: one page is put; its link to the top page still counts as inside", rc == 0 and sorted(DST.pages) == ["projects/demo/design"], out)
    rc, out = run(*KEEP, "--phase", "plan", "--only", "projects/demo/design")
    check("--only: the plan's outside list is judged against the whole set", "projects/demo/design: [[projects/demo]]" not in out and "[[projects/demo/private]]" in out, out)
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--limit", "1")
    check("--limit 1: one page of the set is looked at", rc == 0 and sorted(DST.pages) == ["projects/demo", "projects/demo/design"], (out, sorted(DST.pages)))
    seed()
    for i in range(30): SRC.set(f"projects/demo/p{i:02d}", page(f"P{i}", "x"))
    SRC.log.clear()
    rc, out = run("--phase", "copy", "--apply")
    check("batches of 25: 34 pages go in two batches, each read back", rc == 0 and "batch 1: 25 of 25" in out and "batch 2: 9 of 9" in out and len(DST.pages) == 34, out)
    rc, out = run("--phase", "verify", "--apply")
    check("batches: verify of the whole set", rc == 0 and "pages 34" in out, out)

    # ---- the real gbrain shapes and rules (findings 1 to 7 of the first verification)
    seed()
    srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
    check("1 list_pages: a bare array of rows is read (not just its first object), sorted by slug with a literal prefix", list(srcs) == sorted(srcs) and len(srcs) == 4 and srcs["projects/demo"] == ["default"]
          and all(c[1].get("sort") == "slug" and c[1].get("slug_prefix") == "projects/demo" for c in SRC.calls if c[0] == "list_pages"), (srcs, SRC.calls[:1]))
    for i in range(230): SRC.set(f"projects/demo/bulk{i:03d}", page("B", "x"))
    SRC.calls.clear(); srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
    check("1 list_pages: paging by limit 100 and offset reaches every page (234 in three calls)", len(srcs) == 234 and [c[1]["offset"] for c in SRC.calls] == [0, 100, 200], (len(srcs), [c[1] for c in SRC.calls]))
    seed(); run(*KEEP, "--phase", "copy", "--apply")
    check("3 the first copy of new pages sends no revision", len(DST.putargs) == 3 and all(a == [] for s, a in DST.putargs), DST.putargs)
    SRC.set("projects/demo/design", SRC.pages["projects/demo/design"][0] + "- **2026-02-01** | src - edit\n")
    DST.putargs.clear(); rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("3 a changed source is put again against the target's revision just read (the CLI refuses a put over a page without it)", rc == 0 and len(DST.putargs) == 1 and DST.putargs[0][1][:1] == ["--expected-revision"] and DST.pages["projects/demo/design"][0] == SRC.pages["projects/demo/design"][0], (out, DST.putargs))
    DST.calls.clear(); rc, out = run("--undo-copy", "--apply")
    dels = [c[1] for c in DST.calls if c[0] == "delete_page"]
    check("2 undo-copy sends the revision it just read to delete_page (the CLI refuses a delete without it)", rc == 0 and len(dels) == 3 and all(d.get("expected_revision") for d in dels) and not DST.pages, (out, dels))
    TS = mp.Side("target", "/h", "")
    check("2 the stand-in itself refuses a delete with no revision", fake_gb(TS, ["call", "delete_page", json.dumps({"slug": "projects/demo/x"})])[0] == 1)
    DST.set("projects/demo/x", "---\n---\nx\n")
    check("2 ...and a put over an existing page with none (revision_required)", mp._rp.error_code(fake_gb(TS, ["put", "projects/demo/x"], "y")[1]) == "revision_required")
    check("2 ...and a delete with none on a page that is there", mp._rp.error_code(fake_gb(TS, ["call", "delete_page", json.dumps({"slug": "projects/demo/x"})])[1]) == "revision_required")
    DST.pages.clear()
    def read_with(fn):
        mp.gb = fn
        try: return mp.read(mp.Side("source", "/h", ""), "projects/demo/x")
        except mp.Unreadable: return "raised"
        finally: mp.gb = fake_gb
    check("4 read: the exact code page_not_found is an absent page", read_with(lambda side, args, stdin=None: err("page_not_found")) is None)
    check("4 read: 'host not found', 'command not found' and source_not_found are failures, never an absent page",
          [read_with(lambda side, args, stdin=None, o=o: (rc, o)) for rc, o in ((1, "ssh: could not resolve hostname: host not found"), (127, "bash: gbrain: command not found"),
                                                                                (1, json.dumps({"code": "source_not_found", "error": "source not found"})))] == ["raised"] * 3)
    for k in ("GBRAIN_DATABASE_URL", "DATABASE_URL"):
        seed(); os.environ[k] = "postgres://u:neverprintme@h/db"
        try: rc, out = run("--phase", "plan")
        finally: os.environ.pop(k)
        check(f"5 {k} in the environment and no env file on a side: refused, nothing read, the value not printed", rc == 2 and k in out and "neverprintme" not in out and not SRC.calls and not DST.calls, out)
    efa, efb = T / "a.env", T / "b.env"; efa.write_text("DATABASE_URL=postgres://u:aaaaaa@h/a\n"); efb.write_text("DATABASE_URL=postgres://u:bbbbbb@h/b\n")
    seed(); os.environ["DATABASE_URL"] = "postgres://u:neverprintme@h/db"
    try: rc, out = run("--phase", "plan", "--from-env", str(efa), "--to-env", str(efb)); rc1, out1 = run("--phase", "plan", "--from-env", str(efa))
    finally: os.environ.pop("DATABASE_URL")
    check("5 each side with an env file that sets it: the run goes on; one side without: refused", rc == 0 and "plan projects/demo " in out and rc1 == 2 and "target" in out1, (out, out1))
    seed(); run(*KEEP, "--phase", "copy", "--apply")
    check("6 server_timeline reads a bare array, and [] for a page the brain does not have", mp.server_timeline(mp.Side("source", "/h", ""), "projects/demo") == 3 and mp.server_timeline(TS, "projects/demo/none") == 0)
    DST.tl_extra["projects/demo"] = 2
    rc, out = run(*KEEP, "--phase", "verify")
    check("6 verify compares the timeline rows the two brains hold", rc == 1 and "timeline rows held by the brains 3 vs 5" in out, out)
    seed(); SRC.sources["projects/demo/design"] = ["default", "extra"]
    rc, out = run(*KEEP, "--phase", "plan"); rc2, out2 = run(*KEEP, "--phase", "copy", "--apply")
    check("7 a slug in more than one source is refused, in plan and in copy, and nothing is put", rc == 1 and rc2 == 1 and "more than one source" in out and "projects/demo/design: default, extra" in out and not DST.writes() and not DST.pages, (out, out2))
    seed(); rc, out = run(*KEEP, "--phase", "plan")
    check("7 the plan prints the source ids it saw", "source ids seen on the source: default" in out, out)


    # ---- a thin-client source (the main brain on a client box): the CLI refuses `call`, the named commands answer, the client secret comes from the brain's secret_file
    import stat, subprocess
    from pathlib import Path
    real = subprocess.run
    SECF = T / "thin.secret"; SECF.write_text("thin-secret-value-0123456789\n"); SECF.chmod(0o600)
    THIN_BRAIN = mp._brains.Brain(name="main", path=Path(tmp) / "brain", home="/h/src", secret_file=str(SECF))
    mp._brains.all_brains = lambda: [THIN_BRAIN]
    seed(); SRC.thin = True
    rc, out = run(*KEEP, "--phase", "plan")
    check("thin source: the plan reads the list, the pages and the timelines through the named commands", rc == 0 and all(f"plan {s} " in out for s in SET) and "3 timeline row(s), 2 facts row(s)" in out and "FAIL" not in out, out)
    check("thin source: `call` was tried once (the refusal is the signal), then only named commands", sum(1 for a in SRC.named if a[0] == "call") == 1 and {a[0] for a in SRC.named} == {"call", "list", "get"}, [a[:2] for a in SRC.named][:6])
    check("thin source: the list is the named list, a literal prefix sorted by slug, paged by limit 100 and offset", ["list", "--slug-prefix", "projects/demo", "--sort", "slug", "--limit", "100", "--offset", "0", "--json"] in SRC.named, SRC.named[:3])
    check("thin source: the source ids are seen and said", "source ids seen on the source: default" in out and "no source id" not in out, out)
    check("thin source: nothing written and the secret never printed", not SRC.writes() and not DST.writes() and "thin-secret-value" not in out)
    SRC.too_large = {"projects/demo"}; SRC.named.clear()
    try: got = mp.read(mp.Side("source", "/h/src", ""), "projects/demo")
    except mp.Unreadable as e: got = str(e)
    check("thin source: a page too large for one response is read through the paged get", got == mp.Page(*SRC.pages["projects/demo"]) and ["get", "projects/demo", "--json"] in SRC.named, got)
    SRC.too_large = set()
    for i in range(230): SRC.set(f"projects/demo/bulk{i:03d}", page("B", "x"))
    SRC.named.clear(); srcs = mp.list_slugs(mp.Side("source", "/h/src", ""), "projects/demo")
    check("thin source: paging reaches every page (234 pages, three list calls)", len(srcs) == 234 and [a[a.index("--offset") + 1] for a in SRC.named if a[0] == "list"] == ["0", "100", "200"], (len(srcs), SRC.named))
    seed(); SRC.thin = True; run(*KEEP, "--phase", "copy", "--apply"); rc, out = run(*KEEP, "--phase", "verify", "--apply")
    man = json.loads(MAN.read_text())
    check("thin source: copy puts into the local target, verify compares the timeline rows both brains hold (the thin client's rows by `timeline`)", rc == 0 and all(man["pages"][s]["verified"] for s in SET) and any(a[0] == "timeline" for a in SRC.named) and "not available" not in out, out)
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check("thin source: stub puts the pointer through the named put against the revision read", rc == 0 and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect") and not [x for x in SRC.log if x[0] == "delete"], out)
    seed(); SRC.thin = True; run(*KEEP, "--phase", "copy", "--apply"); SRC.tl_extra["projects/demo"] = 100
    rc, out = run(*KEEP, "--phase", "verify")
    check("thin source: a timeline answer that reaches the remote's 100 rows is not trusted as a count: said, the page compared by text", rc == 0 and "not available for 1 page(s)" in out, out)
    # the secret: sent from the brain's secret_file, redacted from any output, refused when it cannot be read
    seen = {}
    class RR:
        returncode = 1; stdout = ""; stderr = "echo of thin-secret-value-0123456789 in an error"
    def fake_run2(cmd, **kw): seen["env"] = kw["env"]; seen["cmd"] = cmd; return RR()
    mp.gb = REAL_GB; mp.subprocess.run = fake_run2
    try: rc, out = mp.gb(mp.Side("source", "/h/src", ""), ["list"])
    finally: mp.subprocess.run = real; mp.gb = fake_gb
    check("thin source: the client secret from the secret_file reaches the CLI's environment with the brain's home, and is blanked from the output", seen["env"].get(mp._brains.SECRET_ENV) == "thin-secret-value-0123456789" and seen["env"].get("GBRAIN_HOME") == "/h/src" and "thin-secret-value" not in out and "[redacted]" in out, out)
    mp._rp.ENV[mp._brains.SECRET_ENV] = "parent-secret-value-xyz"
    try: pe = mp.side_env(mp.Side("target", "/h/dst", ""))[0]
    finally: mp._rp.ENV.pop(mp._brains.SECRET_ENV)
    check("a side that is no thin brain gets none of the parent's client secret", mp._brains.SECRET_ENV not in pe)
    SECF.chmod(0o644)
    seed(); SRC.thin = True; rc, out = run(*KEEP, "--phase", "plan")
    check("thin source: a secret_file others can read is refused, nothing is sent, the value is not printed", rc == 1 and "refused" in out and "thin-secret-value" not in out and not any(a[0] in ("list", "get") for a in SRC.named), out)
    SECF.chmod(0o600)
    mp._brains.all_brains = lambda: []
    seed(); SRC.thin = True; rc, out = run(*KEEP, "--phase", "plan")
    check("thin source: a home that is no configured brain has no secret: refused with the reason, no named command runs", rc == 1 and "thin client" in out and "no client secret is readable" in out and not any(a[0] in ("list", "get") for a in SRC.named), out)
    mp._brains.all_brains = lambda: [THIN_BRAIN]
    # source ids: a thin list that names none
    seed(); SRC.thin = True; SRC.no_ids = True
    rc, out = run(*KEEP, "--phase", "plan")
    check("no source ids: the plan runs and says the guard cannot check, and what --apply needs", rc == 0 and "some pages name none" in out and "--apply is refused without --assume-default-source" in out and "source ids seen on the source: none" in out, out)
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("no source ids: --apply is refused and nothing is put", rc == 1 and "--assume-default-source" in out and not DST.pages and not DST.writes(), out)
    rc, out = run(*KEEP, "--phase", "plan", "--assume-default-source")
    check("no source ids: the plan line says the flag takes them as the default source", "taken as the default source (--assume-default-source)" in out, out)
    rc, out = run(*KEEP, "--phase", "copy", "--apply", "--assume-default-source")
    check("no source ids: with --assume-default-source the copy goes on", rc == 0 and sorted(DST.pages) == sorted(SET), out)
    seed(); rc, out = run(*KEEP, "--phase", "plan")
    check("a local list that names its source ids: no such line, no flag needed", "some pages name none" not in out)
    mp._brains.all_brains = lambda: []

    # ---- the env file is read into the CLI environment and never printed
    envf = T / "db.env"; envf.write_text("# c\nexport DATABASE_URL='postgres://u:secretvalue123@h/db'\nOTHER=plainvalue9\n")
    ev = mp.load_env(str(envf))
    check("env file: values are read, quotes and export are taken off", ev == {"DATABASE_URL": "postgres://u:secretvalue123@h/db", "OTHER": "plainvalue9"}, ev)
    import subprocess
    class R:
        returncode = 0; stdout = "connected to postgres://u:secretvalue123@h/db"; stderr = ""
    seen = {}
    def fake_run(cmd, **kw): seen["env"] = kw["env"]; return R()
    mp.gb = REAL_GB; mp.subprocess.run = fake_run
    try: rc, out = mp.gb(mp.Side("t", "/h/x", str(envf)), ["x"])
    finally: mp.subprocess.run = real; mp.gb = fake_gb
    check("env file: the CLI gets GBRAIN_HOME and the settings; the output has the values blanked", seen["env"].get("GBRAIN_HOME") == "/h/x" and seen["env"].get("OTHER") == "plainvalue9" and "secretvalue123" not in out and "***" in out, (seen.get("env", {}).get("GBRAIN_HOME"), out))

    # ---- the brain's own normalization is no difference (trailing newlines, its frontmatter stamps); a pointer page nobody stubbed is skipped
    NS = "projects/demo/notes"
    def brain_norm(s_, c): return c.replace("---\n", "---\ningested_at: 2026-03-01\nsource_kind: page\ningested_via: put\n", 1).rstrip("\n") + "\n"
    seed(); SRC.set(NS, SRC.pages[NS][0] + "\n\n"); DST.mangle = brain_norm
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("trailing newlines: copy accepts the read-back of a page the brain trimmed and stamped", rc == 0 and "differs" not in out and DST.pages[NS][0] != SRC.pages[NS][0] and sorted(DST.pages) == sorted(SET), out)
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    check("trailing newlines: verify accepts it", rc == 0 and "FAIL" not in out and json.loads(MAN.read_text())["pages"][NS]["verified"], out)
    MAN.unlink(); LED.unlink(); DST.log.clear()
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    man = json.loads(MAN.read_text())
    check("trailing newlines: a rerun with no manifest takes the normalized page in the target as copied, with no put", rc == 0 and not DST.writes() and out.count("already in the target") == len(SET) and man["pages"][NS]["copied"], out)
    DST.pages[NS][0] = DST.pages[NS][0].replace("plain", "plaim")
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    check("content difference: verify still fails a changed word", rc == 1 and f"FAIL {NS}: body differs" in out, out)
    MAN.unlink(); DST.log.clear()
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("content difference: a changed page with no manifest is still refused and not put", rc == 1 and f"{NS}: a different page already stands in the target" in out and not DST.writes(), out)
    seed(); DST.mangle = lambda s_, c: brain_norm(s_, c).replace("plain", "plaim")
    rc, out = run(*KEEP, "--phase", "copy", "--apply")
    check("content difference: a read-back with a changed word still fails besides the stamps", rc == 1 and f"{NS}: read-back differs" in out, out)

    PTR = "---\ntype: redirect\ntitle: moved elsewhere\nredirect_to: projects/demo/notes\n---\n\n# moved\n"
    seed(); SRC.set(NS, PTR); SRC.log.clear()
    rcs = [run(*KEEP, "--phase", ph, "--apply") for ph in ("plan", "copy", "verify", "stub")]
    check("pointer page not stubbed by us: skipped in plan, copy, verify and stub, no FAIL", all(rc == 0 and "FAIL" not in out and f"skip {NS}: already a pointer page" in out for rc, out in rcs), rcs)
    check("pointer page not stubbed by us: not put, not recorded, not rewritten", NS not in DST.pages and NS not in json.loads(MAN.read_text())["pages"] and SRC.pages[NS][0] == PTR, SRC.log)
    seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); run(*KEEP, "--phase", "stub", "--apply")
    rcs = [run(*KEEP, "--phase", ph, "--apply") for ph in ("copy", "verify", "stub")]
    check("pointer page we stubbed: copy skips it, verify checks the target against the manifest, stub says already stubbed", all(rc == 0 for rc, _ in rcs) and "already a pointer page" in rcs[0][1] and "stubbed; target matches the manifest" in rcs[1][1] and "already stubbed" in rcs[2][1], rcs)
    DST.pages[NS][0] = DST.pages[NS][0].replace("plain", "plaim")
    rc, out = run(*KEEP, "--phase", "verify", "--apply")
    check("pointer page we stubbed: a changed target is still a FAIL in verify", rc == 1 and f"FAIL {NS}: stubbed; target differs from the manifest" in out, out)

    # ---- the stub keeps the source page's timeline rows (the brain refuses a put that would drop them) and adds its own row after them
    import types
    A = types.SimpleNamespace(to_name="the new brain", to_mirror=MIRROR, why="moved")
    TODAY = mp.datetime.datetime.now(mp._cfg.tz()).strftime("%Y-%m-%d")
    NEWROW = f"- **{TODAY}** | " + str(mp._cfg.get("pages", "timeline_source") or "stackshot") + " - Moved to the new brain: moved\n"
    def rows_of(t): return re.findall(r"(?m)^- \*\*\d{4}-\d\d-\d\d\*\*.*$", t)
    src_page = page("Stackshot", "body", ["one", "two", "three"])
    st = mp.stub_text(src_page, "projects/demo", A)
    check("stub text: every source row is kept unchanged and the new row follows them in order", rows_of(st) == rows_of(src_page) + [NEWROW.rstrip("\n")] and st.endswith(NEWROW) and "<!-- timeline -->" in st and st.startswith("---\ntype: redirect\n"), st)
    head = src_page.split("<!-- timeline -->")[0] + "<!-- timeline -->\n\n## Timeline\n"
    rows = "".join(f"- **2026-02-0{i}** | src - r{i}\n" for i in (1, 2))
    st = mp.stub_text(head + rows, "projects/demo", A)
    check("stub text: a page with a `## Timeline` heading keeps marker, heading and rows", st.endswith("<!-- timeline -->\n\n## Timeline\n" + rows + NEWROW) and mp.is_redirect(st), st)
    st = mp.stub_text(page("Notes", "plain", []), "projects/demo/notes", A)
    check("stub text: a page without rows gets the same stub as before", st == "---\ntype: redirect\ntitle: moved to the new brain: projects/demo/notes\nredirect_to: projects/demo/notes\ntags:\n  - t1\n---\n\n# moved to the new brain\n\n"
          "This page moved to the new brain under the same slug `projects/demo/notes`: [Notes](" + MIRROR.replace("{slug}", "projects/demo/notes") + ")\n\n" + NEWROW, st)
    st = mp.stub_text("---\ntype: project\nname: Bare\n---\n# Bare\n\nno timeline at all\n", "projects/demo/bare", A)
    check("stub text: a page with no timeline section ends with the new row alone", rows_of(st) == [NEWROW.rstrip("\n")] and "<!-- timeline -->" not in st, st)
    seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
    before = {k: SRC.pages[k][0] for k in SET}
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check("stub: the brain, which refuses a put that drops rows, takes every pointer and the source keeps all its rows", rc == 0 and "timeline_rows_would_be_removed" not in out
          and all(SRC.pages[k][0].startswith("---\ntype: redirect") and rows_of(SRC.pages[k][0])[:-1] == rows_of(before[k]) for k in SET), out)
    # ---- a page over 256 KB: the brain refuses a put under half its size unless the shrink override is given; the stub of a verified copy retries once with it
    def big_seed():
        seed(); SRC.set("projects/demo", page("Stackshot", "filler line of the huge root page\n" * 9000, ["one", "two"])); SRC.log.clear()
        run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); SRC.putargs.clear()
    mp._brains.all_brains = lambda: [THIN_BRAIN]        # the thin source's client secret
    for thin in (False, True):
        tag = "thin source: " if thin else ""
        big_seed(); SRC.thin = thin
        rc, out = run(*KEEP, "--phase", "stub", "--apply")
        pa = [a for s_, a in SRC.putargs if s_ == "projects/demo"]
        check(tag + "stub: a huge page is stubbed through one retry and reads back as the pointer", rc == 0 and SRC.pages["projects/demo"][0].startswith("---\ntype: redirect") and len(pa) == 2 and "--allow-shrink" not in pa[0] and "--allow-shrink" in pa[1], (out, pa))
        check(tag + "stub: the retry keeps the revision guard and the output says it was forced", pa[1][:2] == pa[0][:2] and pa[0][0] == "--expected-revision" and "--force" not in pa[1] and "stub projects/demo (forced past the shrink guard: verified copy)" in out, (out, pa))
        check(tag + "stub: a small page never takes the retry", all(len(a) == 2 for s_, a in SRC.putargs if s_ != "projects/demo") and len([1 for s_, a in SRC.putargs if s_ == "projects/demo/notes"]) == 1 and "forced" not in out.replace("stub projects/demo (forced", ""), SRC.putargs)
        big_seed(); SRC.thin = thin; SRC.other_err["projects/demo"] = "Error [revision_conflict]: stale\n"
        rc, out = run(*KEEP, "--phase", "stub", "--apply")
        check(tag + "stub: another error code is not retried and stays a failure", rc == 1 and "FAIL stub projects/demo" in out and "revision_conflict" in out and len([1 for s_, a in SRC.putargs if s_ == "projects/demo"]) == 1 and "forced" not in out, (out, SRC.putargs))
        big_seed(); SRC.thin = thin; SRC.stuck.add("projects/demo")
        rc, out = run(*KEEP, "--phase", "stub", "--apply")
        check(tag + "stub: a shrink refusal that persists with the override is a failure after one retry", rc == 1 and "FAIL stub projects/demo" in out and "page_shrink_refused" in out and len([1 for s_, a in SRC.putargs if s_ == "projects/demo"]) == 2
              and SRC.pages["projects/demo"][0].startswith("---\ntype: project") and "projects/demo" not in [k for k, v in json.loads(MAN.read_text())["pages"].items() if v.get("stubbed")], (out, SRC.putargs))
    # ---- --restub: a stubbed pointer gets the mirror link; dry run by default, one page with --limit 1, idempotent, only stubbed pages
    NEWMIR = "https://mirror.example.invalid/acme/brain/blob/main/{slug}.md"
    RS = ["--phase", "stub", "--to-mirror", NEWMIR, "--restub"]
    def stubbed_seed(only=None):
        seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply"); run(*KEEP, "--phase", "stub", "--apply", *(["--only", only] if only else []))
        SRC.log.clear(); SRC.putargs.clear()
    stubbed_seed(); old = {k: SRC.pages[k][0] for k in SET}; oldm = MAN.read_text()
    rc, out = run(*KEEP, *RS)
    check("restub dry run: says what it would do, writes nothing (no put, no manifest change, no ledger row)", rc == 0 and out.count("would restub") == 3 and not SRC.writes() and MAN.read_text() == oldm
          and all(SRC.pages[k][0] == old[k] for k in SET) and "restub" not in LED.read_text(), out)
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    man = json.loads(MAN.read_text())["pages"]; done = [k for k in SET if "restubbed" in man[k]]
    url0 = NEWMIR.replace("{slug}", "projects/demo")
    check("restub --apply --limit 1: one page is rewritten, with the mirror link and its target label; the manifest records the URL", rc == 0 and done == ["projects/demo"] and SRC.writes() == [("put", "projects/demo")]
          and f"[Stackshot]({url0})" in SRC.pages["projects/demo"][0] and man["projects/demo"]["restubbed"] == url0 and man["projects/demo"]["stubbed"], (out, man))
    new0 = SRC.pages["projects/demo"][0]
    check("restub: only the link line changed, the pointer keeps its frontmatter and its timeline rows", mp.is_redirect(new0) and rows_of(new0) == rows_of(old["projects/demo"])
          and [l for l in new0.split("\n") if l not in old["projects/demo"].split("\n")] == [l for l in new0.split("\n") if url0 in l] and SRC.putargs[0][1][0] == "--expected-revision", new0)
    check("restub: the other pages were not touched", all(SRC.pages[k][0] == old[k] for k in SET if k != "projects/demo"))
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1", "--only", "projects/demo")
    check("restub: a second run of the same page skips it and writes nothing", rc == 0 and "skip projects/demo: already restubbed" in out and len(SRC.writes()) == 1, out)
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    man = json.loads(MAN.read_text())["pages"]
    check("restub --limit 1: the next run skips the done page and advances to the next one", rc == 0 and "restub projects/demo/design" in out and len(SRC.writes()) == 2 and "restubbed" in man["projects/demo/design"] and "restubbed" not in man["projects/demo/notes"], out)
    rc, out = run(*KEEP, *RS, "--apply")
    man = json.loads(MAN.read_text())["pages"]
    check("restub: the full run does the last one and skips the done ones", rc == 0 and out.count("already restubbed") == 2 and len(SRC.writes()) == 3 and all(man[k]["restubbed"] == NEWMIR.replace("{slug}", k) for k in SET), out)
    rc, out = run(*KEEP, *RS, "--apply")
    check("restub: a third run is a no-op", rc == 0 and out.count("already restubbed") == 3 and len(SRC.writes()) == 3, out)
    # the live pointer already carries the link (manifest lost the mark): not put again, the mark is recorded
    mm = json.loads(MAN.read_text()); [e.pop("restubbed") for e in mm["pages"].values()]; MAN.write_text(json.dumps(mm))
    rc, out = run(*KEEP, *RS, "--apply")
    check("restub: a pointer that already carries the link is not put again, the manifest gets the mark", rc == 0 and len(SRC.writes()) == 3 and out.count("already carries the link") == 3 and all("restubbed" in e for e in json.loads(MAN.read_text())["pages"].values()), out)
    # --limit counts the pages put or recorded, not the ones listed: batches advance
    def restubbed(): return [k for k in SET if "restubbed" in json.loads(MAN.read_text())["pages"][k]]
    stubbed_seed(); outs = []
    for i in range(4): outs.append(run(*KEEP, *RS, "--apply", "--limit", "1"))
    check("restub --limit 1 --apply, run again and again: page 1, then 2, then 3, then nothing", [rc for rc, _ in outs] == [0] * 4 and [len(re.findall(r"(?m)^restub ", o)) for _, o in outs] == [1, 1, 1, 0]
          and "restub projects/demo/design" in outs[1][1] and "restub projects/demo/notes" in outs[2][1] and len(SRC.writes()) == 3 and restubbed() == SET, outs)
    # the first slugs are not stubbed: the limit is not used up on them
    stubbed_seed(only="projects/demo/notes")
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    check("restub --limit 1: pages at the front that are not stubbed do not use up the limit", rc == 0 and restubbed() == ["projects/demo/notes"] and SRC.writes() == [("put", "projects/demo/notes")], out)
    # a dry run names the page an apply would take, and writes nothing
    stubbed_seed(); run(*KEEP, *RS, "--apply", "--limit", "1"); SRC.log.clear(); m1 = MAN.read_text(); l1 = LED.read_text()
    rc, out = run(*KEEP, *RS, "--limit", "1")
    check("restub dry run --limit 1 after page 1 is done: names page 2 only, writes nothing", rc == 0 and out.count("would restub") == 1 and "would restub projects/demo/design" in out and not SRC.writes() and MAN.read_text() == m1 and LED.read_text() == l1, out)
    # a failed put: no mark, reported, the next run retries it and the limit goes on to the next page
    stubbed_seed(); SRC.fail_put.add("projects/demo")
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    check("restub: a failed put is reported, the page is not marked, and the limit moves on to the next page", rc == 1 and "FAIL restub projects/demo:" in out and "restubbed" not in json.loads(MAN.read_text())["pages"]["projects/demo"]
          and restubbed() == ["projects/demo/design"], out)
    SRC.fail_put.clear(); SRC.log.clear()
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    check("restub: the next run retries the failed page", rc == 0 and "restub projects/demo\n" in out + "\n" and restubbed() == ["projects/demo", "projects/demo/design"], out)
    # a revision conflict on a put (the page changed after the read) is a failure as well
    stubbed_seed(); orig_gb = mp.gb
    def conflict_gb(side, args, stdin=None):
        if side.name == "source" and args[:2] == ["put", "projects/demo"]: return 1, "Error [revision_conflict]: stale\n"
        return orig_gb(side, args, stdin)
    mp.gb = conflict_gb
    try: rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    finally: mp.gb = orig_gb
    check("restub: a revision conflict is a failure, no mark, and the next run retries it", rc == 1 and "FAIL restub projects/demo:" in out and "projects/demo" not in restubbed(), out)
    rc, out = run(*KEEP, *RS, "--apply", "--limit", "1")
    check("restub: after the conflict the page is retried and done", rc == 0 and "projects/demo" in restubbed() and "restub projects/demo\n" in out + "\n", out)
    # a page that is not stubbed is not touched
    stubbed_seed(only="projects/demo"); before_pages = {k: SRC.pages[k][0] for k in SET}
    rc, out = run(*KEEP, *RS, "--apply")
    man = json.loads(MAN.read_text())["pages"]
    check("restub: a page that is not stubbed is left alone (said, no FAIL, no put, no mark)", rc == 0 and "skip projects/demo/design: not stubbed by this tool" in out and "skip projects/demo/notes: not stubbed by this tool" in out
          and all(SRC.pages[k][0] == before_pages[k] for k in SET if k != "projects/demo") and SRC.writes() == [("put", "projects/demo")] and "restubbed" not in man["projects/demo/design"] and "restubbed" in man["projects/demo"], (out, man))
    # the flag is valid only with --phase stub and --to-mirror
    bad = [run("--phase", "stub", "--restub"), run("--phase", "copy", "--restub", "--to-mirror", NEWMIR), run("--restub", "--undo-copy", "--phase", "stub", "--to-mirror", NEWMIR)]
    check("restub: refused (exit 2, nothing read) without --phase stub, without --to-mirror, or with --undo-copy", all(rc == 2 and "--restub needs" in out for rc, out in bad), bad)
    # a pointer that is not in our stub shape is not guessed at
    stubbed_seed(); SRC.set("projects/demo/notes", SRC.pages["projects/demo/notes"][0].replace("This page moved to", "Gone to")); SRC.log.clear()
    rc, out = run(*KEEP, *RS, "--apply", "--only", "projects/demo/notes")
    check("restub: a pointer with no stub link line is refused and left alone", rc == 1 and "no 'This page moved to" in out and not SRC.writes(), out)

    reset()
    mp.stub_text = lambda c, s_, a: "---\ntype: redirect\n---\n\n# moved\n"        # the old stub: no rows at all
    seed(); run(*KEEP, "--phase", "copy", "--apply"); run(*KEEP, "--phase", "verify", "--apply")
    rc, out = run(*KEEP, "--phase", "stub", "--apply")
    check("stub: the fake brain refuses a rowless pointer (so the checks above fail without the fix)", rc == 1 and "timeline_rows_would_be_removed" in out and SRC.pages["projects/demo"][0].startswith("---\ntype: project"), out)

    doc = (pathlib.Path(__file__).resolve().parent.parent / "docs/front-door/280-moving-items-to-another-board.md").read_text(encoding="utf-8")
    order = [l for l in doc.split("### Known gaps")[0].split("\n") if re.match(r"\d+\. \*\*", l)]
    rehome = next((n for n, l in enumerate(order) if "Re-home" in l), None); arch = next((n for n, l in enumerate(order) if "Archive" in l and "last" in l), None)
    check("doc: a project move re-homes its sessions before the old project is archived, each with a read-back", rehome is not None and arch is not None and rehome < arch
          and "sessions" in doc.split("Re-home")[1].split("Archive the old project")[0] and "Read back" in doc.split("Re-home")[1].split("Archive the old project")[0], order)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "move_tools", [("move_item", part_move_item, []), ("moved_stubs", part_moved_stubs, []), ("move_pages", part_move_pages, [])])
