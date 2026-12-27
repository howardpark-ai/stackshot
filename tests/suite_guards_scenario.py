"""Guards of the test harness itself.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite suite_guards  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_isolated_home():
    """Scenario test for the suites' isolated home — no server, no network.

Every suite imports tests/_scratch.py before the code under test. That import points HOME, XDG_CONFIG_HOME, XDG_STATE_HOME, XDG_DATA_HOME and
STACKSHOT_CONFIG at a folder of the suite's own scratch, so a suite never reads the machine's real config, tokens, boards or state (a machine with a
live install failed suites that pass in CI). Covers, asserting the variables rather than the symptoms (so it fails on a machine with a clean home too):
  * after `import _scratch`, in this process: HOME, the XDG config, state and data folders and STACKSHOT_CONFIG are under the scratch folder, none is
    the real home, the config file is a copy of stackshot.example.toml, and the stackshot config module reads no file from the real home
  * XDG_CACHE_HOME stays where it was (the uv environment is reused)
  * a child process sees the same values, and a child that imports _scratch again keeps the folder it was given (makes no second one)
  * the folder is removed when the process ends, and a suite that sets its own HOME afterwards keeps it

    tests/run-suite suite_guards   → exit 0 / 1"""
    import os, pathlib, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, STACK); sys.path.insert(0, SCR)
    REAL_HOME = os.path.realpath(os.path.expanduser("~"))        # read before _scratch changes it
    VARS = ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "STACKSHOT_CONFIG")
    os.environ["XDG_CACHE_HOME"] = "/nonexistent/cache-home"
    for k in ("STACKSHOT_TEST_HOME",):
        os.environ.pop(k, None)                                  # a run inside another suite's isolation starts clean here
    import _scratch
    fails = []; ran = []
    def check(name, ok, detail=""):
        ran.append(name)
        if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:600]}")

    import tempfile
    tmpdir = os.path.realpath(tempfile.gettempdir())            # run-suite's TMPDIR, the scratch folder's parent
    def under(path, root):
        path, root = os.path.realpath(path), os.path.realpath(root)
        return path == root or path.startswith(root + os.sep)

    home = os.environ.get("HOME", "")
    check("HOME is a folder under the scratch TMPDIR, not the real home", under(home, tmpdir) and os.path.realpath(home) != REAL_HOME and os.path.isdir(home), (home, tmpdir))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
        v = os.environ.get(var, "")
        check(f"{var} is a folder under the isolated HOME", bool(v) and under(v, home) and os.path.isdir(v), (var, v, home))
    cfg = os.environ.get("STACKSHOT_CONFIG", "")
    check("STACKSHOT_CONFIG is set to a file under the isolated HOME", bool(cfg) and under(cfg, home), cfg)
    check("…and that file is a copy of stackshot.example.toml (what a checkout with no config of its own, and CI, reads)", bool(cfg) and os.path.isfile(cfg) and open(cfg, "rb").read() == open(os.path.join(STACK, "stackshot.example.toml"), "rb").read(), cfg)
    check("the cache stays where it was (the uv environment is reused)", os.environ.get("XDG_CACHE_HOME") == "/nonexistent/cache-home", os.environ.get("XDG_CACHE_HOME"))
    check("~ expands to the isolated HOME", os.path.expanduser("~") == home, os.path.expanduser("~"))

    # the code under test reads nothing of the real home
    try:
        from stackshot.core import config
        check("the config module reads the isolated STACKSHOT_CONFIG, not a file of the real home", str(config.PATH) == cfg and under(config.PATH, home), config.PATH)
    except Exception as e:                                       # on a tree with no isolation the file named may be missing
        check("the config module reads the isolated STACKSHOT_CONFIG, not a file of the real home", False, repr(e))

    # a child process sees the same
    probe = "import os; print(*(os.environ.get(v, '') for v in %r), sep='\\n')" % (VARS,)
    p = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60)
    check("a child process sees the same HOME, XDG folders and STACKSHOT_CONFIG", under(home, tmpdir) and p.stdout.split("\n")[:len(VARS)] == [os.environ.get(v, "") for v in VARS], (p.stdout, p.stderr[-200:]))

    # a child that imports _scratch again keeps the folder it was given
    before = sorted(os.listdir(tmpdir))
    child = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; print(os.environ['HOME'])"
    p = subprocess.run([sys.executable, "-c", child], capture_output=True, text=True, timeout=60)
    check("a child that imports _scratch again keeps the folder it was given", p.stdout.strip() == home and sorted(os.listdir(tmpdir)) == before, (p.stdout, p.stderr[-200:], before))

    # a fresh process with no isolation inherited makes a folder, and removes it when it ends
    sub = _scratch.mkdtemp(prefix="isohome-")
    env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_TEST_HOME", "KEEP_SCRATCH")}
    env.update(HOME=REAL_HOME, TMPDIR=sub)
    fresh = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; print(os.environ['HOME']); print(os.environ['STACKSHOT_CONFIG'])"
    p = subprocess.run([sys.executable, "-c", fresh], capture_output=True, text=True, timeout=60, env=env)
    out = p.stdout.split("\n")
    check("a process that starts on the real home gets a folder of its own under its TMPDIR", len(out) >= 2 and under(out[0], sub) and under(out[1], out[0]) and out[0] != REAL_HOME, (p.stdout, p.stderr[-200:]))
    check("…and removes it when it ends", os.listdir(sub) == [], os.listdir(sub))

    # a suite that sets its own HOME afterwards keeps it
    own = f"import os, sys; sys.path.insert(0, {SCR!r}); import _scratch; os.environ['HOME'] = '/own/home'; os.environ['STACKSHOT_CONFIG'] = '/own/c.toml'; print(os.path.expanduser('~'), os.environ['STACKSHOT_CONFIG'])"
    p = subprocess.run([sys.executable, "-c", own], capture_output=True, text=True, timeout=60, env=env)
    check("a suite that sets its own HOME and config afterwards keeps them", p.stdout.strip() == "/own/home /own/c.toml", (p.stdout, p.stderr[-200:]))

    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks FAILED", flush=True); os._exit(1)
    print(f"ok: {len(ran)} checks", flush=True); os._exit(0)


def part_private_uv_env():
    """Scenario test: no suite runs install.sh, or `uv run --extra server`, in the shared test uv environment — no server, no network, nothing run, the suites are read as text.

