"""What release.sh and its live guard do in three modes: a hold, a release of another repository and the revert of a fast-lane change that did not show.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite release_modes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_release_hold():
    """Scenario test for release.sh hold: holding every release's deploy for a short, named time.
No network, no real gh, git, systemd or deploy: release.sh is copied into a temp dir beside stubs (tests/_release_harness.py), whose clock moves with the sleeps release.sh asks for, so a
hold's minutes pass at once.

The command: set, --status, --end; a second holder is refused and the same one replaces its own; what it refuses; the end of a hold, a file that does not read as one and one that names a time far off
(120 minutes at most, counted from the file's last change); a deploy under way is waited for. A release: it waits before its deploy without the deploy lock, says who holds and why once, and goes on when
the hold ends by itself, by --end or after a replacement; a group release and a rollback wait the same way. The queue's list and the commands that start a release say that releases are held.

    tests/run-suite release_modes        → exit 0 / 1"""
    import fcntl, json, os, pathlib, re, subprocess, sys, time
    import _scratch
    from _release_harness import BASE, ENV0, GOOD, MERGE, at, check, dirs, enqueues, fast, finish, lock_free, merges, plain_merges, scenario

    os.environ["RELEASE_SUITE_PAR"] = "1"          # nothing here is started ahead: several runs continue one folder
    HOOKS = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-holdhook-")); dirs.append(HOOKS)
    # a sleep that writes down whether the deploy lock was free while the release slept, and runs the scenario's RT_HOOK (n = the number of sleeps so far)
    (HOOKS / "sleep").write_text('#!/bin/sh\necho "$*" >> "$RT_DIR/sleep.log"\nmkdir -p "$RT_DIR/releases"\n'
                                 'if flock -n "$RT_DIR/releases/deploy.lock" true; then echo "free $*"; else echo "held $*"; fi >> "$RT_DIR/sleep.lock"\n'
                                 'n=$(wc -l < "$RT_DIR/sleep.log")\n[ -z "${RT_HOOK:-}" ] || eval "$RT_HOOK"\n')
    (HOOKS / "sleep").chmod(0o755)

    def folder(name):
        d = pathlib.Path(_scratch.mkdtemp(prefix=f"releasetest-{name}-")); (d / "releases").mkdir(); return {"dir": d}
    def cmd(*args, at_=None, **kw):
        """`release.sh hold <args>` in a folder (a new one, or `at_`: a run or folder before)"""
        return scenario("holdcmd", raw=["hold", *args], reuse=at_ or folder("holdcmd"), **kw)
    def holdfile(until, by="tester", why="moving the board"): return f"until={until}\nby={by}\nwhy={why}\n"
    def put(where, text, age=0):
        p = where["dir"] / "releases/hold"; p.write_text(text)
        if age: os.utime(p, (time.time() - age,) * 2)
        return p
    def stamp(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    def fields(p): return dict(l.split("=", 1) for l in p.read_text().splitlines())
    def hfile(s): return s["dir"] / "releases/hold"
    def left(s): return sorted(p.name for p in (s["dir"] / "releases").glob("hold*"))
    now = lambda: int(time.time())
    SET = ("--minutes", "30", "--by", "tester", "--why", "moving the board")

    # ---------------------------------------------------------------- the command
    s = cmd("--status")
    check("status with no hold: says so, exit 0, writes nothing", s["rc"] == 0 and s["out"] == "no hold on releases\n" and left(s) == [], (s["rc"], s["out"], left(s)))
    e = cmd("--end", at_=s)
    check("end with no hold: says so, exit 0", e["rc"] == 0 and e["out"] == "no hold on releases\n", (e["rc"], e["out"]))
    t0 = now(); s = cmd(*SET); t1 = now()
    f = fields(hfile(s)) if hfile(s).exists() else {}
    check("set: exit 0, says who, until when, the minutes left and why", s["rc"] == 0 and re.fullmatch(r"releases are held by tester until \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ \(30 min left\): moving the board\. "
          r"No release deploys until then; release\.sh hold --end lets them go on sooner\n", s["out"]), (s["rc"], s["out"]))
    check("set: the file holds the end (30 minutes on), the holder and the reason, and nothing else is left beside it",
          list(f) == ["until", "by", "why"] and t0 + 1800 - 2 <= int(f["until"]) <= t1 + 1800 + 2 and f["by"] == "tester" and f["why"] == "moving the board" and left(s) == ["hold"], (f, t0, t1, left(s)))
    check("set: the deploy lock is free afterwards", lock_free(s))
    st = cmd("--status", at_=s)
    check("status: the hold in one line", st["rc"] == 0 and st["out"] == f"releases are held by tester until {stamp(int(f['until']))} (30 min left): moving the board\n", st["out"])
    before = hfile(s).read_text()
    o = cmd("--minutes", "5", "--by", "someone else", "--why", "another thing", at_=s)
    check("another holder is refused while the hold stands: exit 1, names the holder, the file unchanged",
          o["rc"] == 1 and "not held: releases are already held by tester until" in o["out"] and "(release.sh hold --end ends it)" in o["out"] and hfile(s).read_text() == before and lock_free(o), (o["rc"], o["out"]))
    r = cmd("--minutes", "10", "--by", "tester", "--why", "the second restart", at_=s)
    f2 = fields(hfile(s))
    check("the same holder replaces its own hold: a new end and reason, said", r["rc"] == 0 and "(your earlier hold is replaced)" in r["out"] and f2["why"] == "the second restart" and now() + 590 <= int(f2["until"]) <= now() + 602, (r["out"], f2))
    e = cmd("--end", at_=s)
    check("end: says whose hold ended and removes it", e["rc"] == 0 and e["out"] == f"hold ended: it was held by tester until {stamp(int(f2['until']))}: the second restart\n" and left(s) == [], (e["out"], left(s)))
    check("...after which status says there is none", cmd("--status", at_=s)["out"] == "no hold on releases\n")
    w = folder("holdrefuse")
    for label, args in (("nothing", ()), ("no --why", ("--minutes", "5", "--by", "a")), ("no --by", ("--minutes", "5", "--why", "w")), ("no --minutes", ("--by", "a", "--why", "w")),
                        ("0 minutes", ("--minutes", "0", "--by", "a", "--why", "w")), ("121 minutes", ("--minutes", "121", "--by", "a", "--why", "w")), ("1000 minutes", ("--minutes", "1000", "--by", "a", "--why", "w")),
                        ("a leading zero", ("--minutes", "05", "--by", "a", "--why", "w")), ("half a minute", ("--minutes", "5.5", "--by", "a", "--why", "w")), ("negative minutes", ("--minutes", "-1", "--by", "a", "--why", "w")),
                        ("words for minutes", ("--minutes", "ten", "--by", "a", "--why", "w")), ("a blank --by", ("--minutes", "5", "--by", "   ", "--why", "w")), ("an empty --why", ("--minutes", "5", "--by", "a", "--why", "")),
                        ("a --by of 81 characters", ("--minutes", "5", "--by", "b" * 81, "--why", "w")), ("a --why of 201 characters", ("--minutes", "5", "--by", "a", "--why", "w" * 201)),
                        ("a second line in --why", ("--minutes", "5", "--by", "a", "--why", "w\nuntil=9999999999")), ("a tab in --by", ("--minutes", "5", "--by", "a\tb", "--why", "w")),
                        ("an option with no value", ("--minutes",)), ("an unknown option", ("--forever", "1")), ("--status with more", ("--status", "x")), ("--end with more", ("--end", "now"))):
        x = cmd(*args, at_=w)
        check(f"refused, exit 2, nothing written: {label}", x["rc"] == 2 and ("usage: release.sh hold" in x["out"] or "release.sh hold: " in x["out"]) and left(x) == [], (x["rc"], x["out"], left(x)))
    x = cmd("--minutes", "120", "--by", "b" * 80, "--why", "w" * 200)
    check("the longest hold, holder and reason are taken", x["rc"] == 0 and fields(hfile(x))["by"] == "b" * 80 and len(fields(hfile(x))["why"]) == 200 and "(120 min left)" in x["out"], (x["rc"], x["out"]))
    x = cmd("--minutes", "1", "--by", "a", "--why", "w")
    check("one minute is taken", x["rc"] == 0 and "(1 min left)" in x["out"], x["out"])

    # a hold past its end
    w = folder("holdold"); ended = now() - 60; put(w, holdfile(ended))
    x = cmd("--status", at_=w)
    check("status after the end: no hold, and whose ended when", x["rc"] == 0 and x["out"] == f"no hold on releases: the one by tester ended at {stamp(ended)} (moving the board)\n" and left(x) == ["hold"], x["out"])
    x = cmd("--minutes", "5", "--by", "someone else", "--why", "w", at_=w)
    check("an ended hold does not stand in another holder's way", x["rc"] == 0 and "replaced" not in x["out"] and fields(hfile(x))["by"] == "someone else", (x["rc"], x["out"]))
    put(w, holdfile(ended)); x = cmd("--end", at_=w)
    check("end after the end: says so and removes the file", x["rc"] == 0 and x["out"] == f"no hold on releases: the one by tester had ended at {stamp(ended)}; its file is removed\n" and left(x) == [], x["out"])
    # a file that does not read as a hold holds, for 120 minutes from its last change
    for label, text in (("junk", "junk\n"), ("empty", ""), ("no reason", f"until={now() + 600}\nby=tester\n"), ("no holder", f"until={now() + 600}\nwhy=w\n"), ("an end that is no number", "until=soon\nby=tester\nwhy=w\n")):
        w = folder("holdjunk"); put(w, text)
        x = cmd("--status", at_=w)
        check(f"a file that does not read as a hold ({label}) holds, and says so", x["rc"] == 0 and x["out"].startswith("releases are held by unknown until ") and "(120 min left)" in x["out"] and "does not read as a hold" in x["out"], x["out"])
    x = cmd(*SET, at_=w)
    check("...nobody takes it over", x["rc"] == 1 and "held by unknown" in x["out"], (x["rc"], x["out"]))
    x = cmd("--end", at_=w)
    check("...and --end removes it", x["rc"] == 0 and x["out"].startswith("hold ended: it was held by unknown") and left(x) == [], (x["out"], left(x)))
    put(w, "junk\n", age=3 * 3600); x = cmd("--status", at_=w)
    check("such a file left from 3 hours ago holds no longer", x["out"].startswith("no hold on releases: the one by unknown ended at "), x["out"])
    w = folder("holdfar"); put(w, holdfile(now() + 10 * 86400))
    x = cmd("--status", at_=w)
    check("an end days off counts as 120 minutes at most", "(120 min left)" in x["out"], x["out"])
    put(w, holdfile(now() + 10 * 86400), age=3 * 3600); x = cmd("--status", at_=w)
    check("...counted from the file's last change, so an old file with such an end holds no longer", x["out"].startswith("no hold on releases: the one by tester ended at "), x["out"])
    w = folder("holddir"); (w["dir"] / "releases/hold").mkdir()
    x = cmd("--end", at_=w)
    check("a hold that cannot be removed is not reported as ended: exit 1, says until when it stands", x["rc"] == 1 and "the hold could not be ended" in x["out"] and "it stands until " in x["out"] and "hold ended" not in x["out"], (x["rc"], x["out"]))
    x = cmd("--status", at_=w)
    check("...and a folder at that path holds like any file that does not read, said", x["rc"] == 0 and x["out"].startswith("releases are held by unknown until ") and "does not read as a hold" in x["out"], (x["rc"], x["out"]))
    x = cmd(*SET, at_=w)
    check("...and cannot be taken over", x["rc"] == 1 and "held by unknown" in x["out"] and (w["dir"] / "releases/hold").is_dir() and not list((w["dir"] / "releases/hold").iterdir()), (x["rc"], x["out"]))
    w = folder("holdclosed"); put(w, holdfile(now() + 600)).chmod(0)
    if os.geteuid() != 0:
        x = cmd("--status", at_=w)
        check("a hold file nobody may read holds, said", x["rc"] == 0 and x["out"].startswith("releases are held by unknown until "), (x["rc"], x["out"]))

    # the deploy under way is waited for
    x = cmd(*SET, hold=True, extra={"DEPLOY_LOCK_WAIT": "1"})
    check("a deploy that holds the lock past the wait: not held, exit 1, nothing written", x["rc"] == 1 and "a deploy is under way: waiting for it, up to 1 s" in x["out"] and "not held: another deploy held the lock" in x["out"] and left(x) == [], (x["rc"], x["out"], left(x)))
    b = cmd("--status"); d = b["dir"]
    env = {**ENV0, "PATH": f"{d}/bin:" + os.environ.get("PATH", ""), "RT_DIR": str(d), "XDG_CONFIG_HOME": str(d / "xdg")}
    lk = open(d / "releases/deploy.lock", "a"); fcntl.flock(lk, fcntl.LOCK_EX)
    out = d / "hold.out"; p = None
    try:
        with open(out, "w") as o: p = subprocess.Popen(["bash", str(d / "box/release.sh"), "hold", *SET], env=env, stdout=o, stderr=o)
        end = time.time() + 60
        while time.time() < end and "a deploy is under way" not in out.read_text() and p.poll() is None: time.sleep(0.05)
        time.sleep(0.5)
        check("while a deploy is under way the command waits and holds nothing yet", p.poll() is None and "a deploy is under way" in out.read_text() and not (d / "releases/hold").exists(), (p.poll(), out.read_text()))
        fcntl.flock(lk, fcntl.LOCK_UN)
        rc = p.wait(60)
        check("...and takes the hold once the deploy is over", rc == 0 and (d / "releases/hold").exists() and "releases are held by tester" in out.read_text(), (rc, out.read_text()))
    finally:
        lk.close()
        if p is not None and p.poll() is None: p.kill(); p.wait(20)

    # ---------------------------------------------------------------- a release under a hold
    def held_release(name, hook="", files=None, extra=None, **kw):
        w = folder(name)
        kw.setdefault("merge", "ok")
        s = fast(name, reuse=w, hook=hook, files=files or {}, extra={"PATH": f"{HOOKS}:{w['dir']}/bin:" + os.environ.get("PATH", ""), **(extra or {})}, **kw)
        s["slept"] = (w["dir"] / "sleep.lock").read_text().splitlines() if (w["dir"] / "sleep.lock").exists() else []
        return s
    def waits(s): return [m for m in s["msgs"] if "waits before its deploy" in m]
    def tens(s): return [x for x in s["sleeps"] if x == "10"]

    s = held_release("hold-none")
    check("no hold: the release deploys with no word of one", s["rc"] == 0 and s["deploys"] == [MERGE] and not tens(s) and not any(w in s["log"] + s["msg"] for w in ("releases are held", "hold on releases", "release.sh hold", "Waiting before the deploy")), (s["rc"], s["sleeps"], s["log"]))
    t0 = now(); s = held_release("hold-wait", files={"releases/hold": holdfile(t0 + 300, why="after the FAILED run, done: step 2")})
    check("a held release deploys once the hold has ended, and exits 0", s["rc"] == 0 and s["deploys"] == [MERGE], (s["rc"], s["deploys"], s["log"][-900:]))
    check("...it waited the hold's five minutes, a look every 10 s", 27 <= len(tens(s)) <= 31, len(tens(s)))
    check("...the deploy lock was free at every one of those waits", s["slept"] and all(l == "free 10" for l in s["slept"] if l.endswith(" 10")), s["slept"][:5])
    check("...the log says it at the start, then that it waits, then that the hold ended, and only then takes the lock and deploys",
          at(s["log"], "note: releases are held by tester until", "releases are held by tester until", "Waiting before the deploy; release.sh hold --end lets it go on", "the hold on releases by tester ended at", "going on", "deploy lock taken")
          and s["log"].count("deploy lock taken") == 2 and s["log"].count("Waiting before the deploy") == 1, s["log"])
    check("...one message says that it waits, who holds and why", len(waits(s)) == 1 and "[release] PR #23 waits before its deploy: releases are held by tester until" in waits(s)[0] and "release.sh hold --end lets it go on" in waits(s)[0], s["msgs"])
    check("...the PR was merged before the wait", s["msgs"] and s["msgs"][0] == waits(s)[0] and (plain_merges(s) or enqueues(s)), (s["msgs"], merges(s)))
    check("...the report of the deploy follows, and the ended hold's file is gone", any("merged and deployed" in m for m in s["msgs"]) and not hfile(s).exists() and lock_free(s), (s["msgs"], left(s)))
    held_lines = [l for l in s["log"].splitlines() if "held by tester" in l or "on releases by tester" in l] + waits(s)
    check("...the holder's words never read as a release's result in the log or the message", held_lines and not any(" FAILED" in l or " done:" in l for l in held_lines) and any("failed run, done step 2" in l for l in held_lines), held_lines)

    END_AT_3 = '[ "$n" != 3 ] || bash "$RT_DIR/box/release.sh" hold --end >> "$RT_DIR/hold_end.out" 2>&1'
    s = held_release("hold-ended", hook=END_AT_3, files={"releases/hold": holdfile(now() + 3600)})
    check("hold --end lets a waiting release go on at its next look", s["rc"] == 0 and s["deploys"] == [MERGE] and s["sleeps"] == ["10"] * 3 and "hold ended: it was held by tester" in (s["dir"] / "hold_end.out").read_text()
          and "going on" not in s["log"] and len(waits(s)) == 1 and not hfile(s).exists(), (s["rc"], s["sleeps"], s["log"][-900:]))
    s = held_release("hold-every", hook=END_AT_3, files={"releases/hold": holdfile(now() + 3600)}, extra={"RELEASE_POLL_HOLD": "30"})
    check("the time between two looks is RELEASE_POLL_HOLD", s["rc"] == 0 and s["sleeps"] == ["30"] * 3, s["sleeps"])
    s = held_release("hold-replaced", hook='[ "$n" != 2 ] || bash "$RT_DIR/box/release.sh" hold --minutes 2 --by tester --why "the second restart" >> "$RT_DIR/hold_again.out" 2>&1',
                     files={"releases/hold": holdfile(now() + 3600)})
    check("a hold replaced while a release waits: it waits for the new end, and says the new one in a second message",
          s["rc"] == 0 and s["deploys"] == [MERGE] and 12 <= len(tens(s)) <= 16 and len(waits(s)) == 2 and "the second restart" in waits(s)[1] and "moving the board" in waits(s)[0]
          and "the hold on releases by tester ended at" in s["log"], (s["rc"], len(tens(s)), s["msgs"], s["log"][-900:]))
    s = held_release("hold-past", files={"releases/hold": holdfile(now() - 5)})
    check("a hold that has ended does not stop a release: said, its file removed", s["rc"] == 0 and s["deploys"] == [MERGE] and not tens(s) and not waits(s) and "the hold on releases by tester ended at" in s["log"] and not hfile(s).exists(), (s["rc"], s["sleeps"], s["log"][-600:]))
    s = held_release("hold-junk", hook=END_AT_3, files={"releases/hold": "junk\n"})
    check("a file that does not read as a hold stops a release too, until --end", s["rc"] == 0 and s["sleeps"] == ["10"] * 3 and len(waits(s)) == 1 and "held by unknown" in waits(s)[0] and "does not read as a hold" in waits(s)[0], (s["sleeps"], s["msgs"]))

    # a group release waits
    M1 = "a1a1a1a" + "0" * 33; M2 = "b2b2b2b" + "0" * 33
    ON = 'mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n'
    s = held_release("hold-group", raw=["--run-group", "23", "25"], mqhost=ON, mq="off", units="", history=",".join([GOOD, BASE, M1, M2]), live=BASE, live_after=M2, tip=M2, fullshas=f"{M1},{M2}",
                     runs=json.dumps([{"databaseId": 7, "headSha": M2}]), mq_prs=f"23=merged@{M1[:7]},25=merged@{M2[:7]}",
                     files={"releases/queue": "23\n25\n", "releases/queue.started": "23\n", "releases/hold": holdfile(now() + 120)})
    glog = (s["dir"] / "releases/group-23.log").read_text() if (s["dir"] / "releases/group-23.log").exists() else ""
    check("a group release waits for the hold before its one deploy", s["rc"] == 0 and s["deploys"] == [M2] and 9 <= len(tens(s)) <= 13 and at(glog, "note: releases are held by tester", "Waiting before the deploy", "going on", "deploy lock taken"),
          (s["rc"], s["deploys"], len(tens(s)), glog[-900:], s["out"][-600:]))
    check("...and its one message names the group", len(waits(s)) == 1 and "[release] the group release of PRs #23" in waits(s)[0] and "#25" in waits(s)[0], s["msgs"])

    # ---------------------------------------------------------------- where a hold is seen
    def raw(name, args, text=None, **kw):
        w = folder(name)
        if text is not None: put(w, text)
        return scenario(name, raw=args, reuse=w, units="", **kw)
    until = now() + 1800
    s = raw("list-held", ["queue", "--list"], holdfile(until))
    check("queue --list shows the hold and how to end it", s["rc"] == 0 and f"on hold: releases are held by tester until {stamp(until)} (30 min left): moving the board (release.sh hold --end)" in s["out"], s["out"])
    s = raw("list-past", ["queue", "--list"], holdfile(now() - 60))
    check("queue --list: an ended hold is said to be no hold now", "no hold now: the one by tester ended at " in s["out"] and "on hold" not in s["out"], s["out"])
    s = raw("list-none", ["queue", "--list"])
    check("queue --list with no hold says nothing of one", s["rc"] == 0 and "hold" not in s["out"], s["out"])
    NOTE = "note: releases are held by tester until "
    for label, args in (("release.sh <pr>", ["23"]), ("release.sh queue <pr>", ["queue", "23"]), ("release.sh --group", ["--group", "23", "25"])):
        kw = {"mqhost": ON} if "--group" in args else {}
        s = raw("start-held", args, holdfile(now() + 1800), **kw)
        check(f"{label} under a hold starts the release and says it will wait", s["rc"] == 0 and s["started"] == ["23"] and NOTE in s["out"] and "A release merges its PR and then waits before its deploy" in s["out"] and hfile(s).exists(), (s["rc"], s["started"], s["out"]))
        s = raw("start-free", args, **kw)
        check(f"{label} with no hold: no note", s["rc"] == 0 and s["started"] == ["23"] and "note:" not in s["out"], (s["rc"], s["out"]))
        s = raw("start-past", args, holdfile(now() - 60), **kw)
        check(f"{label} after a hold's end: no note", s["rc"] == 0 and "note:" not in s["out"], (s["rc"], s["out"]))
    s = raw("usage", ["nonsense"])
    check("a wrong call's usage names the hold commands", s["rc"] == 2 and "hold --minutes N --by NAME --why TEXT | hold --status | hold --end" in s["out"], s["out"][:900])
    s = raw("help", ["--help"])
    check("--help explains the hold", "./release.sh hold --minutes N --by NAME --why TEXT" in s["out"] and "./release.sh hold --end" in s["out"], s["out"][:600])

    finish()


def part_release_repo():
    """Scenario test for release.sh --repo: releasing another repository by that repository's own release.toml.
No network, no real gh, git, systemd or deploy: release.sh is copied into a temp dir beside stubs (tests/_release_harness.py), and the other repository is a throwaway folder beside it with its own
release.toml and deploy.sh.

A release of that folder merges, runs its deploy check and its deploy there, and records the last good commit in its state folder; the unit is named by its unit_prefix and runs a copy of the engine.
A release.toml that cannot be read, or asks for what the engine does only for its own repository, stops everything and says so in the PR's release log.

    tests/run-suite release_modes        → exit 0 / 1"""
    import os, pathlib, re, shlex, subprocess, sys, time
    import _scratch
    from _release_harness import BASE, ENV0, GOOD, HEADSHA, LATER, MERGE, NEWER, STACK, check, check_run, dirs, enqueues, fast, finish, matrix_rollup, scenario

    os.environ["RELEASE_SUITE_PAR"] = "1"          # nothing here is started ahead: some runs continue one folder

    TOML = """[repo]
name = "salamander"
unit_prefix = "salamander-release-"
state_dir = "@DIR@/releases"
tests_check = ["suites", "lint"]

[report]
to = "projects/demo-other"

[wait]
checks_s = 2700
poll_s = 60
queue_s = 7200
orphan_queued_s = 1800
lock_s = 900

[merge]
mode = "auto"
start_max = 4
host_mq = false

[review]
codex = false

[deploy]
cmd = "./deploy.sh"
check_cmd = "./deploy.sh --check"
per_batch = true
ssh = ""
last_good_copy = false
running_notice = false

[session]
enabled = false

[snapshot_mend]
enabled = false

[warm]
cmd = ""
"""
    def read(s, rel): return (s["dir"] / rel).read_text() if (s["dir"] / rel).exists() else ""
    def exists(s, rel): return (s["dir"] / rel).exists()
    def nothing(s): return not enqueues(s) and not exists(s, "deployed") and not exists(s, "started")
    def green(m): return "| --release | green |" in m

    # ---------------------------------------------------------------- one release, end to end
    s = fast("repo-run", other=TOML)
    other = str(s["dir"] / "other")
    check("repo: the release ends well", s["rc"] == 0, (s["rc"], s["out"], s["log"]))
    check("repo: it releases the folder's repository", f"release of PR #23 starts in {other} (example-owner/salamander)" in s["log"], s["log"])
    check("repo: the PR is enqueued", bool(enqueues(s)), s["gh"])
    check("repo: the folder's deploy check ran there", read(s, "checks").split() == [other], (read(s, "checks"), s["log"]))
    check("repo: the folder's deploy ran, not the engine's", exists(s, "deployed") and not exists(s, "engine-deployed"), s["log"])
    check("repo: the deploy lock was held", read(s, "lock_during").strip() == "held", s["log"])
    check("repo: the last good commit is recorded in its state folder", read(s, "releases/last-good").strip() == MERGE, (read(s, "releases/last-good"), s["log"]))
    check("repo: no server box is touched", not exists(s, "ssh.log"), read(s, "ssh.log"))
    check("repo: the report goes to its own page", s["msgs"] and all("projects/demo-other" in m for m in s["msgs"]), s["msgs"])
    check("repo: the report is green and claims no health check (the check_cmd here runs before the merge)", len(s["msgs"]) == 1 and green(s["msgs"][0]) and "healthz" not in s["msg"], s["msgs"])
    check("repo: no stackshot-only step ran", not exists(s, "sala.log") and "suitemap warm: started" not in s["log"], (read(s, "sala.log"), s["log"]))

    s = fast("repo-check-fails", other=TOML, check_rc="1")
    check("repo: a failing deploy check stops before the merge", s["rc"] != 0 and not enqueues(s) and not exists(s, "deployed") and "FAILED at deploy check" in s["log"], (s["rc"], s["log"]))

    s = fast("repo-check-missing", other=TOML.replace('["suites", "lint"]', '["suites", "web"]').replace("checks_s = 2700", "checks_s = 120"))
    check("repo: every check of tests_check must be reported", s["rc"] != 0 and not enqueues(s), (s["rc"], s["log"]))

    # ---------------------------------------------------------------- [release] review_verdicts of the releasing box, read by the engine's package (the released folder has none)
    s = fast("repo-verdicts-off", other=TOML, gate_refuse="23")
    check("repo: review_verdicts off asks the server nothing", s["rc"] == 0 and bool(enqueues(s)) and not exists(s, "gate.log"), (s["rc"], read(s, "gate.log"), s["log"]))
    for name, value in (("on", "on"), ("unreadable", "crash")):
        s = fast(f"repo-verdicts-{name}", other=TOML, gate_refuse="23", verdicts=value)
        check(f"repo: review_verdicts {name} asks the server, and no PASS refuses", s["rc"] != 0 and nothing(s) and "--other --server" in read(s, "gate.log"), (s["rc"], read(s, "gate.log"), s["log"]))

    # ---------------------------------------------------------------- the queue, the unit and its copy of the engine
    q = scenario("repo-queue", raw=["queue", "23"], units="", other=TOML)
    args = read(q, "started-args")
    copy = q["dir"] / "releases/engine/salamander-release-23"
    check("queue: the unit has the repository's name", "--unit salamander-release-23 " in args, (q["out"], args))
    check("queue: the unit works in the repository", f"WorkingDirectory={q['dir'] / 'other'} " in args, args)
    check("queue: the unit runs a copy of the engine, told the repository", f"{copy}/release.sh --repo {q['dir'] / 'other'} --run 23" in args, args)
    check("queue: the copy knows which checkout it came from", (copy / ".engine-of").is_file() and (copy / ".engine-of").read_text() == f"{q['dir'] / 'box'}\n", list(copy.glob(".*")))
    check("queue: the copy is the engine as it was", (copy / "release.sh").exists() and (copy / "release.sh").read_text() == (q["dir"] / "box/release.sh").read_text() and (copy / "tools/release_config.py").exists(), list(copy.glob("*")))
    if (copy / "release.sh").exists():
        s = fast("repo-queue", other=TOML, reuse=q, frozen="releases/engine/salamander-release-23")
        check("queue: the copy releases the PR: deploy and last good commit", s["rc"] == 0 and exists(s, "deployed") and read(s, "releases/last-good").strip() == MERGE, (s["rc"], s["out"], s["log"]))

    # ---------------------------------------------------------------- the engine's own unit: its deploy rewrites the checkout's release code while it runs
    REWRITE = """cd "$RT_DIR/box" || exit 1
for f in release.sh release.toml $(find tools stackshot -name '*.py'); do
  case $f in
    *.py) printf 'import os\\nopen(os.environ["RT_DIR"] + "/new-code-ran", "a").write(__file__ + "\\\\n")\\nraise SystemExit(97)\\n' > "$f" ;;
    *) printf 'echo %s >> "$RT_DIR/new-code-ran"\\nexit 97\\n' "$f" > "$f" ;;
  esac
