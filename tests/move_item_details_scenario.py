"""Moving an item to another board: its log and its project.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite move_item_details  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_log():
    # was tests/move_item_log_scenario.py
    """Scenario test for the run ledger of tools/move_item.py (docs/access-log.md, *Item moves*): each run writes a `move_start` line and a `move_end` line to the access log, whoever ran it, dry run or apply.
Covers a done move, a dry run (marked as one, nothing moved), a refused run (a bad board; an item the tool refuses), a move that fails halfway (the start line and a failed line, with the items and files
done so far) and a crash that is not a MoveError; no item text, no path and no said text in any line.

    tests/run-suite move_item_details        -> exit 0 / 1"""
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

    import stat
    ACC = lambda: [json.loads(l) for p in sorted((A / "state/access").glob("*.jsonl")) for l in p.read_text().splitlines()] if (A / "state/access").is_dir() else []
    def moves(n0): return [r for r in ACC()[n0:] if r["event"] in ("move_start", "move_end")]
    SECRET_SUBJECT = "[home] item 5"
    put(1); put(2); put(3); put(5, said=["the owner's exact words, kept"])
    put(8); put(9, after=["s8"])                                    # waits on an item that does not move in the same run: refused

    # ---- a dry run
    n0 = len(ACC()); rc, out = run(*FB, "--item", "1", "--item", "2")
    rows = moves(n0)
    check("dry: exit 0 and a start and an end line", rc == 0 and [r["event"] for r in rows] == ["move_start", "move_end"], (rc, rows))
    s, e = (rows + [{}, {}])[:2]
    check("dry: the start line names who, both boards, the count and dry_run true", s.get("actor") and s["detail"]["from"] == "alpha" and s["detail"]["to"] == "beta" and s["detail"]["items_named"] == 2 and s["detail"]["dry_run"] is True, s)
    check("dry: the end line is done, marked as a dry run, nothing moved", e["outcome"] == "ok" and e["detail"]["outcome"] == "done" and e["detail"]["dry_run"] is True and e["detail"]["items_moved"] == 0 and e["detail"]["files_written"] == 0, e)

    # ---- a done move
    n0 = len(ACC()); rc, out = run(*FB, "--item", "1", "--item", "2", "--apply")
    rows = moves(n0); s, e = (rows + [{}, {}])[:2]
    check("done: exit 0, start then end", rc == 0 and [r["event"] for r in rows] == ["move_start", "move_end"], (rc, out, rows))
    check("done: start says apply (dry_run false)", s["detail"]["dry_run"] is False and s["detail"]["items_named"] == 2, s)
    check("done: end says done, 2 items, 4 files (a copy and a stub each)", e["detail"]["outcome"] == "done" and e["detail"]["items_moved"] == 2 and e["detail"]["files_written"] == 4 and e["detail"]["exit"] == 0 and "error_class" not in e["detail"], e)

    # ---- a refused run: a board that is not there
    n0 = len(ACC()); rc, out = run("--from-board", "alpha", "--to-board", "nope", "--item", "3", "--apply")
    rows = moves(n0); s, e = (rows + [{}, {}])[:2]
    check("refused run: exit 2, start then a refused end with the error class only", rc == 2 and len(rows) == 2 and e["outcome"] == "refused" and e["detail"]["outcome"] == "refused" and e["detail"]["error_class"] == "MoveError" and e["detail"]["items_moved"] == 0, (rc, rows))
    check("refused run: the start line holds the name the operator typed", s["detail"]["to"] == "nope", s)
    # ---- an item the tool refuses
    n0 = len(ACC()); rc, out = run(*FB, "--item", "9", "--apply")
    rows = moves(n0); e = rows[-1] if rows else {}
    check("refused item: exit 1 and an end line refused with the count", rc == 1 and e.get("detail", {}).get("outcome") == "refused" and e["detail"]["items_refused"] == 1 and e["detail"]["items_moved"] == 0, (rc, out, rows))

    # ---- a move that fails halfway: the second write of the second item raises
    real = M._cstore._write_item; calls = {"n": 0}
    def flaky(path, data):
        calls["n"] += 1
        if calls["n"] == 3: raise OSError("disk went away at /secret/place")
        return real(path, data)
    M._cstore._write_item = flaky
    n0 = len(ACC())
    try: rc, out = run(*FB, "--item", "3", "--item", "5", "--apply"); crashed = ""
    except OSError as ex: crashed = ex.__class__.__name__
    finally: M._cstore._write_item = real
    rows = moves(n0); e = rows[-1] if rows else {}
    check("halfway: the start line is there, and a failed end line with what was done", crashed == "OSError" and [r["event"] for r in rows] == ["move_start", "move_end"] and e["outcome"] == "error" and e["detail"]["outcome"] == "failed"
          and e["detail"]["items_moved"] == 1 and e["detail"]["files_written"] == 2 and e["detail"]["error_class"] == "OSError", (crashed, rows))

    # ---- what no line holds
    allt = "".join(p.read_text() for p in (A / "state/access").glob("*.jsonl"))
    check("no item text, said text or path in any line", SECRET_SUBJECT not in allt and "exact words" not in allt and "/secret/place" not in allt and str(BOARDS) not in allt and str(T) not in allt, [l for l in allt.splitlines() if str(T) in l][:2])
    check("the log folder is 0700 and its files 0600", stat.S_IMODE((A / "state/access").stat().st_mode) == 0o700 and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in (A / "state/access").glob("*.jsonl")))

    print(f"{len(ran) - len(fails)}/{len(ran)} ok")
    sys.exit(1 if fails else 0)


def part_project():
    # was tests/move_item_project_scenario.py
    """Scenario test for `--project` of tools/move_item.py: a whole project moved with one command (docs/front-door.md, *Moving items to another board*).
