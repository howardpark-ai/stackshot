"""Scenario test for the per-board units: every board of [board_create] boards_dir has its own minute runner and puller unit, `install.sh units` makes them from the boards folder (so a board
created later gets them at the next install, with no change to any code), and tools/unit_freshness.py notices a board's unit that is missing, down or left behind.

No real systemd: HOME is a temp folder and systemctl, loginctl and sudo are stubs. The units' files are real: install.sh renders them from units/stackshot-minute.service.in and
units/stackshot-puller.service.in.

Covers:
  * core/boards.py board_units(): a board with a stackshot.toml and no [runner] process = "inline" has `stackshot-minute-<board>.service`; a board with a puller/stackshot.toml has
    `stackshot-puller-<board>.service`; a board made later is listed with no code change; a board that asks for the inline runner, or only pulls, has no minute unit; the main board has neither;
  * install.sh units: the main board's two units are as before; each board's unit is installed with that board's own config and ordered after that board's server; a second run changes nothing; a board added
    after the first run gets its two units at the second;
  * unit_freshness: a board's unit systemd does not know is `unit_missing` (also for a board added after), one that is failed is `unit_down`, a runner older than the main server unit by over the window is
    `unit_stale`, a puller is never stale for its age, a unit in the window is left alone, and the findings are said and sent once by run().

    tests/run-suite board_units        -> exit 0 / 1"""
import os, pathlib, re, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)

T = pathlib.Path(_scratch.mkdtemp(prefix="boardunits-"))      # locked while it runs, removed when the run ends (pass or fail)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


# ---------------------------------------------------------------- stubs
(T / "bin").mkdir()
(T / "bin/sudo").write_text(f"#!/bin/sh\ntouch {T}/sudo-called\nexit 1\n")
(T / "bin/loginctl").write_text('#!/bin/sh\ncase "$*" in show-user*) echo yes ;; esac\nexit 0\n')
(T / "bin/systemctl").write_text(f'#!/bin/sh\necho "$*" >> {T}/systemctl.log\ncase "$*" in *is-active*) echo inactive; exit 3 ;; *is-enabled*) exit 1 ;; esac\nexit 0\n')
for n in ("sudo", "loginctl", "systemctl"): (T / "bin" / n).chmod(0o755)

BOARDS = T / "boards"; BOARDS.mkdir()
(T / "store").mkdir(); (T / "state").mkdir()


def make_board(name, runner="", puller=True, server=True):
    """A board folder as board-create / a puller box leaves it: stackshot.toml (own store and state) and/or puller/stackshot.toml."""
    d = BOARDS / name; d.mkdir()
    if server:
        (d / "store").mkdir(); (d / "state").mkdir()
        (d / "stackshot.toml").write_text(f'[paths]\nstore = "{d}/store"\nstate = "{d}/state"\n' + (f'[runner]\nprocess = "{runner}"\n' if runner else ""), encoding="utf-8")
    if puller:
        (d / "puller").mkdir(); (d / "puller/stackshot.toml").write_text(f'[paths]\nsecrets = "{d}/secrets"\n[client]\nurl = "http://127.0.0.1:1"\n', encoding="utf-8")


toml = _instance.apply(_instance.base_toml())
toml, n = re.subn(r'(?m)^session_links = ".*"', 'session_links = ""', toml, count=1); assert n == 1
toml = re.sub(r'(?m)^process = "inline"', 'process = "unit"', toml, count=1)      # the main board asks for its runner as a unit, so install.sh makes the minute units at all
toml = re.sub(r'(?m)^store = ".*"', f'store = "{T}/store"', toml, count=1)
toml = re.sub(r'(?m)^state = ".*"', f'state = "{T}/state"', toml, count=1)
toml += f'\n[board_create]\nboards_dir = "{BOARDS}"\n'
CFG = T / "main.toml"; CFG.write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CFG)
for k in ("BOARD_MCP_CONFIG",): os.environ.pop(k, None)

from stackshot.core import boards
from stackshot.tools import unit_freshness as UF

