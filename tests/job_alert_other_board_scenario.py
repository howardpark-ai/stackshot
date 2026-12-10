"""A failing job whose project lives on another board (service/job_alert.py `_jobalert_project`, fleet/client.py `job-failed` and `job-ok`) — fixture data, no live store, no network.

Two boards in one scratch folder: this one (`main-board`, the process's own config: projects/alpha live, projects/moved an ARCHIVED stub) and `side-board` (a folder of boards_dir whose own
projects-own.json holds projects/moved live). A failing job whose project is the stub, by its key or through the instance's `[job_alert.projects]` label map, must not be held as pending here (no item
could ever open: the stub is archived and the live page is the other board's): the call is refused at once with the board's name in the body (`board`), so the client sends it there. A project that is
live on this board still files here; a project no board holds keeps its old refusal; a held record whose project is on another board is logged once and stays; the board to file on is not stored in
the record, so the sweep reads it again. The client sends a refused job-failed to the board the server names, and a job-ok to every other board it can call.

    tests/run-suite job_alert_other_board        → exit 0 / 1"""
from _create_env import T, check, finish, json, time      # its import puts the checkout on the path
import contextlib, io
from stackshot.core import config as _cfg
from stackshot.service import job_alert as _ja

SIDE = T / "boards" / "side-board"
for d in ("store", "state"): (SIDE / d).mkdir(parents=True)
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
OWN = SIDE / "state" / "projects-own.json"
OWN.write_text(json.dumps({"projects": {"p1": {"key": "projects/moved", "retired": False}}, "by_key": {}}), encoding="utf-8")
_cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards")

(T / "brain/projects/moved.md").write_text("---\ntitle: Moved\nstatus: archived\nagents:\n  home-front: the front\n---\n\n# Moved\n")
pj = json.loads((T / "store/projects.json").read_text())
pj["pages"]["projects/moved"] = {**pj["pages"]["projects/alpha"], "title": "Moved", "name": "Moved", "status": "archived"}
(T / "store/projects.json").write_text(json.dumps(pj))
_cfg.CFG.setdefault("job_alert", {})["projects"] = {"sala/moved": "projects/moved", "sala/alpha": "projects/alpha"}
_cfg.CFG["job_alert"]["intervals"] = {"once.service": "once"}      # this one's item opens at once; every other unit waits out its grace period, pending
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
PENDING = _cfg.state("job_alert")
held = lambda: sorted(PENDING.glob("*.json")) if PENDING.is_dir() else []
is_held = lambda unit: _ja._jobalert_pending_path(f"{unit} on box-a").exists()


def failed(unit, project, host="box-a"):
    return _ja._jobalert_failed_post("a", {"unit": unit, "host": host, "time": NOW, "project": project})


for label in ("sala/moved", "projects/moved"):
    code, got = failed("sweep.service", label)
    check(f"{label}: the stub is archived and the board holds the live page: refused at once, naming the board", code == 409 and got.get("board") == "side-board" and 'is on board side-board' in got.get("error", ""), (code, got))
    check(f"{label}: nothing is held as pending (no item could ever open here)", not is_held("sweep.service"), held())
code, got = failed("once.service", "sala/moved")
check("a one-shot unit of that project: the same refusal, no item", code == 409 and got.get("board") == "side-board" and not _ja._jobalert_open_items("once.service on box-a"), (code, got))

