"""Scenario test for the writers that replace a file through core/atomic.py: each keeps its bytes, its temporary file's name and what a failed write leaves behind.
anchors/event_log.save_offset, anchors/groundskeeper._write_file, core/runner_files._write, projects/project_registry._roles_sync and _roster_sync.
A scratch folder and stand-ins for what the two syncs build from; no live store, no network, no server.

    tests/run-suite atomic_writers        → exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, threading, types

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

from stackshot.anchors import anchors, event_log, groundskeeper
from stackshot.core import boards, runner_files
from stackshot.fleet import renamed_agents
from stackshot.projects import project_registry, projects
from stackshot.registry import agents

fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:900]}")

def raised(f):
    """the exception `f()` raised, None when it returned"""
    try: f()
    except BaseException as e: return e
    return None

T = pathlib.Path(_scratch.mkdtemp(prefix="atomic-writers-"))
def names(d): return sorted(p.name for p in d.iterdir())

real_replace = os.replace
moves = []
def noted(a, b):
    moves.append((pathlib.Path(a).name, pathlib.Path(b).name)); real_replace(a, b)
def broken(a, b):
    moves.append((pathlib.Path(a).name, pathlib.Path(b).name)); raise OSError("no move")

@contextlib.contextmanager
def replacing(fn):
    moves.clear(); os.replace = fn
    try:
        with contextlib.redirect_stderr(io.StringIO()): yield
    finally: os.replace = real_replace

# ---- event_log.save_offset
d = T / "offset"; p = d / "event-activity.json"
event_log.offset_path = lambda: p
with replacing(noted): ok = event_log.save_offset(7)
check("save_offset: kept, through <stem>.tmp", ok is True and p.read_bytes() == b'{"offset": 7}\n' and moves == [("event-activity.tmp", p.name)] and names(d) == [p.name], (ok, moves, names(d)))
with replacing(broken): ok = event_log.save_offset(9)
check("save_offset: a failed move reads False, keeps the old offset and leaves the temporary file", ok is False and p.read_bytes() == b'{"offset": 7}\n' and names(d) == [p.name, "event-activity.tmp"], (ok, names(d)))
with replacing(noted): ok = event_log.save_offset("x")
check("save_offset: a value that is no number reads False and moves nothing", ok is False and moves == [], (ok, moves))

# ---- groundskeeper._write_file
d = T / "keeper/deep"; p = d / "mark"
with replacing(noted): groundskeeper._write_file(p, "é\n")
check("_write_file: the folder is made, utf-8, through .<name>.tmp", p.read_bytes() == "é\n".encode() and moves == [(".mark.tmp", "mark")] and names(d) == ["mark"], (moves, names(d)))
with replacing(broken): e = raised(lambda: groundskeeper._write_file(p, "new\n"))
check("_write_file: a failed move raises, keeps the old file and leaves the temporary one", isinstance(e, OSError) and p.read_bytes() == "é\n".encode() and names(d) == [".mark.tmp", "mark"], (e, names(d)))

# ---- runner_files._write
d = T / "runner"
runner_files._path = lambda name: d / name
tmp_name = f".wake.{os.getpid()}.{threading.get_ident()}.tmp"
with replacing(noted): ok = runner_files._write("wake", "1 2 3\n")
check("_write: written, through .<name>.<pid>.<thread>.tmp", ok is True and (d / "wake").read_bytes() == b"1 2 3\n" and moves == [(tmp_name, "wake")] and names(d) == ["wake"], (ok, moves, names(d)))
with replacing(broken): ok = runner_files._write("wake", "new\n")
check("_write: a failed move reads False, keeps the old file and no temporary one", ok is False and (d / "wake").read_bytes() == b"1 2 3\n" and names(d) == ["wake"], (ok, names(d)))
with replacing(noted): ok = runner_files._write("wake", 5)
check("_write: a text of the wrong type reads False, keeps the old file and no temporary one", ok is False and moves == [] and names(d) == ["wake"], (ok, moves, names(d)))

# ---- project_registry._roles_sync
d = T / "roles"
project_registry.ROLES = d / "roles.json"; project_registry.ROLES_OWN = d / "roles-own.json"
anchors.registry = lambda: {"a": 1}
anchors.sala_rows = lambda: None
anchors.file_roles = lambda *a: {"é": {"front": True}}
anchors.role_ids = lambda s: {}
anchors.ids_of = lambda rows: {}
renamed_agents.renames_of = lambda rows: {}
renamed_agents.sweep = lambda *a: None
project_registry.roster_build = lambda **kw: None
boards.other_rosters = lambda now: {}
boards.other_roles = lambda now: ({}, {})
roles = '{\n "generated": "1970-01-01T00:16:40Z",\n "sessions": {\n  "é": {\n   "front": true\n  }\n }\n}'.encode()
with replacing(noted): ok = project_registry._roles_sync(now=1000.0)
check("_roles_sync: both files, through their own temporary names, merged file first", ok is True and project_registry.ROLES.read_bytes() == roles and project_registry.ROLES_OWN.read_bytes() == roles
      and moves == [(".roles.json.tmp", "roles.json"), (".roles-own.json.tmp", "roles-own.json")] and names(d) == ["roles-own.json", "roles.json"], (ok, moves, names(d)))
project_registry.ROLES.write_text("{", encoding="utf-8")
with replacing(broken): e = raised(lambda: project_registry._roles_sync(now=1000.0))
check("_roles_sync: a torn file is rewritten; a failed move raises and leaves the temporary file", isinstance(e, OSError) and project_registry.ROLES.read_bytes() == b"{"
      and names(d) == [".roles.json.tmp", "roles-own.json", "roles.json"], (e, names(d)))

# ---- project_registry._roster_sync
d = T / "roster"
project_registry.ROSTER = d / "roster.json"
project_registry.roster_build = lambda: types.SimpleNamespace(entries={"é": 1}, projects={}, to_json=lambda: {"entries": {"é": 1}})
agents.check = lambda *a: None
projects.record_path = lambda: T / "no-record.json"
roster = '{\n "entries": {\n  "é": 1\n },\n "generated": "1970-01-01T00:16:40Z"\n}'.encode()
with replacing(noted): ok = project_registry._roster_sync(now=1000.0)
check("_roster_sync: written, through .roster.json.tmp", ok is True and project_registry.ROSTER.read_bytes() == roster and moves == [(".roster.json.tmp", "roster.json")] and names(d) == ["roster.json"], (ok, moves, names(d)))
project_registry.ROSTER.write_text("[1]", encoding="utf-8")
with replacing(broken): e = raised(lambda: project_registry._roster_sync(now=1000.0))
check("_roster_sync: a file of the wrong type is rewritten; a failed move raises and leaves no temporary file", isinstance(e, OSError) and project_registry.ROSTER.read_bytes() == b"[1]" and names(d) == ["roster.json"], (e, names(d)))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