done"""
    BOARD = 'print("ok stackshot-board-demo.service")\n'
    runs = {}
    for name, rewrite in (("own-kept", ""), ("own-rewritten", REWRITE)):
        files = {"box/tools/board_health.py": BOARD}
        q = scenario(name, raw=["23"], units="", files=files)
        unit_args = read(q, "started-args").split()
        script = next((pathlib.Path(a) for a in unit_args if a.endswith("/release.sh")), q["dir"] / "none")
        check(f"{name}: the unit runs a copy of the engine, not the checkout", script.parent == q["dir"] / "releases/engine/stackshot-release-23", unit_args)
        runs[name] = fast(name, reuse=q, frozen=str(script.parent.relative_to(q["dir"])), files=files, merge="ok", warm="warmcmd", rewrite=rewrite)
    kept, new_code = runs["own-kept"], runs["own-rewritten"]
    def plain(s, key): return [l.replace(str(s["dir"]), "D") for l in s[key]]
    check("rewritten: no file of the new tree was run by the release", not read(new_code, "new-code-ran"), read(new_code, "new-code-ran"))
    check("rewritten: the release ends as it does with the checkout left alone", (new_code["rc"], new_code["msg"].split(" · ")[0]) == (kept["rc"], kept["msg"].split(" · ")[0]) and kept["rc"] == 0, (kept["rc"], new_code["rc"], new_code["out"], new_code["log"]))
    for key in ("trace", "trace_warm"):
        check(f"rewritten: the {key} is unchanged", plain(new_code, key) == plain(kept, key) and plain(kept, key), (plain(kept, key), plain(new_code, key)))
    # the index build runs beside the release: a line of it in the release's trace would land at a place of its own on every run
    s = scenario("own-warm-unit", raw=["--warm", MERGE], units="", warm="warmcmd")
    check("warm unit: every line it traces is in its own file, none in the release's", s["rc"] == 0 and not s["trace"] and "call warm" in s["trace_warm"], (s["rc"], s["trace"], s["trace_warm"], s["out"]))

    # ---------------------------------------------------------------- what stops it
    for name, toml in (("no file", ""), ("not TOML", "[deploy\n"), ("an unknown key", TOML + "\nnope = 1\n")):
        s = scenario("repo-unreadable", raw=["23"], units="", other=toml)
        log = read(s, "home/.local/state/other/releases/pr-23.log")
        check(f"unreadable ({name}): nothing starts", s["rc"] != 0 and nothing(s), (s["rc"], s["out"]))
        check(f"unreadable ({name}): the PR's release log says why", "release.toml could not be read" in log, (log, s["out"]))
    s = scenario("repo-unreadable-run", other="")
    check("unreadable: a unit's own run stops too", s["rc"] != 0 and nothing(s) and "release.toml could not be read" in read(s, "home/.local/state/other/releases/pr-23.log"), (s["rc"], s["out"]))

    for name, toml, key in (("a server box", TOML.replace('ssh = ""', 'ssh = "host:somewhere"'), "deploy.ssh"),
                            ("no ssh key", TOML.replace('ssh = ""\n', ""), "deploy.ssh"),
                            ("the session steps", TOML.replace("[session]\nenabled = false", "[session]\nenabled = true"), "session.enabled"),
                            ("the engine's own mend", TOML.replace("[snapshot_mend]\nenabled = false", "[snapshot_mend]\nenabled = true"), "snapshot_mend.list")):
        s = scenario("repo-refused", raw=["23"], units="", other=toml)
        log = read(s, "releases/pr-23.log")
        check(f"refused ({name}): nothing starts and the log names the key", s["rc"] != 0 and nothing(s) and "STOPPED" in log and key in log, (s["rc"], s["out"], log))

    # ---------------------------------------------------------------- another repository never takes the engine's own state folder or unit names
    OWN = "home/.local/state/stackshot/releases"   # where the engine's own releases are with no host file
    def wrote_in(s, rel): return sorted(p.name for p in (s["dir"] / rel).rglob("*")) if (s["dir"] / rel).exists() else []
    bare = TOML.replace('unit_prefix = "salamander-release-"\n', "").replace('state_dir = "@DIR@/releases"\n', "")
    for name, toml, key, kw in (
            ("its unit prefix", TOML.replace('"salamander-release-"', '"stackshot-release-"'), "repo.unit_prefix", {}),
            ("its name alone", bare.replace('name = "salamander"', 'name = "stackshot"'), "repo.", {}),
            ("its name, a unit prefix of its own", TOML.replace('name = "salamander"', 'name = "stackshot"').replace('state_dir = "@DIR@/releases"\n', ""), "repo.state_dir", {}),
            ("its configured state folder, spelled another way", TOML.replace("@DIR@/releases", "@DIR@/x/../engine-state/"), "repo.state_dir", {}),
            ("a link to its state folder", TOML.replace("@DIR@/releases", "@DIR@/link"), "repo.state_dir", {"link": True})):
        d = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-own-")); dirs.append(d); (d / "engine-state").mkdir()
        if kw.get("link"): (d / "link").symlink_to(d / "engine-state")
        s = scenario("repo-own", raw=["23"], units="", other=toml, reuse={"dir": d})
        check(f"own ({name}): refused, naming the key, and nothing starts", s["rc"] != 0 and nothing(s) and "STOPPED" in s["out"] and key in s["out"], (s["rc"], s["out"]))
        check(f"own ({name}): nothing is written in the engine's state folders", not wrote_in(s, "engine-state") and not wrote_in(s, OWN), (wrote_in(s, "engine-state"), wrote_in(s, OWN)))
        check(f"own ({name}): the reason is still in a release log of the PR", any("STOPPED" in p.read_text() for p in d.rglob("pr-23.log")), s["out"])

    for name, folder, kw in (("a second clone named as the engine's", "stackshot", {}), ("the folder the engine's host file names", "other", {"engine_state": "@DIR@/home/.local/state/other/releases"})):
        s = scenario("repo-clone", raw=["23"], units="", other="[deploy\n", other_name=folder, **kw)
        mine = f"home/.local/state/{folder}/releases"
        check(f"unreadable in {name}: nothing is written in the engine's state folder", s["rc"] != 0 and nothing(s) and not wrote_in(s, mine) and not wrote_in(s, OWN), (s["out"], wrote_in(s, mine)))
        logs = [p for p in s["dir"].rglob("pr-23.log") if "release.toml could not be read" in p.read_text()]
        check(f"unreadable in {name}: the PR's release log is beside it, and the output names it", len(logs) == 1 and str(logs[0]) in s["out"], (logs, s["out"]))

    # ---------------------------------------------------------------- the real engine's copy runs: its client and config load from the copied files alone
    real = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-copy-")); dirs.append(real)
    fn = re.search(r"(?ms)^engine_for_unit\(\) \{.*?^\}\n", (pathlib.Path(STACK) / "release.sh").read_text())
    if fn:
        r = subprocess.run(["bash", "-c", fn[0] + 'ENGINE="$1"; LIVE_ENGINE="$1"; LOGDIR="$2"; engine_for_unit u', "_", STACK, str(real)], capture_output=True, text=True)
        c = real / "engine/u"
        env = {**ENV0, "HOME": str(real)}
        a = subprocess.run([sys.executable, str(c / "stackshot/fleet/client.py"), "--help"], cwd=str(real), env=env, capture_output=True, text=True)
        b = subprocess.run([sys.executable, str(c / "stackshot/core/config.py"), "state", "releases"], cwd=str(real), env=env, capture_output=True, text=True)
        check("copy: what tools/snapshot_regen.py and tools/release_config.py read at the engine's root is in the copy", (c / "release.toml").is_file() and (c / ".github/single-writer-files").is_file(), list(c.glob("*")))
        check("copy: the client and the config of the copied engine load", r.returncode == 0 and "puller.py" in a.stdout and "Traceback" not in a.stderr and b.returncode == 0, (r.stderr, a.stderr[-300:], b.stderr[-300:]))   # the client exits 1 after its help
    else:
        check("copy: release.sh has engine_for_unit", False)

    # ---------------------------------------------------------------- a rollback is reported only when the checkout moved there; [deploy] rollback_cmd
    def with_deploy(line): return TOML.replace('cmd = "./deploy.sh"\n', f'cmd = "./deploy.sh"\n{line}\n', 1)
    def with_repo(line): return TOML.replace('[repo]\n', f'[repo]\n{line}\n', 1)
    BROKE = dict(merge="ok", deploy_fail="1", move_on_fail="1", moved_head=MERGE)   # the deploy moves the checkout, then fails
    RB = with_deploy('rollback_cmd = "./deploy.sh --rollback"')
    s = fast("repo-rb-cmd", other=RB, **BROKE)
    check("rollback_cmd: a failed deploy is rolled back with it, told the target", s["rc"] == 1 and read(s, "deploy_args").splitlines() == ["", "--rollback"] and s["deploys"] == [MERGE, f"rollback {GOOD}"] and "rolled back to 600d000" in s["msg"], (read(s, "deploy_args"), s["deploys"], s["msg"]))
    s = fast("repo-rb-noop", other=TOML, rollback_noop="1", **BROKE)
    check("rollback after a failed deploy: a command that exits 0 and moves nothing is reported as failed", s["rc"] == 1 and "the rollback to 600d000 FAILED" in s["msg"] and "rolled back to" not in s["msg"] + s["log"], (s["msg"], s["log"][-600:]))
    s = fast("repo-rb-main-noop", other=RB, merge="ok", main="fail", heads=NEWER, rollback_noop="1")
    check("rollback after main's tests failed: the same, FAILED at rollback with the command to run by hand", s["rc"] == 1 and "FAILED at rollback" in s["msg"] and "rolled back to" not in s["msg"] + s["log"] and "./deploy.sh --rollback" in s["msg"], (s["msg"], s["log"][-600:]))
    s = fast("repo-rb-main-cmd", other=RB, merge="ok", main="fail", heads=NEWER)
    check("rollback after main's tests failed: rollback_cmd runs and the move is reported", s["rc"] == 1 and read(s, "deploy_args").splitlines() == ["--rollback"] and "FAILED at main's tests: rolled back to 600d000" in s["msg"], (read(s, "deploy_args"), s["msg"]))

    # ---------------------------------------------------------------- the queue file is not the `queue` folder another release script left
    s = scenario("repo-queue-olddir", raw=["queue", "23"], units="", other=TOML, files={"releases/queue/pr-9": ""})
    check("queue: with an old `queue` folder in the state folder, the PR is queued and its release starts", s["rc"] == 0 and "--run 23" in read(s, "started-args") and read(s, "releases/release-queue").split() == ["23"], (s["rc"], s["out"], read(s, "started-args")))
    check("queue: the old folder is left as it was", sorted(p.name for p in (s["dir"] / "releases/queue").iterdir()) == ["pr-9"], sorted(p.name for p in (s["dir"] / "releases/queue").iterdir()))

    # ---------------------------------------------------------------- [repo] main_step
    NOSTEP = with_repo('main_step = ""')
    s = fast("repo-nostep", other=NOSTEP, merge="ok", main="lateabsent")   # a green run of main with no step results
    check('main_step = "": a green run of main passes on its conclusion, with no wait for a step', s["rc"] == 0 and read(s, "releases/last-good").strip() == MERGE and "step results" not in s["log"], (s["rc"], s["log"][-600:]))
    s = fast("repo-nostep-red", other=NOSTEP, merge="ok", main="fail", heads=NEWER)
    check('main_step = "": a failed run of main still rolls back', s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], s["msg"])
    s = fast("repo-step-named", other=with_repo('main_step = "save the map"'), merge="ok", main="savefail", heads=NEWER)
    check("main_step: the named step decides", s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], s["msg"])

    # ---------------------------------------------------------------- [deploy] env
    s = fast("repo-env", other=with_deploy('env = ["SALA_DEPLOY_LOCK_WAIT=900", "SALA_RELEASE_RUN=1"]'), **BROKE)
    check("deploy env: the deploy and its rollback both see it", read(s, "deploy_env").splitlines() == ["900 1", "900 1"], read(s, "deploy_env"))

    # ---------------------------------------------------------------- a rollback to a short last-good, and the by-hand command
    s = fast("repo-rb-short", other=TOML, merge="ok", main="fail", heads=NEWER, lastgood=GOOD[:7], rolled_head=GOOD,
             history=",".join([GOOD[:7], GOOD, BASE, HEADSHA, MERGE, LATER, NEWER]))   # the stub's history is matched by name, so the short one is listed too
    check("rollback: a 7-character last-good that the checkout reaches counts as rolled back", s["rc"] == 1 and "FAILED at main's tests: rolled back to 600d000" in s["msg"], (s["msg"], s["log"][-600:]))
    QUOTED = "true 'two words'"
    s = fast("repo-rb-quote", other=with_deploy(f'rollback_cmd = "{QUOTED}"'), rollback_noop="1", **BROKE)
    by_hand = "bash -c '" + QUOTED.replace("'", "'\\''") + "'"
    check("rollback_cmd with a single quote: the by-hand command in the report pastes into a shell as written", shlex.split(by_hand) == ["bash", "-c", QUOTED] and by_hand in s["msg"], (by_hand, s["msg"]))

    # ---------------------------------------------------------------- the deploy pause: [deploy] hold_until_resume
    HOLD = with_deploy("hold_until_resume = true")
    s = fast("repo-refusal", other=HOLD, merge="ok", deploy_fail="1")
    check("hold: a deploy that never moved the checkout is reported, and deploys are not paused", s["rc"] == 1 and "FAILED at deploy" in s["msg"] and "healthz did not answer" in s["msg"] and "deploys are not paused" in s["msg"] and s["dpaused"] == "", (s["rc"], s["msg"], s["dpaused"]))
    DRIFT = "deploy refused: the production checkout /srv/x has drifted - not on main (detached HEAD at a91a8c0ff)"
    s = fast("repo-drift", other=HOLD, merge="ok", deploy_fail="1", deploy_fail_text=DRIFT)
    check("drift refusal: the message says the merge is NOT live and a session must put the checkout back on main", s["rc"] == 1 and "FAILED at deploy: " + DRIFT in s["msg"] and "The merge is NOT live." in s["msg"] and "./release.sh --merged <pr>" in s["msg"] and "This needs a session to act." in s["msg"], (s["rc"], s["msg"]))
    check("drift refusal: the note is in the message only, the log keeps the refusal as it was", "The merge is NOT live" not in s["log"], s["log"][-600:])
    check("other deploy failures carry no drift note", "NOT live" not in fast("repo-refusal2", other=HOLD, merge="ok", deploy_fail="1")["msg"])
    s = fast("repo-move-restore", other=HOLD, merge="ok", deploy_fail="1", move_restore="1")
    check("hold: a deploy that moved the checkout and put it back itself pauses deploys", s["rc"] == 1 and "failed at deploy" in s["dpaused"] and "half done" in s["msg"] and "deploys are not paused" not in s["msg"] + s["log"], (s["rc"], s["msg"], s["dpaused"]))
    s = fast("repo-no-reflog", other=HOLD, merge="ok", deploy_fail="1", no_reflog="1")
    check("hold: with no reflog to read, an unmoved HEAD proves nothing, so deploys pause", s["rc"] == 1 and "failed at deploy" in s["dpaused"], (s["rc"], s["msg"], s["dpaused"]))
    PAUSE = "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"
    s = fast("repo-paused", other=HOLD, merge="ok", files={"releases/deploy.paused": PAUSE})
    check("hold: a later release merges and does not deploy past the pause", s["rc"] == 1 and not s["deploys"] and bool(enqueues(s)) and "FAILED at deploy paused" in s["msg"] and "deploy --resume" in s["msg"] and s["dpaused"] == PAUSE, (s["rc"], s["deploys"], s["msg"], s["dpaused"]))
    r = scenario("repo-paused-resume", raw=["deploy", "--resume"], units="", other=HOLD, reuse=s)
    check("hold: deploy --resume lifts it", r["rc"] == 0 and r["dpaused"] == "" and "deploys resumed" in r["out"], (r["rc"], r["out"]))
    s = fast("repo-nohold-refusal", other=TOML, merge="ok", deploy_fail="1")
    check("no hold (the default): any failed deploy pauses, as before", s["rc"] == 1 and "failed at deploy" in s["dpaused"], (s["rc"], s["msg"], s["dpaused"]))
    s = fast("repo-nohold-paused", other=TOML, merge="ok", files={"releases/deploy.paused": PAUSE})
    check("no hold: a later release deploys past an older pause and clears it", s["rc"] == 0 and bool(s["deploys"]) and s["dpaused"] == "", (s["rc"], s["deploys"], s["msg"], s["dpaused"]))

    # ---------------------------------------------------------------- [merge] retry_failed_checks: one more try after the merge group failed its checks
    RETRY = TOML.replace("host_mq = false", "host_mq = false\nretry_failed_checks = true")
    DROP = dict(merge="ok", gq_reason="failed_checks")
    REMOVED = "queued,open,open,open,open,open"   # the reads wait_merged makes before it believes the PR left the queue
    THEN_MERGED = REMOVED + ",queued,merged"
    s = fast("repo-retry", other=RETRY, gq=THEN_MERGED, **DROP)
    check("retry: queued again on the same head, merged and deployed", s["rc"] == 0 and len(enqueues(s)) == 2 and enqueues(s)[0] == enqueues(s)[1] and exists(s, "deployed"), (s["rc"], enqueues(s), s["log"]))
    check("retry: the report says so and names the failed run", "queued twice: the first merge group failed its required checks (run 4242, failed jobs: suites)" in s["msg"], s["msg"])
    check("retry: the report is delivered, not green: a merge group failed", len(s["msgs"]) == 1 and not green(s["msg"]), s["msgs"])
    s = fast("repo-retry-matrix", other=RETRY, gq=THEN_MERGED, checks="pass,matrix", rollup=matrix_rollup(check_run("main shard 0")), **DROP)
    check("retry: a replaced unexpanded matrix row among the PR's checks does not make them red", s["rc"] == 0 and len(enqueues(s)) == 2 and exists(s, "deployed"), (s["rc"], enqueues(s), s["msg"]))
    s = fast("repo-retry-off", other=TOML, gq=THEN_MERGED, **DROP)
    check("retry: off by default", s["rc"] == 1 and len(enqueues(s)) == 1 and not exists(s, "deployed"), (s["rc"], enqueues(s), s["log"]))
    s = fast("repo-retry-twice", other=RETRY, gq=REMOVED + ",queued,open", **DROP)
    check("retry: never a second one", s["rc"] == 1 and len(enqueues(s)) == 2 and not exists(s, "deployed") and "twice, the second time after the one retry" in s["msg"], (s["rc"], enqueues(s), s["msg"]))
    for name, kw, said in (("no job of the group failed", dict(groupfail="none"), "no failed job on a merge group built from the queued head"),
                           ("the group is not of this head", dict(group_parent="f00d" * 10), "no failed job on a merge group built from the queued head"),
                           ("the PR is a draft", dict(draft="1"), "the PR is a draft")):
        s = fast("repo-retry-no", other=RETRY, gq=THEN_MERGED, **DROP, **kw)
        check(f"retry: none when {name}", s["rc"] == 1 and len(enqueues(s)) == 1 and "not queued again" in s["msg"] and said in s["msg"], (s["rc"], enqueues(s), s["msg"]))
    s = fast("repo-retry-conflict", other=RETRY, gq=THEN_MERGED, merge="ok", gq_reason="merge_conflict")
    check("retry: only for failed checks, never a conflict", s["rc"] == 1 and len(enqueues(s)) == 1, (s["rc"], enqueues(s), s["msg"]))

    # ---------------------------------------------------------------- [snapshot_mend] list: a conflict is mended by the repository's own list
    stub = pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-regen-")); dirs.append(stub)
    (stub / "snapshot_regen.py").write_text('import os, sys\nopen(os.environ["RT_DIR"] + "/regen.log", "a").write(" ".join(sys.argv[1:]) + "\\n")\nprint(os.environ["RT_REGEN"])\n')
    MEND = TOML.replace("[snapshot_mend]\nenabled = false", '[snapshot_mend]\nenabled = true\nlist = ".github/single-writer-files"').replace('["suites", "lint"]', '["suites"]')
    H1 = "d00d1000000000000000000000000000000000d1"
    s = fast("repo-mend", other=MEND, merge="ok", mergeable="CONFLICTING,UNKNOWN,MERGEABLE", prheads=f"{HEADSHA},{H1},{H1}", regen=f"pushed {H1}", checks="pass,pending,pass", extra={"RELEASE_SNAPSHOT_REGEN": str(stub / "snapshot_regen.py")})
    check("mend: the helper is given the repository's list, and the new head is merged", s["rc"] == 0 and read(s, "regen.log").splitlines() == [f"--repo {s['dir']}/other --branch=agent/topic --head {HEADSHA} --list=.github/single-writer-files"]
          and enqueues(s) == [f"id=PRNODE23 h={H1}"], (s["rc"], read(s, "regen.log"), enqueues(s), s["log"]))
    check("mend: the report says so", "a merge conflict in generated files was mended" in s["msg"], s["msg"])
    s = fast("repo-mend-off", other=TOML, merge="ok", mergeable="CONFLICTING", regen=f"pushed {H1}", extra={"RELEASE_SNAPSHOT_REGEN": str(stub / "snapshot_regen.py")})
    check("mend: off by default", s["rc"] == 1 and not enqueues(s) and not exists(s, "regen.log"), (s["rc"], read(s, "regen.log"), s["log"]))

    # ---------------------------------------------------------------- [deploy] after_cmd
    AFTER = with_deploy('after_cmd = "echo \\"$RELEASE_PR $RELEASE_COMMIT [$RELEASE_CHANGED]\\" >> \\"$RT_DIR/after.txt\\""')
    s = fast("repo-after", other=AFTER, merge="ok", changed="web, server")
    check("after_cmd: runs after the deploy, told the PR, the commit and what changed", s["rc"] == 0 and read(s, "after.txt") == f"23 {MERGE} [web, server]\n", (s["rc"], read(s, "after.txt"), s["log"], read(s, "releases/after-23.log")))
    check("after_cmd: one that ends well adds no message, and the report stays green", len(s["msgs"]) == 1 and green(s["msgs"][0]), s["msgs"])
    check("after_cmd: in a unit of its own", "--unit after-deploy-salamander-release-23-" in read(s, "sysrun-after.log") and read(s, "sysrun-after.log").rstrip().endswith("--after"), read(s, "sysrun-after.log"))
    s = fast("repo-after-nounit", other=AFTER, merge="ok", changed="nothing", after_sysrun="fail")
    for _ in range(200):
        if read(s, "after.txt").endswith("\n"): break
        time.sleep(0.05)
    check("after_cmd: with no user manager it is started detached, and runs when nothing changed too", s["rc"] == 0 and read(s, "after.txt") == f"23 {MERGE} [nothing]\n", (s["rc"], read(s, "after.txt"), s["log"]))
    s = fast("repo-after-failed", other=AFTER, merge="ok", deploy_fail="1")
    check("after_cmd: not run after a failed deploy", s["rc"] == 1 and not exists(s, "after.txt") and not exists(s, "sysrun-after.log"), (s["rc"], s["log"]))
    s = fast("repo-after-crash", other=with_deploy('after_cmd = "exit 7"'), merge="ok", changed="web")
    told = [m for m in s["msgs"] if "after_cmd" in m]
    check("after_cmd: one that fails is reported, in a message that is not green, with its exit status and its log", s["rc"] == 0 and len(told) == 1 and "PR #23" in told[0] and "FAILED (exit 7)" in told[0] and "releases/after-23.log" in told[0] and not green(told[0]), (s["rc"], s["msgs"], read(s, "releases/after-23.log")))
    # a file where the engine's copies go, so the copy for the after-deploy unit cannot be made. quiet_unchanged must not swallow it
    s = fast("repo-after-nostart", other=AFTER.replace('to = "projects/demo-other"', 'to = "projects/demo-other"\nquiet_unchanged = true'), merge="ok", changed="nothing", files={"releases/engine": "not a folder\n"})
    check("after_cmd: one that cannot be started is said in the report, which is then not green", s["rc"] == 0 and len(s["msgs"]) == 1 and "[deploy] after_cmd was NOT started" in s["msg"] and not green(s["msg"]), (s["rc"], s["msgs"], s["log"]))

    # ---------------------------------------------------------------- --merged
    s = fast("repo-merged-open", other=TOML, raw=["--run", "--merged", "23"], merge="ok")
    check("--merged: an open PR is never merged", s["rc"] == 1 and not enqueues(s) and not exists(s, "deployed") and "not merged (--merged" in s["log"], (s["rc"], enqueues(s), s["log"]))
    s = fast("repo-merged", other=TOML, raw=["--run", "--merged", "23"], viewstate="MERGED")
    check("--merged: a merged PR is deployed", s["rc"] == 0 and not enqueues(s) and exists(s, "deployed"), (s["rc"], s["log"]))
    s = scenario("repo-merged-start", raw=["--merged", "23"], units="", other=TOML)
    check("--merged: its unit is told", s["rc"] == 0 and "--run --merged 23" in read(s, "started-args") and "deploys PR #23, which must be merged already (--merged), picks" in s["out"] and "enqueues" not in s["out"], (s["rc"], s["out"], read(s, "started-args")))
    s = scenario("repo-start", raw=["23"], units="", other=TOML)
    check("start: the message of a plain release", s["rc"] == 0 and "enqueues PR #23 in the merge queue when its checks pass, deploys what GitHub merges, picks" in s["out"], (s["rc"], s["out"]))

    # ---------------------------------------------------------------- [wait] no_checks_grace_s
    GRACE = TOML.replace("lock_s = 900", "lock_s = 900\nno_checks_grace_s = 120")
    NORUN = dict(viewstate="MERGED", runs="[]", extra={"RELEASE_CAP_MAIN": "600"})
    s = fast("repo-grace", other=GRACE, headruns="0", **NORUN)
    check("grace: a merge commit with no workflow run is deployed after the grace", s["rc"] == 0 and exists(s, "deployed") and "no workflow run on 0106c0d after 2 min" in s["log"] and "no workflow ran on the merge commit" in s["msg"], (s["rc"], s["log"][-900:]))
    check("grace: the report is delivered, not green: nothing tested the commit", len(s["msgs"]) == 1 and not green(s["msg"]), s["msgs"])
    check("grace: the report does not say the deploy waited for main's tests", "waited for main's tests" not in s["msg"] and "no test of main was waited for" in s["msg"], s["msg"])
    check("grace: it is not recorded as the last good commit", read(s, "releases/last-good").strip() == GOOD, read(s, "releases/last-good"))
    for name, toml, runs in (("off by default", TOML, "0"), ("the commit has a workflow run", GRACE, "1"), ("the runs cannot be counted", GRACE, "fail")):
        s = fast("repo-grace-no", other=toml, headruns=runs, **NORUN)
        check(f"grace: nothing is deployed when {name}", s["rc"] == 1 and not exists(s, "deployed"), (s["rc"], s["log"][-900:]))

    # ---------------------------------------------------------------- [report] quiet_unchanged
    QUIET = TOML.replace('to = "projects/demo-other"', 'to = "projects/demo-other"\nquiet_unchanged = true')
    s = fast("repo-quiet", other=QUIET, merge="ok", changed="nothing")
    check("quiet: a deploy that changed nothing sends no message", s["rc"] == 0 and exists(s, "deployed") and not s["msgs"] and "no message: the deploy changed nothing" in s["log"], (s["rc"], s["msgs"], s["log"]))
    for name, toml, kw in (("something changed", QUIET, dict(changed="web")), ("the deploy does not say", QUIET, {}), ("off by default", TOML, dict(changed="nothing"))):
        s = fast("repo-quiet-no", other=toml, merge="ok", **kw)
        check(f"quiet: the report goes out when {name}", s["rc"] == 0 and len(s["msgs"]) == 1, (s["rc"], s["msgs"]))
    s = fast("repo-quiet-failed", other=QUIET, merge="ok", changed="nothing", deploy_fail="1")
    check("quiet: a failed deploy is reported whatever it said", s["rc"] == 1 and "FAILED at deploy" in s["msg"], (s["rc"], s["msg"]))
    HELD = QUIET.replace('cmd = "./deploy.sh"\n', 'cmd = "./deploy.sh"\nhold_until_resume = true\n', 1)
    s = fast("repo-quiet-held", other=HELD, merge="ok", changed="nothing", files={"releases/deploy.paused": "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"})
    check("quiet: a release held by a deploy pause is reported", s["rc"] == 1 and not s["deploys"] and "FAILED at deploy paused" in s["msg"], (s["rc"], s["msg"]))

    # ---------------------------------------------------------------- the merge-only mode, another repository
    SALA = HELD.replace('cmd = "./deploy.sh"\n', 'cmd = "./deploy.sh"\nafter_cmd = "touch after-ran"\n', 1)
    held = {"releases/deploy.paused": "PR #22 failed at deploy after its merge, 2026-11-02T00:00:00Z\n"}
    s = fast("repo-merge-only", other=SALA, merge="ok", merge_only="on", files=held)
    check("merge-only, salamander: ends at the merge: no deploy, no after_cmd, the deploy pause neither stops it nor is touched, no wait for main", s["rc"] == 0 and not s["deploys"] and not s["sysrun"] and "run list" not in s["gh"]
          and "done: merged, not deployed from here: this repository's merged, green main goes live by itself from the operations side" in s["log"] and "--merged" not in s["log"] + s["msg"] and exists(s, "releases/deploy.paused") and not exists(s, "releases/queue.paused") and "FAILED" not in s["log"], (s["rc"], s["out"], s["log"][-900:]))
    for name, kw in (("path", dict(pickfiles="lib/x.py,web/Migrations/001.py")), ("sql-file", dict(pickfiles="schema.sql")), ("schema-line", dict(extra={"RT_PRDIFF": "+CREATE TABLE IF NOT EXISTS t (k);"})), ("schema-line-after-escapes", dict(extra={"RT_PRDIFF": "+screen = '\x1b[2J'\n+\x1b[1m CREATE TABLE t (k);"}))):
        s = fast("repo-merge-only-db-" + name, other=SALA, merge="ok", merge_only="on", **kw)
        check(f"merge-only, salamander: a database change ({name}) is refused before the merge", s["rc"] != 0 and "FAILED at database" in s["log"] and "enqueued" not in s["log"] and "pr merge" not in s["gh"] and not s["deploys"], (s["rc"], s["log"][-900:]))
    s = fast("repo-merge-only-escapes", other=SALA, merge="ok", merge_only="on", files=held, extra={"RT_PRDIFF": "+screen = '\x1b[2J'"})
    check("merge-only, salamander: a diff that holds escape sequences is read and merged, and none of it reaches the log or the output", s["rc"] == 0 and "done: merged" in s["log"] and "\x1b[2J" not in s["log"] + s["out"] + s["msg"], (s["rc"], s["log"][-900:]))
    for name, extra in (("empty", {"RT_PRDIFF": ""}), ("cut-off", {"RT_PRDIFF_FAIL": "1"})):
        s = fast("repo-merge-only-unread-" + name, other=SALA, merge="ok", merge_only="on", extra=extra)
        check(f"merge-only, salamander: a diff that cannot be read ({name}) stops the release", s["rc"] != 0 and "the PR's diff cannot be read" in s["log"] and "pr merge" not in s["gh"] and "enqueue" not in s["gh"] and not s["deploys"], (s["rc"], s["log"][-900:]))
    for slug in ("example-owner/other", "someone-else/salamander"):
        s = fast("repo-merge-only-refused-" + slug.split("/")[0], other=SALA, merge="ok", merge_only="on", other_slug=slug)
        check(f"merge-only: --repo {slug} is refused and nothing is merged", s["rc"] != 0 and "merges salamander only" in s["out"] and "pr merge" not in s["gh"] and "enqueue" not in s["gh"] and not s["deploys"], (s["rc"], s["out"], s["gh"]))

    # ---------------------------------------------------------------- the engine's own repository
    own =pathlib.Path(_scratch.mkdtemp(prefix="releasetest-repo-self-")); dirs.append(own)
    s = fast("repo-self", raw=["--repo", str(own / "box"), "--run", "23"], reuse={"dir": own})
    check("self: --repo naming the engine's own folder releases as without it", s["rc"] == 0 and "(example-owner/stackshot)" in s["log"] and exists(s, "deployed"), (s["rc"], s["out"], s["log"]))
    check("self: the engine's own report still says healthz ok, which its deploy.sh waits for", "healthz ok" in s["msg"], s["msg"])
    finish()


def part_release_liveguard():
    """tools/live_guard.py: after a release of a fast-lane change, the live page is read for the changed copy or color, and a revert