# this board's own live project files here, as ever
code, got = failed("once.service", "sala/alpha")
check("a project live on this board opens its item here", code == 200 and got["action"] == "opened", (code, got))
code, done = _ja._jobalert_ok_post("a", {"unit": "once.service", "host": "box-a", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
check("and the next good run closes it", code == 200 and done["closed"] == [got["item"]], (code, done))
code, got = failed("tick.service", "projects/alpha")
check("a project live on this board is held pending as ever", code == 200 and got["action"] == "pending" and is_held("tick.service"), (code, got))
_ja._jobalert_pending_clear("tick.service on box-a")

# a project no board holds: the old refusal, no board named
code, got = failed("tick.service", "projects/nowhere")
check("a project no board holds: the old 'no general project' refusal, no board", code == 409 and "board" not in got and "no general project is set" in got["error"], (code, got))
_cfg.CFG["job_alert"]["fallback_project"] = "projects/alpha"
code, got = failed("tick.service", "projects/nowhere")
check("…and with a fallback set it is filed under it, as before", code == 200 and got["action"] == "pending", (code, got))
code, got = failed("tick2.service", "sala/moved")
check("a project another board holds is not sent to the fallback", code == 409 and got.get("board") == "side-board", (code, got))
_ja._jobalert_pending_clear("tick.service on box-a")
del _cfg.CFG["job_alert"]["fallback_project"]

# a record held before: the sweep logs the refusal once, keeps the record, and reads the board again at each sweep
rec = {"unit": "old.service", "host": "box-a", "project": "sala/moved", "machine": "a", "first": "2020-01-01T00:00:00Z", "last": "2020-01-01T00:00:00Z", "count": 1, "runs": ["2020-01-01T00:00:00Z"]}
PENDING.mkdir(parents=True, exist_ok=True)
OLD = _ja._jobalert_pending_path("old.service on box-a")
OLD.write_text(json.dumps(rec), encoding="utf-8")
_ja._JOBALERT_REFUSED.clear()
def sweep():
    err = io.StringIO()
    with contextlib.redirect_stderr(err), _ja._JOBALERT_LOCK:
        _ja._writes.QUESTION.on = _ja._writes.TERMINAL_ROW.on = True
        try: _ja._jobalert_sweep("")
        finally: _ja._writes.QUESTION.on = _ja._writes.TERMINAL_ROW.on = False
    return err.getvalue()
first, second = sweep(), sweep()
check("the sweep says once that it could not file, naming the board", first.count("old.service on box-a was not filed (409)") == 1 and "side-board" in first, first)
check("a second sweep says nothing more", "old.service" not in second, second)
check("the record stays, with the project as the unit named it (the board is not stored)", OLD.exists() and json.loads(OLD.read_text())["project"] == "sala/moved" and "board" not in json.loads(OLD.read_text()))
OWN.unlink(); _cfg.CFG["job_alert"]["fallback_project"] = "projects/alpha"
third = sweep()
check("the other board no longer holds it: the next sweep reads that again, files under the general project here and drops the record", len(_ja._jobalert_open_items("old.service on box-a")) == 1 and not OLD.exists(), (held(), third))

# the client: a refused job-failed goes to the board the server names; a job-ok goes to every other board too
from stackshot.fleet import client as _cl
calls, other = [], object()
_cl._boards = lambda: ("main-board", [], {"side-board": other})
_cl._activate = lambda name, board: (_cl._CALL.clear(), _cl._CALL.update(cli=True, board=name), "")[2]
def fake_post(answers):
    def post(what, body, timeout=20.0, raw=None):
        calls.append((what, _cl._CALL.get("board", ""), body)); return answers.pop(0)
    return post
_cl._CALL.clear(); _cl._CALL.update(cli=True, board="")
_cl.post = fake_post([(409, {"error": 'project projects/moved is on board side-board: pass board="side-board"', "board": "side-board"}), (200, {"item": "side-item-seven", "action": "opened", "failures": 1, "fallback": False})])
err, out = io.StringIO(), io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
    rc = _cl.job_failed(["sweep.service", "box-a", NOW, "sala/moved"])
check("job-failed: sent again to the board the server names, the item printed", rc == 0 and out.getvalue().strip() == "side-item-seven" and [c[1] for c in calls] == ["", "side-board"], (rc, out.getvalue(), calls))
check("…and the call is back on this machine's own board after", _cl._CALL.get("board") == "", dict(_cl._CALL))
calls.clear()
_cl.post = fake_post([(409, {"error": "x", "board": "side-board"}), (409, {"error": "again", "board": "main-board"})])
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    rc = _cl.job_failed(["sweep.service", "box-a", NOW, "sala/moved"])
check("job-failed: one hop only, a second refusal is the answer", rc == 1 and len(calls) == 2, (rc, calls))
calls.clear()
_cl.post = fake_post([(200, {"closed": []}), (200, {"closed": ["side-item-seven"]})])
out = io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
    rc = _cl.job_ok(["sweep.service", "box-a", NOW])
check("job-ok: also sent to the other board, its closed item printed", rc == 0 and out.getvalue().split() == ["side-item-seven"] and [c[1] for c in calls] == ["", "side-board"], (rc, out.getvalue(), calls))
calls.clear()
_cl.post = fake_post([(200, {"closed": ["a1"]})])
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    _cl.job_ok(["sweep.service", "box-a", NOW])
check("job-ok: closed here, not asked of another board", len(calls) == 1, calls)
calls.clear()
_cl._CALL.update(board="side-board"); _cl.post = fake_post([(200, {"closed": []})])
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    _cl.job_ok(["sweep.service", "box-a", NOW])
check("job-ok: a call that named its board (--board) stays on it", len(calls) == 1, calls)

finish("job alert, a project on another board")