# ---------------------------------------------------------------- 1. the list
make_board("beta")                                  # a board with its own server and a puller config
make_board("gamma", server=False)                   # a box that only pulls this board's notices
make_board("delta", runner="inline")                # a board whose server runs the runner itself
rows, skipped = boards.board_units()
got = {(b, k, u) for b, k, u, _c in rows}
check("board_units: a board with a server gets a minute runner and a puller", {("beta", "minute", "stackshot-minute-beta.service"), ("beta", "puller", "stackshot-puller-beta.service")} <= got, rows)
check("board_units: a board that only pulls has a puller and no runner", ("gamma", "puller", "stackshot-puller-gamma.service") in got and not any(b == "gamma" and k == "minute" for b, k, _u in got), rows)
check("board_units: a board whose runner is inline has no minute unit but still its puller", ("delta", "puller", "stackshot-puller-delta.service") in got and not any(b == "delta" and k == "minute" for b, k, _u in got), rows)
check("board_units: the main board is not listed", not any(b == "main" for b, _k, _u in got), rows)
check("board_units: the unit's config is the board's own file", {(b, k): c for b, k, u, c in rows}[("beta", "minute")] == str(BOARDS / "beta/stackshot.toml") and {(b, k): c for b, k, u, c in rows}[("beta", "puller")] == str(BOARDS / "beta/puller/stackshot.toml"), rows)
make_board("zeta")                                  # a board made later: no code changes
rows2, _ = boards.board_units()
check("board_units: a board made later is listed with both units", {("zeta", "minute", "stackshot-minute-zeta.service"), ("zeta", "puller", "stackshot-puller-zeta.service")} <= {(b, k, u) for b, k, u, _c in rows2}, rows2)

# ---------------------------------------------------------------- 2. install.sh units
ENV = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG")}
ENV.update({"PATH": f"{T}/bin:" + os.environ.get("PATH", ""), "STACKSHOT_SYSTEM_UNIT_DIR": str(T / "etc-systemd"), "UV_PROJECT_ENVIRONMENT": str(T / "uv-env")}); ENV.pop("VIRTUAL_ENV", None)
HOME = T / "home"; UD = HOME / ".config/systemd/user"


def units(*extra):
    (T / "systemctl.log").unlink(missing_ok=True)
    r = subprocess.run([os.path.join(STACK, "install.sh"), "units", "--config", str(CFG), *extra], capture_output=True, text=True, env={**ENV, "HOME": str(HOME)}, stdin=subprocess.DEVNULL, timeout=240)
    return r.returncode, r.stdout + r.stderr, (T / "systemctl.log").read_text().splitlines() if (T / "systemctl.log").exists() else []


# the second run is on the folder as the first left it, plus a board made in between
shutil_zeta = BOARDS / "zeta"; moved = T / "zeta-held"; shutil_zeta.rename(moved)
UD.mkdir(parents=True); (UD / "beta-tunnel.service").write_text("[Service]\nExecStart=/bin/true\n")      # this host's own ssh tunnel unit for beta (a board reached through a tunnel); the other boards have none
rc, out, calls = units()
check("units: ran", rc == 0, (rc, out[-900:]))
read = lambda n: (UD / n).read_text() if (UD / n).is_file() else ""
check("units: the main board's two units are installed as before", "STACKSHOT_CONFIG=" + str(CFG) in read("stackshot-minute.service") and "After=stackshot.service" in read("stackshot-minute.service") and (UD / "stackshot-puller.service").is_file(), out[-600:])
m = read("stackshot-minute-beta.service")
check("units: beta's runner is installed with beta's own config, ordered after beta's server", f"STACKSHOT_CONFIG={BOARDS}/beta/stackshot.toml" in m and "After=stackshot-board-beta.service" in m and "ReloadPropagatedFrom=stackshot-board-beta.service" in m and "of the board beta" in m, m[:900])
p = read("stackshot-puller-beta.service")
check("units: beta's puller runs with beta's puller config", f"STACKSHOT_CONFIG={BOARDS}/beta/puller/stackshot.toml" in p and "of the board beta" in p, p[:600])
check("units: a tunnel unit of the host is kept as a dependency of that board's puller", "After=network-online.target beta-tunnel.service\n" in p and "Requires=beta-tunnel.service\n" in p, p[:700])
check("units: no tunnel unit, no tunnel line (another board, the main puller, a runner)", not any("tunnel" in l.split("#")[0] for l in (read("stackshot-puller-gamma.service") + read("stackshot-puller.service") + m).splitlines())
      and "After=network-online.target\n" in read("stackshot-puller-gamma.service") and "\n\n[Service]" in read("stackshot-puller-gamma.service"), read("stackshot-puller-gamma.service")[:700])
