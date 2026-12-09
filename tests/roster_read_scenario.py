"""Scenario test: projects/roster_read.py (S2a of the board-boundaries migration), fixture data, no sala, no network.

  1  fallback   the roster has no front for the project: the caller's page-list answer is returned and exactly one stderr line `roster fallback: <reader> <project key>` is written
  2  answers    the roster has a front: its names are returned, the fallback is not called, no line is written
  3  raises     the roster path raises (the loader, or the roster's own call): fallback answer, one line, the exception class name after the key; the fallback's own error is not swallowed
  4  sink       the line goes to stderr by default (print to sys.stderr); a sink that fails costs the caller nothing
  5  loader     load_roster() is the board's roster from project_registry.roster_build, and answers per project on a two-board fixture (a project of the other board is the fallback with a line naming it, never the roster at hand's answer)

    tests/run-suite roster_read   → exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rosterread-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for d in ("store", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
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
from stackshot.projects import roster_read as RD
from stackshot.projects import project_registry as PR

ALPHA, GAMMA = ("prj_%08x" % n for n in (0x2ab00001, 0x2ab00002))        # fixture ids of the real shape, made up
def ag(front, mandate="x"): return {"front": front, "mandate_line": mandate}
RECORD = {ALPHA: {"name": "lab-alpha", "page": "projects/alpha", "agents": {"lab-front-1": ag(True, "front"), "lab-helper-1": ag(False, "helps")}},
          GAMMA: {"name": "lab-gamma", "page": "projects/gamma", "agents": {"lab-helper-2": ag(False, "helps")}}}
PAGES = {"projects/alpha": {"agents": {"lab-front-1": "front"}, "back_agents": {}}, "projects/gamma": {"agents": {}, "back_agents": {"lab-helper-2": "helps"}}}
OTHERS = {"other-board": {"other-front-1": {"role": "front", "project": "projects/other"}, "other-bg-1": {"role": "back", "project": "projects/other"}}}
ros = R.build_roster("home", RECORD, PAGES, OTHERS)
lines = []
def sink(line): lines.append(line)
def fb(answer, calls):
    def f(): calls.append(1); return answer
    return f

# ---- 1. fallback
calls = []; del lines[:]
got = RD.front_with_fallback("projects/gamma", fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
check("1: no front in the roster: the page-list answer is returned", got == ["page-front"] and calls == [1], (got, calls))
check("1: exactly one line, naming the reader and the project key", lines == ["roster fallback: lead-test projects/gamma"], lines)
del lines[:]; RD.front_with_fallback("projects/nowhere", fb([], []), "r2", load=lambda: ros, emit=sink); RD.front_with_fallback("projects/nowhere", fb([], []), "r2", load=lambda: ros, emit=sink)
check("1: one line per use of the fallback, a project the roster does not know included", lines == ["roster fallback: r2 projects/nowhere"] * 2, lines)

# ---- 2. the roster answers
calls = []; del lines[:]
got = RD.front_with_fallback("projects/alpha", fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
check("2: a front in the roster is returned, as a list, not the page's", got == ["lab-front-1"] and calls == [], (got, calls))
check("2: no line when the roster answers", lines == [], lines)
got = RD.front_with_fallback(ALPHA, fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
check("2: the permanent id answers too", got == ["lab-front-1"] and lines == [], (got, lines))

# ---- 3. the roster path raises
class Boom(Exception): pass
def bad_load(): raise Boom("no roster")
calls = []; del lines[:]
got = RD.front_with_fallback("projects/alpha", fb(["page-front"], calls), "lead-test", load=bad_load, emit=sink)
check("3: a loader that raises: the fallback answer, no exception", got == ["page-front"] and calls == [1], (got, calls))
check("3: one line, with the exception class name after the key", lines == ["roster fallback: lead-test projects/alpha: Boom"], lines)
class BadRoster:
    board = "home"
    def board_of_project(self, key): return "home"
    def front_of_project(self, key): raise KeyError(key)
del lines[:]
got = RD.front_with_fallback("projects/alpha", fb(["page-front"], []), "r3", load=lambda: BadRoster(), emit=sink)
check("3: a roster whose own call raises is the same", got == ["page-front"] and lines == ["roster fallback: r3 projects/alpha: KeyError"], (got, lines))
def bad_fb(): raise ValueError("the page")
try: RD.front_with_fallback("projects/gamma", bad_fb, "r4", load=lambda: ros, emit=sink); leaked = False
except ValueError: leaked = True
check("3: the fallback's own error reaches the caller (only the roster's faults are swallowed)", leaked)

# ---- 4. the sink
real_stderr = sys.stderr; buf = io.StringIO(); sys.stderr = buf
try: RD.front_with_fallback("projects/gamma", fb(["x"], []), "r5", load=lambda: ros)
finally: sys.stderr = real_stderr
check("4: the default sink writes the one line to stderr", buf.getvalue() == "roster fallback: r5 projects/gamma\n", buf.getvalue())
real_emit = RD.emit; seen = []; RD.emit = seen.append
try: RD.front_with_fallback("projects/gamma", fb(["x"], []), "r6", load=lambda: ros)
finally: RD.emit = real_emit
check("4: a test can replace the module's emit and count the lines", seen == ["roster fallback: r6 projects/gamma"], seen)
def broken_sink(line): raise OSError("stderr closed")
check("4: a sink that fails costs the caller nothing", RD.front_with_fallback("projects/gamma", fb(["x"], []), "r7", load=lambda: ros, emit=broken_sink) == ["x"])

# ---- 5. the loader
real_build = PR.roster_build
PR.roster_build = lambda: real_build(ents=RECORD, pages=PAGES, others=OTHERS, renames={}, board="home")
try:
    loaded = RD.load_roster()
    del lines[:]
    home = RD.front_with_fallback("projects/alpha", fb(["page-front"], []), "r8", emit=sink)
    other = RD.front_with_fallback("projects/other", fb(["page-front"], []), "r8", emit=sink)
    none = RD.front_with_fallback("projects/gamma", fb(["page-front"], []), "r8", emit=sink)
finally: PR.roster_build = real_build
check("5: load_roster is the roster project_registry builds, of this board, with the other board's agents on theirs", isinstance(loaded, R.Roster) and loaded.board == "home"
      and loaded.board_of("other-front-1") == "other-board" and loaded.board_of("lab-front-1") == "home", loaded.board)
check("5: a project of this board is answered from the roster; a project of the other board is never answered from the roster at hand (the fallback, the line ends `: other-board`); a silent one is the fallback", home == ["lab-front-1"] and other == ["page-front"] and lines == ["roster fallback: r8 projects/other: other-board", "roster fallback: r8 projects/gamma"] and none == ["page-front"], (home, other, none, lines))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