install.sh runs `uv run --project <checkout> --locked --extra server python ...` (its server_python), which installs the project, editable, into the environment uv uses. A suite that
runs it without a UV_PROJECT_ENVIRONMENT of its own puts that install into the one environment tests/run-suite gives every suite on the box, and a suite running at the same time (the
namespace stub in release_scenario) then imports the checkout's package from the wrong place. A suite that runs install.sh sets UV_PROJECT_ENVIRONMENT to a folder under its own scratch
folder (tests/install_scenario.py is the pattern), or does not run the real one. Covers:
  * every tests/*.py that runs the real install.sh (a `join(<dir>, "install.sh")` argument), or names the server extra as an argument (`"--extra", "server"`), sets UV_PROJECT_ENVIRONMENT
  * the scan finds what it must: it flags a sample that runs install.sh with no such line, and passes the same sample with one; it finds the suites known to run install.sh
  * tests/*.sh: the one script that runs the program on a box of its own is named, with why it is not held to the rule

    tests/run-suite suite_guards        → exit 0 / 1"""
    import os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, STACK); sys.path.insert(0, SCR)
    fails = []; ran = []
    def check(name, ok, detail=""):
        ran.append(name)
        if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:700]}")

    RUNS_INSTALL = re.compile(r"""join\(\s*[\w.]+\s*,\s*["']install\.sh["']\s*\)""")      # os.path.join(STACK, "install.sh") as a program to run
    RUNS_SERVER_EXTRA = re.compile(r"""["']--extra["']\s*,\s*["']server["']""")      # "--extra", "server" in an argument list
    HAS_OWN_ENV = re.compile(r"""UV_PROJECT_ENVIRONMENT["']?\s*[\]\)]?\s*[=:]""")      # UV_PROJECT_ENVIRONMENT set (an assignment, or a key of a dict)

    def offence(text):
        """why a suite's text runs uv in the shared environment: '' when it does not"""
        runs = [what for rx, what in ((RUNS_INSTALL, "runs install.sh"), (RUNS_SERVER_EXTRA, "runs uv with --extra server")) if rx.search(text)]
        return "" if not runs or HAS_OWN_ENV.search(text) else " and ".join(runs) + " and sets no UV_PROJECT_ENVIRONMENT of its own"

    TESTS = pathlib.Path(STACK) / "tests"
    scanned = {p.name: p.read_text(encoding="utf-8") for p in sorted(TESTS.glob("*.py"))}
    bad = {n: offence(t) for n, t in scanned.items() if offence(t)}
    check("every suite that runs install.sh or `uv run --extra server` has a UV_PROJECT_ENVIRONMENT of its own", not bad, "\n     ".join(f"tests/{n}: {w}" for n, w in bad.items()))

    # the scan reads what it should: the suites known to run install.sh are among those it finds, and a sample without the line is flagged
    found = sorted(n for n, t in scanned.items() if RUNS_INSTALL.search(t))
    for n in ("install_scenario.py", "setup_scenario.py", "splitter_boards_scenario.py", "frontdoor_units_scenario.py", "frontdoor_realcall_scenario.py"):
        check(f"the scan finds that tests/{n} runs install.sh", n in found, found)
    SAMPLE = 'import subprocess, os\nr = subprocess.run([os.path.join(STACK, "install.sh"), "render"])\n'
    check("a sample that runs install.sh with no UV_PROJECT_ENVIRONMENT is flagged", offence(SAMPLE) != "", offence(SAMPLE))
    check("the same sample with `ENV[\"UV_PROJECT_ENVIRONMENT\"] = ...` is not", offence(SAMPLE + 'ENV["UV_PROJECT_ENVIRONMENT"] = str(T / "uv-env")\n') == "")
    check("a sample that runs uv with the server extra and no UV_PROJECT_ENVIRONMENT is flagged", offence('subprocess.run(["uv", "run", "--extra", "server", "x"])') != "")
    check("a sample that only reads install.sh as text is not flagged", offence('inst = (pathlib.Path(STACK) / "install.sh").read_text()') == "")

    # the shell scripts: two-users.sh runs `bin/stackshot setup` as two users on a box of its own (root, systemd, the network; not a CI job, not run by tests/run-suite), each user's
    # checkout and uv environment is that user's own; no other script of tests/ runs the program
    SH_NOT_HELD = {"two-users.sh": "runs as root for two real users, each with a checkout and a uv environment of their own; not run by tests/run-suite"}
    sh = sorted(p.name for p in TESTS.glob("*.sh"))
    check("every shell script of tests/ is a suite-less script named here with its reason", all(n in SH_NOT_HELD for n in sh), sh)
    check("every name in the list of scripts not held to the rule is still a script", all(n in sh for n in SH_NOT_HELD), sh)

    print(("ok" if not fails else "FAILED") + f": private uv environment scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)


def part_midnight():
    """Scenario test for tests/_midnight.py `wait_out` - a fake clock and a fake sleep, no live store, no network, no server.

  1  A midnight of the zone that is further away than the margin: no sleep. One that is nearer: a sleep to one second past it (the clock then stands on the far side). Exactly at the margin: no sleep.
  2  The zone decides: 23:58 in Dubai is 19:58 UTC, so the same instant is a close midnight for one zone and a far one for the other; a time just past a midnight is a far one.
  3  The margin is the caller's: a wider one catches a midnight a default one lets pass.
  4  The wiring: each suite that guards itself (GUARDED) calls `wait_out` once, as a statement at the top of the file, before its first read of the clock, with the zone the suite's
     instance is pinned to (read from the `("timezone", ...)` pin in the suite, or in tests/_env.py for each `_env.write` call, never typed here). The checker is shown a suite without the call, with the call nested, after a clock
     read, with another zone, with two pins, and with no clock read at all.

    tests/run-suite suite_guards        -> exit 0 / 1"""
    import ast, datetime, os, sys, zoneinfo

    SCR = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, SCR)
    import _midnight

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    class Clock:
        """What `time` is to the helper: a clock that stands where it is told and a sleep that moves it."""
        def __init__(self, at): self.now = at; self.slept = []
        def time(self): return self.now
        def sleep(self, s): self.slept.append(s); self.now += s

    def at(zone, y, mo, d, h, mi, s=0): return datetime.datetime(y, mo, d, h, mi, s, tzinfo=zoneinfo.ZoneInfo(zone)).timestamp()
    def run(zone, ts, **kw):
        clk = Clock(ts); real = _midnight.time; _midnight.time = clk
        try: got = _midnight.wait_out(zone, **kw)
        finally: _midnight.time = real
        return got, clk

    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 12, 0))
    check("1 noon: no sleep", got == 0.0 and clk.slept == [], (got, clk.slept))
    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 50))
    check("1 ten minutes before midnight: no sleep (the margin is 180 s)", got == 0.0 and clk.slept == [], (got, clk.slept))
    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 57))
    check("1 exactly 180 s before: no sleep", got == 0.0 and clk.slept == [], (got, clk.slept))
    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 57, 1))
    check("1 179 s before: sleeps to one second past midnight", abs(got - 180.0) < 1e-6 and len(clk.slept) == 1 and abs(clk.now - at("Asia/Dubai", 2026, 11, 15, 0, 0, 1)) < 1e-6, (got, clk.slept))
    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 59, 58))
    check("1 two seconds before: sleeps three seconds, to 00:00:01", abs(got - 3.0) < 1e-6 and abs(clk.now - at("Asia/Dubai", 2026, 11, 15, 0, 0, 1)) < 1e-6, (got, clk.slept))
    got, clk = run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 15, 0, 0, 5))
    check("1 just past a midnight: no sleep", got == 0.0 and clk.slept == [], (got, clk.slept))
    check("1 the sleep leaves a second call with nothing to do", run("Asia/Dubai", clk.now)[0] == 0.0, clk.now)

    t = at("Asia/Dubai", 2026, 11, 14, 23, 58)
    check("2 the same instant: a close midnight in Dubai", run("Asia/Dubai", t)[0] > 0.0)
    check("2 …and a far one in UTC (19:58)", run("UTC", t)[0] == 0.0)
    check("2 UTC's own 23:59:30 is close in UTC and far in Dubai (03:59)", run("UTC", at("UTC", 2026, 11, 14, 23, 59, 30))[0] > 0.0 and run("Asia/Dubai", at("UTC", 2026, 11, 14, 23, 59, 30))[0] == 0.0)

    check("3 a wider margin catches a midnight the default lets pass (ten minutes out, margin 15 minutes)", run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 50), within=900.0)[0] > 0.0)
    check("3 …a narrower one lets a close one pass (60 s out, margin 30 s)", run("Asia/Dubai", at("Asia/Dubai", 2026, 11, 14, 23, 59), within=30.0)[0] == 0.0)

    # ================================================================ 4. the wiring of each guarded suite
    GUARDED = ("cap_words", "waiting", "until_write", "agent_due", "event_wait", "state_checks",
               "wait_list", "date_only_wait", "box_online_wait", "handoff", "state", "migration", "until_migrate", "members_migrate")
    def clock_read(node):
        """a call that reads the clock: time.time(), datetime's now()/today()/utcnow(), zone_now(), and time.gmtime()/localtime()/strftime(fmt) with no time given"""
        if not isinstance(node, ast.Call): return False
        f = node.func
        if isinstance(f, ast.Name): return f.id == "zone_now"
        if not isinstance(f, ast.Attribute): return False
        if f.attr in ("now", "today", "utcnow", "zone_now"): return True
        if isinstance(f.value, ast.Name) and f.value.id == "time":
            return f.attr == "time" or (f.attr in ("gmtime", "localtime") and not node.args) or (f.attr == "strftime" and len(node.args) < 2)
        return False
    def zone_pins(tree):
        """the zones a source pins as `timezone`, each written as a ("timezone", "<zone>") pair"""
        return [n.elts[1].value for n in ast.walk(tree) if isinstance(n, ast.Tuple) and len(n.elts) == 2 and isinstance(n.elts[0], ast.Constant) and n.elts[0].value == "timezone"
                and isinstance(n.elts[1], ast.Constant) and isinstance(n.elts[1].value, str)]
    ENV_PINS = zone_pins(ast.parse(open(os.path.join(SCR, "_env.py"), encoding="utf-8").read()))
    check("4 tests/_env.py pins one timezone", len(ENV_PINS) == 1, ENV_PINS)
    def wiring(src):
        """→ "" when the suite's source guards itself properly, else why not: one `_midnight.wait_out(<zone>)` statement at the top level, before the first clock read in the file, with <zone> the string the suite's instance pins as `timezone` (its own pair, or tests/_env.py's for a suite that calls `_env.write`)"""
        tree = ast.parse(src)
        env_writes = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "write" and isinstance(n.func.value, ast.Name) and n.func.value.id == "_env"]
        def written(call):
            kw = [k.value for k in call.keywords if k.arg == "timezone"]
            if not kw: return ENV_PINS
            return [kw[0].value] if isinstance(kw[0], ast.Constant) and isinstance(kw[0].value, str) else []
        pins = zone_pins(tree) + [z for w in env_writes for z in written(w)]
        if len(pins) != 1: return f"the suite pins the timezone {len(pins)} times as a (\"timezone\", \"<zone>\") pair, not once: {pins}"
        is_call = lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "wait_out" and isinstance(n.func.value, ast.Name) and n.func.value.id == "_midnight"
        anywhere = [n for n in ast.walk(tree) if is_call(n)]
        top = [st.value for st in tree.body if isinstance(st, ast.Expr) and is_call(st.value)]
        if len(anywhere) != 1 or len(top) != 1: return f"_midnight.wait_out is called {len(anywhere)} times, {len(top)} of them as a top-level statement: want one, at the top"
        call = top[0]
        if len(call.args) != 1 or call.keywords or not (isinstance(call.args[0], ast.Constant) and call.args[0].value == pins[0]):
            return f"wait_out is given {ast.unparse(call.args[0]) if call.args else 'nothing'}{' and keywords' if call.keywords else ''}, not the pinned zone {pins[0]!r}"
        reads = sorted((n.lineno, n.col_offset) for n in ast.walk(tree) if clock_read(n))
        if not reads: return "the suite reads no clock the checker can see: nothing to guard, or a read it does not know"
        if (call.lineno, call.col_offset) > reads[0]: return f"wait_out stands on line {call.lineno}, after the first read of the clock on line {reads[0][0]}"
        return ""

    def suite(pin='("timezone", "Asia/Dubai")', guard='_midnight.wait_out("Asia/Dubai")', clock="now0 = time.time()", before=""):
        """a miniature suite: the pin, an optional statement before the guard, the guard, the first clock read"""
        return "\n".join(["import _scratch, _instance, _midnight", f"for key, val in (('repo', tmp), {pin}): pass", before, guard, clock, ""])
    check("4 the checker: a suite wired as it should be passes", wiring(suite()) == "", wiring(suite()))
    check("4 …without the call it fails", "0 times" in wiring(suite(guard="")), wiring(suite(guard="")))
    check("4 …with another zone it fails, whichever way round (the call changed, the pin changed)",
          "not the pinned zone" in wiring(suite(guard='_midnight.wait_out("UTC")')) and "not the pinned zone" in wiring(suite(pin='("timezone", "UTC")')), None)
    check("4 …with the zone from a name it fails (it must be the pinned string itself)", "not the pinned zone" in wiring(suite(guard="_midnight.wait_out(ZONE)")), None)
    check("4 …with the guard after the clock read it fails (time.time, datetime now, zone_now, time.gmtime())",
          all("after the first read" in wiring(suite(before=b)) for b in ("x = time.time()", "x = dt.datetime.now(z)", "x = server._pages.zone_now()", "x = time.gmtime()", "x = time.strftime('%Y')")), None)
    check("4 …a time.strftime of a time already in hand is no read of the clock", wiring(suite(before="x = time.strftime('%Y', t)")) == "", None)
    check("4 …nested (an `if`, a function) it fails", all("top-level" in wiring(suite(guard=g)) for g in ('if False: _midnight.wait_out("Asia/Dubai")', 'def f(): _midnight.wait_out("Asia/Dubai")')), None)
    check("4 …called twice it fails", "2 times" in wiring(suite(before='_midnight.wait_out("Asia/Dubai")')), None)
    check("4 …with no pin, or two, it fails", "0 times" in wiring(suite(pin='("tz", "Asia/Dubai")')) and "2 times" in wiring(suite(before='x = [("timezone", "UTC")]')), None)
    check("4 …with no clock read it can see it fails (a guard with nothing to guard is a guard nobody checks)", "no clock" in wiring(suite(clock="now0 = 1")), None)
    shared = suite(before="_env.write(tmp, toml)").replace("('repo', tmp), (\"timezone\", \"Asia/Dubai\")", "('repo', tmp),")
    check("4 …a suite whose instance tests/_env.py writes passes with that module's zone, and fails with another", wiring(shared) == "" and "not the pinned zone" in wiring(shared.replace('wait_out("Asia/Dubai")', 'wait_out("UTC")')), wiring(shared))
    zoned = shared.replace("_env.write(tmp, toml)", '_env.write(tmp, toml, timezone="UTC")')
    check("4 …a zone given to _env.write is the pinned one", wiring(zoned.replace('wait_out("Asia/Dubai")', 'wait_out("UTC")')) == "" and "not the pinned zone" in wiring(zoned), wiring(zoned))
    check("4 …one that also pins its own, or writes twice, fails","2 times" in wiring(suite(before="_env.write(tmp, toml)")) and "2 times" in wiring(shared + "_env.write(tmp, toml)\n"), None)
    # a suite merged into another (tests/_parts.py) lives on as a part function of the merged file: its guard is then a top-level statement of that function's body
    PARTS = {"members_migrate": ("members_rules", "members_migrate")}
    def part_source(src, part):
        """the body of `part_<part>` in a merged suite's source, as the source of a module of its own (the part runs in a process of its own, so its body is its top level)"""
        fns = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == f"part_{part}"]
        return ast.unparse(ast.Module(body=fns[0].body, type_ignores=[])) if len(fns) == 1 else f"raise SystemExit({len(fns)} part_{part} functions)"
    def suite_source(name):
        file, part = PARTS.get(name, (name, None))
        src = open(os.path.join(SCR, f"{file}_scenario.py"), encoding="utf-8").read()
        return part_source(src, part) if part else src
    merged = "import _parts\ndef part_a():\n    import _midnight\n    for k in (('timezone', 'UTC'),): pass\n    _midnight.wait_out('UTC')\n    t = time.time()\ndef part_b():\n    t = time.time()\n"
    check("4 …a part of a merged suite is checked on its own body (the wired one passes, the one without the guard fails)", wiring(part_source(merged, "a")) == "" and "0 times" in wiring(part_source(merged, "b")), None)
    for name in GUARDED:
        why = wiring(suite_source(name))
        check(f"4 {name}: waits out a midnight before its first clock read, with the zone it pins", why == "", why)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" + ("" if not fails else f"; FAILED: {len(fails)}"))
    sys.exit(1 if fails else 0)


def part_runahead():
    """Scenario test for tests/_runahead.py, the run-ahead the release suites use to start their scenarios a few at a time. No release.sh here: a stand-in for the scenario run that
sleeps a little and writes down when it started, in a script of the same shape as the release suites (`s = scenario(...)`, `check(...)`), run once with run-ahead on and once with
RELEASE_SUITE_PAR=1 (off).

What it proves: the same results come back in the same order with it on and off, with nothing run twice that did not have to be; scenarios that are coming start while an earlier
one runs (a plain run of one after another takes the sum of their times, this one overlaps them); and the ones that must not start early do not: after a statement that could
change what they read (a call that is not a reader), when they read a name the suite assigns first, when they continue another scenario's folder (`reuse=`); a run started on
arguments that turn out different when the suite gets there is dropped, and the call runs again with its own.

    tests/run-suite suite_guards        → exit 0 / 1"""
    import json, os, pathlib, re, subprocess, sys, time
    import _scratch
    SCR = os.path.dirname(os.path.abspath(__file__))
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:800]}" if got is not None else ""))

    STEP = 0.5   # seconds one stand-in run takes
    SCRIPT = '''
import json, sys, threading, time
sys.path.insert(0, %(scr)r)
import _runahead
T0 = time.time(); LOG = []; LOCK = threading.Lock()
def run(name, *pos, **kw):
    with LOCK: LOG.append([name, round(time.time() - T0, 2)])
    time.sleep(%(step)s)
    return {"name": name, "kw": kw}
RA = _runahead.make(run)
def scenario(name, *pos, **kw): return RA.call(name, pos, kw) if RA else run(name, *pos, **kw)
def fast(name, **kw): return scenario(name, **{**dict(base="B"), **kw})
LEVEL = 1
def inc(name): return scenario(name, level=LEVEL)
OUT = []
def check(name, cond, got=None): OUT.append([name, bool(cond)])
GOT = {}
# 1. plain calls one after another, with checks between: the ones that follow start with the first
s = scenario("a", n=1)
check("a", s["name"] == "a" and s["kw"] == {"n": 1})
s = scenario("b", n=2)
check("b", s["kw"]["n"] == 2)
s = fast("c")
check("c", s["kw"] == {"base": "B"})
s = scenario("c2", extra={"X": "1"}, files={"f": "t"})
check("c2", s["kw"]["extra"] == {"X": "1"})
# 2. a call that is not a reader stops the look-ahead: what follows starts when the suite reaches it
GOT["barrier"] = [1]
GOT["barrier"].append(2)
s = scenario("d")
check("d", s["name"] == "d")
# 3. a name assigned between the statement the suite is at and the call: the call starts when the suite gets there, and reads the new value
s = scenario("e", n=1)
N = 5
s = scenario("f", n=N)
check("f reads the value assigned before it", s["kw"]["n"] == 5)
# 4. reuse= continues another scenario's folder: never early
s1 = scenario("g")
s2 = scenario("h", reuse=s1)
check("h gets what g returned", s2["kw"]["reuse"]["name"] == "g")
# 5. arguments that turn out different when the suite gets there: the run started for the old ones is dropped, the call runs again with its own
s = scenario("x")
LEVEL = 2
s = inc("y")
check("y reads the level the suite had set", s["kw"] == {"level": 2})
# 6. a loop whose body only runs scenarios and checks does not stop the look-ahead; what follows it starts with the loop
for nm in ("l1", "l2"):
    s = scenario(nm)
    check("loop " + nm, s["name"] == nm)
s = scenario("z1")
s = scenario("z2")
check("z2", s["name"] == "z2")
print(json.dumps({"log": LOG, "out": OUT, "on": RA is not None, "total": round(time.time() - T0, 2)}))
'''

    def play(par):
        d = _scratch.mkdtemp(prefix="runahead-")
        p = pathlib.Path(d) / "play.py"; p.write_text(SCRIPT % {"scr": SCR, "step": STEP})
        r = subprocess.run([sys.executable, str(p)], env={**os.environ, "RELEASE_SUITE_PAR": str(par)}, capture_output=True, text=True, timeout=120)
        try: return json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError): return {"error": r.stdout + r.stderr}

    on, off = play(4), play(1)
    check("both plays ran to the end", "log" in on and "log" in off, (on.get("error"), off.get("error")))
    if "log" in on and "log" in off:
        names = lambda r: [n for n, _ in r["log"]]
        at = lambda r, n: next(t for k, t in r["log"] if k == n)
        expected = ["a", "b", "c", "c2", "d", "e", "f", "g", "h", "x", "y", "l1", "l2", "z1", "z2"]
        check("run-ahead is on in the first play and off in the second", on["on"] and not off["on"], (on["on"], off["on"]))
        check("every check of the script passes with it on and with it off, the same checks in the same order", on["out"] == off["out"] and all(ok for _, ok in on["out"]) and len(on["out"]) == 11, (on["out"], off["out"]))
        check("off: every scenario ran once, in the order of the script, one after another (each starts after the one before ended)",
              names(off) == expected and all(off["log"][i + 1][1] >= off["log"][i][1] + STEP - 0.05 for i in range(len(expected) - 1)), off["log"])
        check("on: a scenario ran for every call of the script, and one more for the call whose arguments changed (y), no other run twice",
              sorted(names(on)) == sorted([*expected, "y"]) and names(on).count("y") == 2, names(on))
        check("on: the scenarios that follow the first start with it (a, b, c, c2 begin within one step of each other)", max(at(on, n) for n in ("b", "c", "c2")) < at(on, "a") + STEP, on["log"])
        check("on: after a call that is not a reader nothing starts early: d starts when the suite reaches it, after a, b, c and c2 are read", at(on, "d") >= at(on, "a") + STEP - 0.05, on["log"])
        check("on: f reads a name the suite assigns after e (N): it starts only when the suite gets to it, after e", at(on, "f") >= at(on, "e") + STEP - 0.05, on["log"])
        check("on: h, that continues g's folder (reuse=), starts after g is done", at(on, "h") >= at(on, "g") + STEP - 0.05, on["log"])
        ys = [t for k, t in on["log"] if k == "y"]
        check("on: y was started early on the level the suite had not yet changed, dropped, and run again after the suite changed it", len(ys) == 2 and ys[1] >= ys[0], ys)
        check("on: a loop of scenarios and checks does not stop the look-ahead: z1, after it, starts before the loop's second run does", at(on, "z1") < at(on, "l2"), on["log"])
        check("on: the whole script takes less than off (the runs overlap)", on["total"] < off["total"] - 2 * STEP, (on["total"], off["total"]))

    # a scenario that raises, and a suite that ends on an exception, with the runs that are coming already started: the failure is at the call that asked for the run, in the same words with it
    # on and off; the folders the runs made are gone; and runs that are queued and not started never start
    SCRIPT2 = '''
import atexit, json, os, sys, threading, time
sys.path.insert(0, %(scr)r)
import _scratch, _runahead
LOG = []; LOCK = threading.Lock()
atexit.register(lambda: print("log", json.dumps(sorted(LOG)), flush=True))   # the threads of the pool are joined before this runs
def run(name, *pos, **kw):
    d = _scratch.mkdtemp(prefix="rsv-ra-" + name + "-")   # a scenario's folder of its own, as the harness makes
    with LOCK: LOG.append(name)
    if name == "boom": raise RuntimeError("boom in scenario " + name)
    time.sleep(%(step)s * (3 if name in ("b", "c") else 1))
    return {"name": name}
RA = _runahead.make(run)
def scenario(name, *pos, **kw): return RA.call(name, pos, kw) if RA else run(name, *pos, **kw)
def check(name, cond, got=None): print("check", name, bool(cond), flush=True)
s = scenario("a")
check("a", s["name"] == "a")
s = scenario("b")
s = scenario("boom")
check("b", s["name"] == "b")
s = scenario("c")
check("never reached", s["name"] == "c")
'''
    # the second: no boom, and the suite itself ends on an exception at its first check; with 2 runs at once, b and c (the long ones) hold the pool while a runs, so d and e are queued
    SCRIPT3 = SCRIPT2.replace('s = scenario("boom")\n', "").replace('check("a", s["name"] == "a")', 'check("a", s["nope"] == "a")').replace('check("b", s["name"] == "b")\n', "") + 's = scenario("d")\ns = scenario("e")\n'

    def end_play(par, script):
        d = pathlib.Path(_scratch.mkdtemp(prefix="runahead-end-")); (d / "tmp").mkdir()
        p = d / "play.py"; p.write_text(script % {"scr": SCR, "step": STEP})
        r = subprocess.run([sys.executable, str(p)], env={**os.environ, "RELEASE_SUITE_PAR": str(par), "TMPDIR": str(d / "tmp"), "KEEP_SCRATCH": ""}, capture_output=True, text=True, timeout=120)
        frames = re.findall(r'File "[^"]*play\.py", line (\d+), in <module>', r.stderr)
        lines = [l for l in r.stdout.splitlines() if not l.startswith("log ")]
        log = next((json.loads(l[4:]) for l in r.stdout.splitlines() if l.startswith("log ")), None)
        return {"rc": r.returncode, "out": lines, "log": log, "last": r.stderr.strip().splitlines()[-1] if r.stderr.strip() else "", "frames": frames, "left": sorted(os.listdir(d / "tmp"))}

    f_on, f_off = end_play(2, SCRIPT2), end_play(1, SCRIPT2)
    check("a scenario that raises, started early or not, fails the suite at the call that asked for it: the same exit status, words and line of the suite",
          f_on["rc"] == f_off["rc"] == 1 and f_on["last"] == f_off["last"] == "RuntimeError: boom in scenario boom" and f_on["frames"] == f_off["frames"] and len(f_on["frames"]) == 1, (f_on, f_off))
    check("a scenario that raises: the checks before it ran, the same with it on and off", f_on["out"] == f_off["out"] == ["check a True"], (f_on["out"], f_off["out"]))
    check("a scenario that raises: the folders of the runs, started ahead or not, are gone when the suite has ended", f_on["left"] == [] and f_off["left"] == [], (f_on["left"], f_off["left"]))
    g_on, g_off = end_play(2, SCRIPT3), end_play(1, SCRIPT3)
    check("a suite that ends on an exception at its first check: the same status and words with it on and off, no folder left", g_on["rc"] == g_off["rc"] == 1 and g_on["last"] == g_off["last"] == "KeyError: 'nope'" and g_on["left"] == [] and g_off["left"] == [], (g_on, g_off))
    check("a suite that ends on an exception does not start the runs that were queued behind the running ones (on: a, b, c ran; d and e did not)", g_on["log"] == ["a", "b", "c"] and g_off["log"] == ["a"], (g_on["log"], g_off["log"]))

    # what the look-ahead may start early and what may stand between: the rules on single statements
    import ast, _runahead as ra
    def stmt(src): return ast.parse(src).body[0]
    for src, want in (('s = scenario("a", n=1)', True), ('scenario("a")', True), ('s = fast("a", runs=json.dumps([{"id": 1}]), files=QF(["1"]))', True), ('a, b = inc("x", "y", merge="ok")', True),
                      ('s = scenario("a", reuse=s1)', False), ('s = scenario("a", lockhook=lambda d: 1)', False), ('s = scenario("a", **kw)', False), ('s = scenario("a", side="25")', False),
                      ('s = scenario("a", extra={"X": write_it()})', False), ('s = scenario("a", extra={"X": (y := 2)})', False), ('s = other("a")', False), ('s.x = scenario("a")', False)):
        check(f"candidate: {src} is {'started early' if want else 'not started early'}", ra._candidate(stmt(src)) == want)
    for src, want in (('check("x", s["rc"] == 0 and len(s["gh"]) == 2)', True), ('check("x", lock_free(s), s["out"])', True), ('check("x", subprocess.run(["true"]).returncode == 0)', False),
                      ('FAST = 1', True), ('a, b = "1", "2"', True), ('x = pathlib.Path(_scratch.mkdtemp(prefix="p-"))', True), ('dirs.append(x)', True), ('x.write_text("a")', False), ('x = open(p, "a")', False),
                      ('import json', True), ('def f(): pass', True), ('s = scenario("a", reuse=s1)', True), ('GOT["a"] = 1', False), ('os.environ["A"] = "1"', False),
                      ('for n in ("a", "b"):\n    s = scenario(n)\n    check(n, s["rc"] == 0)', True), ('for n in ("a", "b"):\n    subprocess.run(["true"])', False),
                      ('if p.exists():\n    check("x", 1)', True), ('if p.exists():\n    p.unlink()', False), ('try:\n    pass\nfinally:\n    pass', False), ('with open(p) as f:\n    pass', False)):
        check(f"between: {src.splitlines()[0]} is {'inert' if want else 'a stop'}", ra._inert(stmt(src)) == want)
    print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
    sys.exit(1 if fails else 0)


_parts.main(__file__, "suite_guards", [("isolated_home", part_isolated_home, []), ("private_uv_env", part_private_uv_env, []), ("midnight", part_midnight, []), ("runahead", part_runahead, [])])