check("units: gamma (pull only) has a puller and no runner", (UD / "stackshot-puller-gamma.service").is_file() and not (UD / "stackshot-minute-gamma.service").exists(), sorted(x.name for x in UD.iterdir()))
check("units: delta (inline runner) has a puller and no runner", (UD / "stackshot-puller-delta.service").is_file() and not (UD / "stackshot-minute-delta.service").exists(), sorted(x.name for x in UD.iterdir()))
check("units: no placeholder is left in a board's unit", "@" not in "".join(l.split("#")[0] for l in (m + p).splitlines()), m + p)
installed = [x.name for d in (UD, T / "etc-systemd") if d.is_dir() for x in d.iterdir()]
check("units: the deploy unit (units/stackshot-deploy.service.in, set up by hand) is neither installed nor started or enabled", installed and not any("stackshot-deploy" in x for x in installed + calls), (installed, calls))
check("units: the board units are enabled", any("enable" in c and "stackshot-minute-beta.service" in c for c in calls) and any("enable" in c and "stackshot-puller-gamma.service" in c for c in calls), calls)
rc, out, calls = units()
check("units, a second run: every board unit is unchanged", rc == 0 and "stackshot-puller-beta.service: unchanged" in out and "stackshot-minute-beta.service: unchanged" in out and "stackshot-puller-gamma.service: unchanged" in out and "installed" not in out, out[-900:])
moved.rename(BOARDS / "zeta")                       # a board made after the last install
check("a board made after the last install has no unit yet", not (UD / "stackshot-minute-zeta.service").exists())
rc, out, calls = units()
check("units, after a board was added: its runner and its puller appear on their own", rc == 0 and (UD / "stackshot-minute-zeta.service").is_file() and (UD / "stackshot-puller-zeta.service").is_file()
      and "STACKSHOT_CONFIG=" + str(BOARDS / "zeta/stackshot.toml") in read("stackshot-minute-zeta.service"), (rc, out[-900:]))
(UD / "gamma-tunnel.service").write_text("[Service]\nExecStart=/bin/true\n")      # a tunnel unit that came after the first install: the next run puts the lines in, and the one after says unchanged
rc, out, calls = units()
check("units: a tunnel unit made later reaches that board's puller on the next run", rc == 0 and "stackshot-puller-gamma.service: installed" in out and "Requires=gamma-tunnel.service\n" in read("stackshot-puller-gamma.service")
      and "stackshot-puller-beta.service: unchanged" in out, out[-900:])
rc, out, calls = units()
check("units: and the run after that is unchanged", rc == 0 and "installed" not in out and "stackshot-puller-gamma.service: unchanged" in out, out[-900:])
rc, out, calls = units("--restart")
check("units --restart with nothing changed restarts no board unit", rc == 0 and not any("restart" in c and "-zeta" in c for c in calls), calls)
(BOARDS / "beta/stackshot.toml").write_text((BOARDS / "beta/stackshot.toml").read_text() + "\n# touched\n")
check("a board's config change is not a unit change", units()[0] == 0 and "stackshot-minute-beta.service: unchanged" in units()[1])

# ---------------------------------------------------------------- 3. the freshness check
expected = UF.real_expected("unit", False)
check("real_expected is the boards' own list", {(b, k, u) for b, k, u in expected} == {(b, k, u) for b, k, u, _c in boards.board_units()[0]}, expected)
for why, rp, sb in (("the main board's runner is inline", "inline", False), ("the host is a read-only standby", "unit", True)):
    ex = UF.real_expected(rp, sb)       # install.sh makes no minute unit there, so none can be missing; the pullers are still made
    check(f"real_expected: {why}: no runner is expected, every puller is", ex and not any(k == "minute" for _b, k, _u in ex) and {u for _b, k, u in ex} == {u for _b, k, u, _c in boards.board_units()[0] if k == "puller"}, ex)
    f, _ = UF.judge_board_units(ex, lambda u: ("loaded", "active", 3 * UF.WINDOW_S) if "puller" in u else ("not-found", "inactive", None), main_age=3 * UF.WINDOW_S)
    check(f"freshness: {why}: a board folder with no runner unit is not unit_missing", f == [], [x.line for x in f])
