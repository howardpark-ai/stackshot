"""Scenario test for the board health check over every board of the registry (health/all_boards.py, health/health.py, health/run.py's gates): a registry with the main board and made-up boards in a temp
folder, one process of its own per board (replaced here by a recorder, except once for real), no model call, no network.

  1  the loop: the main board, then each folder of boards_dir by name, one after the other; one board that fails does not stop the next; a board made later is in the next run; a client-only board is skipped
  2  the child of a board: its own STACKSHOT_CONFIG, the main board's config named in STACKSHOT_MAIN_CONFIG for every board, the program `stackshot.health.run`
  3  the verb: --dry-run runs nothing, a bad argument is exit 2, a failed board is named once and the exit is 0, an unreadable board list or an empty one is exit 1, an unreadable board folder is named
     while the others run
  4  a board with `[health] mode = "off"` is run for real as a child and says so, exit 0
  5  the gates of one board's run: a read-only copy, a paused board and a stall pass that is off do nothing; shadow journals and writes nothing
  6  the program table: `health` is a server program and the dispatcher knows boards, run and forget

    tests/run-suite board_health_all_boards        → exit 0 / 1"""
import io, json, os, pathlib, re, subprocess, sys, logging, contextlib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="bhealth-all-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None); os.environ.pop("STACKSHOT_MAIN_CONFIG", None)
for d in ("home", "store/g", "fleet/a", "state", "brain/projects", "touch"): (T / d).mkdir(parents=True)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
try:
    from stackshot.health import all_boards as AB, health as HD, run as RUN
    from stackshot.core import config as _cfg
    from stackshot import cli
except ImportError as e:
    print(f"FAIL the health package is missing: {e}"); sys.exit(1)
_cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards")
bd = T / "boards"
def board(name, extra=""):
    (bd / name / "store").mkdir(parents=True); (bd / name / "state").mkdir()
    (bd / name / "stackshot.toml").write_text(f'[paths]\nstore = "{bd / name / "store"}"\nstate = "{bd / name / "state"}"\n{extra}')
for n in ("beta", "alpha"): board(n)

# ---- 1. the loop
seen = []
def fake(b): seen.append(b.name); return (1, "boom") if b.name == "alpha" else (0, f"ok {b.name}")
got = AB.run(fake)
check("1 the main board then every board of the folder by name, one after the other; a failing board does not stop the next", [n for n, _c, _t in got] == ["main", "alpha", "beta"] and seen == ["main", "alpha", "beta"] and [c for _n, c, _t in got] == [0, 1, 0], got)
board("gamma")
check("1 a board made after the unit was installed is in the next run", [n for n, _c, _t in AB.run(lambda b: (0, ""))] == ["main", "alpha", "beta", "gamma"])
def boom(b):
    if b.name == "beta": raise RuntimeError("it broke")
    return (0, "ok")
got = AB.run(boom)
check("1 a runner that raises is that board's failure only", [n for n, _c, _t in got] == ["main", "alpha", "beta", "gamma"] and got[2][1] is None and "it broke" in got[2][2] and got[3][1] == 0, got)
class _B:  # a client-only copy: no store, no state
    name, config, store, state, main = "copy", "", None, None, False
got = AB.run(lambda b: 1 / 0, boards=[_B()])
check("1 a board with no server of its own here is skipped and its run is never started", got == [("copy", 0, "skipped: no server of its own on this machine")], got)

# ---- 2. the child
boards_ = AB._boards.listing()[0]
cmd_m, env_m = AB._child(boards_[0]); cmd_a, env_a = AB._child([b for b in boards_ if b.name == "alpha"][0])
check("2 the child runs stackshot.health.run", cmd_a[1:] == ["-m", "stackshot.health.run"] and cmd_m[1:] == ["-m", "stackshot.health.run"], cmd_a)
check("2 a board's child has its own config; the main board's keeps the environment's", env_a["STACKSHOT_CONFIG"] == str(bd / "alpha" / "stackshot.toml") and env_m.get("STACKSHOT_CONFIG") == os.environ["STACKSHOT_CONFIG"], (env_a.get("STACKSHOT_CONFIG"), env_m.get("STACKSHOT_CONFIG")))
check("2 every child is told the main board's config (where the main operator is read from)", env_a["STACKSHOT_MAIN_CONFIG"] == os.environ["STACKSHOT_CONFIG"] == env_m["STACKSHOT_MAIN_CONFIG"], (env_a.get("STACKSHOT_MAIN_CONFIG"),))

# ---- 3. the verb
def run_main(argv):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        rc = AB.main(argv)
    return rc, o.getvalue(), e.getvalue()
