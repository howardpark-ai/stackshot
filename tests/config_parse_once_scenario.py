"""Scenario test: a config file is parsed again only when it changed (stackshot/core/config.py _parse), and one `get` or one `update` parses each file at most once and builds the
board roster at most once (web/tools/get.py, service/update.py: the pass memo). Fixture files in a scratch folder, no server socket, no network.

  1  reread    a changed file is read again, one replaced with the old size and mtime too; a changed include is seen though the including file is not touched
  2  copy      what a caller does to a result does not reach the next read
  3  broken    a missing or broken file raises at every read, as before, and reads again once it is mended
  4  get       each config file is parsed at most once and the roster is built once
  5  update    the same for one update write
  6  unread    a roster built while a file could not be read is not kept, and the next one that reads it is

    tests/run-suite config_parse_once        → exit 0 / 1"""
import json, logging, os, pathlib, sys, time, tomllib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="cfgonce-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()), prefixes=True, person=True, require_marks=False, transcripts=("transcripts",))
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts"): (T / d).mkdir(parents=True, exist_ok=True)
NAMES = ("home-front", "team-back", "home-stew")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item 1", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 3600,
                                              "state_updated": now0 - 3600, "confirmed": now0 - 3600, "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}}))
sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.web import server  # noqa: F401  (wires the write's hooks)
from stackshot.core import config as C
from stackshot.projects import roster_read as RR
from stackshot.service import update as update_svc
from stackshot.web.tools import get as get_tool
C.CFG["board_create"] = {"boards_dir": str(T / "boards")}      # one other board, none of this machine

parsed: list[str] = []      # the files config.py itself parsed
_load = tomllib.load
def _counting(f, **kw):
    if sys._getframe(1).f_globals.get("__name__") == C.__name__:
        parsed.append(os.path.realpath(f.name))
    return _load(f, **kw)
tomllib.load = _counting

def settle():      # a file written just now is not kept: wait past that window
    time.sleep(C._PARSED_FRESH_NS / 1e9 + 0.1)

BASE, BOARD = T / "base.toml", T / "board.toml"
BASE.write_text('[t]\nfrom_base = "one"\nlist = ["a"]\n[[t.rows]]\nk = "v"\n', encoding="utf-8")
BOARD.write_text(f'include = "{BASE}"\n[t]\nown = "aaa"\n', encoding="utf-8")
settle()

# ---- 1 reread
first = C.read(BOARD)
parsed.clear()
C.read(BOARD)
check("1 an unchanged file and its include are not parsed again", parsed == [], parsed)
before = os.stat(BOARD)
BOARD.write_text(f'include = "{BASE}"\n[t]\nown = "bbb"\n', encoding="utf-8")
os.utime(BOARD, ns=(before.st_atime_ns, before.st_mtime_ns))
check("1 a rewrite of the same size with the old mtime is read", C.read(BOARD)["t"]["own"] == "bbb", C.read(BOARD)["t"])
new = T / "board.new"
new.write_text(f'include = "{BASE}"\n[t]\nown = "ccc"\n', encoding="utf-8")
os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
os.replace(new, BOARD)
check("1 a file replaced by another is read", C.read(BOARD)["t"]["own"] == "ccc", C.read(BOARD)["t"])
settle()
C.read(BOARD)
BASE.write_text('[t]\nfrom_base = "two"\nlist = ["a"]\n[[t.rows]]\nk = "v"\n', encoding="utf-8")
check("1 a changed include is seen", C.read(BOARD)["t"]["from_base"] == "two", C.read(BOARD)["t"])

# ---- 2 copy
settle()
for _ in range(2):      # the read that parses, then the reads of the kept parse
    got = C.read(BOARD)
    got["t"]["own"] = "changed"; got["t"]["list"].append("b"); got["t"]["rows"][0]["k"] = "changed"; got["added"] = 1
    again = C.read(BOARD)
    check("2 a changed result does not reach the next read", again["t"] == {"from_base": "two", "list": ["a"], "rows": [{"k": "v"}], "own": "ccc"} and "added" not in again, again)

# ---- 3 broken
def raised(p, kind):
    try:
        C.read(p)
    except kind:
        return True
    return False
check("3 a missing file raises", raised(T / "none.toml", FileNotFoundError) and raised(T / "none.toml", FileNotFoundError))
BOARD.write_text("[t\n", encoding="utf-8")
settle()
check("3 a broken file raises at every read", raised(BOARD, tomllib.TOMLDecodeError) and raised(BOARD, tomllib.TOMLDecodeError))
BOARD.write_text("[t]\nown = 'mended'\n", encoding="utf-8")
check("3 a mended file is read", C.read(BOARD)["t"]["own"] == "mended")
BOARD.write_text(f'include = "{BASE}"\n', encoding="utf-8")
BASE.unlink()
check("3 a missing include raises", raised(BOARD, C.IncludeError))

# ---- 4 get, 5 update
builds: list[int] = []
_roster = RR.load_roster
def _counted_roster():
    builds.append(1)
    return _roster()
RR.load_roster = _counted_roster
settle()
for name, call in (("4 get", lambda: get_tool.stackshot_get("a1")), ("5 update", lambda: update_svc._update("a1", draft="Hello", sender="home-front"))):
    C._PARSED.clear(); C._BASES.clear(); parsed.clear(); builds.clear()
    out = call()
    check(f"{name}: answered", bool(out), out)
    check(f"{name}: each config file is parsed at most once", len(parsed) == len(set(parsed)), parsed)
    check(f"{name}: the roster is built at most once", len(builds) <= 1, len(builds))

# ---- 6 unread
import errno
from stackshot.projects import project_registry as PR, projects as PRJ
for d in ("boards/side", "side-store", "side-state"): (T / d).mkdir(parents=True)
(T / "boards/side/stackshot.toml").write_text(f'[paths]\nstore = "{T}/side-store"\nstate = "{T}/side-state"\n', encoding="utf-8")
SIDE = T / "side-store/project-record.json"
SIDE.write_text('{"projects": {}}', encoding="utf-8")
settle()
def fail_on(target, real):
    def read(p, *a, **kw):
        if os.fspath(p) == str(target):
            raise OSError(errno.EIO, "input/output error")
        return real(p, *a, **kw)
    return read
real_read_text = pathlib.Path.read_text
for name, breaking, mending in (
        ("the page registry", lambda: setattr(PRJ, "open", fail_on(PRJ.registry_path(), open)), lambda: delattr(PRJ, "open")),
        ("another board's record", lambda: setattr(pathlib.Path, "read_text", fail_on(SIDE, real_read_text)), lambda: setattr(pathlib.Path, "read_text", real_read_text))):
    PR._HELD = None
    breaking()
    try:
        PR.roster_held()
        check(f"6 {name} unread: the build is not kept", PR._HELD is None)
    finally:
        mending()
    PR.roster_held()
    check(f"6 {name} read again: the build is kept", PR._HELD is not None)

print(f"config_parse_once: {len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