os.environ.pop("STACKSHOT_READ_ONLY", None)
sh = {"Environment": "A=1 STACKSHOT_READ_ONLY=1", "EnvironmentFiles": ""}
check("read_only_standby: the server unit's Environment= says 1", UF.read_only_standby(lambda n, p: sh[p]), None)
envf = T / "ro.env"; envf.write_text("X=1\nSTACKSHOT_READ_ONLY=1\n")
check("read_only_standby: an EnvironmentFile says 1", UF.read_only_standby(lambda n, p: {"Environment": "", "EnvironmentFiles": f"{envf} (ignore_errors=no)"}[p]), None)
envf.write_text("STACKSHOT_READ_ONLY=0\n")
check("read_only_standby: the file's last line wins over Environment=", not UF.read_only_standby(lambda n, p: {"Environment": "STACKSHOT_READ_ONLY=1", "EnvironmentFiles": f"{envf} (ignore_errors=no)"}[p]), None)
check("read_only_standby: nothing set is not a standby", not UF.read_only_standby(lambda n, p: ""), None)
WIN = UF.WINDOW_S
ST: dict[str, tuple[str, str, float | None]] = {}      # unit -> (LoadState, ActiveState, age)
for _b, _k, u in expected: ST[u] = ("loaded", "active", 3 * WIN)
state = lambda u: ST.get(u, ("not-found", "inactive", None))
f, fresh = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: every board's units running and as old as the main server: nothing found", f == [] and fresh == len(expected), (f, fresh))
ST2 = dict(ST); ST.pop("stackshot-minute-zeta.service")
f, fresh = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: a board's runner that is not installed is unit_missing", [x.line for x in f] == ["unit_missing unit=stackshot-minute-zeta.service board=zeta why=not_installed"], [x.line for x in f])
ST.update(ST2); ST["stackshot-puller-gamma.service"] = ("loaded", "failed", None)
f, _ = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: a failed puller is unit_down", [x.line for x in f] == ["unit_down unit=stackshot-puller-gamma.service board=gamma state=failed"], [x.line for x in f])
ST.update(ST2); ST["stackshot-minute-beta.service"] = ("loaded", "active", 3 * WIN + 10 * WIN)
f, _ = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: a runner that entered active long before the main server did is unit_stale", [x.line for x in f] == ["unit_stale unit=stackshot-minute-beta.service board=beta why=older_than_stackshot.service"], [x.line for x in f])
ST["stackshot-puller-beta.service"] = ("loaded", "active", 99 * WIN)
f, _ = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: an old puller is never stale (it reloads its own code)", all("puller" not in x.unit for x in f), [x.line for x in f])
ST["stackshot-minute-beta.service"] = ("loaded", "active", WIN / 2)
f, _ = UF.judge_board_units(expected, state, main_age=3 * WIN)
check("freshness: a runner inside its window is left alone", f == [], [x.line for x in f])
f, _ = UF.judge_board_units(expected, lambda u: ("not-found", "inactive", None), main_age=None)
check("freshness: with no unit installed every expected one is missing", len(f) == len(expected) and {x.kind for x in f} == {"missing"}, [x.line for x in f])

said: list[str] = []; sent: list[str] = []
rc = UF.run(live="a" * 40, units=[], fetch=lambda u: "", ancestor=lambda a, b: None, state=T / "fresh-state.json", notify=sent.append, say=said.append, now=1e9,
            board_findings=UF.judge_board_units(expected, lambda u: ("not-found", "inactive", None), None))
check("run: a board's missing unit makes the run fail, is said, and is sent once each", rc == 1 and len(said) == len(expected) and len(sent) == len(expected), (rc, said, sent))
said.clear(); sent.clear()
rc = UF.run(live="a" * 40, units=[], fetch=lambda u: "", ancestor=lambda a, b: None, state=T / "fresh-state.json", notify=sent.append, say=said.append, now=1e9 + 60,
            board_findings=UF.judge_board_units(expected, lambda u: ("not-found", "inactive", None), None))
check("run: the second run says it again and sends nothing", rc == 1 and len(said) == len(expected) and sent == [], (said, sent))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
