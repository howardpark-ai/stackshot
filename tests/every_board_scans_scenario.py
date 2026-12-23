"""Passes and reads that cover every registered board.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite every_board_scans  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_per_board_after_scans():
    """Scenario test for the two paths that must look at EVERY registered board and not the main one only:

  * the audit unit's scans after the run (`stackshot audit boards --after-scans`, stackshot/audit/all_boards.py `after_scans`): the rulebook scan, the refusals count and the catches count, once for each board
    under that board's own config;
  * a reboot's resume of the inbox (reboot-hooks/reboot-queue.py `resume`): the lines held on any registered board for a session that reboots are released with that board's own state folder, not the own board's only.

The fixture is a temporary main board and two more boards (`beta`, `gamma`: folders of `[board_create] boards_dir`, each with its own toml, store and state), plus a folder that is a board by its file but cannot be
read (`broken`). Nothing real is read or written: the config, the home, the state and the boards folder are all in a scratch folder; the scans are a fake that records the config each one ran with.

Covers (one table row per path and board; a registered board that is skipped by either path fails its row):
  * scans: every scan of SCANS runs for main, beta and gamma, each with that board's toml (main keeps the environment's), in that order; a board made after the table was built is covered with no code change;
  * a scan that fails, times out or cannot start never stops the next scan or the next board, and the verb exits 1 then (0 when all passed); an unreadable board list or one with no board is exit 1;
  * the unit text: one ExecStartPost, `audit boards --after-scans`, with the leading `-` (a failed scan never fails the unit);
  * reboot resume: a line queued on each of the three boards for a session the reboot verified is released on every one of them (each board's own answer is in `boards`, the counts add up), a board that cannot be
    read is named and does not stop the others, the own board's answer is unchanged.

    tests/run-suite every_board_scans   -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, subprocess, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch
    tmp = _scratch.mkdtemp(prefix="perboardscans-"); T = pathlib.Path(tmp)       # locked while it runs, removed when the run ends (pass or fail)
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


    BD = T / "boards"


    def make_board(name, root, extra=""):
        (root / "store").mkdir(parents=True); (root / "state").mkdir()
        (root / "stackshot.toml").write_text(f'[paths]\nstore = "{root}/store"\nstate = "{root}/state"\n{extra}')
        return root


    make_board("main", T / "main-board", f'\n[board_create]\nboards_dir = "{BD}"\n')
    os.environ.update(STACKSHOT_CONFIG=str(T / "main-board/stackshot.toml"))
    for n in ("beta", "gamma"):
        make_board(n, BD / n)
    (BD / "broken").mkdir(parents=True); (BD / "broken/stackshot.toml").write_text("[paths\nnot a toml")      # a board by its file that cannot be read

    from stackshot.audit import all_boards
    from stackshot.core import boards as _boards

    NAMES = ["main", "beta", "gamma"]
    CFG = {"main": os.environ["STACKSHOT_CONFIG"], "beta": str(BD / "beta/stackshot.toml"), "gamma": str(BD / "gamma/stackshot.toml")}
    SCAN_NAMES = [s[0] for s in all_boards.SCANS]

    # ---------------------------------------------------------------- 1. the scans after the audit: one table row per board and scan
    seen: list[tuple[str, str]] = []


    def fake_run(cmd, env=None, **kw):
        cfg = (env or {}).get("STACKSHOT_CONFIG", "")
        seen.append((cfg, " ".join(cmd[3:])))
        name = next((n for n, c in CFG.items() if c == cfg), "?")
        code = {"beta": 1}.get(name, 0) if "refusals" in cmd else 0
        if name == "gamma" and cmd[-1] == "--weekly": raise subprocess.TimeoutExpired(cmd, 1)
        return subprocess.CompletedProcess(cmd, code, stdout=f"ok {name}\n", stderr="")


    real_run = all_boards.subprocess.run
    all_boards.subprocess.run = fake_run
    try:
        got = all_boards.after_scans()
        rows = {(n, s): (c, t) for n, s, c, t in got}
        for n in NAMES:
            for s in SCAN_NAMES:
                check(f"scans: {s} ran for board {n}", (n, s) in rows, got)
        check("scans: the main board, then each board by name; every scan of a board before the next board", [(n, s) for n, s, _c, _t in got] == [(n, s) for n in NAMES for s in SCAN_NAMES], got)
        check("scans: each scan ran under its own board's config (main keeps the environment's)", sorted({c for c, _ in seen}) == sorted(CFG.values()) and all(sum(1 for c, _ in seen if c == CFG[n]) == len(SCAN_NAMES) for n in NAMES), seen)
        check("scans: the three verbs are the rulebook scan --weekly, refusals and catches", {v for _, v in seen} == {"scan --weekly", "refusals", "catches"}, seen)
        check("scans: a scan that exits 1 or times out is a nonzero row and the next scan and board still ran",
              rows[("beta", "refusals")][0] == 1 and rows[("gamma", "rulebook scan")][0] is None and rows[("gamma", "catches")][0] == 0 and rows[("beta", "catches")][0] == 0, got)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = all_boards.main(["--after-scans"])
        check("scans: a failed scan makes the verb exit 1, each named, with the unreadable board named on the way",
              rc == 1 and "board beta: refusals FAILED" in err.getvalue() and "board gamma: rulebook scan FAILED" in err.getvalue() and "broken" in err.getvalue() and "scans over 3 boards, 2 failed" in out.getvalue(), (rc, out.getvalue(), err.getvalue()))
        seen.clear()
        make_board("zeta", BD / "zeta")                      # a board made later: covered with no code change
        all_boards.after_scans()
        check("scans: a board made after the table was built is covered with no code change", sum(1 for c, _ in seen if c == str(BD / "zeta/stackshot.toml")) == len(SCAN_NAMES), seen)
        import shutil; shutil.rmtree(BD / "zeta")            # the reboot part below runs on the three boards of the table
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc_dry = all_boards.main(["--after-scans", "--dry-run"])
        check("scans: --dry-run lists every row and runs nothing", rc_dry == 0 and out.getvalue().count("would run") == 3 * len(SCAN_NAMES), out.getvalue())
        all_boards.subprocess.run = lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="ok\n", stderr="")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc_ok = all_boards.main(["--after-scans"])
        check("scans: every scan passing gives exit 0", rc_ok == 0, rc_ok)
        real_listing = _boards.listing
        _boards.listing = lambda *a, **k: ([], [("x", "bad")])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc_none = all_boards.main(["--after-scans"])
        _boards.listing = real_listing
        check("scans: no board to run is exit 1, and a bad flag is exit 2", rc_none == 1 and all_boards.main(["--after-scan"]) == 2, rc_none)
    finally:
        all_boards.subprocess.run = real_run

    svc = pathlib.Path(STACK, "units/stackshot-audit.service.in").read_text(encoding="utf-8").splitlines()
    posts = [l for l in svc if l.startswith("ExecStartPost")]
    check("unit: one ExecStartPost, `audit boards --after-scans`, with the `-` in front so a failed scan never fails the unit", len(posts) == 1 and posts[0].startswith("ExecStartPost=-/") and posts[0].endswith("stackshot audit boards --after-scans"), posts)

    # ---------------------------------------------------------------- 2. the reboot's resume: a line held on any board is released with that board's own state
    KEY = {n: f"wake-{n}" for n in NAMES}
    STATE = {"main": T / "main-board/state", "beta": BD / "beta/state", "gamma": BD / "gamma/state"}
    for n in NAMES:
        (STATE[n] / "anchor-hub").mkdir(); d = STATE[n] / "inbox/msg"; d.mkdir(parents=True)
        (d / f"0000000000001-{n}.json").write_text(json.dumps({"id": f"0000000000001-{n}", "ts": 1.0, "src": "msg", "to": KEY[n], "uuid": "", "name": KEY[n], "pid": "", "text": f"a line for {KEY[n]}", "from": ""}))
    (T / "listed.txt").write_text("".join(k + "\n" for k in KEY.values()))
    env = {**os.environ, "HOME": str(T / "home"), "XDG_CONFIG_HOME": str(T / "home/.config")}
    env.pop("STACKSHOT_RESUME_BOARD", None); env.pop("STACKSHOT_FLEET_DIR", None)
    r = subprocess.run([sys.executable, f"{STACK}/reboot-hooks/reboot-queue.py", "resume", "--source", "msg", "--sessions", str(T / "listed.txt"), "--wait", "1"], capture_output=True, text=True, env=env, timeout=300)
    q = {}
    try: q = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception: pass
    b = q.get("boards") or {}
    for n in ("beta", "gamma"):
        check(f"reboot resume: board {n} was resumed under its own state: its listed session's line was released (still waiting for a puller to confirm)", (b.get(n) or {}).get("waiting_sessions") == [KEY[n]], (r.stdout, r.stderr[-400:]))
    check("reboot resume: the own board's line is released too, as before", KEY["main"] in (q.get("waiting_sessions") or []), q)
    check("reboot resume: the counts add up over the three boards and every board's session is named", q.get("waiting") == 3 and q.get("waiting_sessions") == sorted(KEY.values()), q)
    check("reboot resume: a board that cannot be read is named and stopped nobody", [u["board"] for u in q.get("unreadable_boards") or []] == ["broken"], q)
    check("reboot resume: no board failed, and the run's own release lists are gone", "failed_boards" not in q and not any((STATE[n] / "anchor-hub/release-msg.txt").exists() for n in NAMES), q)

    print(("ok" if not fails else "FAILED") + f": per-board after-scans scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


def part_projects_all_boards():
    """Scenario test: the projects.json the fleet reads lists the projects of every board kept on the machine, so a project (and its agents) that sits only on another board is in the published file.

Same two real boards as roles_all_boards (this board and a second one in its boards_dir); the second board's server is stood in for by the `<state>/projects-own.json` it would write. No sala, no network.

  1  alone      with no other board the published file is this board's own body, and `projects-own.json` is written beside it with the same projects and by_key
  2  merged     a project only the second board holds is added with the id and the fields that board wrote, and by_key names it; this board's entries are as they were; the own file
                never holds the other board's entries; the file is rewritten when the second board's file changed, and not when nothing changed
  3  key clash  a page key both boards hold keeps this board's entry and id: the other board's id is not in the file at all
  4  id clash   an id two different pages hold keeps both (the second under `<id>@<key>`, its `id` field untouched, by_key pointing at the slot) and a line to stderr names it
  5  skipped    a missing file, one that is not JSON, one with no `projects` or one that is not an object, an entry with no string id or key, a file over an hour old, and a board whose
                folder is broken add nothing and raise nothing (the malformed ones log a line)
  6  three      a third board's projects are merged beside the second's; where both hold a key the board listed first wins
  7  retired    where the entry held so far for a key is retired and a later board's is live, the live one replaces it (own or another board's, one entry per key, no dangling slot, a
                `<id>@<key>` slot when its id is held); live against live and retired against anything else keep the first
  8  files      the same through real pages and files, the own file written again when it is missing while projects.json is unchanged, and the `[board_create] main_state` board

    tests/run-suite every_board_scans       → exit 0 / 1"""
    import contextlib, io, json, os, re, sys, pathlib, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="prjboards-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch (on a pass, a failing check or an exception)
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()                  # nothing of the host's boards folder
    base = _instance.apply(_instance.base_toml(), owner=True)
    base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base


    def toml_of(root, extra=""):
        t = base
        for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                         ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
        t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
        return t + extra


    main = T / "main"; dev = T / "boards/dev"; dev2 = T / "boards/dev2"
    for root in (main, dev, dev2):
        for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
    for root in (dev, dev2): (root / "stackshot.toml").write_text(toml_of(root), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)
    (main / "brain/projects/mine.md").write_text("---\ntype: project\ntitle: Mine\ndisplay-name: home-mine\nagents:\n  home-mine: talks\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    (main / "brain/projects/other.md").write_text("---\ntype: project\ntitle: Other\ndisplay-name: home-other\nagents:\n  home-other: talks\nstatus: active\n---\n\n# x\n", encoding="utf-8")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import projects as P
    from stackshot.projects import project_registry as PR
    p.cmd_registry(quiet=True)
    PJ = main / "state/projects.json"; OWN = main / "state/projects-own.json"
    DJ = dev / "state/projects-own.json"; D2 = dev2 / "state/projects-own.json"
    def pub(): return json.loads(PJ.read_text())
    def own_file(): return json.loads(OWN.read_text())
    def ent(i, key, **kw): return {"id": i, "key": key, "keeper": "", "agents": {f"{i}-agent": {"front": True, "role": "talks", "mandate_line": ""}}, **kw}
    def theirs(path, entries, age=0.0):
        path.write_text(json.dumps({"schema": 1, "generated": "2026-12-03T00:00:00Z", "projects": {e["id"]: e for e in entries}, "by_key": {e["key"]: e["id"] for e in entries}}))
        os.utime(path, (time.time() - age,) * 2)
    def sync(dt, force=False):
        err = io.StringIO()
        with contextlib.redirect_stderr(err): r = P.sync(now=t + dt, force=force, path=PR.PROJECTS)
        return r, err.getvalue()
    t = time.time()

    # ---- 1. alone
    OWNB = P.build_own()
    M = OWNB["by_key"]["projects/mine"]; O = OWNB["by_key"]["projects/other"]
    check("1: (setup) this board's own body holds its two pages", {"projects/mine", "projects/other"} <= set(OWNB["by_key"]), OWNB["by_key"])
    r, _ = sync(0)
    check("1: no other board's file → written, projects and by_key are this board's own body", r is True and pub()["projects"] == OWNB["projects"] and pub()["by_key"] == OWNB["by_key"], pub()["by_key"])
    check("1: projects-own.json is written beside it with the same projects and by_key", own_file()["projects"] == OWNB["projects"] and own_file()["by_key"] == OWNB["by_key"], own_file()["by_key"])
    check("1: …unchanged → not rewritten", sync(60)[0] is False)

    # ---- 2. merged
    theirs(DJ, [ent("prj_dev00001", "projects/sala"), ent("prj_dev00002", "projects/beta", keeper="beta-front")])
    r, _ = sync(120)
    P1 = pub()
    check("2: the second board's file changes the published file → rewritten", r is True)
    check("2: a project only the second board holds is added with its own id and fields", P1["projects"].get("prj_dev00001") == ent("prj_dev00001", "projects/sala") and P1["projects"].get("prj_dev00002", {}).get("keeper") == "beta-front", list(P1["projects"]))
    check("2: by_key names the added projects", P1["by_key"].get("projects/sala") == "prj_dev00001" and P1["by_key"].get("projects/beta") == "prj_dev00002", P1["by_key"])
    check("2: this board's entries are as they were", all(P1["projects"][i] == OWNB["projects"][i] and P1["by_key"][k] == i for k, i in OWNB["by_key"].items()), list(P1["projects"]))
    check("2: the own file never holds the other board's entries", own_file()["by_key"] == OWNB["by_key"] and not {"prj_dev00001", "prj_dev00002"} & set(own_file()["projects"]), own_file()["by_key"])
    check("2: …unchanged → not rewritten", sync(180)[0] is False)
    theirs(DJ, [ent("prj_dev00001", "projects/sala", keeper="sala-front"), ent("prj_dev00002", "projects/beta")])
    r, _ = sync(240)
    check("2: the second board's entry changes → rewritten with the new one", r is True and pub()["projects"]["prj_dev00001"]["keeper"] == "sala-front")

    # ---- 3. key clash: this board wins
    theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="intruder"), ent("prj_dev00001", "projects/sala")])
    r, _ = sync(300)
    P3 = pub()
    check("3: a page key both boards hold keeps this board's entry and id", P3["by_key"]["projects/mine"] == M and P3["projects"][M] == OWNB["projects"][M], P3["by_key"].get("projects/mine"))
    check("3: …and the other board's id for it is not in the file", "prj_dev00009" not in P3["projects"] and "prj_dev00009" not in P3["by_key"].values(), list(P3["projects"]))
    check("3: …while its other project is still added", P3["by_key"].get("projects/sala") == "prj_dev00001")

    # ---- 4. id clash: both kept, logged
    theirs(DJ, [ent(M, "projects/elsewhere", keeper="the-other-one"), ent("prj_dev00001", "projects/sala")])
    r, err = sync(360)
    P4 = pub(); slot = P4["by_key"].get("projects/elsewhere")
    check("4: an id held by two pages keeps this board's entry under it", P4["projects"][M] == OWNB["projects"][M] and P4["by_key"]["projects/mine"] == M, P4["by_key"])
    check("4: …and the other page is kept too, under its own slot, with its own id field", slot and slot != M and P4["projects"][slot]["key"] == "projects/elsewhere" and P4["projects"][slot]["id"] == M and P4["projects"][slot]["keeper"] == "the-other-one", (slot, list(P4["projects"])))
    check("4: …and the clash is named in the log", M in err and "projects/elsewhere" in err, err)

    # ---- 5. skipped
    good = ent("prj_dev00001", "projects/sala")
    def only_own(name):
        check(f"5: {name}: adds nothing", pub()["by_key"] == OWNB["by_key"] and pub()["projects"] == OWNB["projects"], list(pub()["by_key"]))
    n = 400
    DJ.unlink(); r, err = sync(n); only_own("no file"); check("5: no file → no log line", err == "", err); n += 10
    DJ.write_text("{ not json"); r, err = sync(n); only_own("a file that is not JSON"); check("5: …and a line is logged", "projects-own.json" in err, err); n += 10
    for bad in ('{"generated": "x"}', '{"projects": []}', '{"projects": null}', "[]", ""):
        DJ.write_text(bad); r, err = sync(n); only_own(f"a file {bad[:30]!r}"); n += 10
    DJ.write_text(json.dumps({"projects": {"a": 1, "b": {"id": "x"}, "c": {"key": "projects/c"}, "d": None, "e": {"id": 3, "key": "projects/e"}, "f": {"id": "prj_f", "key": 4}}}))
    r, err = sync(n); only_own("entries that are no object or lack a string id and key"); n += 10
    theirs(DJ, [good], age=2 * 3600); r, err = sync(n); only_own("a file over an hour old"); n += 10
    (T / "boards/broken").mkdir(); (T / "boards/broken/stackshot.toml").write_text("[paths\nstore = ")
    (T / "boards/nostore").mkdir(); (T / "boards/nostore/stackshot.toml").write_text(toml_of(T / "boards/nostore").replace(f"{T}/boards/nostore/store", f"{T}/boards/nostore/missing"))
    theirs(DJ, [good]); r, err = sync(n)
    check("5: a broken board and a board with no store beside it stop nothing: the readable one is still merged", pub()["by_key"].get("projects/sala") == "prj_dev00001" and len(pub()["by_key"]) == len(OWNB["by_key"]) + 1, list(pub()["by_key"])); n += 10

    # ---- 6. three boards
    theirs(D2, [ent("prj_two00001", "projects/third"), ent("prj_two00002", "projects/sala", keeper="second-board-sala")])
    r, _ = sync(n)
    P6 = pub()
    check("6: a third board's project is merged beside the second's", P6["by_key"].get("projects/third") == "prj_two00001" and P6["by_key"].get("projects/sala") in ("prj_dev00001", "prj_two00002"), P6["by_key"])
    first = [b.name for b in __import__("stackshot.core.boards", fromlist=["x"]).listing()[0] if not b.main and b.name in ("dev", "dev2")][0]
    check("6: where two boards hold a key the one listed first wins", P6["by_key"]["projects/sala"] == ("prj_dev00001" if first == "dev" else "prj_two00002"), (first, P6["by_key"]["projects/sala"]))
    check("6: the published file holds no entry twice for one key", sorted(r["key"] for r in P6["projects"].values()) == sorted(P6["by_key"]), P6["by_key"])
    check("6: the own file still holds this board's entries only", own_file()["by_key"] == OWNB["by_key"], own_file()["by_key"])

    # ---- 7. retired against live (merge_others on its own: the rule, by entries)
    def own_of(*entries):
        ps = {e["id"]: e for e in entries}
        return {"projects": ps, "by_key": {e["key"]: e["id"] for e in entries}}
    def ret(e): return {**e, "retired": True}
    def merged(own, *others):
        with contextlib.redirect_stderr(io.StringIO()): return P.merge_others(own, list(others))
    def one_per_key(m): return sorted(r["key"] for r in m["projects"].values()) == sorted(m["by_key"]) and all(m["projects"][i]["key"] == k for k, i in m["by_key"].items())
    K = "projects/gamma"
    B_live, B_ret = ent("prj_dev10002", K, keeper="new"), ret(ent("prj_dev10002", K))
    o = own_of(ret(ent("prj_dev10001", K)), ent("prj_dev10003", "projects/x")); before = json.dumps(o, sort_keys=True)
    m = merged(o, B_live)
    check("7: own retired + other live → the other board's entry is published, with its own id", m["by_key"][K] == "prj_dev10002" and m["projects"]["prj_dev10002"] == B_live, m["by_key"])
    check("7: …and the replaced entry's slot is gone: one entry for the key, no dangling slot", "prj_dev10001" not in m["projects"] and one_per_key(m) and len(m["projects"]) == 2, list(m["projects"]))
    check("7: …and the other entries are as they were; `own` is not changed", m["projects"]["prj_dev10003"] == o["projects"]["prj_dev10003"] and json.dumps(o, sort_keys=True) == before, m["by_key"])
    m = merged(own_of(ent("prj_dev10001", K)), B_ret)
    check("7: own live + other retired → own wins", m["by_key"][K] == "prj_dev10001" and m["projects"]["prj_dev10001"] == ent("prj_dev10001", K) and len(m["projects"]) == 1, m["by_key"])
    m = merged(own_of(ret(ent("prj_dev10001", K))), B_ret)
    check("7: both retired → own wins", m["by_key"][K] == "prj_dev10001" and m["projects"]["prj_dev10001"].get("retired") is True and len(m["projects"]) == 1, m["by_key"])
    m = merged(own_of(ent("prj_dev10001", K)), B_live)
    check("7: both live → own wins (the rule did not change)", m["by_key"][K] == "prj_dev10001" and "prj_dev10002" not in m["projects"], m["by_key"])
    m = merged(own_of(ent("prj_dev10003", "projects/x")), ret(ent("prj_dev10002", K)), ent("prj_dev10004", K, keeper="third"))
    check("7: of two other boards, an earlier retired entry gives way to a later live one", m["by_key"][K] == "prj_dev10004" and "prj_dev10002" not in m["projects"] and one_per_key(m), m["by_key"])
    m = merged(own_of(ent("prj_dev10003", "projects/x")), ent("prj_dev10002", K), ent("prj_dev10004", K))
    check("7: …and an earlier live one still wins over a later live one", m["by_key"][K] == "prj_dev10002" and "prj_dev10004" not in m["projects"], m["by_key"])
    m = merged(own_of(ret(ent("prj_dev10001", K))), ret(ent("prj_dev10002", K)), ent("prj_dev10004", K))
    check("7: own retired, first other board retired, later one live → the live one is published alone", m["by_key"][K] == "prj_dev10004" and sorted(m["projects"]) == ["prj_dev10004"], m["by_key"])
    m = merged(own_of(ret(ent("prj_dev10001", K))), ent("prj_dev10001", K, keeper="same-id"))
    check("7: the replacing entry has the same id → it takes the slot, one entry", m["projects"] == {"prj_dev10001": ent("prj_dev10001", K, keeper="same-id")} and m["by_key"] == {K: "prj_dev10001"}, m)
    # slot-name collision: the replacing entry's id is held by another page of this board → `<id>@<key>`, the retired slot is still removed
    own = own_of(ret(ent("prj_dev10001", K)), ent("prj_dev10002", "projects/holder"))
    err = io.StringIO()
    with contextlib.redirect_stderr(err): m = P.merge_others(own, [ent("prj_dev10002", K, keeper="clash")])
    slot = m["by_key"][K]
    check("7: the replacing entry's id held by another page → kept under `<id>@<key>`, with its id field untouched", slot == f"prj_dev10002@{K}" and m["projects"][slot]["id"] == "prj_dev10002" and m["projects"][slot]["keeper"] == "clash", m["by_key"])
    check("7: …the holder keeps its slot, the retired one is gone, a line names the clash", m["by_key"]["projects/holder"] == "prj_dev10002" and "prj_dev10001" not in m["projects"] and one_per_key(m) and "prj_dev10002" in err.getvalue() and K in err.getvalue(), (m["by_key"], err.getvalue()))
    # the retired entry sat in an `<id>@<key>` slot itself (its id clashed with an earlier page): the slot goes with it
    own = own_of(ent("prj_dev10001", "projects/first"))
    own["projects"][f"prj_dev10001@{K}"] = ret(ent("prj_dev10001", K)); own["by_key"][K] = f"prj_dev10001@{K}"
    m = merged(own, ent("prj_dev10002", K))
    check("7: a retired entry kept under `<id>@<key>` is removed with its slot when replaced", m["by_key"][K] == "prj_dev10002" and f"prj_dev10001@{K}" not in m["projects"] and m["by_key"]["projects/first"] == "prj_dev10001" and one_per_key(m), m["by_key"])

    # ---- 8. retired against live through the files (a real page of this board retired; the second board keeps it live), the own file, and the main_state board
    page = main / "brain/projects/mine.md"; live_text = page.read_text(encoding="utf-8")
    page.write_text(live_text.replace("status: active", "status: archived"), encoding="utf-8"); p.cmd_registry(quiet=True)
    OWNR = P.build_own()
    check("8: (setup) this board's page with `status: archived` is an entry with `retired` true", OWNR["projects"][M].get("retired") is True and OWNR["by_key"]["projects/mine"] == M, OWNR["projects"].get(M))
    DJ.unlink(missing_ok=True); n += 10
    r, _ = sync(n); P8 = pub()
    check("8: no other board holds it → the retired entry is published as it is", P8["by_key"]["projects/mine"] == M and P8["projects"][M].get("retired") is True, P8["by_key"])
    theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
    r, _ = sync(n); P8 = pub()
    check("8: the second board holds the page live → its entry (its id, its agents) is in the published file, this board's retired one is not", P8["by_key"]["projects/mine"] == "prj_dev00009" and P8["projects"]["prj_dev00009"]["keeper"] == "live-on-dev" and M not in P8["projects"], P8["by_key"])
    check("8: …exactly one entry for the key, and the other pages are untouched", one_per_key(P8) and all(P8["projects"][i] == OWNR["projects"][i] for k, i in OWNR["by_key"].items() if k != "projects/mine"), list(P8["projects"]))
    check("8: …while the own file still holds this board's retired entry and none of the other board's", own_file()["by_key"] == OWNR["by_key"] and own_file()["projects"][M].get("retired") is True and "prj_dev00009" not in own_file()["projects"], own_file()["by_key"])
    theirs(DJ, [ret(ent("prj_dev00009", "projects/mine", keeper="retired-on-dev"))]); n += 10
    r, _ = sync(n); P8 = pub()
    check("8: the second board's entry is retired too → this board's wins", P8["by_key"]["projects/mine"] == M and "prj_dev00009" not in P8["projects"], P8["by_key"])
    # the own file is gone while the merged file is unchanged: the next sync writes it again (sync's `own_path.exists()` term)
    theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
    sync(n); OWN.unlink(); n += 10
    before_pub = PJ.read_text(); r, _ = sync(n)
    check("8: the own file missing while projects.json is unchanged → the file is written again", r is True and OWN.exists() and own_file()["by_key"] == OWNR["by_key"], r)
    check("8: …with the same projects and by_key in projects.json", pub()["projects"] == json.loads(before_pub)["projects"] and pub()["by_key"] == json.loads(before_pub)["by_key"], pub()["by_key"])
    check("8: …and once both are there nothing is rewritten", sync(n + 10)[0] is False); n += 20
    # the `[board_create] main_state` board (read last, by path) is merged by the same rule
    MS = T / "mainstate/state"; MS.mkdir(parents=True)
    bc = P._boards._cfg.CFG.setdefault("board_create", {}); was = bc.get("main_state"); bc["main_state"] = str(MS)
    try:
        DJ.unlink(); theirs(MS / "projects-own.json", [ent("prj_ms000001", "projects/mine", keeper="live-on-main-state"), ent("prj_ms000002", "projects/only-ms")]); n += 10
        r, _ = sync(n); P8 = pub()
        check("8: main_state board: its live entry replaces this board's retired one, and its other pages are added", P8["by_key"]["projects/mine"] == "prj_ms000001" and M not in P8["projects"] and P8["by_key"].get("projects/only-ms") == "prj_ms000002" and one_per_key(P8), P8["by_key"])
        theirs(DJ, [ent("prj_dev00009", "projects/mine", keeper="live-on-dev")]); n += 10
        r, _ = sync(n); P8 = pub()
        check("8: …a listed board's live entry is ahead of it (the main_state board is read last)", P8["by_key"]["projects/mine"] == "prj_dev00009" and "prj_ms000001" not in P8["projects"] and one_per_key(P8), P8["by_key"])
    finally:
        if was is None: bc.pop("main_state", None)
        else: bc["main_state"] = was
    page.write_text(live_text, encoding="utf-8"); p.cmd_registry(quiet=True)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roster_pages():
    """Scenario test: the roster lists every non-retired page key with exactly one board (core/roster.py page-key rule; boards.other_records_by_board), fixture data, no sala, no network.

  1  other      a sub-page of a project another board holds live is listed with that board, the key of the project itself too (with the other board's permanent id)
  2  both       a top-level key both boards have a record for goes to the board with the live record, whichever board it is; two live records go to this board, never both
  3  own        a sub-page of this board's own project is listed with this board
  4  agentless  a top-level page with no record and no agent is listed with this board
  5  retired    a retired project's sub-pages are left out (a retired record on either board with no live one, or a retired page status); a retired sub-page is left out
  6  shape      the agents and drift are unchanged by the other boards' records, and the document keeps its keys
  7  reader     boards.other_records_by_board reads page, status and the lead and builder roles of each other board's project-record.json; a broken or missing file adds nothing

    tests/run-suite every_board_scans   -> exit 0 / 1"""
    import json, os, pathlib, re, sys, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rosterpages-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml += f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'
    for d in ("store", "state", "brain/projects", "secrets", "touch", "boards"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import roster as R
    from stackshot.core import boards as B

    def ag(front=True): return {"front": front, "role": "front" if front else "builder", "mandate_line": "x"}
    ID_A, ID_B, ID_C, ID_D = ("prj_%08x" % n for n in (0x3ab00001, 0x3ab00002, 0x3ab00003, 0x3ab00004))      # fixture ids of the real shape, made up
    OWN = {ID_A: {"name": "own-a", "page": "projects/own-a", "agents": {"own-a-main": ag()}}}
    OTHER = {"dev": {ID_B: {"page": "projects/dev-b", "status": "active"}}}
    PAGES = {"projects/own-a": {"agents": {"own-a-main": "main"}, "back_agents": {}},
             "projects/own-a/design": {"agents": {}, "back_agents": {}},
             "projects/dev-b": {"agents": {}, "back_agents": {}},
             "projects/dev-b/board-boundaries": {"agents": {}, "back_agents": {}},
             "projects/dev-b/board-boundaries/notes": {"agents": {}, "back_agents": {}},
             "projects/loose": {"agents": {}, "back_agents": {}}}

    r = R.build_roster("main", OWN, PAGES, {}, other_records=OTHER)
    P = {k: v[0] for k, v in r.projects.items()}
    check("1: a sub-page of another board's project is listed with that board", P.get("projects/dev-b/board-boundaries") == "dev", P)
    check("1: a page two levels down is listed with that board too", P.get("projects/dev-b/board-boundaries/notes") == "dev", P)
    check("1: the other board's project key carries its permanent id, a sub-page none", r.projects.get("projects/dev-b") == ("dev", ID_B) and r.projects["projects/dev-b/board-boundaries"] == ("dev", ""), r.projects)
    check("1: board_of_project answers the sub-page exactly", r.board_of_project("projects/dev-b/board-boundaries") == "dev")
    check("3: a sub-page of this board's project is listed with this board", P.get("projects/own-a/design") == "main" and r.projects["projects/own-a"] == ("main", ID_A), r.projects)
    check("4: an agentless top-level page with no record is listed with this board", P.get("projects/loose") == "main", P)

    # 2: a key both boards have records for
    two = {"dev": {ID_B: {"page": "projects/own-a", "status": "active"}}}
    r2 = R.build_roster("main", OWN, PAGES, {}, other_records=two)
    check("2: both live: the key goes to this board, once", r2.projects["projects/own-a"] == ("main", ID_A) and r2.projects["projects/own-a/design"][0] == "main", r2.projects)
    own_gone = {ID_A: {**OWN[ID_A], "status": "archived"}}
    r3 = R.build_roster("main", own_gone, PAGES, {}, other_records=two)
    check("2: this board's record archived, the other's live: the key and its sub-page go to the other board", r3.projects["projects/own-a"] == ("dev", ID_B) and r3.projects["projects/own-a/design"] == ("dev", ""), r3.projects)
    gone_there = {"dev": {ID_B: {"page": "projects/own-a", "status": "archived"}}}
    r4 = R.build_roster("main", OWN, PAGES, {}, other_records=gone_there)
    check("2: the other board's record archived, this board's live: this board", r4.projects["projects/own-a"] == ("main", ID_A) and r4.projects["projects/own-a/design"][0] == "main", r4.projects)
    three = {"zed": {ID_C: {"page": "projects/dev-b", "status": "active"}}, **OTHER}
    r5 = R.build_roster("main", OWN, PAGES, {}, other_records=three)
    check("2: two other boards live: the first by name, one board", r5.projects["projects/dev-b"][0] == "dev" and r5.projects["projects/dev-b/board-boundaries"][0] == "dev", r5.projects)

    # 5: retired projects
    r6 = R.build_roster("main", own_gone, PAGES, {}, other_records=OTHER)
    check("5: a project archived on this board with no live record anywhere: key and sub-pages left out", not any(k.startswith("projects/own-a") for k in r6.projects), r6.projects)
    dead_there = {"dev": {ID_B: {"page": "projects/dev-b", "status": "archived"}}}
    r7 = R.build_roster("main", OWN, PAGES, {}, other_records=dead_there)
    check("5: a project archived on the other board, none live: its sub-pages are left out, this board's project stays", not any(k.startswith("projects/dev-b") for k in r7.projects) and "projects/own-a/design" in r7.projects, r7.projects)
    pg_gone = {**PAGES, "projects/loose": {"status": "archived", "agents": {}}, "projects/loose/sub": {"agents": {}}, "projects/own-a/design": {"status": "closed", "agents": {}}}
    r8 = R.build_roster("main", OWN, pg_gone, {}, retired=("archived", "closed"), other_records=OTHER)
    check("5: a retired page status leaves the page and its sub-pages out, and a retired sub-page alone", not any(k.startswith("projects/loose") for k in r8.projects) and "projects/own-a/design" not in r8.projects and "projects/own-a" in r8.projects, r8.projects)

    # 6: shape
    base = R.build_roster("main", OWN, PAGES, {})
    check("6: the other boards' records change no agent and no drift", r.entries == base.entries and r.drift == base.drift)
    js = r.to_json()
    check("6: the document keeps its keys", set(js) == {"schema", "board", "agents", "projects", "fields", "drift"} and js["schema"] == 1 and set(js["projects"]["projects/dev-b"]) == {"board", "id"}, sorted(js))
    check("6: with no other records every page key is this board's", all(v[0] == "main" for v in base.projects.values()) and "projects/loose" in base.projects, base.projects)
    oth = R.build_roster("main", OWN, PAGES, {"dev": {"dev-b-main": {"role": "front", "project": "projects/dev-b/elsewhere"}}}, other_records=OTHER)
    check("6: a key another board's agent names stays on that board", oth.projects["projects/dev-b/elsewhere"][0] == "dev", oth.projects)

    cl = R.build_roster("main", OWN, PAGES, {"dev": {"dev-l-main": {"role": "front", "project": "projects/loose"}}}, other_records=OTHER)
    check("6: no record anywhere, another board's agent names the project: its pages go to that board, a page of this board's agents stays", cl.projects["projects/loose"][0] == "dev" and cl.projects["projects/own-a/design"][0] == "main", cl.projects)

    # 8: a page that lists this board's own agents stays on this board, first
    XP = {**PAGES, "projects/x": {"agents": {}, "back_agents": {}}, "projects/x/sub": {"agents": {"me": "main"}, "back_agents": {}}, "projects/x/other": {"agents": {}, "back_agents": {}}}
    x_live = {"dev": {ID_B: {"page": "projects/x", "status": "active"}}}
    r9 = R.build_roster("main", OWN, XP, {}, other_records=x_live)
    check("8a: an own-agent page under another board's live project stays on this board, id empty", r9.projects.get("projects/x/sub") == ("main", ""), r9.projects)
    check("8c: a page with no own agents under the same live project still goes to the other board", r9.projects.get("projects/x/other") == ("dev", ""), r9.projects)
    x_dead = {"dev": {ID_B: {"page": "projects/x", "status": "archived"}}}
    r10 = R.build_roster("main", OWN, XP, {}, other_records=x_dead)
    check("8b: an own-agent page whose project is retired only in another board's record is still listed, on this board", r10.projects.get("projects/x/sub") == ("main", ""), r10.projects)
    check("8b: its sibling with no own agents is left out", "projects/x/other" not in r10.projects, r10.projects)
    x_self = {"dev": {ID_B: {"page": "projects/x/sub", "status": "archived"}}}
    r11 = R.build_roster("main", OWN, XP, {}, other_records=x_self)
    check("8b: an own-agent page that another board's record retires itself is kept on this board", r11.projects.get("projects/x/sub") == ("main", ""), r11.projects)

    # 7: the reader
    def put(name, rec):
        d = T / "boards" / name; (d / "store").mkdir(parents=True); (d / "state").mkdir()
        (d / "stackshot.toml").write_text(f'[paths]\nstore = "{d / "store"}"\nstate = "{d / "state"}"\n', encoding="utf-8")
        if rec is not None: (d / "store/project-record.json").write_text(rec if isinstance(rec, str) else json.dumps(rec), encoding="utf-8")
    put("dev", {"projects": {ID_B: {"page": "projects/dev-b", "status": "active", "agents": {"x": {}, "y": {"role": "builder"}, "z": {"role": "front"}}}, ID_D: {"page": "projects/old", "status": "archived"}}})
    put("broken", "{ not json")
    put("none", None)
    bad = []
    got = B.other_records_by_board(bad)
    check("7: the reader gives page, status and the stored lead and builder of each project of another board, nothing else", got.get("dev") == {ID_B: {"page": "projects/dev-b", "status": "active", "roles": {"y": "builder"}}, ID_D: {"page": "projects/old", "status": "archived"}}, got)
    check("7: a broken file adds nothing and is named; a board with no record file adds nothing", set(got) == {"dev"} and [b for b, _ in bad] == ["broken"], (got, bad))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_touch_boards():
    """Scenario test for the page debt of a write on a second board (stackshot/projects/pages.py, `touch` and `nag`): two boards number their items apart, so the same number is two different items.

The machine's own board (`alpha`) and a second board (`beta`, a folder of `[board_create] boards_dir` with a `puller/stackshot.toml`) both hold items 41, 42, 43 and 44, each filed on another project.
The HTTP boundary (`urllib.request.urlopen`) is a fake that answers by address; the hooks are run in this process with the JSON Claude Code would hand them.

Covers:
  * a write with `board` naming the second board, by the direct tool and inside a portal Code Mode script, owes that board's page only, and the reminder (full and repeated) names the item `beta#N`;
  * the same with no `board`, the id itself naming the board; the reply's own id and `project:` line; a create;
  * no `board`, or the own board's name (in `board` or in the id): the own board's page, the item under the own board's name, `alpha#N`;
  * a board the script computes, or one this machine does not hold: no page of the own board is charged;
  * the second board does not answer: the debt waits, naming `beta#N`, and moves to that board's page when it answers;
  * a stored debt that names no board (the older record) still loads, is read as the own board's, and clears; `pending` lists each item with its board;
  * one script that writes on both boards: each call is paired with its own part of the reply, and a call whose part is not in it is asked of its own board;
  * the end-of-turn board check: a write on the second board is no write to the own board's item of that number;
  * the second board never answers: the lookups of one run share one time budget under the hook's limit.

    tests/run-suite every_board_scans        -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, sys, time, urllib.error, urllib.parse

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch
    T = pathlib.Path(_scratch.mkdtemp(prefix="touchboards-"))
    fails = []; ran = []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


    def I(board, n):
        return f"{board}#{n}"


    OWN_URL, BETA_URL = "http://alpha.invalid:8020", "http://beta.invalid:18050"
    for d in ("secrets", "touch", "store", "state", "brain", "home", "boards/beta/puller", "boards/beta/secrets"):
        (T / d).mkdir(parents=True)
    (T / "secrets/client.token").write_text("own-token-aaaaaaaaaaaa\n")
    (T / "boards/beta/secrets/client.token").write_text("beta-token-bbbbbbbbbbbb\n")
    (T / "boards/beta/puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/boards/beta/secrets"\n[client]\nurl = "{BETA_URL}"\n')
    (T / "connectors.json").write_text(json.dumps({
        "servers": {"stackshot": {"connector": "claude.ai Stackshot", "prefix": "mcp__claude_ai_Stackshot__"}},
        "portal": {"connector": "claude.ai Portal", "prefix": "mcp__claude_ai_Portal__"}}))
    (T / "stackshot.toml").write_text(
        "[paths]\n" + "".join(f'{k} = "{T}/{v}"\n' for k, v in (("repo", ""), ("secrets", "secrets"), ("project_touch", "touch"), ("store", "store"), ("state", "state"), ("brain", "brain")))
        + f'[server]\nbox = false\n[client]\nurl = "{OWN_URL}"\n[instance]\nboard_url = "https://board.invalid/alpha"\n'
        + f'[board_create]\nboards_dir = "{T}/boards"\n[portal]\ncatalog_file = "{T}/connectors.json"\n')
    os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
    os.environ["HOME"] = str(T / "home")
    for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)

    OWN = {"41": "projects/vole", "42": "projects/otter", "43": "projects/heron", "44": "projects/vole"}
    BETA = {"41": "projects/newt", "42": "projects/newt", "43": "projects/newt", "44": "projects/newt/sub"}
    down: set = set()          # hosts that do not answer
    asked: list = []           # (host, read) of every call
    hung: set = set()          # hosts that never answer: a call waits its whole timeout
    waited = [0.0]             # s those calls waited, added to the clock instead of slept


    class _Resp:
        def __init__(self, body): self.status, self._b = 200, body.encode()
        def read(self): return self._b
        def __enter__(self): return self
        def __exit__(self, *a): return False


    def fake_urlopen(req, timeout=None):
        u = urllib.parse.urlsplit(req.full_url); q = dict(urllib.parse.parse_qsl(u.query)); read = u.path.rsplit("/", 1)[-1]
        asked.append((u.hostname, read))
        if u.hostname in down: raise urllib.error.URLError("down")
        if u.hostname in hung:
            waited[0] += timeout
            raise urllib.error.URLError("timed out")
        if u.hostname == "alpha.invalid" and read == "item-facts":
            return _Resp(json.dumps({"items": {g: {"project": OWN[g[1:]], "status": "open", "mover": "another-pane"} for g in q["ids"].split(",") if g[1:] in OWN}}))
        if u.hostname == "beta.invalid" and read == "item-record":
            n = q["key"].rsplit(chr(35), 1)[-1]
            if n in BETA: return _Resp(json.dumps({"id": "s" + n, "shown": I("beta", n), "record": {"metadata": {"project": BETA[n]}}, "anchors": []}))
        if u.hostname == "alpha.invalid" and read == "page-ts":
            return _Resp(json.dumps({"ts": 1}))          # no page was edited since: every debt stays
        raise urllib.error.HTTPError(req.full_url, 404, "no", {}, io.BytesIO(b"no"))


    import urllib.request
    urllib.request.urlopen = fake_urlopen
    from stackshot.projects import pages
    import _stored_roles
    _stored_roles.follow(pages, T / "store", T / "brain")

    DIRECT, PORTAL = "mcp__claude_ai_Stackshot__", "mcp__claude_ai_Portal__portal_codemode_execute"


    def run(cmd, payload):
        old, out = sys.stdin, io.StringIO()
        sys.stdin = io.StringIO(json.dumps(payload))
        try:
            with contextlib.redirect_stdout(out): cmd()
        finally: sys.stdin = old
        return out.getvalue()


    def touch(sid, tool, inp, reply="ok"):
        run(pages.cmd_touch, {"session_id": sid, "tool_name": tool, "tool_input": inp, "tool_response": reply})


    def direct(sid, args, verb="update", reply="ok"):
        touch(sid, DIRECT + verb, args, reply)


    def script(sid, code, reply='"ok"'):
        touch(sid, PORTAL, {"code": "async () => { " + code + " }"}, reply)


    def owed(sid):
        return {k: v.get("task") for k, v in pages.load_state(sid).get("touches", {}).items()}


    def nag(sid):
        return run(pages.cmd_nag, {"session_id": sid})


    # ---- a write on the second board, by `board`
    direct("direct", {"board": "beta", "item_id": "41", "next": "ship it"})
    check("direct tool, board=beta: only that board's page is owed", owed("direct") == {"projects/newt": I("beta", 41)}, owed("direct"))
    said = nag("direct")
    check("direct tool: the reminder names the item with its board", I("beta", 41) in said and "projects/newt" in said, said)
    check("direct tool: the reminder names neither the own board's page nor board#N", "projects/vole" not in said and I("board", 41) not in said, said)
    again = nag("direct")
    check("direct tool: the repeated line names the item with its board", f"still owed: projects/newt ({I('beta', 41)}, " in again, again)

    script("code", 'return await codemode.stackshot_update({board: "beta", item_id: "43", next: "x"});')
    check("Code Mode, board=beta: only that board's page is owed", owed("code") == {"projects/newt": I("beta", 43)}, owed("code"))
    said = nag("code")
    check("Code Mode: the reminder names beta#N and its page", I("beta", 43) in said and "projects/heron" not in said, said)

    for form in (I("board", 42), "#42"):
        sid = "form-" + form[0]
        script(sid, f'await codemode.stackshot_complete({{board: "beta", item_id: "{form}"}});')
        check(f"board=beta with the id written {form}: that board's item", owed(sid) == {"projects/newt": I("beta", 42)}, owed(sid))

    script("reply", 'return await codemode.stackshot_update({board: "beta", item_id: "44", next: "x"});',
           reply=f'"updated {I("beta", 44)} [open] project: projects/newt (filed on projects/newt/sub)"')
    check("the reply's project line, with board=beta", owed("reply") == {"projects/newt/sub": I("beta", 44)}, owed("reply"))

    direct("create", {"board": "beta", "project": "projects/newt", "subject": "s"}, verb="create", reply=f"created {I('beta', 45)} [open]")
    check("a create on the second board names the new item with its board", owed("create") == {"projects/newt": I("beta", 45)}, owed("create"))

    script("loop", 'for (const id of ids) await codemode.stackshot_complete({board: "beta", item_id: id});', reply=f'"completed {I("board", 41)}"')
    check("a computed id: the reply's number is that board's item", owed("loop") == {"projects/newt": I("beta", 41)}, owed("loop"))

    # ---- `board` absent
    direct("qualified", {"item_id": I("beta", 41), "next": "x"})
    check("no board, the id names the second board: its page", owed("qualified") == {"projects/newt": I("beta", 41)}, owed("qualified"))

    direct("absent", {"item_id": "41", "next": "x"})
    check("no board and a bare number: the own board's page, as before", owed("absent") == {"projects/vole": "g41"}, owed("absent"))
    said = nag("absent")
    check("...and the reminder names the item with the own board's name", I("alpha", 41) in said and I("beta", 41) not in said, said)
    again = nag("absent")
    check("...the repeated line too", f"still owed: projects/vole ({I('alpha', 41)}, " in again, again)

    direct("own-id", {"item_id": I("alpha", 43), "next": "x"})
    check("no board, the id names the own board: that item's page", owed("own-id") == {"projects/heron": "g43"}, owed("own-id"))

    # ---- one session, the same number written on both boards
    direct("both", {"item_id": "42", "next": "x"})
    direct("both", {"board": "beta", "item_id": "42", "next": "x"})
    said = nag("both")
    check("the same number on both boards: each page is owed for its own board's item", owed("both") == {"projects/otter": "g42", "projects/newt": I("beta", 42)}, owed("both"))
    check("...and each is said with its own board's id", f"board item {I('alpha', 42)} changed" in said and f"board item {I('beta', 42)} changed" in said, said)

    script("named-own", 'await codemode.stackshot_update({board: "alpha", item_id: "43", next: "x"});')
    check("board naming the own board: the own board's page", owed("named-own") == {"projects/heron": "g43"}, owed("named-own"))

    # ---- a board that cannot be told or cannot be asked: never the own board's page
    asked.clear()
    script("computed", 'await codemode.stackshot_update({board: b, item_id: "41", next: "x"});')
    check("a board the script computes: nothing is charged from a number alone", owed("computed") == {}, owed("computed"))
    check("...and no board is asked about the number", not [a for a in asked if a[1] in ("item-facts", "item-record")], asked)

    direct("elsewhere", {"board": "gamma", "item_id": "41", "next": "x"})
    check("a board this machine does not hold: no page of another board is charged", "projects/vole" not in owed("elsewhere") and "projects/newt" not in owed("elsewhere"), owed("elsewhere"))
    nag("elsewhere")
    check("...and the debt that names no page is dropped at the next prompt", owed("elsewhere") == {}, owed("elsewhere"))

    down.add("beta.invalid")
    direct("down", {"board": "beta", "item_id": "41", "next": "x"})
    check("the second board does not answer: the debt waits under no project, naming its board", owed("down") == {pages.NO_PROJECT: I("beta", 41)}, owed("down"))
    said = nag("down")
    check("...and the reminder names beta#N", I("beta", 41) in said and "projects/vole" not in said, said)
    down.clear()
    nag("down")
    check("when it answers, the debt moves to that board's page", owed("down") == {"projects/newt": I("beta", 41)}, owed("down"))

    # ---- a record stored before debts named a board
    pages.save_state("old", {"touches": {"projects/vole": {"ts": 1_900_000_000, "task": "g41", "tool": "update"}}})
    said = nag("old")
    check("an older record loads and is said as the own board's item", I("alpha", 41) in said and "projects/vole" in said, said)
    listed = io.StringIO()
    with contextlib.redirect_stdout(listed): pages.cmd_pending()
    check("pending lists each item with its board", I("alpha", 41) in listed.getvalue() and I("beta", 41) in listed.getvalue(), listed.getvalue())
    with contextlib.redirect_stdout(io.StringIO()):
        os.environ["CLAUDE_CODE_SESSION_ID"] = "old"
        pages.cmd_clear("projects/vole")
    check("...and clears", owed("old") == {}, owed("old"))

    # ---- one script, writes on both boards
    def full(board, n, page):
        return f"updated {I(board, n)}.\n{I(board, n)} [open] a subject\nproject: {page}\nnext: x"


    OWN42 = 'await codemode.stackshot_update({item_id: "42", next: "x"})'
    BETA41 = 'await codemode.stackshot_update({board: "beta", item_id: "41", next: "x"})'
    want = {"projects/otter": "g42", "projects/newt": I("beta", 41)}
    a, b = full("alpha", 42, "projects/otter"), full("beta", 41, "projects/newt")
    script("two", f"return [{OWN42}, {BETA41}];", reply=json.dumps([a, b]))
    check("one script, both boards: each item is paired with its own board's page", owed("two") == want, owed("two"))
    script("two-rev", f"return [{BETA41}, {OWN42}];", reply=json.dumps([b, a]))
    check("...the other board's write first, the same", owed("two-rev") == want, owed("two-rev"))
    script("two-joined", f"return [{OWN42}, {BETA41}].join();", reply=json.dumps(a + "\n" + b))
    check("...both replies joined into one string, the same", owed("two-joined") == want, owed("two-joined"))
    script("two-wrapped", f"return [{OWN42}, {BETA41}];", reply=[{"type": "text", "text": json.dumps([a, b])}])
    check("...inside the portal's own wrapper, the same", owed("two-wrapped") == want, owed("two-wrapped"))
    script("two-own", f"{BETA41}; return {OWN42};", reply=json.dumps(a))
    check("only the own board's reply returned: the other item's page is read from its board", owed("two-own") == want, owed("two-own"))
    script("two-beta", f"{OWN42}; return {BETA41};", reply=json.dumps(b))
    check("only the other board's reply returned: the own item's page is read from the own board", owed("two-beta") == want, owed("two-beta"))
    script("two-loop", f'{OWN42}; for (const id of ids) await codemode.stackshot_update({{board: "beta", item_id: id, next: "x"}});', reply=json.dumps([a, b]))
    check("a computed id beside an own-board write: it is the number in that board's own reply", owed("two-loop") == want, owed("two-loop"))


    # ---- the end-of-turn board check: which items the turn wrote to
    def turn(name, code):
        tp = T / f"{name}.jsonl"
        recs = [{"type": "user", "timestamp": "2030-01-01T00:00:00Z", "message": {"content": "go"}},
                {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": PORTAL, "input": {"code": "async () => { " + code + " }"}}]}}]
        tp.write_text("".join(json.dumps(r) + "\n" for r in recs))
        return pages.turn_activity(str(tp))


    line = f"Board:\n- {I('board', 41)}: no change, it was not touched"
    for n, (label, args) in enumerate((("board=beta", f'board: "beta", item_id: "{I("board", 41)}"'), ("an id naming beta", f'item_id: "{I("beta", 41)}"'),
                                       ("a computed board", f'board: b, item_id: "{I("board", 41)}"'))):
        act = turn(f"turn{n}", "await codemode.stackshot_update({" + args + ', sender: "me", next: "x"});')
        check(f"{label}: the write counts as work but names no item of the own board", act["writes"] and "g41" not in act["items"], act)
        noted = pages.board_foreign("t", line, act)
        check(f"{label}: a Board line on the own board's item of that number is still noted as another session's", [g for g, _ in noted] == ["g41"], noted)
    act = turn("turn-own", f'await codemode.stackshot_update({{board: "alpha", item_id: "{I("board", 41)}", sender: "me", next: "x"}});')
    check("a write naming the own board is that item's", act["items"] == {"g41": True} and pages.board_foreign("t", line, act) == [], act)

    # ---- the second board never answers: one time budget for the whole run
    real_clock = time.monotonic
    time.monotonic = lambda: real_clock() + waited[0]
    hung.add("beta.invalid")
    try:
        began = time.monotonic()
        script("hung", "".join(f'await codemode.stackshot_update({{board: "beta", item_id: "{n}", next: "x"}}); ' for n in (41, 42, 43, 44)))
        took = time.monotonic() - began
    finally:
        time.monotonic = real_clock; hung.clear()
    check("four writes against a board that never answers end inside the hook's time limit", took < pages.HOOK_SECONDS - 1, took)
    check("...and the debt waits under no project, naming that board", list(owed("hung")) == [pages.NO_PROJECT] and str(owed("hung")[pages.NO_PROJECT]).startswith(I("beta", "")), owed("hung"))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "every_board_scans", [("per_board_after_scans", part_per_board_after_scans, []), ("projects_all_boards", part_projects_all_boards, []), ("roster_pages", part_roster_pages, []), ("touch_boards", part_touch_boards, [])])