check("3 --dry-run lists every board and runs nothing", [n for n, _c, _t in AB.run(lambda b: 1 / 0, dry=True)] == ["main", "alpha", "beta", "gamma"])
check("3 a bad argument is a usage error (exit 2)", run_main(["--wat"])[0] == 2)
real_one, real_listing = AB._run_one, AB._boards.listing
AB._run_one = lambda b: {"alpha": (1, "boom"), "beta": (None, "no answer in 1500 seconds")}.get(b.name, (0, f"ok {b.name}"))
rc, o, e = run_main([])
check("3 a failed board and a timed-out board are each named once; the exit is 0; the last line counts them", rc == 0 and e.count("board alpha FAILED") == 1 and e.count("board beta FAILED") == 1 and "4 boards run, 2 ok, 2 failed (alpha, beta)" in o, (rc, o, e))
AB._boards.listing = lambda *a, **k: (real_listing()[0], [("broken", "bad toml")])
rc, o, e = run_main([])
check("3 an unreadable board folder is named while the others run", rc == 0 and "board broken not checked, it cannot be read: bad toml" in e and "board gamma: ok gamma" in o, (rc, o, e))
def unreadable(*a, **k): raise OSError("registry unreadable")
AB._boards.listing = unreadable; rc1, _o, e1 = run_main([])
AB._boards.listing = lambda *a, **k: ([], [("x", "bad toml")]); rc2, _o, _e = run_main([])
AB._run_one, AB._boards.listing = real_one, real_listing
check("3 a board list that cannot be read, or holds no board, is exit 1", rc1 == 1 and "cannot be read" in e1 and rc2 == 1, (rc1, rc2, e1))

# ---- 4. a board with mode off, run for real as a child
board("quiet", '[health]\nmode = "off"\n')
b_ = [b for b in AB._boards.listing()[0] if b.name == "quiet"][0]
cmd, env = AB._child(b_); env["HOME"] = str(T / "home")
env["STACKSHOT_CONFIG"] = str(T / "stackshot.toml").replace("stackshot.toml", "stackshot.toml")
off_toml, n_ = re.subn(r'(?ms)^(\[health\][^\n]*\n(?:[^\[]*?\n)?)mode = "[a-z]*"', r'\g<1>mode = "off"', toml, count=1); assert n_ == 1
(T / "off.toml").write_text(off_toml, encoding="utf-8"); env["STACKSHOT_CONFIG"] = str(T / "off.toml")
p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300, cwd=STACK)
check("4 a board with mode off: its run says so and exits 0, with nothing written", p.returncode == 0 and "[health] mode is off" in p.stdout and not (T / "state/health.json").exists(), (p.returncode, p.stdout, p.stderr[-400:]))

# ---- 5. the gates of one board's run
from stackshot.core import readonly as _ro
from stackshot.service import handoff as _handoff, stall as _stall
from stackshot.web import server as _server      # noqa: F401  — the hook tables
now = 1_800_000_000.0
item = {"id": "1", "subject": "[home] x", "description": "- a\n- b\n- c", "status": "open", "metadata": {"mover": "builder-a", "needs": ["builder-a"], "next": "builder-a: go", "state": "doing", "last_progress": {"at": now - 7200, "kind": "step_done", "what": "x"}}}
items = {"g1": item}
(T / "state/health.json").write_text(json.dumps({"_pass": {"since": now - 90000}, "_seen": {"g1": {"mover": "builder-a", "since": now - 80000}}}))
real = (_ro.is_read_only, _handoff.handoff_paused, _stall.stall_on)
def tk(**kw):
    with contextlib.redirect_stderr(io.StringIO()) as e:
        out = RUN.tick(now=now, items=items, opts=RUN.Opts(runner=lambda m: (_ for _ in ()).throw(AssertionError("a model call")), **kw))
    out["log"] = e.getvalue(); return out
_ro.is_read_only = lambda: True; _handoff.handoff_paused = lambda: False; _stall.stall_on = lambda n=None: True
check("5 a read-only copy does nothing", tk(mode="on", judge="model")["skipped"] == "a read-only copy")
_ro.is_read_only = lambda: False; _handoff.handoff_paused = lambda: True
check("5 a paused board does nothing", "paused" in tk(mode="on", judge="model")["skipped"])
_handoff.handoff_paused = lambda: False; _stall.stall_on = lambda n=None: False
check("5 a stall pass that is off or paused does nothing", "stall" in tk(mode="on", judge="model")["skipped"])
_stall.stall_on = lambda n=None: True
before = (T / "state/health.json").read_text()
out = tk(mode="shadow", judge="code")
check("5 shadow finds the item, says what it would do, and writes and sends nothing", out["A"] == 1 and "would" in out["log"] and not out["woke"] and (T / "state/health.json").read_text() == before and not (T / "state/health").exists(), (out, ))
_ro.is_read_only, _handoff.handoff_paused, _stall.stall_on = real

# ---- 6. the programs
check("6 `health` is a server program of the command line", "health" in cli.PROGRAMS and "health" in cli.SERVER_PROGRAMS, None)
check("6 the dispatcher has boards, run and forget", all(w in open(HD.__file__, encoding="utf-8").read() for w in ("boards", "run", "forget")), None)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
