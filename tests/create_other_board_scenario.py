"""Scenario test for a create or a project change that names a project another board holds (service/gates.py other_board_refusal, core/boards.py live_holder) — fixture data, no live store, no network.

Two boards in one scratch folder: this one (`main-board`, the process's own config, which holds projects/alpha live and projects/moved archived) and `side-board` (a folder of boards_dir with its own
projects-own.json). Covers: a create for a project another board holds live is refused with the board's name, whether this board has the page archived or has none, and for a sub-page of it; a create for this
board's own live project is accepted even when the other board holds the key too; a project nobody holds keeps its old refusal; a retired entry of the other board holds nothing; with no other board
configured nothing changes; a board whose file cannot be read lets the call through (and says so on stderr); an update that sets such a project is refused, one that leaves the project as it is
(an item already filed there) is not.

    uv run tests/create_other_board_scenario.py        → exit 0 / 1"""
from _create_env import *
import contextlib, io
from stackshot.core import config as _cfg

SIDE = T / "boards" / "side-board"
for d in ("store", "state"): (SIDE / d).mkdir(parents=True)
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
OWN = SIDE / "state" / "projects-own.json"
def side(*entries):
    """The other board's own record: (key, retired) rows."""
    OWN.write_text(json.dumps({"projects": {f"prj_0000000{i}": {"id": f"prj_0000000{i}", "key": k, "retired": r} for i, (k, r) in enumerate(entries)}, "by_key": {}}), encoding="utf-8")
def boards_dir(on):
    _cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards") if on else str(T / "no-boards-here")

# this board: alpha live, moved archived (the project went to the other board)
(T / "brain/projects/moved.md").write_text("---\ntitle: Moved\nstatus: archived\nagents:\n  home-front: the front\n---\n\n# Moved\n")
pj = json.loads((T / "store/projects.json").read_text())
pj["pages"]["projects/moved"] = {**pj["pages"]["projects/alpha"], "title": "Moved", "name": "Moved", "status": "archived"}
(T / "store/projects.json").write_text(json.dumps(pj))
BOARD_TEXT = lambda key: f'project {key} is on board side-board: pass board="side-board"'

boards_dir(True); side(("projects/moved", False), ("projects/onlyside", False), ("projects/alpha", False), ("projects/dead", True), ("ops/opsonly", False))
out, e = attempt(lambda: mk(project="projects/moved"))
check("create for a project this board archived and another board holds: refused, naming the board", not created(out) and BOARD_TEXT("projects/moved") in e, e or out[-300:])
n_before = nfiles()
out, e = attempt(lambda: mk(project="moved"))
check("the same by its bare slug: refused the same", BOARD_TEXT("projects/moved") in e, e or out[-300:])
out, e = attempt(lambda: mk(project="projects/onlyside"))
check("create for a project this board has no page for and another board holds: refused, naming the board", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])
out, e = attempt(lambda: mk(project="projects/onlyside/design"))
check("create for a sub-page of such a project: refused, naming the project", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])
out, e = attempt(lambda: mk(project="projects/onlyside.md"))
check("a page key with .md: refused the same, naming the board", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])
out, e = attempt(lambda: mk(project="onlyside/design.md"))
check("a bare sub-page with .md: refused, naming the project (the .md is stripped before the match patterns fill in)", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])
out, e = attempt(lambda: mk(project="opsonly.md"))
check("a bare slug with .md that only a later match pattern (ops/{value}) resolves: refused, naming the page", BOARD_TEXT("ops/opsonly") in e, e or out[-300:])
check("a refused create writes no item", nfiles() == n_before, (n_before, nfiles()))
out, e = attempt(lambda: mk(project="projects/alpha"))
check("create for this board's own live project: accepted, though the other board holds the key too", created(out), e or out[-300:])
out, e = attempt(lambda: mk(project="projects/nowhere"))
check("create for a project no board holds: not the board refusal (its own 'names no page')", "is on board" not in e and "names no page" in e, e or out[-300:])
out, e = attempt(lambda: mk(project="projects/dead"))
check("a project the other board holds only retired: not the board refusal", "is on board" not in e, e or out[-300:])

# an update
item(1, project="projects/alpha"); item(2, project="projects/moved")
out, e = attempt(lambda: upd(1, project="projects/moved"))
check("update that moves an item to a project of another board: refused, naming the board", BOARD_TEXT("projects/moved") in e, e or out[-300:])
check("the refused update changed nothing", rd(1)["metadata"]["project"] == "projects/alpha", rd(1)["metadata"])
out, e = attempt(lambda: upd(2, project="projects/moved", priority="p2"))
check("update that names the project the item is already filed under: not judged", "is on board" not in e, e or out[-300:])
for spelling in ("moved", "projects/moved/", "projects/moved.md", "moved.md"):
    out, e = attempt(lambda: upd(2, project=spelling, priority="p2"))
    check(f"update that names the filed project as {spelling!r}: the same page, not judged", "is on board" not in e, e or out[-300:])
out, e = attempt(lambda: upd(2, priority="p3"))
check("update that leaves the project alone: not judged", "is on board" not in e, e or out[-300:])
out, e = attempt(lambda: upd(1, project="projects/alpha", priority="p2"))
check("update to this board's own project: accepted", not e, e or out[-300:])

# the other board's file cannot be read: fail open, a line on stderr
OWN.write_text("{ not json")
err = io.StringIO()
with contextlib.redirect_stderr(err):
    out, e = attempt(lambda: mk(project="projects/moved"))
check("the other board's record is unreadable: the call goes through (the page here exists, archived)", "is on board" not in e, e or out[-300:])
check("and a line on stderr says the check was not made", "projects-own.json of board side-board" in err.getvalue(), err.getvalue()[-300:])
OWN.unlink()
out, e = attempt(lambda: mk(project="projects/moved"))
check("the other board has no record file: the call goes through", "is on board" not in e, e or out[-300:])

# a record file not rewritten for over an hour is a retired board's: nobody holds the page
import os
side(("projects/onlyside", False))
out, e = attempt(lambda: mk(project="projects/onlyside"))
check("a fresh record file: the page is held, refused", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])
old = time.time() - 3601
os.utime(OWN, (old, old))
out, e = attempt(lambda: mk(project="projects/onlyside"))
check("a record file older than 3600 seconds is skipped: the page is read as not held (its own 'names no page')", "is on board" not in e and "names no page" in e, e or out[-300:])
recent = time.time() - 3500
os.utime(OWN, (recent, recent))
out, e = attempt(lambda: mk(project="projects/onlyside"))
check("a file just under that age still counts", BOARD_TEXT("projects/onlyside") in e, e or out[-300:])

# one board only
side(("projects/moved", False)); boards_dir(False)
out, e = attempt(lambda: mk(project="projects/moved"))
check("no other board configured: no board refusal", "is on board" not in e, e or out[-300:])
finish("create other board scenario")
