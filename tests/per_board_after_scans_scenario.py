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

    tests/run-suite per_board_after_scans   -> exit 0 / 1"""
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