pull request is opened when it does not show. Nothing here reaches a real site or GitHub: the live page is a local HTTP server,
GitHub is a bare repository plus a stand-in `gh`.

Covers: a change that shows opens nothing; a missing color and a missing text each open exactly one revert PR (its branch undoes the
merge, its body ends `Release: auto`, main is not moved); a color that is no color counts as missing; text a person wrote on the board
never opens one, and copy outside the page's keyed table is logged as not checked; a page without the theme proves nothing about a
color; the pages are read from the site root, also on the real app with a board name in board_url; a page with nothing to judge is
"could not check", never a pass; an unreachable page, a refused sign-in and a server that does not run the merge yet open nothing and say so;a second run opens
nothing new; the revert is built on main even when another fetch runs meanwhile; a revert that fails the check opens no revert of
itself; a change that is not fast-lane, docs only, or changed again since is left alone; a dry run writes nothing; the cookie is sent
and never printed; release.sh calls the guard after each live check and reports every result that needs a person.

    tests/run-suite release_modes        -> exit 0 / 1"""
    import html, http.server, json, os, pathlib, re, shutil, socket, subprocess, sys, threading

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR)
    import _scratch, _no_units

    _no_units.stub()      # the app it serves asks systemd which releases run
    GUARD = os.path.join(STACK, "tools", "live_guard.py")
    THEME = "stackshot/core/theme.css"
    CATALOG = "stackshot/web/i18n_catalog.json"
    SECRET = "stackshot_ui=not-a-real-value-0123"

    ran, fails = [], []


    def check(name, cond, got=""):
        ran.append(name)
        if not cond:
            fails.append(name)
            print(f"FAIL {name}: {str(got)[:1500]}")


    tmp = pathlib.Path(_scratch.mkdtemp(prefix="liveguard-"))
    HOME = tmp / "home"; HOME.mkdir()
    BIN = tmp / "bin"; BIN.mkdir()
    GH_STATE = tmp / "gh.json"

    (BIN / "gh").write_text('''#!/usr/bin/env python3
import json, os, sys
p = os.environ["FAKE_GH_STATE"]
s = json.load(open(p))
a = sys.argv[1:]
def opt(n): return a[a.index(n) + 1]
if s.get("down"):
    sys.exit("gh: cannot reach the host")
if a[:2] == ["pr", "list"]:
    print(json.dumps([{"number": x["number"], "url": x["url"]} for x in s["prs"] if x["head"] == opt("--head")]))
elif a[:2] == ["pr", "create"]:
    n = 100 + len(s["prs"])
    s["prs"].append({"number": n, "url": f"https://github.test/demo/app/pull/{n}", "head": opt("--head"), "base": opt("--base"),
                     "title": opt("--title"), "body": open(opt("--body-file")).read(), "repo": opt("--repo")})
    json.dump(s, open(p, "w"))
    print(f"https://github.test/demo/app/pull/{n}")
else:
    sys.exit("fake gh: unexpected call: " + " ".join(a))
''')
    (BIN / "gh").chmod(0o755)

    ENV = {k: v for k, v in os.environ.items() if not k.startswith(("COVERAGE_", "RELEASE_", "STACKSHOT_", "GIT_"))}
    ENV.update(HOME=str(HOME), PATH=f"{BIN}:{os.environ['PATH']}", FAKE_GH_STATE=str(GH_STATE), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")


    def git(repo, *args):
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV)
        if r.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {r.stderr}")
        return r.stdout.strip()


    BASE_THEME = "/* colors */\n:root{--bg:#fafaf8;--acc:#ad4608}\n:root[data-theme=dark]{--bg:#161617;--acc:#f0a06a}\n"
    BASE_COPY = {"home.title": "Everything waiting on you today", "home.empty": "Nothing is waiting here yet", "rare.note": "Shown only in a corner nobody opens",
                 "count.open": "There are {n} open things to look at", "js.saved": "Your change is saved on this board",
                 "js.left": "There are {n} open </things> to look at"}


    class World:
        """One release checkout, its bare "GitHub" remote, and what the fake gh holds."""
        n = 0

        def __init__(self, theme=None, copy=None):
            World.n += 1
            self.root = tmp / f"w{World.n}"; self.root.mkdir()
            self.bare = self.root / "remote.git"; self.repo = self.root / "checkout"
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.bare)], check=True, env=ENV)
            subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True, env=ENV)
            git(self.repo, "remote", "add", "origin", str(self.bare))
            self.write({THEME: theme or BASE_THEME, CATALOG: copy or json.dumps(BASE_COPY, indent=1) + "\n", "docs/a.md": "# a\n", "app.py": "x = 1\n"})
            git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", "base"); git(self.repo, "push", "-q", "origin", "main")
            GH_STATE.write_text(json.dumps({"prs": []}))

        def write(self, files):
            for path, text in files.items():
                f = self.repo / path; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text, encoding="utf-8")

        def merge(self, files, pr, branch=None, subject="feat: a small change"):
            """a pull request merged the way the merge queue does it: a merge commit on main"""
            branch = branch or f"feat/change-{pr}"
            git(self.repo, "checkout", "-q", "-b", branch)
            self.write(files)
            git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", subject)
            git(self.repo, "checkout", "-q", "main")
            git(self.repo, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{pr} from demo/{branch}", branch)
            git(self.repo, "push", "-q", "origin", "main")
            return git(self.repo, "rev-parse", "HEAD")

        def at(self, rev, path):
            return git(self.repo, "show", f"{rev}:{path}") + "\n"

        def prs(self):
            return json.loads(GH_STATE.read_text())["prs"]

        def branches(self):
            return sorted(git(self.bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split())


    class Site:
        """The live board: /healthz?format=json at the root, signed-in pages that inline the theme and show some of the copy."""

        def __init__(self):
            self.mode, self.theme, self.copy, self.running, self.cookies, self.paths = "ok", BASE_THEME, dict(BASE_COPY), "", [], []
            self.lang, self.items, self.bare, self.away = "en", [], set(), {}
            site = self

            class H(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a): pass

                def send(self, status, body, ctype="text/html; charset=utf-8", extra=()):
                    data = body.encode()
                    self.send_response(status); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data)))
                    for k, v in extra: self.send_header(k, v)
                    self.end_headers(); self.wfile.write(data)

                def do_GET(self):
                    site.paths.append(self.path)
                    if self.path.startswith("/healthz"):
                        return self.send(200, json.dumps({"ok": True, "running_commit": site.running[:7]}), "application/json")
                    site.cookies.append(self.headers.get("Cookie"))
                    if site.mode == "login":
                        return self.send(302, "", extra=[("Location", "/ui/login")])
                    if site.mode == "forbidden":
                        return self.send(403, "this render cookie has expired")
                    if site.mode == "broken":
                        return self.send(502, "bad gateway")
                    if self.path in site.away:
                        return self.send(site.away[self.path], "", extra=[("Location", "/")])
                    if self.path in site.bare:
                        return self.send(200, "<!doctype html><html><body>Back in a moment</body></html>")
                    # the keyed table the page scripts read (only the server writes it), text the server draws, and text people wrote
                    table = json.dumps({k: v for k, v in site.copy.items() if k.startswith("js.")}).replace("</", "<\\/")
                    drawn = "".join(f"<p>{html.escape(v.replace('{n}', '3'))}</p>" for k, v in site.copy.items() if not k.startswith(("rare.", "js.")))
                    items = "".join(f"<li title='{html.escape(t)}'>{html.escape(t)}</li>" for t in site.items)
                    self.send(200, f'<!doctype html><html lang="{site.lang}"><head><script>window.SSD={table};window.SSI=window.SSI||{{}};</script>'
                                   f"<style>\n{site.theme}\nbody{{margin:0}}</style></head><body>{drawn}<ul>{items}</ul></body></html>")

            self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

        def serves(self, world, rev, running=None):
            """the server restarted at `running` (default: rev) and shows rev's theme and copy"""
            self.mode, self.theme, self.copy, self.running = "ok", world.at(rev, THEME), json.loads(world.at(rev, CATALOG)), running or rev
            self.lang, self.items, self.bare, self.away = "en", [], set(), {}


    cookie_file = tmp / "render-cookie"; cookie_file.write_text(SECRET + "\n")


    def guard(world, merge, pr, url, *extra):
        r = subprocess.run([sys.executable, "-I", GUARD, "--pr", str(pr), "--merge", merge, "--repo-dir", str(world.repo), "--repo", "demo/app", "--url", url,
                            "--cookie", str(cookie_file), "--retry-seconds", "0", *extra], capture_output=True, text=True, env=ENV, timeout=120)
        return r.returncode, r.stdout + r.stderr


    def theme_with(old, new):
        return {THEME: BASE_THEME.replace(old, new)}


    def copy_with(**changes):
        return {CATALOG: json.dumps({**BASE_COPY, **{k.replace("_", ".", 1): v for k, v in changes.items()}}, indent=1) + "\n"}


    site = Site()
    try:
        # ---- a change that shows: no revert
        w = World()
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 7)
        site.serves(w, m); site.cookies.clear()
        rc, out = guard(w, m, 7, site.url)
        check("color on the page: exit 0, passed, no pull request, no new branch", rc == 0 and "passed" in out and w.prs() == [] and w.branches() == ["main"], (rc, out, w.prs(), w.branches()))
        check("the pages are read with the cookie from the file", SECRET in site.cookies, site.cookies)
        check("the cookie's value is never printed", "not-a-real-value" not in out, out)

        w = World()
        m = w.merge(copy_with(js_saved="Saved & kept </here>"), 8)
        site.serves(w, m)
        rc, out = guard(w, m, 8, site.url)
        check("text in the page's table: passed, no pull request", rc == 0 and "passed" in out and "js.saved" in out and w.prs() == [], (rc, out))

        w = World()
        m = w.merge(copy_with(js_left="You have {n} things still open"), 9)
        site.serves(w, m); site.items = [f"Please reword: {BASE_COPY['js.left']}"]; site.lang = "ko"
        rc, out = guard(w, m, 9, site.url)
        check("the table has the new text while an item quotes the old: passed, no pull request", rc == 0 and "passed" in out and w.prs() == [], (rc, out))

        # ---- a color that does not show: exactly one revert pull request
        w = World()
        base = git(w.repo, "rev-parse", "HEAD")
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 11)
        site.serves(w, base, running=m)          # the server restarted, and the page still has the old color
        rc, out = guard(w, m, 11, site.url)
        prs = w.prs()
        check("color missing: exit 10 and exactly one pull request", rc == 10 and len(prs) == 1, (rc, out, prs))
        if prs:
            p = prs[0]
            check("the pull request goes from fix/revert-pr-11 into main of this repository", (p["head"], p["base"], p["repo"]) == ("fix/revert-pr-11", "main", "demo/app"), p)
            check("its title names the pull request it undoes", p["title"] == "revert: PR #11 failed the live check", p["title"])
            check("its body ends with the line Release: auto, and has no other Release: line",
                  p["body"].rstrip().split("\n")[-1] == "Release: auto" and len(re.findall(r"(?m)^Release:", p["body"])) == 1, p["body"])
            check("its body names what did not show", "--acc" in p["body"], p["body"])
            check("the branch is on the remote and undoes the merge exactly",
                  "fix/revert-pr-11" in w.branches() and git(w.bare, "diff", base, "fix/revert-pr-11") == "", w.branches())
            check("main is not moved: nothing is merged", git(w.bare, "rev-parse", "main") == m, git(w.bare, "log", "--oneline", "main"))
            msg = git(w.bare, "log", "-1", "--format=%B", "fix/revert-pr-11")
            check("the revert commit's message does not repeat the old branch name or owner", msg.startswith("revert: PR #11 failed the live check") and "demo/" not in msg, msg)
            check("the temporary worktree is gone", len(git(w.repo, "worktree", "list").split("\n")) == 1, git(w.repo, "worktree", "list"))
        check("the failure is logged with what was missing", "FAILED" in out and "--acc" in out, out)

        # ---- a second run opens nothing new
        rc, out = guard(w, m, 11, site.url)
        check("repeat run: still one pull request, and it says so", rc == 0 and len(w.prs()) == 1 and "already" in out, (rc, out, w.prs()))

        # ---- the revert itself fails the check: no revert of the revert
        git(w.repo, "fetch", "-q", "origin")
        git(w.repo, "merge", "-q", "--no-ff", "-m", "Merge pull request #12 from demo/fix/revert-pr-11", "origin/fix/revert-pr-11")
        git(w.repo, "push", "-q", "origin", "main")
        rm = git(w.repo, "rev-parse", "HEAD")
        site.serves(w, m, running=rm)            # the revert is deployed, and the page still has the color it took back
        rc, out = guard(w, rm, 12, site.url)
        check("a revert that fails the check: exit 11, no second pull request", rc == 11 and len(w.prs()) == 1 and "no revert of a revert" in out, (rc, out, w.prs()))
        check("no revert-of-the-revert branch either", "fix/revert-pr-12" not in w.branches(), w.branches())

        # ---- a text that does not show
        w = World()
        base = git(w.repo, "rev-parse", "HEAD")
        m = w.merge(copy_with(js_saved="All caught up for now"), 13)
        site.serves(w, base, running=m)
        rc, out = guard(w, m, 13, site.url)
        check("text missing (the page's table still has the old one): exactly one pull request that names the key",
              rc == 10 and len(w.prs()) == 1 and "js.saved" in w.prs()[0]["body"], (rc, out, w.prs()))

        # ---- text a person wrote on the board never causes a revert
        def quoted(pr, change, key, lang="en", stale=False):
            w = World()
            base = git(w.repo, "rev-parse", "HEAD")
            m = w.merge(copy_with(**change), pr)
            site.serves(w, base if stale else m, running=m)
            old = BASE_COPY[key]
            site.lang, site.items = lang, [f"Reword this: {old}", old, f'<script>window.SSD={json.dumps({key: old})};</script>']
            rc, out = guard(w, m, pr, site.url)
            return rc, out, w.prs()

        rc, out, prs = quoted(31, {"rare_note": "Another text for that corner"}, "rare.note")
        check("the changed key is on no page and an item quotes its old words: not checked, no pull request",
              rc == 0 and prs == [] and "not checked" in out and "rare.note" in out, (rc, out, prs))
        rc, out, prs = quoted(32, {"home_empty": "All caught up for now"}, "home.empty", lang="ko")
        check("a page in another language and an item quoting the old English: not checked, no pull request",
              rc == 0 and prs == [] and "not checked" in out and "home.empty" in out, (rc, out, prs))
        rc, out, prs = quoted(33, {"js_saved": "All caught up for now"}, "js.saved")
        check("items quoting the old words, even as a copy table, do not outvote the page's own table", rc == 0 and prs == [] and "passed" in out, (rc, out, prs))
        rc, out, prs = quoted(34, {"home_empty": "All caught up for now"}, "home.empty", stale=True)
        check("text outside the table cannot be told from a person's: not checked even when the old words show",
              rc == 0 and prs == [] and "not checked" in out, (rc, out, prs))

        # ---- a page that does not carry the theme proves nothing about a color
        w = World()
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 35)
        site.serves(w, m); site.theme = ":root{--spinner:#000}"
        rc, out = guard(w, m, 35, site.url)
        check("a page with other custom properties and no theme: could not check, no pull request",
              rc == 12 and w.prs() == [] and "could not check" in out and "theme" in out, (rc, out, w.prs()))

        # ---- another fetch in the checkout while the revert is built
        w = World()
        base = git(w.repo, "rev-parse", "HEAD")
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 36)
        git(w.repo, "checkout", "-q", "-b", "other")
        w.write({"other.txt": "someone else's work\n"}); git(w.repo, "add", "-A"); git(w.repo, "commit", "-qm", "other")
        decoy = git(w.repo, "rev-parse", "HEAD"); git(w.repo, "checkout", "-q", "main")
        shim = w.root / "shim"; shim.mkdir()
        # after any fetch, FETCH_HEAD names another commit, as when a second fetch ran in between
        (shim / "git").write_text("#!/bin/sh\n"
                                  f'"{shutil.which("git")}" "$@"; rc=$?\n'
                                  f'case " $* " in *" fetch "*) echo {decoy} > "{w.repo}/.git/FETCH_HEAD" ;; esac\n'
                                  "exit $rc\n")
        (shim / "git").chmod(0o755)
        site.serves(w, base, running=m)
        plain = ENV["PATH"]; ENV["PATH"] = f"{shim}:{plain}"
        try:
            rc, out = guard(w, m, 36, site.url)
        finally:
            ENV["PATH"] = plain
        parent = git(w.bare, "rev-parse", "fix/revert-pr-36^") if "fix/revert-pr-36" in w.branches() else ""
        check("the revert is built on main, whatever another fetch left in FETCH_HEAD", rc == 10 and parent == m, (rc, out, parent, m, decoy))
        check("no ref of its own is left behind", git(w.repo, "for-each-ref", "refs/live-guard") == "", git(w.repo, "for-each-ref"))

        # ---- a color value that no browser reads
        w = World()
        m = w.merge(theme_with("--acc:#f0a06a}", "--acc:#f0a06a;--probe:#12345}"), 14)
        site.serves(w, m)
        rc, out = guard(w, m, 14, site.url)
        check("a color that is not a color: counted as missing, one pull request", rc == 10 and len(w.prs()) == 1 and "--probe" in out, (rc, out, w.prs()))

        # ---- the check cannot run: no revert, and the log says so
        w = World()
        base = git(w.repo, "rev-parse", "HEAD")
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 15)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); dead = f"http://127.0.0.1:{s.getsockname()[1]}"
        rc, out = guard(w, m, 15, dead)
        check("unreachable page: exit 12, no pull request, says it could not check", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
        for mode, label in (("login", "sent to the sign-in page"), ("forbidden", "cookie refused"), ("broken", "a 502")):
            site.serves(w, base, running=m); site.mode = mode
            rc, out = guard(w, m, 15, site.url)
            check(f"{label}: exit 12, no pull request, says it could not check", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
        site.serves(w, base)                     # the server still runs the commit before the merge
        rc, out = guard(w, m, 15, site.url)
        check("the server does not run the merge yet: exit 12, no pull request", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))
        rc, out = guard(w, m, 15, "https://example.com/board")
        check("a placeholder address: nothing is fetched, no pull request", rc == 12 and w.prs() == [] and "could not check" in out, (rc, out))

        # ---- GitHub does not answer: no pull request, and it says the revert is still owed
        site.serves(w, base, running=m)
        GH_STATE.write_text(json.dumps({"prs": [], "down": True}))
        rc, out = guard(w, m, 15, site.url)
        check("gh unreachable: exit 11, says no revert was opened, pushes nothing", rc == 11 and "no revert" in out and "fix/revert-pr-15" not in w.branches(), (rc, out, w.branches()))

        # ---- a dry run
        GH_STATE.write_text(json.dumps({"prs": []}))
        rc, out = guard(w, m, 15, site.url, "--dry-run")
        check("dry run: says what it would open, writes nothing", rc == 0 and "would open" in out and w.prs() == [] and "fix/revert-pr-15" not in w.branches(), (rc, out))

        # ---- left alone
        w = World()
        m = w.merge({"app.py": "x = 2\n", THEME: BASE_THEME.replace("--acc:#ad4608", "--acc:#1155cc")}, 16)
        site.serves(w, m); site.paths.clear()
        rc, out = guard(w, m, 16, site.url)
        check("not a fast-lane change: nothing is fetched, no pull request", rc == 0 and "not a fast-lane change" in out and site.paths == [] and w.prs() == [], (rc, out, site.paths))

        w = World()
        m = w.merge({"docs/a.md": "# a\n\nmore\n"}, 17)
        site.serves(w, m); site.paths.clear()
        rc, out = guard(w, m, 17, site.url)
        check("docs only: nothing on the page to check", rc == 0 and "nothing" in out and site.paths == [] and w.prs() == [], (rc, out))

        w = World()
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 19)
        later = w.merge({THEME: w.at(m, THEME).replace("--acc:#1155cc", "--acc:#228833")}, 20)
        site.serves(w, later)
        rc, out = guard(w, m, 19, site.url)
        check("changed again by a later release: that merge is not reverted", rc == 0 and w.prs() == [] and "changed again" in out, (rc, out))

        # ---- which pages are read: from the site root, whatever path board_url ends in
        w = World()
        m = w.merge(copy_with(js_saved="Saved for good"), 40)
        site.serves(w, m); site.paths.clear()
        rc, out = guard(w, m, 40, site.url + "/main")
        read = [p for p in site.paths if not p.startswith("/healthz")]
        check("board_url ends in the board's name: the pages are read from the site root", rc == 0 and "passed" in out and read == ["/", "/closed"], (rc, out, read))

        site.serves(w, m); site.away = {"/closed": 302}
        rc, out = guard(w, m, 40, site.url)
        check("a listed page that does not answer 200 is named in the log, and the other is judged", rc == 0 and "passed" in out and "/closed answered 302" in out, (rc, out))

        # ---- a page that answers 200 with nothing to judge
        site.serves(w, m); site.bare = {"/", "/closed"}
        rc, out = guard(w, m, 40, site.url)
        check("pages with no copy table: could not check (exit 12) with the reason, never a silent pass",
              rc == 12 and "copy table" in out and "passed" not in out and w.prs() == [], (rc, out))
        site.serves(w, m); site.bare = {"/closed"}
        rc, out = guard(w, m, 40, site.url)
        check("one page with no copy table beside one that has it: judged, and the bare one is named", rc == 0 and "passed" in out and "/closed carries no copy table" in out, (rc, out))

        w = World()
        m = w.merge(theme_with("--acc:#ad4608", "--acc:#1155cc"), 41)
        site.serves(w, m); site.bare = {"/", "/closed"}
        rc, out = guard(w, m, 41, site.url)
        check("pages with no theme styles: could not check (exit 12) with the reason", rc == 12 and "stylesheet" in out and w.prs() == [], (rc, out))
        site.serves(w, m); site.bare = {"/closed"}
        rc, out = guard(w, m, 41, site.url)
        check("one page with no theme styles beside one that has them: judged, and the bare one is named", rc == 0 and "passed" in out and "/closed carries no theme styles" in out, (rc, out))
    finally:
        site.server.shutdown(); site.server.server_close()

    # ---- the real renderer: every color of the real theme.css is found on the page it draws, so a good release is never called missing
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    import logging
    logging.disable(logging.INFO)
    import live_guard
    from stackshot.web.ui import render
    store = tmp / "store"; store.mkdir()
    page = f"<style>{render.Board(str(store))._css()}</style>"
    real = live_guard.declarations(pathlib.Path(STACK, THEME).read_text(encoding="utf-8"))
    wanted = [(name, sorted(set(values))) for name, values in sorted(real.items())]
    shown, missing, untold = live_guard.judge_pages([page], wanted, [])
    check("the page the renderer draws shows every color of theme.css", len(shown) == len(wanted) > 20 and missing == [] and untold == [], (missing, untold))
    from stackshot.web import i18n
    english = json.loads(pathlib.Path(STACK, CATALOG).read_text(encoding="utf-8"))
    keyed = {k: v for k, v in english.items() if k.startswith(i18n.JS_PREFIXES)}
    table = getattr(live_guard, "copy_table", lambda p: {})(render._SST_HEAD)
    differ = [k for k, v in keyed.items() if table.get(k) != v]
    check("every catalog key of the page scripts is read back from the page head the renderer writes", len(keyed) > 20 and differ == [], (len(keyed), len(table), differ[:5]))

    # ---- the real app: a board_url with the board's name in its path, the several-boards home on, signed in by a render cookie.
    # A process of its own, because the board's path is read when the server is imported.
    SERVE = r'''
import contextlib, io, json, logging, os, pathlib, re, socket, sys, threading, time
STACK, T, RUNNING = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3]
sys.path[:0] = [os.path.join(STACK, "tests"), STACK]
import _instance
EMAIL = "you@example.com"
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("fleet_names", T / "names.tsv"),
                 ("state", T / "state"), ("secrets", T / "secrets"), ("session_links", T / "sala"), ("project_touch", T / "touch"), ("base_url", "https://stackshot.test")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r"(?m)^prefixes = .*$", 'prefixes = ["[work] ", "[home] "]'), (r"(?m)^ui_open = (true|false)", "ui_open = false"), (r"(?m)^emails = .*$", f'emails = ["{EMAIL}"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
for d in ("store/a", "state/site", "secrets", "home"): (T / d).mkdir(parents=True)
(T / "secrets/identity").write_text("s" * 40); (T / "secrets/identity").chmod(0o600)
(T / "members.json").write_text(json.dumps({"you": {"boards": ["main"], "emails": [EMAIL]}}))
toml = toml.replace("[web]\n", '[web]\npath_prefix = "main"\n', 1) if "\n[web]\n" in toml else toml + '\n[web]\npath_prefix = "main"\n'
toml += f'\n[behind_frontdoor]\nmembers_file = "{T}/members.json"\nboard_name = "main"\nidentity_secret_file = "{T}/secrets/identity"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), HOME=str(T / "home"), STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
logging.disable(logging.WARNING)
from stackshot.web import server
from stackshot.web.auth import render_cookie
from stackshot.web.routes import board_pages, my_boards
with contextlib.redirect_stdout(io.StringIO()):
    render_cookie.main(["issue"])
# the board's name picks the cookie file: the right cookie is only in render-cookie.main
issued = T / "home/.config/stackshot/render-cookie"
issued.rename(issued.with_name("render-cookie.main"))
issued.write_text("stackshot_ui=wrong\n")
board_pages._RUNNING_COMMIT = RUNNING
import uvicorn
sock = socket.socket(); sock.bind(("127.0.0.1", 0))
srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), log_level="critical", lifespan="on", timeout_graceful_shutdown=3))
th = threading.Thread(target=lambda: srv.run(sockets=[sock]), daemon=True); th.start()
for _ in range(600):
    if srv.started: break
    time.sleep(0.05)
print(json.dumps({"port": sock.getsockname()[1], "started": srv.started, "shell": my_boards.enabled()}), flush=True)
sys.stdin.read()          # until the suite closes the pipe
srv.should_exit = True; th.join(10)
'''

    theme_now = pathlib.Path(STACK, THEME).read_text(encoding="utf-8")
    color = re.search(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6})\b", theme_now)
    first, second = sorted(k for k, v in keyed.items() if k.startswith("js.") and "{" not in v)[:2]


    def real_catalog(**changed):
        return json.dumps({**english, **changed}, ensure_ascii=False, indent=1) + "\n"


    # main before: one text and one color older than what the server runs; merge 50 brings both; merge 51 words a text the server does not have
    w = World(theme=theme_now.replace(color.group(0), f"{color.group(1)}:#010203", 1), copy=real_catalog(**{first: "an older wording"}))
    shows = w.merge({THEME: theme_now, CATALOG: real_catalog()}, 50)
    not_there = w.merge({CATALOG: real_catalog(**{second: "a wording no page has"})}, 51)
    (tmp / "serve.py").write_text(SERVE, encoding="utf-8")
    served = tmp / "real"; served.mkdir()
    proc = subprocess.Popen([sys.executable, str(tmp / "serve.py"), STACK, str(served), not_there[:7]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=ENV)
    try:
        hello = proc.stdout.readline()
        up = json.loads(hello) if hello.startswith("{") else {}
        check("the real app started with the several-boards home on", up.get("started") and up.get("shell"), hello)
        if up.get("started"):
            def real_guard(merge, pr, *extra):
                r = subprocess.run([sys.executable, "-I", GUARD, "--pr", str(pr), "--merge", merge, "--repo-dir", str(w.repo), "--repo", "demo/app",
                                    "--url", f"http://127.0.0.1:{up['port']}/main", "--retry-seconds", "0", *extra],
                                   capture_output=True, text=True, env={**ENV, "HOME": str(served / "home")}, timeout=120)
                return r.returncode, r.stdout + r.stderr

            rc, out = real_guard(shows, 50)
            check("real app: the text and the color it serves pass", rc == 0 and "passed" in out and first in out and color.group(1) in out, (rc, out))
            check("real app: every page of the list answered with everything to judge", "answered" not in out and "carries no" not in out, out)
            rc, out = real_guard(not_there, 51, "--dry-run")
            check("real app: a text it does not serve is found missing", rc == 0 and f"missing: {second}" in out and "would open a revert" in out, (rc, out))
    finally:
        proc.stdin.close()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()

    # ---- release.sh: the block that calls the tool
    SH = pathlib.Path(STACK, "release.sh").read_text(encoding="utf-8")
    found = re.search(r"(?m)^# --- the live guard of a fast-lane release \(begin.*?^# --- the live guard of a fast-lane release \(end\) ---$", SH, re.S)
    check("release.sh has the live guard block", found is not None)
    if found:
        box = tmp / "sh"; (box / "tools").mkdir(parents=True); (box / "stackshot/core").mkdir(parents=True)
        (box / "stackshot/core/config.py").write_text("print('https://board.test/main')\n")
        (box / "tools/live_guard.py").write_text("import os, sys\nprint('live guard: ' + ' '.join(sys.argv[1:]))\nprint('live guard: last line')\nsys.exit(int(os.environ['STUB_RC']))\n")
        driver = ("set -uo pipefail\ntrace() { :; }\nsay() { echo \"SAY $*\"; }\ntell() { echo \"TELL $1\"; }\nOTHER=\"${OTHER:-}\"; REPO=demo/app; ENGINE=\"$PWD\"\n"
                  + found.group(0) + "\nlive_guard_after 7 abc1234 /srv/demo/pr-7.log\necho \"RC $?\"\n")

        def sh(**env):
            r = subprocess.run(["bash", "-c", driver], cwd=box, capture_output=True, text=True, env={**ENV, "STUB_RC": "0", **env}, timeout=60)
            return r.stdout + r.stderr

        out = sh()
        check("the tool gets the PR, its merge commit, the repository and the board's address",
              all(s in out for s in ("--pr 7", "--merge abc1234", "--repo demo/app", "--url https://board.test/main")), out)
        check("every line of the result is logged", "SAY live guard: last line" in out, out)
        check("a pass sends no message", "TELL" not in out and "RC 0" in out, out)
        told = {}
        for code, what in (("10", "a revert was opened"), ("11", "a failure with no revert"), ("12", "a check that could not run"), ("124", "a timeout"), ("1", "a crash")):
            out = sh(STUB_RC=code)
            lines = [ln for ln in out.split("\n") if ln.startswith("TELL ")]
            told[code] = lines[0] if len(lines) == 1 else ""
            check(f"{what}: one message of one line, the release does not fail", len(lines) == 1 and "PR #7" in lines[0] and "log /srv/demo/pr-7.log" in lines[0] and "RC 0" in out, out)
        check("an opened revert: the message names the PR it reverts and says it still needs a review", "revert of PR #7" in told["10"] and "needs a review before it can release" in told["10"], told["10"])
        check("could not check: the message carries the reason and says what to do", "last line" in told["12"] and "render cookie" in told["12"] and "by hand" in told["12"], told["12"])
        for code in ("124", "1"):
            check(f"exit {code}: the message says a branch may be left without a pull request, and what to do",
                  "fix/revert-pr-7" in told[code] and "without a pull request" in told[code] and "by hand" in told[code], told[code])
        for off in ({"RELEASE_LIVE_GUARD": "off"}, {"RELEASE_LIVE_CHECK": "off"}, {"OTHER": "/srv/demo/other"}):
            out = sh(**off)
            check(f"not run with {off}", out.strip() == "RC 0", out)

    # ---- whole releases: each of the four ways a release reports its deploy runs the guard, once for every PR it released, with that PR's merge commit
    os.environ["RELEASE_SUITE_PAR"] = "1"
    import shutil
    import _release_harness as rh
    m1, m2 = "a1a1a1a" + "0" * 33, "b2b2b2b" + "0" * 33
    guard = 'import os, sys\nopen(os.environ["RT_DIR"] + "/guarded", "a").write(" ".join(sys.argv[1:5]) + "\\n")\n'
    on = {"files": {"box/tools/live_guard.py": guard}, "extra": {"RELEASE_LIVE_CHECK": "on"}}   # the live check finds no tools/live_check.py in the copy: nothing reaches a network
    group = dict(merge="ok", raw=["--run-group", "23", "25"], pr="23", mqhost='mode = "on"\ndeploy_lock = "@DIR@/releases/deploy.lock"\n', mq="off", units="", history=",".join([rh.GOOD, rh.BASE, m1, m2]),
                 live=rh.BASE, live_after=m2, tip=m2, fullshas=f"{m1},{m2}", runs=json.dumps([{"databaseId": 7, "headSha": m2}]), mq_prs=f"23=merged@{m1[:7]},25=merged@{m2[:7]}",
                 files={**on["files"], "releases/queue": "23\n25\n", "releases/queue.started": "23\n"}, extra=on["extra"])
    one, both = [f"--pr 23 --merge {rh.MERGE}"], [f"--pr 23 --merge {m1[:7]}", f"--pr 25 --merge {m2[:7]}"]
    # the last value: the line of the release log that says which way this release went, so that the four runs stay four different paths
    for what, run, want, way in (("a lone release that deploys after main's run", lambda: rh.scenario("guard-lone", merge="ok", **on), one, "not deployed at the merge: "),
                                 ("a lone release that finds its merge live already", lambda: rh.fast("guard-lone-live", merge="ok", heads=rh.NEWER, **on), one, "already live: "),
                                 ("a group that deploys after main's run", lambda: rh.scenario("guard-group", **group), both, "not deployed at the merge yet: "),
                                 ("a group that deploys at the merge", lambda: rh.fast("guard-group-fast", **group), both, "deploying b2b2b2b at once: ")):
        s = run()
        got = (s["dir"] / "guarded").read_text().splitlines() if (s["dir"] / "guarded").exists() else []
        logs = "".join(p.read_text() for p in s["dir"].glob("releases/*.log"))
        check(f"{what}: the guard runs once for each released PR, on its merge commit", s["rc"] == 0 and got == want and way in logs, (s["rc"], got, [l for l in logs.splitlines() if "deploy" in l or "live" in l]))
    for d in rh.dirs: shutil.rmtree(d, ignore_errors=True)

    print(f"release_liveguard: {len(ran) - len(fails)}/{len(ran)} passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "release_modes", [("release_hold", part_release_hold, []), ("release_repo", part_release_repo, []), ("release_liveguard", part_release_liveguard, [])])
