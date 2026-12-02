"""Scenario test for the run ledger of tools/move_item.py (docs/access-log.md, *Item moves*): each run writes a `move_start` line and a `move_end` line to the access log, whoever ran it, dry run or apply.
Covers a done move, a dry run (marked as one, nothing moved), a refused run (a bad board; an item the tool refuses), a move that fails halfway (the start line and a failed line, with the items and files
done so far) and a crash that is not a MoveError; no item text, no path and no said text in any line.

    tests/run-suite move_item_log        -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="moveitem-"); T = pathlib.Path(tmp)
BOARDS = T / "boards"
now0 = time.time(); DAY = 86400.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

def board_toml(name, issues=False):
    toml = _instance.apply(_instance.base_toml())
    if issues:
        toml, n = re.subn(r'(?m)^issue_ids = false', 'issue_ids = true', toml); assert n == 1
        toml, n = re.subn(r'(?m)^issues_repo = ""', 'issues_repo = "example-owner/example-board"', toml); assert n == 1
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    b = f"{BOARDS}/{name}"
    for key, val in (("repo", b), ("store", f"{b}/store"), ("markdown", f"{b}/board.md"), ("brain", f"{b}/brain"), ("state", f"{b}/state"), ("secrets", f"{b}/secrets"),
                     ("project_touch", f"{b}/touch"), ("rules", f"{b}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{b}/no-such-root"]', toml); assert n == 1
    toml += f'\n[behind_frontdoor]\nboard_name = "{name}"\n' if "[behind_frontdoor]" not in toml else ""
    return toml

for name in ("alpha", "beta", "gamma"):
    b = BOARDS / name
    for d in ("store/s", "state", "brain/projects", "secrets"): (b / d).mkdir(parents=True)
    (b / "stackshot.toml").write_text(board_toml(name, issues=(name == "gamma")), encoding="utf-8")
    (b / "store/anchors.json").write_text("{}")
    (b / "store/next-id").write_text("1" if name == "alpha" else "39")
    if name == "gamma": (b / "store/g").mkdir()
    (b / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}}}))
os.environ.update(STACKSHOT_CONFIG=str(BOARDS / "alpha/stackshot.toml"), STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
A, B = BOARDS / "alpha", BOARDS / "beta"
# alpha also holds a page beta does not
pj = json.loads((A / "store/projects.json").read_text()); pj["pages"]["projects/only-alpha"] = pj["pages"]["projects/alpha"]; (A / "store/projects.json").write_text(json.dumps(pj))

import logging; logging.disable(logging.INFO)
import move_item as M
from stackshot.web import server
from stackshot.web.tools import get as _wt_get
from stackshot.web.ui import render as _render

DESC = "- A thing\n- It lives here\n- Done when done"
def put(i, status="open", ago=2 * DAY, **meta):
    base = {"project": "projects/alpha", "next": "home-peer: do the thing", "mover": "home-peer", **meta}
    d = {"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - ago, "state_updated": now0 - ago - 60, "confirmed": now0 - ago, "metadata": base}
    (A / f"store/s/{i}.json").write_text(json.dumps(d))
def rd(board, i): return json.loads((board / f"store/s/{i}.json").read_text())
def snap(board): return {str(p.relative_to(board / "store")): p.read_bytes() for p in sorted((board / "store").rglob("*")) if p.is_file()}
def run(*argv):
    buf = io.StringIO(); err = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        rc = M.main(["--boards-dir", str(BOARDS), *argv])
    return rc, buf.getvalue() + err.getvalue()
FB = ["--from-board", "alpha", "--to-board", "beta"]

import stat
ACC = lambda: [json.loads(l) for p in sorted((A / "state/access").glob("*.jsonl")) for l in p.read_text().splitlines()] if (A / "state/access").is_dir() else []
def moves(n0): return [r for r in ACC()[n0:] if r["event"] in ("move_start", "move_end")]
SECRET_SUBJECT = "[home] item 5"
put(1); put(2); put(3); put(5, said=["the owner's exact words, kept"])
put(8); put(9, after=["s8"])                                    # waits on an item that does not move in the same run: refused

# ---- a dry run
n0 = len(ACC()); rc, out = run(*FB, "--item", "1", "--item", "2")
rows = moves(n0)
check("dry: exit 0 and a start and an end line", rc == 0 and [r["event"] for r in rows] == ["move_start", "move_end"], (rc, rows))
s, e = (rows + [{}, {}])[:2]
check("dry: the start line names who, both boards, the count and dry_run true", s.get("actor") and s["detail"]["from"] == "alpha" and s["detail"]["to"] == "beta" and s["detail"]["items_named"] == 2 and s["detail"]["dry_run"] is True, s)
check("dry: the end line is done, marked as a dry run, nothing moved", e["outcome"] == "ok" and e["detail"]["outcome"] == "done" and e["detail"]["dry_run"] is True and e["detail"]["items_moved"] == 0 and e["detail"]["files_written"] == 0, e)

# ---- a done move
n0 = len(ACC()); rc, out = run(*FB, "--item", "1", "--item", "2", "--apply")
rows = moves(n0); s, e = (rows + [{}, {}])[:2]
check("done: exit 0, start then end", rc == 0 and [r["event"] for r in rows] == ["move_start", "move_end"], (rc, out, rows))
check("done: start says apply (dry_run false)", s["detail"]["dry_run"] is False and s["detail"]["items_named"] == 2, s)
check("done: end says done, 2 items, 4 files (a copy and a stub each)", e["detail"]["outcome"] == "done" and e["detail"]["items_moved"] == 2 and e["detail"]["files_written"] == 4 and e["detail"]["exit"] == 0 and "error_class" not in e["detail"], e)

# ---- a refused run: a board that is not there
n0 = len(ACC()); rc, out = run("--from-board", "alpha", "--to-board", "nope", "--item", "3", "--apply")
rows = moves(n0); s, e = (rows + [{}, {}])[:2]
check("refused run: exit 2, start then a refused end with the error class only", rc == 2 and len(rows) == 2 and e["outcome"] == "refused" and e["detail"]["outcome"] == "refused" and e["detail"]["error_class"] == "MoveError" and e["detail"]["items_moved"] == 0, (rc, rows))
check("refused run: the start line holds the name the operator typed", s["detail"]["to"] == "nope", s)
# ---- an item the tool refuses
n0 = len(ACC()); rc, out = run(*FB, "--item", "9", "--apply")
rows = moves(n0); e = rows[-1] if rows else {}
check("refused item: exit 1 and an end line refused with the count", rc == 1 and e.get("detail", {}).get("outcome") == "refused" and e["detail"]["items_refused"] == 1 and e["detail"]["items_moved"] == 0, (rc, out, rows))

# ---- a move that fails halfway: the second write of the second item raises
real = M._cstore._write_item; calls = {"n": 0}
def flaky(path, data):
    calls["n"] += 1
    if calls["n"] == 3: raise OSError("disk went away at /secret/place")
    return real(path, data)
M._cstore._write_item = flaky
n0 = len(ACC())
try: rc, out = run(*FB, "--item", "3", "--item", "5", "--apply"); crashed = ""
except OSError as ex: crashed = ex.__class__.__name__
finally: M._cstore._write_item = real
rows = moves(n0); e = rows[-1] if rows else {}
check("halfway: the start line is there, and a failed end line with what was done", crashed == "OSError" and [r["event"] for r in rows] == ["move_start", "move_end"] and e["outcome"] == "error" and e["detail"]["outcome"] == "failed"
      and e["detail"]["items_moved"] == 1 and e["detail"]["files_written"] == 2 and e["detail"]["error_class"] == "OSError", (crashed, rows))

# ---- what no line holds
allt = "".join(p.read_text() for p in (A / "state/access").glob("*.jsonl"))
check("no item text, said text or path in any line", SECRET_SUBJECT not in allt and "exact words" not in allt and "/secret/place" not in allt and str(BOARDS) not in allt and str(T) not in allt, [l for l in allt.splitlines() if str(T) in l][:2])
check("the log folder is 0700 and its files 0600", stat.S_IMODE((A / "state/access").stat().st_mode) == 0o700 and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in (A / "state/access").glob("*.jsonl")))

print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
