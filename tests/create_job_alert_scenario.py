"""A create that names a failing scheduled job says so: the create tool's reply gains one line when the title or description names a unit with a pending or open failure alert, on this board or on
another board of the machine that the caller is a member of.

    tests/run-suite create_job_alert"""
from _create_env import T, attempt, check, created, finish, json, time      # its import puts the checkout on the path
from stackshot.core import boards as _boards, config as _cfg
from stackshot.web.tools import create as _wt_create
from stackshot.service import job_alert as _job_alert

WHO = "oliver@example.org"
MARK = "(job alert: "
_cfg.CFG.setdefault("job_alert", {})["intervals"] = {"night-report.service": "once"}      # this one's item opens at once; every other unit waits out its grace period, pending


def make(subject, description="- Goal: the report is back\n- Done when it runs"):
    return _wt_create.stackshot_create(subject=subject, description=description, project="projects/alpha", sender="home-front", mover="team-back", next="team-back: read the journal")


def line(reply):
    got = [ln for ln in reply.splitlines() if ln.startswith(MARK)]
    return got[0] if len(got) == 1 else ("" if not got else f"{len(got)} lines: {got}")


def failed(unit, host="box-a"):
    return _job_alert._jobalert_failed_post("a", {"unit": unit, "host": host, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": "projects/alpha"})


check("nothing is failing: no line", line(make("Fix the disk-sweep job")) == "")

# ---- this board, pending
code, got = failed("disk-sweep.service")
check("the failure is held pending", code == 200 and got["action"] == "pending", got)
out = make("Fix disk-sweep.service on the build box")
check("the create succeeds", created(out), out)
check("a pending alert, named with .service in the title",
      line(out) == "(job alert: disk-sweep.service on box-a has failed and its alert item is about to be filed on this board: check that alert before working the same fix)", out)
check("named without .service", "disk-sweep.service on box-a has failed" in line(make("Fix the disk-sweep job")))
out = make("Fix the nightly cleanup", "- Goal: the cleanup is back\n- Done when disk-sweep.service passes")
check("named in the description only", "disk-sweep.service on box-a" in line(out), out)
check("a name before a colon", "disk-sweep.service" in line(make("Fix disk-sweep: it fails every night")))
check("a name at the end of a sentence","disk-sweep.service" in line(make("Fix the cleanup", "- Goal: repair disk-sweep.\n- Done when it runs")))
for other in ("disk-sweeper", "old-disk-sweep", "disk-sweep.timer", "disk-sweep-2.service", "disk sweep"):
    check(f"{other} is another name", line(make(f"Fix the {other} job")) == "", other)

# ---- this board, an open item, then closed
code, got = failed("night-report.service")
check("the one-shot unit's item opens", code == 200 and got["action"] == "opened", got)
alert, mover = got["item"], got["mover"]
out = make("Fix night-report")
check("an open alert names the item and its mover",
      line(out) == f"(job alert: night-report.service on box-a already has a failure alert, {alert} on this board, moved by {mover}: check that alert before working the same fix)", out)
code, got = _job_alert._jobalert_ok_post("a", {"unit": "night-report.service", "host": "box-a", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
check("the good run closes it", code == 200 and got["closed"] == [alert], got)
out = make("Fix night-report again")
check("a closed alert adds no line", created(out) and line(out) == "", out)

# ---- another board
beta = T / "boards" / "beta"
(beta / "store" / "g").mkdir(parents=True)
(beta / "state" / "job_alert").mkdir(parents=True)
(beta / "stackshot.toml").write_text(f'[paths]\nstore = "{beta}/store"\nstate = "{beta}/state"\n', encoding="utf-8")


def other_item(n, unit, status="open"):
    (beta / "store" / "g" / f"{n}.json").write_text(json.dumps({"id": str(n), "subject": f"Fix {unit} on box-b", "description": "- private words of the other board", "status": status,
                                                                 "metadata": {"job_alert": f"{unit} on box-b", "job_alert_unit": unit, "job_alert_host": "box-b", "mover": "beta-builder"}}), encoding="utf-8")


other_item(12, "mail-fetch.service")
other_item(13, "old-export.service", status="completed")
(beta / "state" / "job_alert" / "p.json").write_text(json.dumps({"unit": "index-build.service", "host": "box-b", "project": "projects/other", "machine": "b", "first": "2099-06-08T01:00:00Z",
                                                                 "last": "2099-06-08T01:00:00Z", "count": 1, "runs": ["2099-06-08T01:00:00Z"]}), encoding="utf-8")
members = T / "members.json"
_cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}
_cfg.CFG["behind_frontdoor"] = {"members_file": str(members), "board_name": "alpha"}
_wt_create._oauth._who = lambda: WHO


def member_of(*boards):
    members.write_text(json.dumps({"oliver": {"boards": list(boards), "emails": [WHO]}}), encoding="utf-8")


member_of("alpha", "beta")
check("the other board is listed", [b.name for b in _boards.listing()[0]] == [_boards.MAIN, "beta"], _boards.listing())
out = make("Fix mail-fetch")
check("an open alert on another board names its item and mover",
      line(out) == "(job alert: mail-fetch.service on box-b already has a failure alert, beta#12 on board beta, moved by beta-builder: check that alert before working the same fix)", out)
check("nothing else of the other board's item is shown", "private words" not in out, out)
out = make("Fix index-build")
check("a pending alert on another board names that board", "index-build.service on box-b has failed and its alert item is about to be filed on board beta" in line(out), out)
out = make("Fix old-export")
check("a closed alert on another board adds no line", created(out) and line(out) == "", out)
out = make("Fix mail-fetch and index-build and disk-sweep")
check("several alerts share the one line", all(u in line(out) for u in ("mail-fetch.service", "index-build.service", "disk-sweep.service")), out)

# ---- a caller who is not on the other board
member_of("alpha")
for unit in ("mail-fetch", "index-build"):
    out = make(f"Fix {unit}")
    check(f"not on the board: nothing of its {unit} alert", created(out) and line(out) == "" and "beta" not in out, out)
check("not on the board: this board's alert is still said", "disk-sweep.service" in line(make("Fix disk-sweep")))
member_of("alpha", "beta")
_wt_create._oauth._who = lambda: ""
out = make("Fix mail-fetch")
check("no signed-in caller: nothing of another board", created(out) and line(out) == "" and "beta" not in out, out)
_wt_create._oauth._who = lambda: WHO

# ---- the main board seen from another one: only its state folder is known (`[board_create] main_state`)
main_state = T / "main-board" / "state"
(main_state / "job_alert").mkdir(parents=True)
(main_state / "job_alert" / "p.json").write_text(json.dumps({"unit": "feed-pull.service", "host": "box-c", "project": "projects/other", "machine": "c", "first": "2099-06-08T01:00:00Z",
                                                              "last": "2099-06-08T01:00:00Z", "count": 1, "runs": ["2099-06-08T01:00:00Z"]}), encoding="utf-8")
_cfg.CFG["board_create"]["main_state"] = str(main_state)
member_of("alpha", "main")
out = make("Fix feed-pull")
check("a pending alert of the main board is named", "feed-pull.service on box-c has failed and its alert item is about to be filed on board main" in line(out), out)
member_of("alpha", "beta")
out = make("Fix feed-pull")
check("not on the main board: nothing of its alert", created(out) and line(out) == "", out)

# ---- the main board's filed item: its config sits beside the boards folder and names the same state folder as `main_state`
main_dir = T / "main-board"
(main_dir / "boards").mkdir()
(main_dir / "store" / "g").mkdir(parents=True)
(main_dir / "stackshot.toml").write_text(f'[paths]\nstore = "{main_dir}/store"\nstate = "{main_state}"\n[behind_frontdoor]\nboard_name = "hq"\n', encoding="utf-8")
(main_dir / "store" / "g" / "21.json").write_text(json.dumps({"id": "21", "subject": "Fix photo-sync.service on box-c", "status": "open",
                                                              "metadata": {"job_alert": "photo-sync.service on box-c", "job_alert_unit": "photo-sync.service", "job_alert_host": "box-c", "mover": "hq-builder"}}), encoding="utf-8")
boards_dir_before = _cfg.CFG["board_create"]["boards_dir"]
_cfg.CFG["board_create"]["boards_dir"] = str(main_dir / "boards")
member_of("alpha", "hq")
out = make("Fix photo-sync")
check("an alert item the main board filed is named",
      line(out) == "(job alert: photo-sync.service on box-c already has a failure alert, hq#21 on board hq, moved by hq-builder: check that alert before working the same fix)", out)
member_of("alpha")
out = make("Fix photo-sync")
check("not on the main board: nothing of its item", created(out) and line(out) == "" and "hq" not in out, out)
_cfg.CFG["board_create"]["boards_dir"] = boards_dir_before

# ---- a `main_state` under a folder that cannot be read hides nothing else
locked = T / "locked"
(locked / "state").mkdir(parents=True)
_cfg.CFG["board_create"]["main_state"] = str(locked / "state")
member_of("alpha", "beta")
locked.chmod(0)
try:
    out, err = attempt(lambda: make("Fix disk-sweep and mail-fetch"))
finally:
    locked.chmod(0o700)
check("an unreadable main_state leaves this board's alert", created(out) and "disk-sweep.service on box-a" in line(out), err or out)
check("an unreadable main_state leaves the other board's alert", "beta#12" in line(out), err or out)
del _cfg.CFG["board_create"]["main_state"]

# ---- a broken lookup never fails the create
real = _boards.listing
_boards.listing = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boards cannot be listed"))
out, err = attempt(lambda: make("Fix mail-fetch"))
check("a lookup that raises leaves the create alone", created(out) and not err and line(out) == "", err or out)
_boards.listing = real
(beta / "store" / "g" / "14.json").write_text('{"job_alert": ', encoding="utf-8")
(beta / "store" / "g" / "15.json").write_text('["job_alert"]', encoding="utf-8")
(beta / "state" / "job_alert" / "broken.json").write_text("{", encoding="utf-8")
out = make("Fix mail-fetch")
check("a broken file is skipped and the rest is read", created(out) and "beta#12" in line(out), out)

finish("a create naming a failing job")