Two throwaway boards (each its own config, store, state and counter) in one scratch folder; nothing outside the folder is read or written, no network, no server socket.

  1  --project KEY selects the open items filed on KEY and on a sub-page, a completed one inside the 14 days, and not a page that only starts with KEY, an older completed one or a test item
  2  the preflight names the item to add when a selected item waits on one that is not selected; a dry run and an apply both exit 1 and write nothing (a project moves whole or not at all)
  3  a page key the target lacks is a preflight failure, also for a page of an item added with --item; --project with no item on a page the target lacks fails too
  4  a dry run writes nothing (both stores byte for byte) and prints the closing report: counts before and after, old -> new, refused, still on the old board, read-back not run
  5  the apply moves the project; the report counts are the ones the dry run said and the ones the stores hold; the old -> new table matches the copies; the read-back line says OK
  6  a second run says already moved, writes nothing and exits 0
  7  a hand-picked run that leaves an open item on the same page warns (`missed:`), and the report lists it under `still on the old board:`
  8  --page KEY=NEW files the project on NEW and its sub-pages on NEW/...; a bad --project is refused with exit 2
  9  a project run interrupted after some copies and before their stubs: the rerun finishes every item once (no duplicate copy, the numbers the first run took are the ones used, the ledger is reused);
     a completed item that aged out of --done-within-days in between is finished too
 10  a dry run changes neither the store folder nor the target's number ledger nor any other file of the state folder (the access-log lines it writes are expected, and left out of the comparison)

    tests/run-suite move_item_details         -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    import _scratch, _instance

    tmp = _scratch.mkdtemp(prefix="moveproj-"); T = pathlib.Path(tmp)
    BOARDS = T / "boards"
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))

    def board_toml(name):
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
        b = f"{BOARDS}/{name}"
        for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                         ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
        toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
        return toml

    PAGE = {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}
    def set_pages(board, *keys): (board / "store/projects.json").write_text(json.dumps({"pages": {k: PAGE for k in keys}}))
    for name in ("alpha", "beta"):
        b = BOARDS / name
        for d in ("store/s", "state", "brain/projects", "secrets"): (b / d).mkdir(parents=True)
        (b / "stackshot.toml").write_text(board_toml(name), encoding="utf-8")
        (b / "store/anchors.json").write_text("{}")
        (b / "store/next-id").write_text("1" if name == "alpha" else "39")
    A, B = BOARDS / "alpha", BOARDS / "beta"
    set_pages(A, "projects/proj", "projects/proj/sub", "projects/proj-other", "projects/loose", "projects/mapme", "projects/mapme/x")
    set_pages(B, "projects/proj", "projects/proj/sub", "projects/loose", "projects/mapped", "projects/mapped/x")
    os.environ.update(STACKSHOT_CONFIG=str(A / "stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)

    import logging; logging.disable(logging.INFO)
    import move_item as M

    DESC = "- A thing\n- It lives here\n- Done when done"
    def put(i, project, status="open", ago=2 * DAY, **meta):
        base = {"project": project, "next": "home-peer: do the thing", "mover": "home-peer", **meta}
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
    def counts_line(out): m = re.search(r"^counts .*$", out, re.M); return re.sub(r"^counts \([^)]*\)", "counts", m.group(0)) if m else ""
    def counts_label(out): m = re.search(r"^counts \(([^)]*)\)", out, re.M); return m.group(1) if m else ""
    def table(out): return dict(re.findall(r"^  (alpha#s\d+) -> (beta#s\d+)$", out, re.M))

    put(1, "projects/proj", canvas=7)
    put(2, "projects/proj/sub")
    put(3, "projects/proj", after=["s2"])
    put(4, "projects/proj", status="completed", ago=3 * DAY, outcome="done", reason="done", outcome_text="- shipped")
    put(5, "projects/proj", status="completed", ago=30 * DAY, outcome="done", reason="done", outcome_text="- shipped long ago")
    put(6, "projects/proj-other")                                        # starts with the key but is not a sub-page
    put(7, "projects/proj/sub", after=["s6"])                            # waits on an item outside the project
    put(8, "projects/proj", test=True)
    put(9, "projects/loose"); put(10, "projects/loose"); put(11, "projects/loose")
    put(12, "projects/mapme"); put(13, "projects/mapme/x")

    # ---- 1 + 2 the selection and the preflight that names the item to add
    before_a, before_b = snap(A), snap(B)
    rc, out = run(*FB, "--project", "projects/proj")
    sel = set(re.findall(r"^  alpha#(s\d+) '", out, re.M))
    check("select: the project's open items, its sub-page's and the recent completed one; not the older completed, the look-alike page or the test item", sel == {"s1", "s2", "s3", "s4", "s7"}, (sel, out))
    check("preflight: the wait on an item that is not selected names it and the item to add", rc == 1 and "alpha#s7 waits on, or is superseded by, alpha#s6" in out and "--item s6" in out, out)
    check("preflight: the dry run writes nothing", snap(A) == before_a and snap(B) == before_b)
    rc, out = run(*FB, "--project", "projects/proj", "--apply")
    check("preflight: an apply of a project with a failed check writes nothing and says so", rc == 1 and "apply blocked" in out and "whole or not at all" in out and snap(A) == before_a and snap(B) == before_b, out)
    check("preflight: the blocked apply's counts line says nothing was written", counts_label(out) == "nothing was written, so unchanged", counts_label(out))
    check("preflight: the blocked apply still prints the report, read-back not run", "report: alpha -> beta, project projects/proj (apply blocked" in out and "read-back: not run" in out, out)

    # ---- 3 a page key the target lacks
    rc, out = run(*FB, "--project", "projects/proj", "--item", "6", "--apply")
    check("page: an item added with --item whose page the target lacks fails the preflight, nothing is written", rc == 1 and "beta holds no page 'projects/proj-other'" in out and snap(A) == before_a and snap(B) == before_b, out)
    rc, out = run(*FB, "--project", "projects/nothere")
    check("page: a project key the target lacks fails the preflight, exit 1, nothing selected", rc == 1 and "beta holds no page 'projects/nothere'" in out and "0 to move" in out, out)
    set_pages(B, "projects/proj", "projects/proj/sub", "projects/loose", "projects/mapped", "projects/mapped/x", "projects/proj-other")

    # ---- 4 dry run
    before_a, before_b = snap(A), snap(B)
    rc, dry = run(*FB, "--project", "projects/proj", "--item", "6")
    check("dry: exit 0 with the wait now inside the selection", rc == 0, dry)
    check("dry: nothing is written", snap(A) == before_a and snap(B) == before_b)
    check("dry: the preflight says the page is held and nothing is missed", "page projects/proj: beta holds it" in dry and "page projects/proj/sub: beta holds it" in dry and "missed: none" in dry, dry)
    check("dry: the report block is complete", all(x in dry for x in ("report: alpha -> beta, project projects/proj (dry run)", "old -> new:", "dropped: nothing", "refused: none", "still on the old board: nothing", "read-back: not run (a dry run writes nothing)")), dry)
    check("dry: the counts line is labelled as the counts after the move, if applied", counts_label(dry) == "after the move, if applied", counts_label(dry))
    check("dry: the counts say what the apply will give", "alpha: open 10 -> 5, completed 2 -> 1, stubs 0 -> 6" in dry and "beta: open 0 -> 5, completed 0 -> 1, stubs 0 -> 0" in dry, counts_line(dry))
    check("dry: the table gives six numbers from the target's counter", sorted(table(dry).values()) == sorted(f"beta#s{n}" for n in range(40, 46)), table(dry))

    # ---- 5 apply
    rc, app = run(*FB, "--project", "projects/proj", "--item", "6", "--apply")
    check("apply: exit 0, every copy read back", rc == 0 and app.count(": ok") == 6 and "FAILED" not in app and "read-back: OK (6 item(s)" in app, app)
    check("apply: the report counts are the dry run's and the stores'", counts_line(app) == counts_line(dry) and M.counts_of(M.resolve_board("alpha", str(BOARDS))) == (5, 1, 6) and M.counts_of(M.resolve_board("beta", str(BOARDS))) == (5, 1, 0), (counts_line(app), counts_line(dry)))
    check("apply: the counts line says they are the counts after the move", counts_label(app) == "after the move", counts_label(app))
    tab = table(app)
    check("apply: the table names each old number and the copy that carries it", len(tab) == 6 and all(rd(B, int(new.split("#s")[1]))["metadata"]["moved_from"]["gid"] == old.split("#")[1] for old, new in tab.items()), tab)
    moved1 = rd(B, int(tab["alpha#s1"].split("#s")[1]))["metadata"]
    check("apply: a canvas number is the old board's: the stub keeps it, the copy carries none and its history says so",
          rd(A, 1)["metadata"].get("canvas") == 7 and "canvas" not in moved1 and "canvas 7 stays on board alpha" in moved1["stall"]["log"][-1]["text"], (rd(A, 1)["metadata"], moved1))
    check("apply: the dry run's table was the apply's", table(dry) == tab, (table(dry), tab))
    check("apply: the waits name the new numbers", rd(B, int(tab["alpha#s3"].split("#s")[1]))["metadata"]["after"] == [tab["alpha#s2"].split("#")[1]] and rd(B, int(tab["alpha#s7"].split("#s")[1]))["metadata"]["after"] == [tab["alpha#s6"].split("#")[1]], tab)
    check("apply: the sub-page keeps its page key on the target", rd(B, int(tab["alpha#s2"].split("#s")[1]))["metadata"]["project"] == "projects/proj/sub")
    check("apply: what the project did not hold stays: the older completed item and the test item are not stubs", all("moved_to" not in rd(A, i)["metadata"] for i in (5, 8)))
    check("apply: nothing is left of the project on the old board", "still on the old board: nothing" in app, app)

    # ---- 6 a second run
    snap_a, snap_b = snap(A), snap(B)
    rc, again = run(*FB, "--project", "projects/proj", "--item", "6", "--apply")
    check("second run: exit 0, every item already moved, nothing written", rc == 0 and again.count("already moved") >= 6 and "0 to move" in again and snap(A) == snap_a and snap(B) == snap_b, again)
    rc, again = run(*FB, "--project", "projects/proj")
    check("second run: the project alone says already moved too", rc == 0 and "5 moved already" in again and "0 to move" in again, again)

    # ---- 7 a hand-picked run that misses an item
    snap_a, snap_b = snap(A), snap(B)
    rc, hp = run(*FB, "--item", "9")
    check("missed: a hand-picked dry run warns of the open items left on the page", rc == 0 and "missed: 2 open item(s)" in hp and "alpha#s10" in hp and "alpha#s11" in hp, hp)
    check("missed: the dry run writes nothing", snap(A) == snap_a and snap(B) == snap_b)
    rc, hp = run(*FB, "--item", "9", "--apply")
    left = hp.split("still on the old board:", 1)[1] if "still on the old board:" in hp else ""
    check("missed: after the apply the report lists them under `still on the old board:`", rc == 0 and "alpha#s10" in left and "alpha#s11" in left and "alpha#s9" not in left.split("read-back")[0], hp)
    rc, hp = run(*FB, "--project", "projects/loose", "--apply")
    check("missed: the project then takes the two it missed", rc == 0 and "still on the old board: nothing" in hp and rd(A, 10)["metadata"].get("moved_to") and rd(A, 11)["metadata"].get("moved_to"), hp)

    # ---- 8 --page and a bad --project
    rc, mp = run(*FB, "--project", "projects/mapme", "--page", "projects/mapme=projects/mapped", "--apply")
    n12 = next(rd(B, int(n.split("#s")[1])) for o, n in table(mp).items() if o == "alpha#s12"); n13 = next(rd(B, int(n.split("#s")[1])) for o, n in table(mp).items() if o == "alpha#s13")
    check("page: --page KEY=NEW files the project on NEW and its sub-page on NEW/...", rc == 0 and n12["metadata"]["project"] == "projects/mapped" and n13["metadata"]["project"] == "projects/mapped/x", (mp, n12["metadata"].get("project"), n13["metadata"].get("project")))
    rc, bad = run(*FB, "--project", "", "--apply")
    check("refused: an empty --project is an argument error, exit 2", rc == 2 and "move_item:" in bad, (rc, bad))

    # ---- 9 + 10 a project run that stops after some copies, before their stubs
    for bd in (A, B):
        d = json.loads((bd / "store/projects.json").read_text()); d["pages"]["projects/intr"] = PAGE; (bd / "store/projects.json").write_text(json.dumps(d))
    put(30, "projects/intr"); put(31, "projects/intr", status="completed", ago=3 * DAY, outcome="done", reason="done", outcome_text="- shipped"); put(32, "projects/intr"); put(33, "projects/intr")
    orig = {i: (A / f"store/s/{i}.json").read_bytes() for i in (30, 31)}
    real_stub = M.stub_of
    def stopping_stub(src, tgt, j, now):
        if j.gid == "s32": raise RuntimeError("the process stopped before the stub of s32")
        return real_stub(src, tgt, j, now)
    M.stub_of = stopping_stub
    try: rc, cut = run(*FB, "--project", "projects/intr", "--apply")
    except RuntimeError as e: rc, cut = None, str(e)                   # main re-raises a crash
    finally: M.stub_of = real_stub
    for i in (30, 31): (A / f"store/s/{i}.json").write_bytes(orig[i])        # their stub writes never reached the disk: the copies of s30, s31 and s32 are there, no stub
    @contextlib.contextmanager
    def later(days):                                                    # the clock the tool reads runs on: s31 closed 3 days ago, so it is out of the 14 days after 40 more
        real = time.time; M.time.time = lambda: real() + days * DAY
        try: yield
        finally: M.time.time = real
    LEDGER = B / "state" / M.LEDGER
    ledger1 = {k: v for k, v in json.loads(LEDGER.read_text()).items() if k in [f"alpha/s{n}" for n in (30, 31, 32, 33)]}
    def copies(): return sorted((p.stem, json.loads(p.read_text())["metadata"]["moved_from"]["gid"]) for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") in ("s30", "s31", "s32", "s33"))
    mid = copies()
    check("interrupt: the run stopped, the ledger holds the four numbers it took, three items have a copy and no stub, the fourth has only its number",
          rc is None and sorted(ledger1) == [f"alpha/s{n}" for n in (30, 31, 32, 33)] and [g for _n, g in mid] == ["s30", "s31", "s32"] and not any(rd(A, i)["metadata"].get("moved_to") for i in (30, 31, 32, 33)), (rc, ledger1, mid, cut[-300:]))

    # the dry run: the store folders, the ledger and the rest of the state folder stay as they were (its access-log lines, under state/access of the old board, are expected and left out)
    def state_of(bd): return {str(p.relative_to(bd / "state")): p.read_bytes() for p in sorted((bd / "state").rglob("*")) if p.is_file() and "access" not in p.relative_to(bd / "state").parts}
    shot = (snap(A), snap(B), state_of(A), state_of(B)); ledger_bytes = LEDGER.read_bytes()
    with later(40): rc, dry = run(*FB, "--project", "projects/intr")
    check("dry after the stop: exit 0, the half-moved items are named as finishing with the number they have, the old completed one too", rc == 0 and dry.count("its copy is already there") == 3 and "alpha#s31" in dry and "a number an earlier run took is used again" in dry, dry)
    check("dry run: the store folders, the target's number ledger and the rest of the state folders are as they were", (snap(A), snap(B), state_of(A), state_of(B)) == shot and LEDGER.read_bytes() == ledger_bytes, None)

    # the rerun
    next_before = (B / "store/next-id").read_text()
    with later(40): rc, again = run(*FB, "--project", "projects/intr", "--apply")
    done = copies()
    check("rerun: exit 0, four items read back", rc == 0 and "FAILED" not in again and "read-back: OK (4 item(s)" in again, again)
    check("rerun: every item has its stub and exactly one copy, no duplicate", all(rd(A, i)["metadata"].get("moved_to") for i in (30, 31, 32, 33)) and [g for _n, g in done] == ["s30", "s31", "s32", "s33"], done)
    check("rerun: the copies carry the numbers the first run took, the ledger is the one it was and the counter took no new number", {f"alpha/{g}": f"s{n}" for n, g in done} == ledger1 and all(json.loads(LEDGER.read_text()).get(k) == v for k, v in ledger1.items()) and (B / "store/next-id").read_text() == next_before, (done, ledger1, next_before))
    check("rerun: the completed item that aged out of the window is finished, not left half moved", rd(A, 31)["metadata"]["outcome"] == "moved" and rd(A, 31)["metadata"]["moved_to"]["gid"] == next(f"s{n}" for n, g in done if g == "s31"), rd(A, 31)["metadata"])
    rc, third = run(*FB, "--project", "projects/intr", "--apply")
    check("rerun: a third run moves nothing", rc == 0 and "0 to move" in third and copies() == done, third)

    print(f"\n{len(ran)} checks, {len(fails)} failed")
    sys.exit(1 if fails else 0)


def part_names():
    """Scenario test for the names an item holds when it moves (tools/move_item.py, `unlisted names:` and `--map OLD=NEW`; docs/front-door/280-moving-items-to-another-board.md).
Two throwaway boards in one scratch folder, no real home, no secrets, no network. The target lists an agent, a background agent and a human member; the old board's items hold an old name, a bare uuid
in needs, an unlisted contact and a step-line actor.

  1  the dry run lists, per open item, each mover, needs, contact, observers and step actor that the target does not know (a uuid always), says they are copied unchanged, and counts a completed item apart
  2  an item whose names are an agent, a background agent or a member of the target is not listed; the list never blocks (exit 0), and a dry run writes nothing
  3  `--map` to a name the target does not know is refused (exit 2, nothing written)
  4  the dry run with `--map` shows the rewrite; the apply rewrites mover, needs, observers and the step actor on the copy only (the stub keeps its words), leaves the unmapped contact, and the read-back is OK
  5  an apply without `--map` copies every name unchanged; a completed item is never rewritten

    tests/run-suite move_item_details         -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    import _scratch, _instance

    tmp = _scratch.mkdtemp(prefix="movenames-"); T = pathlib.Path(tmp)
    BOARDS = T / "boards"
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""))

    def board_toml(name):
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
        b = f"{BOARDS}/{name}"
        for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                         ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
        toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
        if name == "beta":
            toml += '\n[[members]]\nname = "human-one"\nemails = ["human-one@example.com"]\n'
        return toml

    PAGE = {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}
    for name in ("alpha", "beta"):
        b = BOARDS / name
        for d in ("store/s", "state", "brain/projects", "secrets"): (b / d).mkdir(parents=True)
        (b / "stackshot.toml").write_text(board_toml(name), encoding="utf-8")
        (b / "store/anchors.json").write_text("{}")
        (b / "store/next-id").write_text("1" if name == "alpha" else "39")
    A, B = BOARDS / "alpha", BOARDS / "beta"
    (A / "store/projects.json").write_text(json.dumps({"pages": {"projects/p": PAGE}}))
    (B / "store/projects.json").write_text(json.dumps({"pages": {"projects/p": {**PAGE, "agents": {"new-agent": "does the work", "back-agent": "runs in the background"}, "back_agents": {"back-agent": "runs in the background"}}}}))
    os.environ.update(STACKSHOT_CONFIG=str(A / "stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)

    import logging; logging.disable(logging.INFO)
    import move_item as M

    UU = "123e4567-e89b-12d3-a456-426614174000"
    def put(i, status="open", **meta):
        line = meta.pop("line", "")
        base = {"project": "projects/p", **meta}
        if line:
            base.update(next=line, steps=[{"text": line, "status": "open", "by": "x", "at": now0}])
        d = {"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- Done when done", "status": status, "updated": now0 - DAY, "state_updated": now0 - DAY - 60, "confirmed": now0 - DAY, "metadata": base}
        (A / f"store/s/{i}.json").write_text(json.dumps(d))
    def rd(board, i): return json.loads((board / f"store/s/{i}.json").read_text())
    def snap(board): return {str(p.relative_to(board / "store")): p.read_bytes() for p in sorted((board / "store").rglob("*")) if p.is_file()}
    def run(*argv):
        buf = io.StringIO(); err = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            rc = M.main(["--boards-dir", str(BOARDS), *argv])
        return rc, buf.getvalue() + err.getvalue()
    FB = ["--from-board", "alpha", "--to-board", "beta"]

    put(1, mover="old-agent", needs=["decision", UU], contact="old-contact", observers=["old-agent", "new-agent"], line="old-agent: do the thing")
    put(2, mover="new-agent", needs=["decision", "back-agent"], contact="new-agent", observers=["human-one"], line="human-one: look at it")
    put(3, status="completed", mover="old-agent", needs=[UU], contact=UU, observers=[UU], outcome="done")
    put(4, mover="old-agent", line="Note: no actor here")
    before = (snap(A), snap(B))

    rc, dry = run(*FB, "--item", "1", "--item", "2", "--item", "3", "--item", "4")
    lines = dry.splitlines(); at = next((i for i, l in enumerate(lines) if l.startswith("unlisted names:")), None)
    sec = ""
    if at is not None:
        j = at + 1
        while j < len(lines) and lines[j].startswith("  ") and "would become" not in lines[j]: j += 1
        sec = "\n".join(lines[at:j])
    check("dry: exit 0, the section is there and says the values are copied unchanged", rc == 0 and "unlisted names:" in dry and "copied unchanged" in sec, dry)
    row1 = next((l for l in sec.splitlines() if "alpha#s1:" in l), "")
    check("dry: item 1 lists its mover, the uuid in needs, the contact and the step actor", all(x in row1 for x in ("mover 'old-agent'", f"needs '{UU}'", "contact 'old-contact'", "step actor 'old-agent'", "observers 'old-agent'")), row1)
    check("dry: a decision word, an agent, a background agent and a member are not listed; `Note:` is no actor", "alpha#s2:" not in sec and "decision" not in row1 and "new-agent" not in row1.replace("-> 'new-agent'", "") and "alpha#s4:" in sec and "step actor" not in next((l for l in sec.splitlines() if "alpha#s4:" in l), ""), sec)
    check("dry: the completed item is counted, not listed", "completed items with such names: 1" in sec and "alpha#s3:" not in sec, sec)
    check("dry: nothing was written", (snap(A), snap(B)) == before, None)

    rc, bad = run(*FB, "--item", "1", "--map", "old-agent=nobody-here", "--apply")
    check("map to an unknown name: exit 2, refused with the name, nothing written", rc == 2 and "nobody-here" in bad and (snap(A), snap(B)) == before, (rc, bad))
    rc, bad = run(*FB, "--item", "1", "--map", "no-equals")
    check("map without OLD=NEW is refused", rc == 2 and "OLD=NEW" in bad, (rc, bad))

    rc, dry2 = run(*FB, "--item", "1", "--map", "old-agent=new-agent", "--map", UU + "=human-one")
    check("dry with --map: shows the rewrite, exit 0, writes nothing", rc == 0 and "old-agent' -> 'new-agent' (--map)" in dry2 and f"--map {UU} -> human-one: 1 open item(s) rewritten on the copy" in dry2 and (snap(A), snap(B)) == before, dry2)

    rc, out = run(*FB, "--item", "1", "--item", "3", "--map", "old-agent=new-agent", "--map", UU + "=human-one", "--apply")
    new1 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s1")
    new3 = next(p for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s3")
    c1, c3 = json.loads(new1.read_text())["metadata"], json.loads(new3.read_text())["metadata"]
    check("apply with --map: exit 0 and the read-back is OK", rc == 0 and "read-back: OK" in out and "FAILED" not in out, out)
    check("apply with --map: mover, needs, observers and the step actor are rewritten on the copy, the unmapped contact stays", c1["mover"] == "new-agent" and c1["needs"] == ["decision", "human-one"] and c1["observers"] == ["new-agent"]
          and c1["next"] == "new-agent: do the thing" and c1["steps"][0]["text"] == "new-agent: do the thing" and c1["contact"] == "old-contact", c1)
    st1 = rd(A, 1)["metadata"]
    check("apply with --map: the old board's stub keeps the old words", st1["observers"] == ["old-agent", "new-agent"] and st1["contact"] == "old-contact" and st1["moved_to"]["board"] == "beta" and "old-agent" in json.dumps(st1["steps"]), st1)
    check("apply with --map: a completed item is copied unchanged", c3["needs"] == [UU] and c3["contact"] == UU and c3["observers"] == [UU] and c3["mover"] == "old-agent", c3)

    rc, out2 = run(*FB, "--item", "4", "--apply")
    c4 = next(json.loads(p.read_text())["metadata"] for p in (B / "store/s").glob("*.json") if json.loads(p.read_text())["metadata"].get("moved_from", {}).get("gid") == "s4")
    check("apply without --map: exit 0, the unlisted name is copied unchanged", rc == 0 and c4["mover"] == "old-agent" and "unlisted names: 1 value(s)" in out2 and "read-back: OK" in out2, out2)

    print(f"\n{len(ran)} checks, {len(fails)} failed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "move_item_details", [("log", part_log, []), ("project", part_project, []), ("names", part_names, [])])
