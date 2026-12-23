"""The audit's run records, the busy tell of its hourly line and its send-time recheck.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite audit_runs  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_audit():
    """Scenario test for the server side of the daily board audit (audit.py) on a temp state
dir — a fixed clock, the push replaced by a recorder, no live store, no network.

Covers: runs / running / last on the run records (newest first, a date added from the file name, a broken file skipped; an
unfinished record younger than two hours is running, an older one is a crashed run); status's shape, with the record's times as
epoch seconds whether the record holds numbers or ISO-8601 strings (an offset, a trailing Z, none; unreadable ones null); next_run before, at and
after today's run time, and None when the audit is off; cue → 409 while a run is in progress, 404 when [audit] enabled is
false, 202 when push.py delivers, 503 when it does not (push.py's answer in the text), every cue logged to cues.jsonl; the
push goes through push.py as the message source; the CLI (`cue`, `status`); and over HTTP in-process, POST /audit/now and
GET /audit/status (405 for any other method on /audit/now, the board's sign-in in front of both when ui_open is false).

[audit] at as one "HH:MM" string or a list of them (config.audit_at: sorted, once each, bad entries left out, default 05:00) and next_run over two times a day.

    tests/run-suite audit_runs        → exit 0 / 1"""
    import datetime as dt, json, os, re, subprocess, sys, pathlib, tempfile, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="audittest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    toml = toml.replace('pattern_review = "off"', 'pattern_review = "shadow"', 1)      # these tests read the findings log, which only a pattern review other than off keeps
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1    # Oliver's instance: on
    toml, n = re.subn(r'(?m)^mode = "script"', 'mode = "agent"', toml); assert n == 1    # this suite covers the agent-cue path (the rollback); tests/audit_run_scenario.py covers the script mode
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))

    from stackshot.core import config; from stackshot.audit import audit
    config.CFG["audit"]["at"] = "05:00"          # the example ships a list of two times; sections 1 to 3 are the once-a-day schedule, the list has its own section 3c
    ZONE_HOURS = 4; ZONE = dt.timezone(dt.timedelta(hours=ZONE_HOURS))     # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    OFFSET = f"+{ZONE_HOURS:02d}:00"; ABBR = f"+{ZONE_HOURS:02d}"             # an ISO offset, and the zone's own abbreviation as the audit prints it after a clock time
    def at(y, mo, d, h, mi=0): return dt.datetime(y, mo, d, h, mi, tzinfo=ZONE).timestamp()
    T0 = at(2026, 10, 5, 6)                                  # Mon Oct 5th 2026, 06:00 local time
    D = T / "state/audit"
    def rec(date, **kw): (D / f"run-{date}.json").write_text(json.dumps(kw) if not isinstance(kw.get("raw"), str) else kw["raw"], encoding="utf-8")
    pushed = []
    def recorder(ok, said): return lambda agent, text: (pushed.append((agent, text)), (ok, said))[1]

    # ---- 1. no records yet
    check("state_dir: <paths.state>/audit, made on first use", not D.exists() and audit.state_dir() == D and D.is_dir())
    _real_mkdir = pathlib.Path.mkdir
    def _no_mkdir(self, *a, **k): raise AssertionError(f"mkdir {self}")
    pathlib.Path.mkdir = _no_mkdir
    try: only_returned = audit.state_dir() == D
    except AssertionError: only_returned = False
    finally: pathlib.Path.mkdir = _real_mkdir
    check("state_dir on a folder that is there only returns it: it calls no mkdir (a read-only standby copy reads the records)", only_returned)
    import shutil; shutil.rmtree(D)
    audit.runs(); audit.last(); audit.running(T0); audit.status(T0)
    check("reading the records with no audit folder makes none", not D.exists())
    audit.state_dir()
    check("no records: runs, last and running are empty", audit.runs() == [] and audit.last() is None and audit.running(T0) is None)
    st = audit.status(T0)
    check("status with no records: the shape, nothing running, no last run", st == {"enabled": True, "agent": "falcon-audit", "running": False, "running_since": None,
                                                                               "last": None, "next": at(2026, 10, 6, 5)}, st)

    # ---- 2. the run records
    F1 = [{"id": "s1", "project": "projects/a", "owner": "home-a", "category": "stale"}, {"id": "s2", "project": "projects/b", "owner": "home-b", "category": "no-ask"}]
    rec("2026-10-03", started=at(2026, 10, 3, 5), finished=at(2026, 10, 3, 5, 20), items_read=40, findings=F1[:1], by_session={"home-a": 1}, by_category={"stale": 1})
    rec("2026-10-04", started=at(2026, 10, 4, 5), finished=at(2026, 10, 4, 5, 25), items_read=42, findings=F1, by_session={"home-a": 1, "home-b": 1}, by_category={"stale": 1, "no-ask": 1})
    rec("2026-10-02", raw="{not json")
    rec("2026-10-01", raw="[1, 2]")
    (D / "run-latest.json").write_text("{}")
    r = audit.runs()
    check("runs: newest first, each with its date from the file name; broken files skipped", [x["date"] for x in r] == ["2026-10-04", "2026-10-03"] and r[0]["items_read"] == 42, r)
    check("runs(limit=1): the newest only", [x["date"] for x in audit.runs(limit=1)] == ["2026-10-04"])
    check("last: the newest record", (audit.last() or {}).get("date") == "2026-10-04")
    check("finished records only: nothing running", audit.running(T0) is None)
    rec("2026-10-05", started=at(2026, 10, 5, 5), finished=None, items_read=10, findings=F1[1:], by_session={"home-b": 1}, by_category={"no-ask": 1})
    run = audit.running(T0)
    check("an unfinished record an hour old is running", run is not None and run["date"] == "2026-10-05", run)
    check("…still at 1:59 old", audit.running(at(2026, 10, 5, 6, 59)) is not None)
    check("…but at two hours old it is a crashed run, not a running one", audit.running(at(2026, 10, 5, 7)) is None and audit.running(at(2026, 10, 5, 9)) is None)
    check("last: the record in progress is the newest", (audit.last() or {}).get("date") == "2026-10-05")
    st = audit.status(T0)
    check("status: running since its start, the last run in brief with its findings as a count",
          st["running"] is True and st["running_since"] == at(2026, 10, 5, 5) and st["last"] == {"date": "2026-10-05", "started": at(2026, 10, 5, 5), "finished": None,
          "items_read": 10, "findings": 1, "by_category": {"no-ask": 1}, "by_session": {"home-b": 1}} and set(st) == {"enabled", "agent", "running", "running_since", "last", "next"}, st)
    check("status is JSON", json.loads(json.dumps(st)) == st)

    # ---- 3. next_run
    check("next_run before today's run time: today at 05:00", audit.next_run(at(2026, 10, 5, 4, 59)) == at(2026, 10, 5, 5))
    check("next_run at the run time: tomorrow's", audit.next_run(at(2026, 10, 5, 5)) == at(2026, 10, 6, 5))
    check("next_run after it: tomorrow at 05:00", audit.next_run(at(2026, 10, 5, 23, 30)) == at(2026, 10, 6, 5))
    config.CFG["audit"]["at"] = "22:30"
    check("[audit] at = 22:30: tonight", audit.next_run(T0) == at(2026, 10, 5, 22, 30))
    config.CFG["audit"]["at"] = "nonsense"
    check("[audit] at that is no time of day: 05:00", audit.next_run(at(2026, 10, 5, 4)) == at(2026, 10, 5, 5))
    config.CFG["audit"]["at"] = "05:00"
    config.CFG["audit"]["enabled"] = False
    check("next_run when the audit is off: None", audit.next_run(T0) is None and audit.status(T0)["next"] is None and audit.status(T0)["enabled"] is False)
    config.CFG["audit"]["enabled"] = True

    # ---- 3a. [audit] at: one "HH:MM" string or a list of them (config.audit_at)
    def at_of(v):
        config.CFG["audit"]["at"] = v
        return config.audit_at()
    check("audit_at, one string: that time, as a list of one", at_of("05:00") == ["05:00"] and at_of("22:30") == ["22:30"] and at_of("7:05") == ["07:05"])
    check("audit_at, a list: the times, sorted, each HH:MM", at_of(["20:00", "05:00"]) == ["05:00", "20:00"] and at_of(["05:00", "20:00"]) == ["05:00", "20:00"])
    check("audit_at, a list: a repeat counts once, a one-digit hour is padded", at_of(["20:00", "20:00", "5:00"]) == ["05:00", "20:00"])
    check("audit_at, a list with an entry that is no time of day: that entry is left out", at_of(["05:00", "25:99", "later", 5, ""]) == ["05:00"])
    check("audit_at, a list of one: the same as the string", at_of(["06:30"]) == at_of("06:30") == ["06:30"])
    check("audit_at, nothing usable (garbage string, empty list, empty string, a number, a table): the default 05:00",
          all(at_of(v) == ["05:00"] for v in ("nonsense", "25:99", [], "", ["x", "99:99"], 5, {"a": "06:00"})))
    del config.CFG["audit"]["at"]
    check("audit_at, the key absent: the default 05:00", config.audit_at() == ["05:00"])
    config.CFG["audit"]["at"] = "05:00"
    ex = config.tomllib.loads(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    check("the shipped example: at = [\"05:00\", \"20:00\"]", ex["audit"]["at"] == ["05:00", "20:00"], ex["audit"].get("at"))

    # ---- 3c. next_run with two times a day (05:00 and 20:00)
    config.CFG["audit"]["at"] = ["05:00", "20:00"]
    check("two times, before the first: today 05:00", audit.next_run(at(2026, 10, 5, 4, 59)) == at(2026, 10, 5, 5))
    check("two times, at the first: today 20:00", audit.next_run(at(2026, 10, 5, 5)) == at(2026, 10, 5, 20))
    check("two times, between them: today 20:00", audit.next_run(at(2026, 10, 5, 12)) == at(2026, 10, 5, 20))
    check("two times, at the second: tomorrow 05:00", audit.next_run(at(2026, 10, 5, 20)) == at(2026, 10, 6, 5))
    check("two times, after the second: tomorrow 05:00", audit.next_run(at(2026, 10, 5, 23, 30)) == at(2026, 10, 6, 5))
    check("two times, listed the other way round: the same", (config.CFG["audit"].__setitem__("at", ["20:00", "05:00"]), audit.next_run(at(2026, 10, 5, 12)))[1] == at(2026, 10, 5, 20))
    check("two times: status reports the soonest as `next`", audit.status(at(2026, 10, 5, 12))["next"] == at(2026, 10, 5, 20))
    config.CFG["audit"]["at"] = "05:00"

    # ---- 3b. the agent writes its times as ISO-8601 strings: status gives epoch seconds either way
    E1, E2 = at(2026, 10, 20, 5), at(2026, 10, 20, 5, 10)
    rec("2026-10-20", started=f"2026-10-20T05:00{OFFSET}", finished=f"2026-10-20T05:10{OFFSET}", items_read=5, findings=F1[:1], by_category={"stale": 1})
    st = audit.status(at(2026, 10, 20, 12))
    check("status: ISO started and finished (with an offset) come back as the same epoch seconds a number gives, floats", st["last"]["started"] == E1 and st["last"]["finished"] == E2
          and isinstance(st["last"]["started"], float) and not st["running"] and st["running_since"] is None, st)
    utc = lambda ep: dt.datetime.fromtimestamp(ep, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")      # the same two instants as UTC strings
    rec("2026-10-20", started=utc(E1), finished=utc(E2), items_read=5, findings=[])
    st = audit.status(at(2026, 10, 20, 12))
    check("status: a trailing Z is UTC", st["last"]["started"] == E1 and st["last"]["finished"] == E2, st)
    rec("2026-10-20", started="2026-10-20T05:00:00", finished="2026-10-20T05:10:00", items_read=5, findings=[])
    st = audit.status(at(2026, 10, 20, 12))
    check("status: a string with no offset is read in the instance timezone", st["last"]["started"] == E1 and st["last"]["finished"] == E2, st)
    rec("2026-10-20", started=E1, finished=f"2026-10-20T05:10{OFFSET}", items_read=5, findings=[])
    st = audit.status(at(2026, 10, 20, 12))
    check("status: a number and an ISO string in one record", st["last"]["started"] == E1 and st["last"]["finished"] == E2, st)
    for bad in ("yesterday", "", "  ", f"2026-13-45T00:00{OFFSET}", True, [], {}, "nan", float("inf")):
        rec("2026-10-20", started=bad, finished=bad, items_read=5, findings=[])
        st = audit.status(at(2026, 10, 20, 12))
        check(f"status: a time that cannot be read ({bad!r}) is null, never an error", st["last"]["started"] is None and st["last"]["finished"] is None and st["running"] is False, st)
    rec("2026-10-20", started=f"2026-10-20T05:00{OFFSET}", finished=None, items_read=5, findings=[])
    st = audit.status(at(2026, 10, 20, 6))
    check("status: a run in progress with an ISO start is running, since its epoch; finished stays null",
          st["running"] is True and st["running_since"] == E1 and st["last"]["started"] == E1 and st["last"]["finished"] is None, st)
    check("cue while that run is in progress: 409 with its start time, not an error", audit.cue("button", at(2026, 10, 20, 6)) == (409, f"an audit is running since 2026-10-20 05:00 {ABBR}") and pushed == [], pushed)
    (D / "cues.jsonl").unlink()                              # the section 4 checks below count the cues from none
    st = audit.status(at(2026, 10, 20, 8))
    check("status: an ISO start two hours old is a crashed run: not running, started kept, finished null", st["running"] is False and st["running_since"] is None
          and st["last"]["started"] == E1 and st["last"]["finished"] is None, st)
    check("status with ISO times is JSON", json.loads(json.dumps(st)) == st)
    (D / "run-2026-10-20.json").unlink()

    # ---- 4. cue
    audit._push = recorder(True, "delivered → falcon-audit")
    check("cue while a run is in progress: 409 with its start time, nothing pushed",
          audit.cue("button", T0) == (409, f"an audit is running since 2026-10-05 05:00 {ABBR}") and pushed == [], pushed)
    T1 = at(2026, 10, 5, 8)                                  # the 05:00 record is three hours old now: a crashed run
    config.CFG["audit"]["enabled"] = False
    check("cue when [audit] enabled is false: 404, nothing pushed", audit.cue("button", T1) == (404, "the audit is not enabled on this instance ([audit] enabled)") and pushed == [], pushed)
    config.CFG["audit"]["enabled"] = True
    check("cue past a crashed run, delivered: 202", audit.cue("button", T1) == (202, "audit cued to falcon-audit"), pushed)
    check("…one line to the agent, saying why and when",
          pushed == [("falcon-audit", f"[stackshot] Audit now (button, 2026-10-05 08:00 {ABBR}): run the audit as your brief says, write the run record, report as usual.")], pushed)
    config.CFG["audit"]["agent"] = "ops-other-audit"; pushed.clear()
    audit._push = recorder(False, "queued → ops-other-audit")
    check("cue when push.py does not deliver: 503 with push.py's answer",
          audit.cue("scheduled", T1) == (503, "the audit agent ops-other-audit is not running: queued → ops-other-audit") and pushed[0][0] == "ops-other-audit"
          and pushed[0][1].startswith(f"[stackshot] Audit now (scheduled, 2026-10-05 08:00 {ABBR})"), pushed)
    config.CFG["audit"]["agent"] = "falcon-audit"
    log = [json.loads(l) for l in (D / "cues.jsonl").read_text(encoding="utf-8").splitlines()]
    check("every cue logged to cues.jsonl: ts, reason, code, text, whatever the outcome",
          [(x["reason"], x["code"]) for x in log] == [("button", 409), ("button", 404), ("button", 202), ("scheduled", 503)]
          and all(set(x) == {"ts", "reason", "code", "text"} for x in log) and log[0]["ts"] == T0 and log[2]["text"] == "audit cued to falcon-audit", log)
    check("the server never writes a run record", sorted(p.name for p in D.glob("run-*.json")) == ["run-2026-10-01.json", "run-2026-10-02.json", "run-2026-10-03.json", "run-2026-10-04.json", "run-2026-10-05.json", "run-latest.json"])

    # ---- 5. the push goes through push.py, as the message source
    import importlib; audit = importlib.reload(audit)          # the module's own _push again
    fake = T / "fakepush.py"
    fake.write_text(f"import json, os, sys\nopen({str(T / 'push.args')!r}, 'w').write(json.dumps([sys.argv[1:], os.environ.get('ANCHOR_PUSH_SOURCE')]))\n"
                    "print(os.environ.get('FAKE_OUT', ''))\nerr = os.environ.get('FAKE_ERR')\nerr and print(err, file=sys.stderr)\n")
    audit.PUSH = [sys.executable, str(fake)]
    os.environ["FAKE_OUT"] = "delivered → falcon-audit"
    ok, said = audit._push("falcon-audit", "hello")
    args, src = json.loads((T / "push.args").read_text())
    check("_push: push.py --from <its name> <session> <text>, as the message source; delivered → True", ok is True and args == ["--from", "stackshot audit", "falcon-audit", "hello"] and src == "msg", (ok, said, args, src))
    os.environ.update(FAKE_OUT="inbox → falcon-audit", FAKE_ERR="machine asleep")
    check("_push: a line left waiting in the inbox is not delivered; the answer carries stderr too",
          audit._push("falcon-audit", "x") == (False, "inbox → falcon-audit — machine asleep"))
    os.environ.pop("FAKE_ERR")
    check("the real push.py is the default", pathlib.Path(audit.PUSH[1]).name == "fakepush.py" and importlib.reload(audit).PUSH[1] == os.path.join(STACK, "stackshot/fleet/push.py"))
    audit.PUSH = [sys.executable, str(fake)]
    # the interpreter this timer's process runs on was deleted under it (its uv environment): the push still goes out, through uv
    audit.PUSH = [str(T / "gone-env/bin/python"), str(fake)]; os.environ["FAKE_OUT"] = "delivered → falcon-audit"
    ok, said = audit._push("falcon-audit", "env gone")
    args, src = json.loads((T / "push.args").read_text())
    check("_push with a deleted interpreter: delivered through the fallback command", ok is True and args == ["--from", "stackshot audit", "falcon-audit", "env gone"] and src == "msg", (ok, said, args, src))
    audit.PUSH = [sys.executable, str(fake)]

    # ---- 6. the CLI (what the timer's service runs)
    def cli(*a, **env):
        r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/audit/audit.py"), *a], capture_output=True, text=True, env={**os.environ, **env})
        return r.returncode, r.stdout, r.stderr
    rc, out, _ = cli("status")
    st = json.loads(out) if rc == 0 else {}
    check("audit.py status: the status JSON", rc == 0 and st.get("enabled") is True and st.get("last", {}).get("date") == "2026-10-05", out[:300])
    off = T / "off.toml"; off.write_text(re.sub(r'(?m)^(\[audit\][^\n]*\n)enabled = true', r'\g<1>enabled = false', toml), encoding="utf-8")
    rc, out, _ = cli("cue", "scheduled", STACKSHOT_CONFIG=str(off))
    check("audit.py cue scheduled with the audit off: prints the refusal, exit 1", rc == 1 and out.strip() == "the audit is not enabled on this instance ([audit] enabled)", (rc, out))
    rc, out, err = cli("bogus")
    check("audit.py with no verb it knows: usage, exit 2", rc == 2 and "usage" in err, (rc, err))
    check("audit.py orphans names itself in the usage, and with no server to reach it says so and exits 1 (the server makes the check)", "orphans [--apply]" in err and cli("orphans")[0] == 1 and "not run" in cli("orphans")[2], err)
    rc, _o, err2 = cli("orphans", "--bogus")
    check("audit.py orphans takes only --apply: anything else is the usage, exit 2", rc == 2 and "usage" in err2, (rc, err2))
    import contextlib as _ctx, io; from stackshot.fleet import client as _cl
    _real_oh = _cl.orphan_handover
    def _orph_out(ans, apply):
        _cl.orphan_handover = lambda a, timeout=120.0: (200, ans)
        buf = io.StringIO()
        try:
            with _ctx.redirect_stdout(buf):
                rc_ = audit.orphans(apply)
        finally:
            _cl.orphan_handover = _real_oh
        return rc_, buf.getvalue()
    _mv = [{"id": "c7", "from": "gone-main", "to": "live-main", "why": "gone-main is gone"}]
    rc_, txt = _orph_out({"checked": True, "applied": False, "read": 9, "found": 1, "moved": _mv, "left": [], "note": "[audit] orphan_handover is report: nothing was moved; set it to apply under [audit] to hand these over"}, True)
    check("audit.py orphans --apply in report mode: the dry-run lines AND the server's note (nothing was moved, set apply) are printed", rc_ == 0 and "1 would move" in txt and "(a dry run: nothing written, nobody told)" in txt and "nothing was moved; set it to apply" in txt, txt)
    rc_, txt = _orph_out({"checked": True, "applied": False, "ceiling": True, "read": 20, "found": 12, "moved": _mv, "left": [], "note": "12 of 20 open items read as left with a gone session: that is a partial view, so nothing was moved"}, True)
    check("audit.py orphans when the ceiling trips: the note that nothing was moved is printed with the list", rc_ == 0 and "partial view, so nothing was moved" in txt, txt)
    rc_, txt = _orph_out({"checked": True, "applied": True, "read": 9, "found": 1, "moved": _mv, "left": [], "note": ""}, True)
    check("audit.py orphans --apply that applied: no dry-run wording and no note line", "handed over" in txt and "dry run" not in txt and txt.count("audit:") == 1, txt)
    n0 = len((D / "cues.jsonl").read_text().splitlines())
    check("…the CLI's cue was logged like any other", n0 == 5 and json.loads((D / "cues.jsonl").read_text().splitlines()[-1])["reason"] == "scheduled")

    # ---- 7. over HTTP, in-process
    from stackshot.web import server
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.audit import audit as _audit_mod
    from stackshot.web.auth import signin as _signin
    from stackshot.service import writes
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient
    calls = []
    _audit_mod.cue = lambda reason: (calls.append(reason), (202, "audit cued to falcon-audit"))[1]
    with TestClient(server.mcp.http_app()) as c:
        r = c.post("/audit/now")
        check("POST /audit/now: audit.cue('button'), its code and text as text/plain", r.status_code == 202 and r.text == "audit cued to falcon-audit"
              and r.headers["content-type"].startswith("text/plain") and calls == ["button"], (r.status_code, r.text, calls))
        for code, text in ((409, f"an audit is running since 2026-10-05 05:00 {ABBR}"), (404, "the audit is not enabled on this instance ([audit] enabled)"), (503, "the audit agent x is not running: queued → x")):
            _audit_mod.cue = lambda reason, c_=code, t_=text: (c_, t_)
            r = c.post("/audit/now"); check(f"POST /audit/now: {code} passed through", r.status_code == code and r.text == text, (r.status_code, r.text))
        calls.clear(); _audit_mod.cue = lambda reason: (calls.append(reason), (202, "x"))[1]
        bad = {m: c.request(m, "/audit/now").status_code for m in ("GET", "PUT", "DELETE", "PATCH")}
        check("any other method on /audit/now: 405, nothing cued", all(v == 405 for v in bad.values()) and calls == [], (bad, calls))
        check("…and it says POST is allowed", c.get("/audit/now").headers.get("allow") == "POST")
        r = c.get("/audit/status")
        check("GET /audit/status: audit.status() as JSON, not cached", r.status_code == 200 and r.headers["content-type"].startswith("application/json")
              and set(r.json()) == {"enabled", "agent", "running", "running_since", "last", "next", "runner", "phase_sweep", "card", "autospawn", "red_minutes"} and r.headers.get("cache-control") == "no-store", (r.status_code, r.text[:200]))
        check("…and no waiting counts: the ladder's counts (open, overdue, stuck, undelivered, nodate, unaddressed) went with the ladder", "waiting" not in r.json(), list(r.json()))
        check("…and the runner's record instead (the minute set's mode and a record per tick)", r.json().get("runner", {}).get("mode") == "runner" and r.json()["runner"].get("enabled") is True, r.json().get("runner"))
        card_ = r.json().get("card") or {}
        check("…and the side panel card's shortlist (card): eight groups, each with its audits and its findings in 24 hours, null for the two that keep no findings log, and the note that says what the dash means",
              [g["name"] for g in card_.get("groups", [])] == ["Silence", "Filing", "Wording", "Dates", "Proof and patterns", "Pages and agents", "Fleet and services", "Text and rules"]
              and [g["found"] for g in card_["groups"]][-2:] == [None, None] and all(isinstance(g["found"], int) and isinstance(g["audits"], int) for g in card_["groups"][:6])
              and card_.get("note") == "– keeps no findings log", card_)
        from stackshot.service import autospawn as _asp
        _real_asp = _asp.status
        def _asp_boom(*a, **k): raise RuntimeError("secret detail /srv/demo/x")
        _asp.status = _asp_boom
        try:
            r = c.get("/audit/status")
        finally:
            _asp.status = _real_asp
        check("GET /audit/status: an error in the auto-spawn's status leaves the route 200 with the rest and `autospawn` as the class name only",
              r.status_code == 200 and r.json().get("autospawn", {}).get("lines") == [] and r.json()["autospawn"].get("builders") == [] and r.json()["autospawn"].get("error") == "RuntimeError"
              and "secret" not in r.text and "enabled" in r.json()["autospawn"] and "runner" in r.json() and "card" in r.json(), (r.status_code, r.text[:300]))
        check("POST /audit/status is not a route: 405", c.post("/audit/status").status_code == 405)
        real_mode, _signin._auth_mode = _signin._auth_mode, (lambda: "google"); config.CFG["auth"]["ui_open"] = False
        r1, r2 = c.post("/audit/now", follow_redirects=False), c.get("/audit/status", follow_redirects=False)
        check("[auth] ui_open = false: both ask for the board's sign-in first, as the board and the item pages do",
              r1.status_code == 302 and r1.headers["location"].startswith("/ui/login") and r2.status_code == 302 and r2.headers["location"] == "/ui/login?next=%2Faudit%2Fstatus" and calls == [],
              (r1.status_code, r1.headers.get("location"), r2.status_code, r2.headers.get("location")))
        _signin._auth_mode = real_mode; config.CFG["auth"]["ui_open"] = True

    # ---- 8. the audit's own writes and a bare confirm do not move an item's activity clock (activity.py; its full table is tests/activity_scenario.py)
    from stackshot.model import activity
    audit_agent = config.audit_agent()
    check("8 the server counts the configured audit agent among the audit's own writers", audit_agent in writes.audit_writer_names() and "stackshot audit" in writes.audit_writer_names(), writes.audit_writer_names())
    ACT_OLD = T0 - 7200
    (T / "store/a/60.json").write_text(json.dumps({"id": "60", "subject": "[home] an item", "description": "- A\n- B\n- C", "status": "open", "updated": ACT_OLD, "state_updated": ACT_OLD, "confirmed": ACT_OLD,
                                                   "metadata": {"owner": "home-a", "project": "projects/a", "next": "home-a: do it", "mover": "home-a"}}))
    def act60(): return json.loads((T / "store/a/60.json").read_text()).get("activity")
    def save60(**kw): it = _service_store._load("a60"); it["updated"] = time.time(); writes.save("a60", it, **kw)
    save60(writer=audit_agent)
    seed = act60()
    check("8 an audit agent's write to an old item leaves its activity at the item's last update (the field is seeded, not set to now)", seed is not None and abs(seed - ACT_OLD) < 1, (seed, ACT_OLD))
    save60(note="stall: the notice was sent again")
    save60(note="nudge", author=("stackshot audit", "stackshot audit"))
    check("8 …nor does the server's own nudge, nor a write stamped with the audit's label", act60() == seed, act60())
    time.sleep(0.02)
    item60 = _service_store._load("a60"); item60["confirmed"] = time.time(); writes.save("a60", item60, writer="home-a", activity=activity.CONFIRM)
    check("8 a bare confirm moves `confirmed` and not `activity`", json.loads((T / "store/a/60.json").read_text())["confirmed"] > ACT_OLD + 1 and act60() == seed, act60())
    save60(writer="home-a")
    check("8 a write by the item's mover does move it", act60() > seed + 3600, act60())

    # ---- 9. the code checks live in audit_checks.py; the filing pass's record sits beside the run records and is none of them
    from stackshot.audit import audit_checks; from stackshot.audit import audit_run
    before = (audit.runs(), audit.last(), audit.status(T0)); running_before = audit.running(T0)
    (D / "filing.json").write_text(json.dumps({"started": T0, "finished": T0 + 30, "items_read": 3, "repeats": 0, "findings": [{"id": "board#1", "category": "stuck-elsewhere", "project": "projects/a", "owner": "home-a"}], "flags": []}))
    check("9 filing.json beside the run records is no run: runs, last and status are what they were", (audit.runs(), audit.last(), audit.status(T0)) == before)
    check("9 …nor a run in progress: that is told from the run records alone (the filing record is never running)", audit.running(T0) == running_before and not any(r.get("date") == "filing" for r in audit.runs()))
    check("9 the daily run's check names are importable from audit_run and are audit_checks' own", all(getattr(audit_run, n) is getattr(audit_checks, n) for n in ("field_findings", "check_stale", "check_ask_missing", "check_stuck_elsewhere", "idle_pass", "FIX", "CHECKS_CODE")))
    check("9 the filing categories (the minute wait-loop walk's included) all have a fix line, as every finding needs one", all(audit_checks.FIX.get(c) for c in ("step-time-passed", "stuck-elsewhere", "mover-no-session", "board checks", "reads-as-wait", "step-handover", "ask-options", "ask-edited", "why-not-now", "wait-end", "event-missing", "wait-loop", "title-cut", "pr-ended", "check-unread")) and audit_checks.CHECKS_FILING == ("step-time-passed", "stuck-elsewhere", "mover-no-session", "board checks", "reads-as-wait", "step-handover", "ask-options", "ask-edited", "why-not-now", "wait-end", "event-missing", "wait-loop", "title-cut", "pr-ended", "check-unread"))
    check("9 the board report has no silence kind any more (idle-on-agent is gone; the quiet-time audits are the hourly line and the idle hand-over) and the filing kinds are its kinds", "idle-on-agent" not in audit_checks.FILING_KINDS and "idle-on-agent" not in __import__("stackshot.tools.board_report", fromlist=["_"]).KINDS and set(audit_checks.FILING_KINDS) <= set(__import__("stackshot.tools.board_report", fromlist=["_"]).KINDS))
    (D / "filing.json").unlink()

    # ---- 10. one hourly audit over every board of the registry (audit/all_boards.py), no unit per board
    from stackshot.audit import all_boards
    config.CFG["audit"]["at"] = "hourly"
    check("10 `at = hourly`: the timer's OnCalendar parts are one `*:00` line", config.audit_hourly() and config.audit_times() == ["*:00"], config.audit_times())
    check("10 `at = hourly`: next_run is the top of the next hour, also from exactly on the hour", audit.next_run(T0 + 1800) == at(2026, 10, 5, 7) and audit.next_run(T0) == at(2026, 10, 5, 7))
    config.CFG["audit"]["at"] = ["06:00", "hourly"]; check("10 a list that holds `hourly` is hourly too", config.audit_hourly())
    config.CFG["audit"]["at"] = ["05:00", "20:00"]
    check("10 a list of times is not hourly and keeps its OnCalendar times", not config.audit_hourly() and config.audit_times() == ["05:00", "20:00"])
    config.CFG["audit"]["at"] = "05:00"
    # a run the registry unit starts covers a board with no [audit] enabled; a board that says false stays out
    was_enabled = config.CFG["audit"].get("enabled")
    config.CFG["audit"].pop("enabled", None)
    _was_running = audit.running; audit.running = lambda now=None: None      # an earlier section left a run in progress
    check("10 a board with no [audit] enabled: a plain cue is refused (404)", audit.claim(T0)[0] == 404)
    os.environ[audit.REGISTRY_ENV] = "1"
    try:
        check("10 …and a registry run goes on (agent mode here: 0, the caller cues the agent)", audit.claim(T0) == (0, ""), audit.claim(T0))
        config.CFG["audit"]["enabled"] = False
        check("10 …but a board that says `[audit] enabled = false` is left out even for the registry run (404)", audit.claim(T0)[0] == 404)
    finally:
        os.environ.pop(audit.REGISTRY_ENV, None); config.CFG["audit"]["enabled"] = was_enabled; audit.running = _was_running
    # the loop: main, then each folder of boards_dir that holds a stackshot.toml; one board that fails does not stop the next
    bd = T / "boards"
    for n in ("beta", "alpha"):
        (bd / n / "store").mkdir(parents=True); (bd / n / "state").mkdir()
        (bd / n / "stackshot.toml").write_text(f'[paths]\nstore = "{bd / n / "store"}"\nstate = "{bd / n / "state"}"\n')
    config.CFG.setdefault("board_create", {})["boards_dir"] = str(bd)
    seen = []
    def fake_run(b): seen.append(b.name); return (1, "boom") if b.name == "alpha" else (0, f"ok {b.name}")
    got10 = all_boards.run(fake_run)
    check("10 the run covers the main board then every board of the folder by name, one after the other, and a failing board does not stop the next",
          [n for n, _c, _t in got10] == ["main", "alpha", "beta"] and seen == ["main", "alpha", "beta"] and [c for _n, c, _t in got10] == [0, 1, 0], got10)
    (bd / "gamma" / "store").mkdir(parents=True); (bd / "gamma" / "state").mkdir()
    (bd / "gamma" / "stackshot.toml").write_text(f'[paths]\nstore = "{bd / "gamma" / "store"}"\nstate = "{bd / "gamma" / "state"}"\n')
    check("10 a board made after the unit was installed is in the next run with no step", [n for n, _c, _t in all_boards.run(lambda b: (0, ""))] == ["main", "alpha", "beta", "gamma"])
    cmd_main, env_main = all_boards._child(all_boards._boards.listing()[0][0])
    cmd_b, env_b = all_boards._child([b for b in all_boards._boards.listing()[0] if b.name == "alpha"][0])
    check("10 the child of a board runs `cue scheduled --registry` with that board's own config; the main board's keeps the environment's",
          cmd_b[-3:] == ["cue", "scheduled", "--registry"] and cmd_b[1:3] == ["-m", "stackshot.audit.audit"] and env_b["STACKSHOT_CONFIG"] == str(bd / "alpha" / "stackshot.toml")
          and env_main.get("STACKSHOT_CONFIG") == os.environ.get("STACKSHOT_CONFIG"), (cmd_b, env_b.get("STACKSHOT_CONFIG")))
    check("10 --dry-run lists every board and runs nothing", [n for n, _c, _t in all_boards.run(lambda b: 1 / 0, dry=True)] == ["main", "alpha", "beta", "gamma"])
    check("10 `audit.py boards` is a verb and a bad argument is a usage error (exit 2)", all_boards.main(["--wat"]) == 2 and audit.main(["boards", "--dry-run"]) == 0)
    # the exit code: a board that failed or timed out never fails the run (the unit's ExecStartPost scans follow only an exit 0); an unreadable board list does
    _real_one, _real_listing = all_boards._run_one, all_boards._boards.listing
    all_boards._run_one = lambda b: {"alpha": (1, "boom"), "beta": (None, "no answer in 7200 seconds")}.get(b.name, (0, f"ok {b.name}"))
    _o, _e = io.StringIO(), io.StringIO()
    with _ctx.redirect_stdout(_o), _ctx.redirect_stderr(_e):
        rc10 = all_boards.main([])
    check("10 one failing board and one timed-out board still give exit 0, each named once as failed, and the last line counts them", rc10 == 0 and _e.getvalue().count("board alpha FAILED") == 1 and _e.getvalue().count("board beta FAILED") == 1
          and "board gamma FAILED" not in _e.getvalue() and "4 boards run, 2 ok, 2 failed (alpha, beta)" in _o.getvalue(), (rc10, _o.getvalue(), _e.getvalue()))
    def _unreadable(*a, **k): raise OSError("registry unreadable")
    all_boards._boards.listing = _unreadable
    _o, _e = io.StringIO(), io.StringIO()
    with _ctx.redirect_stdout(_o), _ctx.redirect_stderr(_e):
        rc10b = all_boards.main([])
    all_boards._boards.listing = lambda *a, **k: ([], [("x", "bad toml")])
    with _ctx.redirect_stdout(io.StringIO()), _ctx.redirect_stderr(io.StringIO()):
        rc10c = all_boards.main([])
    all_boards._run_one, all_boards._boards.listing = _real_one, _real_listing
    check("10 a board list that cannot be read, or holds no board, gives a nonzero exit", rc10b == 1 and "cannot be read" in _e.getvalue() and rc10c == 1, (rc10b, rc10c, _e.getvalue()))

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": audit scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


def part_audit_busy_tell():
    """Scenario test for a long busy stretch telling the right agent once (audit/busy_tell.py, service/audit_ticks._busy_tell_tick, run from the ten-minute audit tick after the idle hand-over, `[audit] busy_tell` and `busy_tell_hours`):
an item on an agent whose hourly audit lines have said only "the mover's pane is in a turn" for about 4 hours, with no other write between them, tells the project's -main agent ONCE; an item a front agent holds with only
hourly lines for that long tells that front agent itself, once; the owner is never told. Fixture items in a temporary store, a fake clock (the passes are given their `now`), the agent state (a mover's pane and subagents, as the audit reads them) replaced by a dict, no live
store, no network, no model call, no message really sent. The timelines run the real hourly tick and the real busy tick every ten minutes, so the lines the rule reads are the ones the audit writes.

  1  the switch and the threshold: the example config documents `busy_tell = true` and `busy_tell_hours = 4`, absent or a TOML true is on, false / the string "true" / 1 are off, the hours read at use (floor 1, garbage reads 4);
     a read-only copy, the board paused, the hourly line off and agent mode do nothing
  2  the timeline: busy-only lines for 3 h 59 min tell nobody, at 4 h the -main agent is told once (the message, its form, the History line, the record), at 5 h and 6 h still only that one; the owner is never told
  3  the stretch ends: real activity in the middle (the tell comes 4 h after it), a line that verified something else, an idle line mid-way, and a mover with several items (its pane verifies none of them)
  4  an item whose newest line is idle is not told of (it is the idle hand-over's), and the idle hand-over still finds it
  5  a front agent's item: the front agent itself is told once, whatever the lines said, never -main and never the owner; a busy pane or idle lines alike; real activity resets it
  6  -main: missing is a log line and never raises (the item is told of later when one appears); the mover is itself -main; one message for several items
  7  once: the record is in the item's own metadata and survives a restart, the audit's own lines are no activity and never reset it, a new stretch is told again, a torn record is no record
  8  what is read: lines ahead of now, a stale newest line, torn entries; a hold, a wait, a closed item, the owner's item and an item with no lines are left alone
  9  the tick: `_silence_tick` runs it after the hourly line and the idle hand-over, a failure in it stops nothing; the hourly log marks a pane-only line and no other
  10 a recorded commit, how long it says, a future record, the lines no other check pinned
  11 a stretch is only built from lines about an hour apart (`BT.EXTEND_GAP`): the slow cadence tells nobody, a longer gap restarts the stretch at that line, two pane-only lines at least; the wording of both History lines, the freshness margin
     (a background mover's: the same gap, up to the tell itself; a front agent's: the wide one), one unreadable item among others, a queued item
  12 the follow-up: a tell only on a fresh line, a recorded event no line has seen holds it back (the audit's own stamp does not), a log that rolled past the activity is told with the length its lines show

    tests/run-suite audit_runs       -> exit 0 / 1"""
    import io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="busytell-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml = _instance.set_person(toml)
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: never the host's pane registry
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
    NAMES = ("home-main", "team-back", "team-aux", "other-back", "beta-main", "home-peer", "home-peer2", "home-stew", "lone-back", "lone-main", "gamma-main", "delta-main", "delta-one", "delta-two")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = float(int(time.time()))
    if min((now0 + 4 * 3600) % 86400, 86400 - (now0 + 4 * 3600) % 86400) < 4000: now0 -= 7200      # not near a local midnight: the times in the lines stay on one day
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    ALPHA = {"home-main": "the front", "team-back": "builds, merges and releases the code", "team-aux": "reviews the notes"}
    BETA = {"beta-main": "the front", "other-back": "builds the beta code"}
    LONE = {"lone-main": "the front", "lone-back": "reviews the notes"}
    GAMMA = {"gamma-main": "the front"}                                      # a project with no background agent at all
    DELTA = {"delta-main": "the front", "delta-one": "builds the code", "delta-two": "builds and releases the code"}      # a project with two builders
    pages = {"projects/alpha": ("home-stew", ALPHA), "projects/beta": ("beta-main", BETA), "projects/gamma": ("gamma-main", GAMMA), "projects/delta": ("delta-main", DELTA)}
    (T / "store/projects.json").write_text(json.dumps({"pages": {k: {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": s, "status": "active", "board": [], "board_open": 0,
                                                                      "agents": ag, "back_agents": {n: m for n, m in ag.items() if not n.endswith("-main")}} for k, (s, ag) in pages.items()}}))
    _stored_roles.backfill(T / "store")
    for k, (s, ag) in pages.items():
        back = "".join(f"    {n}: {m}\n" for n, m in ag.items() if not n.endswith("-main")); front = "".join(f"  {n}: {m}\n" for n, m in ag.items() if n.endswith("-main"))
        (T / f"brain/{k}.md").parent.mkdir(parents=True, exist_ok=True)
        (T / f"brain/{k}.md").write_text(f"---\ntitle: {k}\ndisplay-name: {s}\nagents:\n{front}  background:\n{back}---\n\n# {k}\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
    (T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    MIN = 60.0; H = 3600.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server, wiring
    from stackshot.service import answer as answer_svc
    from stackshot.service import event_activity as event_activity_svc
    from stackshot.service import audit_ticks as audit_ticks_svc
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.web.tools import get as _get_tool
    from stackshot.web.tools import notes as _notes_tool
    from stackshot.service import client_reads as client_reads_svc, recycle as recycle_svc, merge_progress as mprog_svc
    from stackshot.service import asks as asks_svc, wait_gates as wait_gates_svc, answer_handover as handover_svc
    from stackshot.service import messaging as _messaging
    from stackshot.service import agents as _agents
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import readonly as _ro
    from stackshot.core import config as _cfg
    from stackshot.web.tools import text as _web_tools_text
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import migrations as migsvc
    from stackshot.service import stamp as stamp_svc
    from stackshot.service import retire_passes as retire_svc
    from stackshot.service import github_events as ghev_svc
    from stackshot.service import page_debt as pdebt_svc
    from stackshot.service import fleet_events as fleetev
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import handoff_cold as hcold_svc
    from stackshot.service import checks as checks_svc, proofs as proofs_svc, released as released_svc
    from stackshot.service import pane_recovery as _pane_recovery
    from stackshot.service import mover_steps as _mover_steps
    from stackshot.service import owner_words as _owner_words
    from stackshot.service import telling
    from stackshot.audit import hourly as HR, hand_idle as HI, silence as SL, busy_tell as BT
    from stackshot.waits import stall as ST, handoff as HO
    from stackshot.audit import hourly_log as HL
    from stackshot.model import last_activity as LA
    from stackshot.tools import next_report as NR
    _web_publish._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.PUSH = [sys.executable, "-c", "pass"]
    class _Clock:
        """The server's `time` module for the saves below: the pass is given its `now`, and the saves stamp from the server's own clock."""
        t = None
        def __getattr__(self, n): return getattr(time, n)
        def time(self): return time.time() if self.t is None else self.t
    CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = client_reads_svc.time = recycle_svc.time = mprog_svc.time = _wait_fixes_svc.time = _notes_tool.time = _get_tool.time = fleetev.time = migsvc.time = stamp_svc.time = retire_svc.time = ghev_svc.time = pdebt_svc.time = handoff_svc.time = hcold_svc.time = checks_svc.time = proofs_svc.time = released_svc.time = asks_svc.time = audit_ticks_svc.time = wait_gates_svc.time = handover_svc.time = _pane_recovery.time = _mover_steps.time = _owner_words.time = CLK
    _cfg.CFG["audit"]["pattern_review"] = "off"
    _cfg.CFG["audit"]["mode"] = "script"
    sent = []                                                          # every notice the server was asked to send: (items, recipient's id, text, tag)
    def fake_tell(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); return None
    telling.tell_woken = fake_tell
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append(("message", to, text, "message")), "delivered to " + to)[1]
    fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", "", "", "flag"))
    panes = {}; dead = {}                                              # a name -> its pane's status; a name -> why it has no pane
    def fake_status(who, idx=None):
        st = panes.get(who, "")
        if st == "boom": raise OSError("registry unreadable")
        return (st, now0 - 3600) if st else ("", 0.0)
    handoff_svc.handoff_status = fake_status
    def fake_pane(who):
        """The pane word the hourly line reads for a mover (what the agent-state snapshot would give): the dict's status, unknown ("") when it has none."""
        st = panes.get(who, "")
        if st == "boom": raise OSError("agent state unreadable")
        return st
    handoff_svc.handoff_pane = lambda who, idx=None: dead.get(who, "")
    _fleet_sessions_registry._sessions_index = fleetev._sessions_index = pdebt_svc._sessions_index = handoff_svc._sessions_index = hcold_svc._sessions_index = proofs_svc._sessions_index = lambda: {}

    sent_at = []                                                       # when (the fake clock) each notice was sent, in step with `sent`
    def fake_tell2(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); sent_at.append(CLK.t); return None
    telling.tell_woken = fake_tell2
    HRS = 4
    def put(i, mover="team-back", status="open", act=0, project="projects/alpha", log=None, **meta):
        """An open doing item on `mover`; its last real activity was `act` minutes before now0. `log` = [(minutes after the activity, kind)] of audit lines already on it, kind pane | idle | unknown | other | pr."""
        base = {"owner": U["home-main"], "project": project, "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
        base.update(meta)
        at = now0 - act * MIN
        if log is not None:
            ent = []
            for m, k in log:
                t = at + m * MIN
                tx = {"pane": "verified the mover's pane is in a turn (live state only, nothing recorded on the item)", "idle": "idle, nothing verified", "unknown": "a subagent of the mover is running, not tied to an item, nothing verified",
                      "other": "verified a subagent is running on it (live state only, nothing recorded on the item)", "pr": "verified CI failed on PR 5"}[k]
                e = {"at": t, "text": f"Audit 10:00: {tx}", "kind": {"pane": "audit", "other": "audit", "pr": "audit", "idle": "audit_idle", "unknown": "audit_unknown"}[k]}
                if k == "pane": e["pane_only"] = True
                ent.append(e)
            base["hourly_audit"] = {"log": ent}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 2 * MIN, "state_updated": at, "confirmed": now0 - 2 * MIN,
                                                           "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def wr(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))
    def mt(i): return rd(i)["metadata"]
    def lines(i): return HL.log_of(mt(i))
    def wipe():
        for p_ in (T / "store/a").glob("*.json"): p_.unlink()
        sent.clear(); sent_at.clear(); panes.clear(); dead.clear(); audit_ticks_svc._BALANCE_LOGGED.clear(); (T / "store/anchors.json").write_text("{}")
        for k in ("busy_tell", "busy_tell_hours", "hourly_line", "hand_idle"): _cfg.CFG["audit"].pop(k, None)
    def at(m): return now0 + m * MIN                                    # `m` minutes after the item's last activity in the timelines (act=0)
    def hourly(t):
        CLK.t = t
        try: return audit_ticks_svc._hourly_tick(now=t, pane=fake_pane, subagents=lambda who: [], anchored={})
        finally: CLK.t = None
    def tick(t, **kw):
        CLK.t = t
        try: return audit_ticks_svc._busy_tell_tick(now=t, **kw)
        finally: CLK.t = None
    def run(frm, to, step=10, line=True, each=None):
        """The audit ticks of minutes frm..to after the activity: the hourly line, then the busy tell; `each(m)` runs first (an event of the fixture). → the ids told."""
        out = []
        for m in range(frm, to + 1, step):
            if each: each(m)
            if line: hourly(at(m))
            out += tick(at(m))
        return out
    def activity_at(i, t):
        d = rd(i); d["activity"] = d["written_at"] = t; wr(i, d)
    def to_main(): return [x for x in sent if x[1] == U["home-main"]]
    def to(name): return [x for x in sent if x[1] == U[name]]
    def history(i): return [e["text"] for e in ST.log_of(mt(i))]
    def owner_free(): return all(x[1] in U.values() for x in sent) and not any(x[1] in ("Oliver", "") for x in sent)      # every recipient is a session and nobody is the owner
    def S0(): return sent[0] if sent else ("", "", "", "")      # the first notice, or an empty one (a check then fails, it does not raise)
    def first_told(): return (sent_at[0] - now0) / MIN if sent_at else None
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()
    def pane_busy(*names):
        for n in names: panes[n] = "busy"
    def seed(kinds_minutes): return [(m, k) for k, m in kinds_minutes]      # [(kind, minutes after the activity)] -> the `log` of `put`
    SEVEN = [(50 * k, "pane") for k in range(1, 8)]                        # seven busy-only lines, 50 minutes apart: the newest 50 minutes before an activity 400 minutes ago

    # ================================================================ 1. the switch and the threshold
    EXAMPLE = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    check("1 the example config documents `busy_tell = true` and `busy_tell_hours = 4` in [audit]", re.search(r"(?m)^busy_tell = true\b", EXAMPLE) is not None and re.search(r"(?m)^busy_tell_hours = 4\b", EXAMPLE) is not None)
    wipe()
    check("1 with the keys absent the code's defaults are on and 4 hours", BT.enabled() is True and BT.hours() == 4.0)
    def hours_of(v):
        _cfg.CFG["audit"]["busy_tell_hours"] = v
        try: return BT.hours()
        finally: _cfg.CFG["audit"].pop("busy_tell_hours", None)
    check("1 busy_tell_hours: a number is taken, never under 1; text, a boolean, nan and infinity read as 4", hours_of(6) == 6.0 and hours_of(2.5) == 2.5 and hours_of(0) == 1.0 and hours_of(-3) == 1.0 and all(hours_of(v) == 4.0 for v in ("5", True, float("nan"), float("inf"), None, [3])),
          [hours_of(v) for v in (6, 0, -3)])
    for label, val in (("false", False), ("the string true", "true"), ("1", 1), ("yes", "yes")):
        wipe(); put(1, act=400, log=seed([("pane", 50), ("pane", 100), ("pane", 395)])); _cfg.CFG["audit"]["busy_tell"] = val
        check(f"1 {label} leaves it off (only a TOML true leaves it on): nobody is told, nothing is written", BT.enabled() is False and tick(now0) == [] and sent == [] and "busy_tell" not in mt(1))
    wipe(); put(1, act=400, log=SEVEN)
    _cfg.CFG["audit"]["busy_tell"] = True
    check("1 a TOML true switches it on", tick(now0) == ["a1"] and len(to_main()) == 1, sent)
    for label, tgt, name, val in (("a read-only standby copy", _ro, "is_read_only", lambda: True), ("a paused board", handoff_svc, "handoff_paused", lambda: True)):
        wipe(); put(1, act=400, log=SEVEN)
        real = getattr(tgt, name); setattr(tgt, name, val)
        try: got = tick(now0)
        finally: setattr(tgt, name, real)
        check(f"1 {label} tells nobody", got == [] and sent == [] and "busy_tell" not in mt(1))
    wipe(); put(1, act=400, log=SEVEN); _cfg.CFG["audit"]["hourly_line"] = False
    check("1 with the hourly line off the busy tell stands still (the lines it reads are not being written)", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, log=SEVEN); _cfg.CFG["audit"]["mode"] = "agent"
    audit_ticks_svc._silence_tick()
    check("1 …and so does the tick in agent mode", sent == [])
    _cfg.CFG["audit"]["mode"] = "script"

    # ================================================================ 2. the timeline
    wipe(); put(1, act=0); pane_busy("team-back")
    told = run(10, 230)
    check("2 busy-only lines are written (the audit's own: kind audit, only the pane, marked pane_only) and nobody is told in the first 3 h 50 min", told == [] and sent == [] and len(lines(1)) >= 4 and all(l["kind"] == "audit" and l.get("pane_only") is True for l in lines(1)), (told, lines(1)))
    check("2 the activity clock is untouched by the audit's lines (they are no activity)", SL.clock(rd(1), "team-back") == now0 and rd(1)["activity"] == now0)
    check("2 3 h 59 min: still nobody", tick(at(239)) == [] and sent == [])
    got = tick(at(240))
    check("2 4 h: the -main agent is told, once", got == ["a1"] and len(sent) == 1 and S0()[1] == U["home-main"] and S0()[0] == "a1", (got, sent))
    m = S0()[2]
    check("2 the message is the front agent's form: no owner mark (nothing is for him), the stall tag that gets it delivered, the item and its project, the mover, about 4 hours, a request to look, no reply owed, the tag the ladder's notices use",
          m.startswith("[stackshot] ") and _web_tools_text._FOR_OWNER not in m and 'home · item 1' in m and "projects/alpha" in m and "team-back" in m and "about 4 hours" in m and "Please look" in m and "pane is in a turn" in m and "No reply is owed" in m and S0()[3] == "stall", m)
    check("2 one History line says who was told, and the record is on the item (told at 4 h, the stretch counting from the last activity)", len(history(1)) == 1 and "home-main was told" in history(1)[0] and "about 4 hours" in history(1)[0]
          and mt(1).get("busy_tell") == {"at": at(240), "to": "home-main", "kind": "main", "since": now0}, (history(1), mt(1).get("busy_tell")))
    told2 = run(250, 360)
    check("2 5 h and 6 h: still only that one message and one record (told once per stretch)", told2 == [] and len(sent) == 1 and len(history(1)) == 1 and mt(1).get("busy_tell", {}).get("at") == at(240) and owner_free(), (told2, len(sent)))
    check("2 the audit kept writing its hourly lines meanwhile, and none of them moved the clock", len(lines(1)) >= 6 and SL.clock(rd(1), "team-back") == now0)

    # ================================================================ 3. the stretch ends
    wipe(); put(1, act=0); pane_busy("team-back")
    run(10, 120); activity_at(1, at(120)); told = run(130, 350)
    check("3 real activity in the middle resets the stretch: nobody is told at 4 h after the first activity (and 3 h 50 min after the second)", told == [] and sent == [], (told, sent_at))
    told = run(360, 370)
    check("3 …the tell comes 4 h after the activity that reset it", told == ["a1"] and first_told() == 360 and mt(1).get("busy_tell", {}).get("since") == at(120), (told, first_told(), mt(1).get("busy_tell")))
    def pr_event(m):
        if m == 140:
            d = rd(1); d["metadata"]["last_activity"] = {"at": at(138), "kind": "ci_result", "what": "CI failed on PR 5"}; wr(1, d)      # a recorded event: it verifies the next line besides the pane and moves no clock
    wipe(); put(1, act=0); pane_busy("team-back")
    told = run(10, 400, each=pr_event)
    other = [l for l in lines(1) if not l.get("pane_only")]
    check("3 a line that verified something else besides the pane ends the stretch: the tell comes 4 h after it, not 4 h after the activity", len(other) >= 1 and told == ["a1"] and sent_at[0] >= other[-1]["at"] + 4 * H - 1 and first_told() > 240, (told, first_told(), [(l["at"] - now0) / 60 for l in other]))
    def idle_window(m):
        panes["team-back"] = "idle" if 95 <= m <= 130 else "busy"
    wipe(); put(1, act=0); pane_busy("team-back")
    told = run(10, 420, each=idle_window)
    idl = [l for l in lines(1) if l["kind"] == "audit_idle"]
    check("3 an idle line mid-way ends the stretch: nobody is told at 4 h, the tell comes 4 h after the last idle line", told == ["a1"] and first_told() > 240 and (not idl or sent_at[0] >= idl[-1]["at"] + 4 * H - 1), (told, first_told(), [(l["at"] - now0) / 60 for l in idl]))
    wipe(); put(1, act=0); put(2, mover="team-back", act=0); pane_busy("team-back")
    told = run(10, 400)
    check("3 a mover with several items on an agent has none verified by its pane (the lines are idle), so nothing is told of busy", told == [] and sent == [] and all(l["kind"] == "audit_idle" for l in lines(1)), (told, lines(1)))

    # ================================================================ 4. an idle line is the idle hand-over's
    wipe(); put(1, act=0); panes["team-back"] = "idle"
    told = run(10, 400)
    check("4 an item whose lines are all idle is not told of, whatever the hours", told == [] and sent == [] and lines(1) and all(l["kind"] == "audit_idle" for l in lines(1)), (told, sent))
    wipe(); put(1, act=300, log=seed([("pane", 50), ("pane", 100), ("pane", 150), ("pane", 200), ("pane", 250), ("idle", 295)]))
    check("4 an item with an idle line as its newest is not told of even when its pane lines are old enough…", tick(now0) == [] and sent == [])
    check("4 …and the idle hand-over finds it (it is that pass's case)", [g for g, _r in HI.due_all(NR.load_all(None), now0, audit_ticks_svc._silence_env().is_front)] == ["a1"])
    wipe(); put(1, act=370, log=seed([("pane", 50), ("pane", 100), ("idle", 150), ("pane", 200), ("pane", 250), ("pane", 300)]))
    check("4 an idle line in the middle of the lines moves the start to it: 250 minutes after it is not yet 4 h, so nobody is told", tick(now0) == [] and sent == [])
    wipe(); put(1, act=450, log=seed([("pane", 50), ("pane", 100), ("idle", 150), ("pane", 200), ("pane", 250), ("pane", 300), ("pane", 350), ("pane", 400)]))
    check("4 …and past 4 h after it the pane-only lines since tell -main", tick(now0) == ["a1"] and mt(1).get("busy_tell", {}).get("since") == now0 - 450 * MIN + 150 * MIN and len(to_main()) == 1, (mt(1).get("busy_tell"), sent))

    # ================================================================ 5. a front agent's item
    wipe(); put(1, mover="beta-main", act=0); pane_busy("beta-main")
    told = run(10, 230)
    check("5 a front agent's item: nobody is told before 4 h", told == [] and sent == [] and lines(1) and all(l["kind"] == "audit" for l in lines(1)), (told, lines(1)))
    told = run(240, 360)
    check("5 at 4 h the front agent ITSELF is told, once (beta-main holds it; -main of the project, home-main, is not), never the owner", told == ["a1"] and len(sent) == 1 and S0()[1] == U["beta-main"] and to_main() == [] and owner_free(), (told, sent))
    m = S0()[2]
    check("5 its message is for the holder: no owner mark, no write but the hourly lines for about 4 hours, write a line or say what blocks it, no reply owed", m.startswith("[stackshot] ") and _web_tools_text._FOR_OWNER not in m and "no write on it but the hourly audit lines" in m and "about 4 hours" in m and "No reply is owed" in m and S0()[3] == "stall", m)
    check("5 the History line names the front agent and the record says kind front", len(history(1)) == 1 and "beta-main was told" in history(1)[0] and mt(1).get("busy_tell", {}).get("kind") == "front" and mt(1).get("busy_tell", {}).get("to") == "beta-main", (history(1), mt(1).get("busy_tell")))
    wipe(); put(1, mover="beta-main", act=0); panes["beta-main"] = "idle"
    _cfg.CFG.setdefault("audit", {})["mover_tell"] = False  # with the idle mover's tell on, it speaks for this item (hand_idle.tell_covers) and the busy-stretch tell stays out
    try: told = run(10, 250)
    finally: _cfg.CFG["audit"].pop("mover_tell", None)
    check("5 a front agent's item with idle lines (its pane is not in a turn) is told too: only hourly lines for 4 h, whatever they said", told == ["a1"] and S0()[1] == U["beta-main"] and len(sent) == 1 and all(l["kind"] == "audit_idle" for l in lines(1)), (told, sent))
    wipe(); put(1, mover="beta-main", act=0); panes["beta-main"] = "idle"
    told = run(10, 250)
    check("5 with the idle mover's tell on, the busy-stretch tell leaves a front agent's item with an open step and idle lines to it (no second message)", told == [] and sent == [], (told, sent))
    wipe(); put(1, mover="beta-main", act=0); pane_busy("beta-main")
    run(10, 120); activity_at(1, at(120)); told = run(130, 350)
    check("5 real activity on a front agent's item resets it (nobody is told 4 h after the first activity, the tell comes 4 h after the second)", told == [] and sent == [], (told, sent_at))
    told = run(360, 370)
    check("5 …", told == ["a1"] and first_told() == 360 and S0()[1] == U["beta-main"], (told, first_told()))
    wipe(); put(1, mover="beta-main", act=0, project="projects/beta"); pane_busy("beta-main")
    told = run(10, 250)
    check("5 a front agent that is its own project's -main agent is told itself, in the front wording", told == ["a1"] and len(sent) == 1 and S0()[1] == U["beta-main"] and "no write on it but the hourly audit lines" in S0()[2], (told, sent))

    wipe(); put(1, mover="beta-main", act=400, log=[])
    check("5 a front agent's item with no audit line since its last activity is not told of (nothing says it was watched)", tick(now0) == [] and sent == [])
    wipe(); put(1, mover="beta-main", act=400, log=SEVEN)
    check("5 …and with its lines it is (the same item, the front agent itself)", tick(now0) == ["a1"] and S0()[1] == U["beta-main"] and len(sent) == 1)

    # ================================================================ 6. -main
    wipe(); put(1, act=400, log=SEVEN)
    real_main = _agents._main_agent; _agents._main_agent = lambda p: ""
    try:
        with _Err() as err: got = tick(now0)
        check("6 a project with no -main agent is a log line, tells nobody and never raises", got == [] and sent == [] and "no -main agent to tell" in err.text and "busy_tell" not in mt(1) and history(1) == [], (got, err.text))
        with _Err() as err2: tick(now0 + 10 * MIN)
        check("6 …the line is logged once an hour per item, not at every tick", err2.text == "", err2.text)
    finally: _agents._main_agent = real_main
    check("6 …and when a -main agent appears the item is told of then, while its newest line is still fresh (nothing was marked)", tick(now0 + 12 * MIN) == ["a1"] and len(to_main()) == 1)
    wipe(); put(1, act=400, log=SEVEN)
    _agents._main_agent = lambda p: "Oliver"
    try: got = tick(now0)
    finally: _agents._main_agent = real_main
    check("6 a -main agent that is the owner is no one to tell", got == [] and sent == [], (got, sent))
    wipe(); put(1, mover="team-back", act=400, log=SEVEN)
    _agents._main_agent = lambda p: "team-back"
    try: got = tick(now0)
    finally: _agents._main_agent = real_main
    check("6 a mover that is itself the project's -main agent is told in the front wording, once", got == ["a1"] and len(sent) == 1 and S0()[1] == U["team-back"] and "no write on it but the hourly audit lines" in S0()[2], (got, sent))
    wipe(); put(1, mover="team-back", act=400, log=SEVEN); put(2, mover="team-aux", act=400, log=SEVEN); put(3, mover="team-aux", act=0, log=[])
    got = tick(now0)
    check("6 several items for one -main agent are one message, one line each, naming both ids", got == ["a1", "a2"] and len(sent) == 1 and S0()[0] == "a1,a2" and S0()[2].count("\n- ") == 2 and S0()[1] == U["home-main"], (got, sent))

    # ================================================================ 7. once
    wipe(); put(1, act=0); pane_busy("team-back"); run(10, 245)
    check("7 told once, the record on the item itself (its own metadata key, apart from hand_idle and balance)", len(sent) == 1 and set(mt(1).get("busy_tell", {})) == {"at", "to", "kind", "since"} and "hand_idle" not in mt(1) and "balance" not in mt(1))
    import importlib
    importlib.reload(BT); audit_ticks_svc._BALANCE_LOGGED.clear()
    told = run(250, 400)
    check("7 a restart (the module reloaded, nothing held in memory) does not tell again: the record is in the store", told == [] and len(sent) == 1, (told, len(sent)))
    d = rd(1); d["metadata"]["busy_tell"] = {"at": "yesterday", "to": 1}; wr(1, d)
    check("7 a torn record is no record: the stretch is told of again, and the new record is whole", tick(at(410)) == ["a1"] and len(sent) == 2 and isinstance(mt(1).get("busy_tell", {}).get("at"), float))
    d = rd(1); d["metadata"]["busy_tell"] = {"at": float("nan")}; wr(1, d)
    check("7 …a nan time is none either", tick(at(420)) == ["a1"])
    activity_at(1, at(430)); d = rd(1); d["metadata"]["busy_tell"] = {"at": at(420), "to": "home-main", "kind": "main", "since": now0}; wr(1, d)
    for m in range(440, 700, 10): hourly(at(m))
    n0 = len(sent); tick(at(430 + 239)); n1 = len(sent); tick(at(430 + 240))
    check("7 a new stretch (activity after the record) is told again 4 h after it, not before", n1 == n0 and len(sent) == n0 + 1 and mt(1).get("busy_tell", {}).get("since") == at(430), (n0, n1, len(sent)))

    wipe(); put(1, act=400, log=SEVEN); snap = NR.load_all(None); activity_at(1, now0 - 5 * MIN)
    check("7 the item is read again under the lock: a write that came after the pass read it ends the tell", tick(now0, items=snap) == [] and sent == [] and "busy_tell" not in mt(1), (sent, mt(1).get("busy_tell")))
    wipe(); put(1, act=400, log=SEVEN); snap = NR.load_all(None); d = rd(1); d["metadata"]["busy_tell"] = {"at": now0 - MIN, "to": "home-main", "kind": "main", "since": now0 - 400 * MIN}; wr(1, d)
    check("7 …and so does a tell that came after it (told once, though the pass's own read had no record)", tick(now0, items=snap) == [] and sent == [])

    # ================================================================ 8. what is read
    wipe(); put(1, act=400, log=[(50, "pane"), (100, "pane"), (150, "pane"), (200, "pane"), (250, "pane"), (300, "pane"), (350, "pane"), (700, "idle")])
    check("8 a line dated ahead of now is not read (an idle line in the future would end the stretch)", tick(now0) == ["a1"] and mt(1).get("busy_tell", {}).get("since") == now0 - 400 * MIN)
    wipe(); put(1, act=700, log=[(50, "pane"), (100, "pane"), (150, "pane")])
    check("8 a stretch whose newest line is old (the hourly pass is off, or the item left the agent since) is no news", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, log=[])
    check("8 an item with no audit line at all is not told of (nothing says it was watched)", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, hourly_audit={"log": [{"at": "bad", "text": "x", "kind": "audit", "pane_only": True}, {"at": float("inf"), "text": "x", "kind": "audit", "pane_only": True}, "not a dict", {"at": now0 - 100 * MIN, "kind": "audit", "pane_only": True},
                                                  {"at": now0 - 10 * MIN, "text": "Audit 10:00: verified the mover's pane is in a turn", "kind": "audit", "pane_only": True}, {"at": now0 - 20 * MIN, "text": "Audit 10:00: verified x", "kind": "audit", "pane_only": "yes"}]})
    with _Err() as err3: got = tick(now0)
    check("8 torn log entries are left out and never raise (a pane_only that is not a true is no mark, and it ends the stretch)", err3.text == "" and got == [] and sent == [], (got, err3.text))
    wipe(); put(1, act=400, log=SEVEN, hold=True)
    check("8 an item on hold is left alone", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, log=SEVEN, wait_kind="relay")
    check("8 an item the board shows waiting is left alone", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, status="completed", log=SEVEN, outcome="done")
    check("8 a closed item is left alone", tick(now0) == [] and sent == [])
    wipe(); put(1, mover="Oliver", act=400, log=SEVEN, needs=["decision"], ask="pick one", state="your-call", next="Oliver: pick")
    check("8 the owner's item is left alone and the owner is never told", tick(now0) == [] and sent == [])
    wipe(); put(1, act=400, log=SEVEN); d = rd(1); d["metadata"]["next"] = 7; d["metadata"]["needs"] = {"x": 1}; wr(1, d); put(2, act=400, log=SEVEN); wr(3, {"status": "open", "metadata": "torn"})
    with _Err() as err4: got = tick(now0)
    check("8 an item that cannot be read is left out and stops no other", "a2" in got and len(to_main()) == 1, (got, err4.text))
    wipe(); put(1, act=400, log=SEVEN)
    fr = telling.front_keeper; telling.front_keeper = lambda w, p, strict=False, unread_front=False: (_ for _ in ()).throw(OSError("roles unreadable"))
    try: got = tick(now0)
    finally: telling.front_keeper = fr
    check("8 a front test that cannot answer reads as front: the holder is told, never a guess at -main", got == ["a1"] and S0()[1] == U["team-back"] and "no write on it but the hourly audit lines" in S0()[2], (got, sent))

    # ================================================================ 9. the threshold in the config, never the owner, the tick
    for hrs, expect in ((2, 120), (6, 360)):
        wipe(); put(1, act=0); pane_busy("team-back"); _cfg.CFG["audit"]["busy_tell_hours"] = hrs
        told = run(10, expect - 10); before = list(sent); told += run(expect, expect + 10)
        check(f"9 busy_tell_hours = {hrs}: nobody told before {hrs} h, the -main agent told at {hrs} h, the message says about {hrs} hours", before == [] and told == ["a1"] and first_told() == expect and f"about {hrs} hours" in S0()[2], (before, told, first_told()))
    wipe(); put(1, act=0); pane_busy("team-back"); _cfg.CFG["audit"]["busy_tell"] = False
    check("9 the switch off: nothing is told and nothing written over 6 h", run(10, 360) == [] and sent == [] and "busy_tell" not in mt(1))
    _cfg.CFG["audit"]["busy_tell"] = True
    check("9 …and switched on again, the stretch that ran meanwhile is told of at the next tick", tick(at(370)) == ["a1"] and len(sent) == 1)
    order = []
    real = (audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick)
    audit_ticks_svc._hourly_tick = lambda *a, **k: order.append("hourly"); audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand"); audit_ticks_svc._busy_tell_tick = lambda *a, **k: order.append("busy")
    try: audit_ticks_svc._silence_tick()
    finally: audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick = real
    check("9 `_silence_tick` runs the busy tell last, after the hourly line and the idle hand-over", order == ["hourly", "hand", "busy"], order)
    def boom(*a, **k): raise OSError("store gone")
    order.clear()
    audit_ticks_svc._hourly_tick = lambda *a, **k: order.append("hourly"); audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand"); audit_ticks_svc._busy_tell_tick = boom
    try:
        with _Err() as err5: audit_ticks_svc._silence_tick()
    finally: audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick = real
    check("9 a failure in the busy tell is a stderr line and stops nothing (the lines before it have run)", order == ["hourly", "hand"] and "long busy stretches not told: OSError" in err5.text, (order, err5.text))
    order.clear()
    audit_ticks_svc._hourly_tick = boom; audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand"); audit_ticks_svc._busy_tell_tick = lambda *a, **k: order.append("busy")
    try:
        with _Err(): audit_ticks_svc._silence_tick()
    finally: audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick = real
    check("9 …and a failure in the hourly line stops neither of the others", order == ["hand", "busy"], order)
    check("9 the hourly log marks a pane-only line and no other (an idle, a subagent and a recorded-event line carry no mark)",
          HR.pane_only({"kind": "audit", "verified": [HR.PANE], "recorded": []}) and not HR.pane_only({"kind": "audit", "verified": [HR.PANE, "a subagent is running on it"], "recorded": []})
          and not HR.pane_only({"kind": "audit", "verified": [HR.PANE, "CI failed on PR 5"], "recorded": ["CI failed on PR 5"]}) and not HR.pane_only({"kind": "audit_idle", "verified": [], "recorded": []})
          and not HR.pane_only({"kind": "audit_unknown", "verified": [], "recorded": []}) and not HR.pane_only(None) and not HR.pane_only({"kind": "audit", "verified": ["a subagent is running on it"], "recorded": []}))
    m9 = {}; HL.note(m9, 5.0, "a", "audit", pane_only=True); HL.note(m9, 6.0, "b", "audit"); HL.note(m9, 7.0, "c", "audit_idle")
    check("9 the entry carries pane_only only when it is true, and a later note keeps the earlier marks", HL.log_of(m9)[0].get("pane_only") is True and "pane_only" not in HL.log_of(m9)[1] and "pane_only" not in HL.log_of(m9)[2])

    # ================================================================ 10. a recorded commit, how long it says, a future record, and the lines no other check pinned
    def commit_event(m):
        if m == 140:
            d = rd(1); d["metadata"]["last_activity"] = {"at": at(138), "kind": "commit", "what": "commit on PR 5"}; wr(1, d)      # a new head commit on the tied pull request: recorded, and it moves no clock
    wipe(); put(1, act=0); pane_busy("team-back")
    told = run(10, 400, each=commit_event)
    other = [l for l in lines(1) if not l.get("pane_only")]
    check("10 a recorded commit with a busy pane verifies the line besides the pane (the line names both), so it carries no pane_only mark", len(other) == 1 and other[0]["kind"] == "audit" and "commit on PR 5" in other[0]["text"] and "pane is in a turn" in other[0]["text"], other)
    check("10 …and it ends the stretch like a CI result does: nobody is told at 4 h after the first activity, the tell comes 4 h after that line", told == ["a1"] and first_told() > 240 and sent_at[0] >= other[-1]["at"] + 4 * H - 1, (told, first_told(), [(l["at"] - now0) / 60 for l in other]))
    item_c = {"metadata": {"last_activity": {"at": now0 - 600, "kind": "commit", "what": "commit on PR 5"}}}
    vc, rc = HR.verified(item_c, item_c["metadata"], "team-back", now0, lambda who: "busy", None, None, None)
    check("10 hourly.verified: a commit newer than an hour verifies (recorded) and makes the line no pane-only one; one older than an hour verifies nothing", rc == ["commit on PR 5"] and not HR.pane_only({"kind": "audit", "verified": vc, "recorded": rc})
          and HR.verified({"metadata": {"last_activity": {"at": now0 - 2 * H, "kind": "commit", "what": "commit on PR 5"}}}, {"last_activity": {"at": now0 - 2 * H, "kind": "commit", "what": "commit on PR 5"}}, "team-back", now0, lambda who: "idle", None, None, None) == ([], []), (vc, rc))

    # the length it says is the real one (whole hours, never under the threshold)
    wipe(); put(1, mover="beta-main", act=3000, log=[(2900, "pane")])      # beta-main is a front agent of projects/alpha (it is the keeper of projects/beta, which is the own-main case: a background mover under the two-line rule)
    check("10 a front agent's item quiet for 50 hours is told so (about 50 hours), in the message and the History line, not as the threshold's 4", tick(now0) == ["a1"] and "about 50 hours" in S0()[2] and "about 4 hours" not in S0()[2] and "about 50 hours" in history(1)[0] and "about 4 hours" not in history(1)[0], (sent, history(1)))
    wipe(); put(1, act=400, log=SEVEN)
    check("10 a background mover's stretch that is 6 h 40 min old when first seen says about 6 hours (the real time in whole hours, rounded down)", tick(now0) == ["a1"] and "about 6 hours" in S0()[2] and "about 6 hours" in history(1)[0], (sent, history(1)))
    wipe(); put(1, act=0); pane_busy("team-back"); run(10, 235); told = run(240, 250)
    check("10 …and a stretch told on the tick it turns 4 h still says about 4 hours", told == ["a1"] and "about 4 hours" in S0()[2] and "about 4 hours" in history(1)[0], (sent, history(1)))
    wipe(); put(1, act=70, log=[(50, "pane"), (60, "pane")]); _cfg.CFG["audit"]["busy_tell_hours"] = 1
    check("10 a one-hour threshold reads `about 1 hour`, never `1 hours`", tick(now0) == ["a1"] and "about 1 hour (" in S0()[2] and "1 hours" not in S0()[2] and "about 1 hour:" in history(1)[0], (sent, history(1)))
    wipe(); put(1, act=0); pane_busy("team-back"); _cfg.CFG["audit"]["busy_tell_hours"] = 2.5; run(10, 140)
    check("10 a threshold of 2.5 hours keeps its own wording when the stretch is just that long (never below it: 2 h 30 min is not `2 hours`)", tick(at(150)) == ["a1"] and "about 2.5 hours" in S0()[2], sent)
    check("10 BT.span: the real hours rounded down, never under the threshold", BT.span(0.0, 4 * H, 4) == "4 hours" and BT.span(0.0, 4 * H + 60, 4) == "4 hours" and BT.span(0.0, 50.3 * H, 4) == "50 hours" and BT.span(0.0, 3 * H, 4) == "4 hours"
          and BT.span(0.0, 3.2 * H, 2.5) == "3 hours" and BT.span(0.0, 2.6 * H, 2.5) == "2.5 hours" and BT.span(0.0, 2.5 * H, 2.5) == "2.5 hours" and BT.span(0.0, 6.9 * H, 4) == "6 hours" and BT.span(0.0, H, 1) == "1 hour", [BT.span(0.0, x * H, 4) for x in (4, 50.3, 3)])

    # a record dated in the future is no record
    wipe(); put(1, act=400, log=SEVEN); d = rd(1); d["metadata"]["busy_tell"] = {"at": now0 + 3 * H, "to": "home-main", "kind": "main", "since": now0 - 400 * MIN}; wr(1, d)
    check("10 a told-record dated 3 hours ahead of now is no record: the stretch is told, and the new record is dated now", tick(now0) == ["a1"] and len(to_main()) == 1 and mt(1)["busy_tell"]["at"] == now0, (sent, mt(1).get("busy_tell")))
    wipe(); put(1, act=400, log=SEVEN); d = rd(1); d["metadata"]["busy_tell"] = {"at": now0 + 30 * MIN, "to": "home-main", "kind": "main", "since": now0 - 400 * MIN}; wr(1, d)
    check("10 …a record dated half an hour ahead (a clock skew inside the audit's hour) still counts: told once, not again", tick(now0) == [] and sent == [], sent)
    check("10 BT.told_since: a record at or after the start counts, one before it, a torn one and one more than an hour ahead do not",
          BT.told_since({"busy_tell": {"at": 100.0}}, 100.0, 200.0) and not BT.told_since({"busy_tell": {"at": 99.0}}, 100.0, 200.0) and not BT.told_since({"busy_tell": {"at": "x"}}, 100.0, 200.0)
          and BT.told_since({"busy_tell": {"at": 200.0 + H}}, 100.0, 200.0) and not BT.told_since({"busy_tell": {"at": 201.0 + H}}, 100.0, 200.0) and not BT.told_since(None, 100.0, 200.0))

    # lines older than the item's last activity make nothing due
    wipe(); put(1, act=100, log=[(-250, "idle"), (-20, "pane")])
    check("10 a background item whose only lines are older than its last activity is not due (an old idle line would otherwise start a stretch 6 h back)", tick(now0) == [] and sent == [], sent)
    wipe(); put(1, mover="beta-main", act=250, log=[(-10, "pane")])
    check("10 a front agent's item whose only line is older than its last activity is not told (the lines must come after the activity)", tick(now0) == [] and sent == [], sent)

    # the newest line must be a pane-only one, over 4 h old included (the slow cadence reaches it)
    for label, lg in (("a line that verified something else", [(50, "pane"), (100, "pane"), (150, "pane"), (200, "other")]), ("an idle line", [(50, "pane"), (100, "pane"), (150, "idle")]),
                      ("an unknown line", [(50, "pane"), (100, "pane"), (200, "unknown")])):
        wipe(); put(1, act=520, log=lg)
        check(f"10 a stretch whose newest line is {label} is not told as busy, though it started over 4 h ago", tick(now0) == [] and sent == [] and "busy_tell" not in mt(1), (sent, lg))

    # a line that verified something else, or an idle one, in the middle resets the run
    def due_row(i, front_test=None):
        return BT.due(NR.load_all(None), f"a{i}", now0, front_test if front_test is not None else (lambda who, project: False), None, 4.0)
    wipe(); put(1, act=450, log=seed([("pane", 50), ("pane", 100), ("idle", 150), ("pane", 200), ("pane", 250), ("pane", 300), ("pane", 350), ("pane", 400)]))
    r13 = due_row(1)
    check("10 an idle line in the middle resets the run: the lines of the stretch are the five after it", r13 is not None and r13["lines"] == 5 and r13["kind"] == "main" and r13["since"] == now0 - 300 * MIN, r13)
    wipe(); put(1, act=450, log=seed([("pane", 50), ("pane", 100), ("other", 150), ("pane", 200), ("pane", 250), ("pane", 300), ("pane", 350), ("pane", 400)]))
    r13 = due_row(1)
    check("10 a line that verified something else in the middle resets the run too (five lines, counted from it)", r13 is not None and r13["lines"] == 5 and r13["since"] == now0 - 300 * MIN, r13)
    wipe(); put(1, act=450, log=seed([("pane", 50), ("pane", 100), ("unknown", 150), ("pane", 200), ("pane", 250), ("pane", 300), ("pane", 350), ("pane", 400)]))
    r13 = due_row(1)
    check("10 …and an unknown line the same", r13 is not None and r13["lines"] == 5 and r13["since"] == now0 - 300 * MIN, r13)

    # a front test that raises reads as front (the holder is told, never a guess at -main)
    def front_raises(who, project): raise OSError("roles unreadable")
    wipe(); put(1, act=400, log=SEVEN)
    r16 = due_row(1, front_raises); r16b = due_row(1)
    check("10 BT.due with a front test that raises reads the mover as front (kind front, counted from the last activity); the same item with a front test that says no is a -main case", r16 is not None and r16["kind"] == BT.KIND_FRONT and r16["since"] == now0 - 400 * MIN and r16["mover"] == "team-back"
          and r16b is not None and r16b["kind"] == BT.KIND_MAIN, (r16, r16b))
    check("10 BT.due with no front test at all reads none as front", BT.due(NR.load_all(None), "a1", now0, None, None, 4.0)["kind"] == BT.KIND_MAIN)

    # the open check: an item that closes between the pass's read and the locked re-read is not told
    wipe(); put(1, act=400, log=SEVEN); snap = NR.load_all(None); d = rd(1); d["status"] = "completed"; d["metadata"]["outcome"] = "done"; wr(1, d)
    check("10 an item closed after the pass read it is not told (the re-read under the lock sees it closed)", tick(now0, items=snap) == [] and sent == [] and "busy_tell" not in mt(1), (sent, mt(1).get("busy_tell")))
    closed = NR.load_all(None)
    check("10 BT.due itself refuses a closed item and a missing one (the check is its own, not only due_all's)", BT.due(closed, "a1", now0, lambda w, p: False, None, 4.0) is None and BT.due(closed, "a99", now0, lambda w, p: False, None, 4.0) is None)

    # ================================================================ 11. a stretch is only built from lines about an hour apart
    def due_rows(**kw): return BT.due(NR.load_all(None), "a1", now0, lambda who, project: False, kw.get("queue"), kw.get("hrs", 4.0))
    LIMIT = 65                                                         # minutes: BT.EXTEND_GAP = hourly.HOUR + hourly.SLACK
    check("11 BT.EXTEND_GAP is the fast cadence's hour plus the tick's slack, taken from the hourly module's own constants, and a stretch needs two pane-only lines",
          BT.EXTEND_GAP == HR.HOUR + HR.SLACK and BT.EXTEND_GAP == LIMIT * MIN and BT.MIN_LINES == 2, (BT.EXTEND_GAP, BT.MIN_LINES))

    # the slow cadence: a CI result a few hours before a line that is pane-only because the hourly check sees events only up to an hour old
    wipe(); put(1, act=29 * 60 + 20, log=[(23 * 60 + 20, "pr"), (29 * 60 + 20, "pane")])
    check("11 the reviewer's scenario: a line that verified a CI result at 23 h 20, then ONE pane-only line after a 6 h gap (29 h 20): nobody is told, nothing is written", tick(now0) == [] and sent == [] and "busy_tell" not in mt(1) and history(1) == [], (sent, mt(1).get("busy_tell")))
    wipe(); put(1, act=29 * 60 + 20, log=[(23 * 60 + 20, "pr"), (29 * 60 + 20 - 6, "pane"), (29 * 60 + 20, "pane")])
    check("11 …and two pane-only lines 6 minutes apart after that gap are a stretch of 6 minutes, not 6 hours: nobody is told", tick(now0) == [] and sent == [], (sent, mt(1).get("busy_tell")))
    wipe(); put(1, act=0); pane_busy("team-back")
    def slow_ci(m):
        if m == 22 * 60 + 50: d = rd(1); d["metadata"]["last_activity"] = {"at": at(m), "kind": "ci_result", "what": "CI failed on PR 5"}; wr(1, d)
        if m == 27 * 60: d = rd(1); d["metadata"]["last_activity"] = {"at": at(m), "kind": "ci_result", "what": "CI passed on PR 5"}; wr(1, d)
    told = run(10, 31 * 60, each=slow_ci)
    lg = [(l["at"] - now0) / MIN for l in lines(1)]
    check("11 the whole timeline through the real hourly and busy ticks (a CI result at 22 h 50 and another at 27 h): the line after 24 h of silence comes about 6 h after the one before it, and the mover is told ONCE, at 4 h, never again at the slow cadence",
          told == ["a1"] and len(sent) == 1 and first_told() == 240 and any(l - p > 300 for p, l in zip(lg, lg[1:])) and lg[-1] > 24 * 60 and len(to_main()) == 1, (told, first_told(), lg[-8:]))

    # the fast zone: the same item is told 4 hours after the line that ended the earlier stretch
    wipe(); put(1, act=400, log=[(50, "pr")] + [(m, "pane") for m in range(100, 401, 50)])
    r = due_rows()
    check("11 the same item in the fast zone (lines 50 minutes apart) is told once it has been 4 h since the line that verified the CI result", r is not None and r["kind"] == "main" and r["since"] == at(50 - 400) and r["lines"] == 7 and tick(now0) == ["a1"] and len(to_main()) == 1, r)

    # a gap: restarts the stretch at the line after it, unless it is no longer than the limit
    def gap_log(gap, before=((50, 'pane'), (100, 'pane'), (150, 'pane'))):
        lg = list(before); t = lg[-1][0] + gap; lg += [(t, "pane"), (t + 50, "pane"), (t + 100, "pane"), (t + 150, "pane")]
        return lg, t + 150
    for gap, label, told_ in ((LIMIT, "exactly the limit (65 minutes: the hour plus the tick's slack)", True), (61, "61 minutes (a skipped tick)", True), (LIMIT + 1, "66 minutes", False)):
        lg, newest = gap_log(gap); wipe(); put(1, act=newest + 5, log=lg)
        r = due_rows()
        check(f"11 a gap of {label} inside a stretch {'does not restart it: told, the stretch counts from the last activity' if told_ else 'restarts it at the line after the gap: 3 h 50 min of lines since, nobody told'}",
              (r is not None and r["since"] == now0 - (newest + 5) * MIN and r["lines"] == 7) if told_ else (r is None and tick(now0) == [] and sent == []), (gap, r, newest))
    lg, newest = gap_log(LIMIT + 1); wipe(); put(1, act=newest + 5, log=lg)
    check("11 …and the restart is counted from that line: at a two-hour threshold the stretch (2 h 35 min since the line after the gap) is told, from that line", (lambda r: r is not None and r["since"] == now0 - (newest + 5) * MIN + (150 + LIMIT + 1) * MIN and r["lines"] == 4)(BT.due(NR.load_all(None), "a1", now0, lambda w, p: False, None, 2.0)))
    wipe(); put(1, act=500, log=[(400, "pane"), (450, "pane")])
    check("11 the first line after the last real activity is held to the same limit: one 400 minutes after it starts the stretch at its own time (100 min of stretch, not told), the next line extends it", due_rows() is None and tick(now0) == [] and sent == [], sent)
    wipe(); put(1, act=170, log=[(100, "pane"), (150, "pane")])
    r = due_rows(hrs=1.0)
    check("11 a line after a long gap counts as the first line of the new stretch (the restart line and one more are two: told at a one-hour threshold, 2 lines)", r is not None and r["lines"] == 2 and r["since"] == now0 - 70 * MIN, r)

    # two pane-only lines at least
    wipe(); put(1, act=300, log=[(60, "pane")])
    check("11 ONE pane-only line is not a stretch of 4 hours: 5 h after the last activity with a single line (an hour after it) nobody is told", due_rows() is None and tick(now0) == [] and sent == [], sent)
    wipe(); put(1, act=300, log=[(50, "pane"), (100, "pane"), (150, "pane"), (200, "pane"), (250, "pane"), (295, "pane")])
    check("11 …and a run of them is (the same 5 h, a line every 50 minutes, the newest 5 minutes ago)", (lambda r: r is not None and r["lines"] == 6 and r["since"] == now0 - 300 * MIN)(due_rows()) and tick(now0) == ["a1"], sent)
    wipe(); put(1, act=125, log=[(60, "pane")])
    check("11 …and at the shortest threshold (one hour) a single line that is itself fresh is still not a stretch (2 h of quiet, one pane-only line 65 minutes old: MIN_LINES holds)", due_rows(hrs=1.0) is None and BT.due(NR.load_all(None), "a1", now0, lambda w, p: False, None, 1.0) is None, sent)
    wipe(); put(1, act=125, log=[(60, "pane"), (100, "pane")])
    check("11 …and two lines at that threshold are", (lambda r: r is not None and r["lines"] == 2)(due_rows(hrs=1.0)))
    wipe(); put(1, mover="beta-main", act=300, log=[(60, "pane")])
    check("11 the front agent's rule is unchanged: one line since its last activity, and 5 h of quiet, tell that front agent itself", tick(now0) == ["a1"] and S0()[1] == U["beta-main"] and "no write on it but the hourly audit lines" in S0()[2] and "pull request" not in S0()[2], sent)
    for who, proj in (("team-back", "projects/alpha"), ("beta-main", "projects/alpha")):
        pass
    r_bt = BT.stretch_start({"hourly_audit": {"log": [{"at": 100.0, "text": "x", "kind": "audit", "pane_only": True}, {"at": 100.0 + LIMIT * MIN, "text": "x", "kind": "audit", "pane_only": True}]}}, 0.0, 10 ** 6)
    r_bt2 = BT.stretch_start({"hourly_audit": {"log": [{"at": 100.0, "text": "x", "kind": "audit", "pane_only": True}, {"at": 100.0 + LIMIT * MIN + 1, "text": "x", "kind": "audit", "pane_only": True}]}}, 0.0, 10 ** 6)
    check("11 BT.stretch_start: two lines exactly the limit apart are one stretch from the activity; one second more and the stretch restarts at the second line, with one line, so there is none", r_bt == (0.0, 2) and r_bt2 is None, (r_bt, r_bt2))

    # the History line of both wordings, the freshness margin, one unreadable item among others, a queued item
    wipe(); put(1, act=400, log=SEVEN); tick(now0)
    check("11 the History line of a background mover's item, word for word", history(1) == ["team-back's item has had only a busy pane for its hourly audit lines for about 6 hours: home-main was told"], history(1))
    check("11 …and the message to -main, word for word up to the shared tail", S0()[2].split("\n")[1] == "[stackshot] [home] item 1 \"[home] item 1\" (projects/alpha): team-back has looked busy for about 6 hours (every audit line since said only that its pane is in a turn) with no step change, pull request event or other sign of progress on this item. Please look at what it is doing."
          or "has looked busy for about 6 hours (every audit line since said only that its pane is in a turn) with no step change, pull request event or other sign of progress on this item. Please look at what it is doing." in S0()[2], S0()[2])
    wipe(); put(1, mover="beta-main", act=400, log=SEVEN); tick(now0)
    check("11 the History line of a front agent's item, word for word", history(1) == ["beta-main's item has had no write but the hourly audit lines for about 6 hours: beta-main was told"], history(1))
    check("11 …and its message says no write but the hourly audit lines, and asks for a line or what blocks it, and claims no pull request event", "no write on it but the hourly audit lines for about 6 hours. If you are at work on it, write a line on it; if you are not, say what blocks it or hand it on." in S0()[2] and "pull request" not in S0()[2], S0()[2])

    FRESH_MIN = 375                                                    # FRESH = the slow cadence's 6 h plus 15 minutes: a FRONT agent's margin
    check("11 BT.FRESH is the slow cadence's 6 h plus a quarter of an hour, and a background mover's margin is the stretch's own gap (BT.EXTEND_GAP, 65 minutes)", BT.FRESH == HR.SLOW_EVERY + 900.0 and BT.FRESH == FRESH_MIN * MIN and BT.EXTEND_GAP == LIMIT * MIN, (BT.FRESH, BT.EXTEND_GAP))
    for ago, told_, label in ((LIMIT, True, "65 minutes old (exactly the gap that joins two lines) still counts as a fresh line"), (LIMIT + 1, False, "66 minutes old is no news"), (FRESH_MIN, False, "6 h 15 min old (the old margin) is no news")):
        wipe(); put(1, act=350 + ago, log=[(50 * k, "pane") for k in range(1, 8)])
        check(f"11 the freshness margin of a background mover's item: a stretch of 4 h and more whose newest line is {label}: {'told' if told_ else 'nobody told, nothing written'}",
              (tick(now0) == ["a1"] and len(to_main()) == 1) if told_ else (tick(now0) == [] and sent == [] and "busy_tell" not in mt(1) and BT.due(NR.load_all(None), "a1", now0, lambda w, p: False, None, 4.0) is None), (ago, sent))
    wipe(); put(1, mover="beta-main", act=110 + FRESH_MIN + 15, log=[(60, "pane"), (110, "pane")])
    check("11 the front agent's item keeps the wide margin (6 h 30 min since its newest line: nobody told)", tick(now0) == [] and sent == [])
    wipe(); put(1, mover="beta-main", act=110 + FRESH_MIN, log=[(60, "pane"), (110, "pane")])
    check("11 …and 6 h 15 min is fresh for it", tick(now0) == ["a1"])
    wipe(); put(1, mover="beta-main", act=110 + FRESH_MIN, log=[(60, "pane"), (110, "pane")]); put(2, act=110 + FRESH_MIN, log=[(60, "pane"), (110, "pane")])
    check("11 …the same 6 h 15 min old lines of a background mover are not told, the front agent's are", tick(now0) == ["a1"] and S0()[1] == U["beta-main"] and "busy_tell" not in mt(2), sent)

    class _BadQueue(dict):
        def get(self, k, d=None):
            if k == "a2": raise RuntimeError("torn queue entry")
            return dict.get(self, k, d)
    wipe(); put(1, act=400, log=SEVEN); put(2, act=400, log=SEVEN); put(3, mover="team-aux", act=400, log=SEVEN)
    rows = BT.due_all(NR.load_all(None), now0, lambda w, p: False, _BadQueue({"a9": "a8"}), 4.0)
    check("11 BT.due_all: an item whose reading raises is left out and the others are still returned, in id order", [g for g, _r in rows] == ["a1", "a3"], rows)

    _cfg.CFG.setdefault("model", {})["queued_behind"] = True
    try:
        wipe(); put(1, act=400, log=SEVEN); put(2, act=400, log=SEVEN, last_activity={"at": now0 - 10 * MIN, "kind": "audit", "what": "audit verified the mover's pane is in a turn"})      # a2 is the item in hand (activity within the hour: an audit stamp, which holds no tell back), a1 waits behind it
        qm = SL.queued(NR.load_all(None), now0, audit_ticks_svc._silence_env())
        told_ = tick(now0)
        check("11 a queued item is not told: of two items of one mover, the one the board queues behind the item in hand is left out, and the item in hand is told", qm == {"a1": "a2"} and told_ == ["a2"] and len(to_main()) == 1 and "busy_tell" not in mt(1) and "busy_tell" in mt(2), (qm, told_, sent))
    finally: _cfg.CFG["model"].pop("queued_behind", None)
    wipe(); put(1, act=400, log=SEVEN)
    check("11 BT.due: an item the queue shows behind another is not due (the queue passed in is read)", BT.due(NR.load_all(None), "a1", now0, lambda w, p: False, {"a1": "a2"}, 4.0) is None and BT.due(NR.load_all(None), "a1", now0, lambda w, p: False, {"a2": "a1"}, 4.0) is not None)

    # the log keeps eight lines: once it has rolled past the activity, the gap between the activity and the oldest line left says nothing (or a told stretch would read as a new one every time the window moves on)
    wipe(); put(1, act=350, log=[(200 + 20 * k, "pane") for k in range(7)])
    check("11 a log that holds every line since the activity (seven of eight kept) and whose first line comes 200 minutes after it: that line starts the stretch (140 minutes of stretch, nobody told)", due_rows() is None and tick(now0) == [] and sent == [], sent)
    wipe(); put(1, act=350, log=[(200 + 20 * k, "pane") for k in range(8)])
    r = due_rows()
    check("11 …and a full log (eight lines, the oldest 200 minutes after the activity: earlier ones may have rolled off) counts from the activity: told once, as before the window moved", r is not None and r["since"] == now0 - 350 * MIN and r["lines"] == 8, r)

    # …but a full log that still holds a line from before the activity has lost nothing since it: the first new line is held to the gap like any other (the reading is `any`, not `all`, of the lines being at or before the activity)
    wipe(); put(1, act=250, log=[(-180, "pane"), (-130, "pane"), (-80, "pane"), (-30, "pane"), (70, "pane"), (120, "pane"), (170, "pane"), (220, "pane")])
    r8 = due_rows(hrs=2.5)
    check("11 a full log (eight lines) with four lines from before the activity and the first new line 70 minutes after it (more than BT.EXTEND_GAP): it restarts the stretch at that line, so 250 minutes of quiet are a stretch of 180 minutes, four lines: nobody is told at 4 hours, and at 2.5 hours the stretch counts from that line",
          len(lines(1)) == HL.KEEP == 8 and BT._whole(mt(1), now0 - 250 * MIN) and due_rows() is None and tick(now0) == [] and sent == [] and r8 is not None and r8["since"] == now0 - 180 * MIN and r8["lines"] == 4, (len(lines(1)), r8, sent))
    wipe(); put(1, act=250, log=[(-180, "pane"), (-130, "pane"), (-80, "pane"), (-30, "pane"), (45, "pane"), (95, "pane"), (145, "pane"), (195, "pane")])
    r8b = due_rows()
    check("11 …and the same full log with the first new line 45 minutes after the activity (within the gap) extends the stretch from the activity: told once, 250 minutes, four lines", r8b is not None and r8b["since"] == now0 - 250 * MIN and r8b["lines"] == 4 and tick(now0) == ["a1"] and len(to_main()) == 1, (r8b, sent))

    wipe(); put(1, act=375, log=[(0, "pane")] + [(70 + 50 * k, "pane") for k in range(7)])
    r8c = due_rows()
    check("11 …a full log whose oldest line was written at the very second of the activity has lost nothing since it either: the first new line, 70 minutes on, restarts the stretch (it counts from that line, 305 minutes, seven lines)", len(lines(1)) == 8 and r8c is not None and r8c["since"] == now0 - 305 * MIN and r8c["lines"] == 7, (len(lines(1)), r8c))

    # ================================================================ 12. the follow-up to the third review: a tell on a fresh line, an event no line has seen, a span the lines can show
    # L1: a stretch is told only while its newest line is within BT.EXTEND_GAP of now (the tell is built from lines about an hour apart up to the tell itself)
    wipe(); put(1, act=400, log=seed([("pane", 50), ("pane", 100), ("pane", 150), ("pane", 200), ("pane", 250), ("pane", 300)]))
    check("12 a stretch of 6 h whose lines are an hour apart but whose newest is 100 minutes old (the hourly pass stopped, or the item was off the agent) is not told: nothing is written, nobody is sent anything",
          due_rows() is None and tick(now0) == [] and sent == [] and "busy_tell" not in mt(1) and history(1) == [], (sent, mt(1).get("busy_tell")))
    wipe(); put(1, act=400, log=seed([("pane", 50), ("pane", 100), ("pane", 150), ("pane", 200), ("pane", 250), ("pane", 300)]))
    check("12 …the same lines are told while the newest is within its 65-minute margin, and not a minute after (100 minutes old now: 35 minutes earlier it was 65)",
          BT.due(NR.load_all(None), "a1", now0 - 35 * MIN, lambda w, p: False, None, 4.0) is not None and BT.due(NR.load_all(None), "a1", now0 - 34 * MIN, lambda w, p: False, None, 4.0) is None)
    wipe(); put(1, mover="beta-main", act=400, log=seed([("pane", 50), ("pane", 100), ("pane", 150), ("pane", 200), ("pane", 250), ("pane", 300)]))
    check("12 …and the front agent's item with the same lines is told (its rule is unchanged: the wide margin, the last real activity as the start)", tick(now0) == ["a1"] and S0()[1] == U["beta-main"], sent)

    # L2: a recorded event after the stretch began that no line has seen holds the tell back
    EVENTS = (("ci_result", "CI failed on PR 5"), ("review", "review on PR 5"), ("comment", "comment on #5"), ("commit", "commit on PR 5"), ("pr_merged", "PR 5 merged"), ("update", "a status update"), ("step_done", "a step done"), ("state_change", "state change"))
    for kind_, what_ in EVENTS:
        wipe(); put(1, act=400, log=SEVEN, last_activity={"at": now0 - 10 * MIN, "kind": kind_, "what": what_})
        check(f"12 a recorded {kind_} event 10 minutes ago (after the stretch began, after the newest line) holds the tell back: nobody is told, nothing is written", due_rows() is None and tick(now0) == [] and sent == [] and "busy_tell" not in mt(1) and history(1) == [], (kind_, sent))
    wipe(); put(1, act=400, log=SEVEN, last_activity={"at": now0 - 10 * MIN, "kind": "audit", "what": "audit verified the mover's pane is in a turn"})
    check("12 …an audit's own stamp (every pane-only line stamps one) is no event: told", tick(now0) == ["a1"] and len(to_main()) == 1, sent)
    wipe(); put(1, act=400, log=SEVEN, last_activity={"at": now0 - 400 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"})
    check("12 …an event at the very start of the stretch (the last real activity) is not after it: told", tick(now0) == ["a1"], sent)
    wipe(); put(1, act=400, log=SEVEN, last_activity={"at": now0 - 400 * MIN + 1, "kind": "ci_result", "what": "CI failed on PR 5"})
    check("12 …one second after the start is after it: not told", tick(now0) == [] and sent == [], sent)
    for label, rec_ in (("a record dated more than an hour ahead (no record)", {"at": now0 + 2 * H, "kind": "ci_result", "what": "CI failed on PR 5"}), ("a torn record (a time that is text)", {"at": "soon", "kind": "ci_result", "what": "CI failed on PR 5"}),
                        ("a kind nobody knows", {"at": now0 - 10 * MIN, "kind": "nothing", "what": "x"})):
        wipe(); put(1, act=400, log=SEVEN, last_activity=rec_)
        check(f"12 …{label} holds nothing back: told", tick(now0) == ["a1"], (label, sent))
    wipe(); put(1, mover="beta-main", act=400, log=SEVEN, last_activity={"at": now0 - 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"})
    check("12 …and the front agent's item is told whatever the event (its message claims no pull request event, only that nothing was written)", tick(now0) == ["a1"] and "pull request" not in S0()[2], sent)
    wipe(); put(1, act=0); pane_busy("team-back")
    def ev_before_tell(m):
        if m == 230: d = rd(1); d["metadata"]["last_activity"] = {"at": at(m), "kind": "ci_result", "what": "CI failed on PR 5"}; wr(1, d)      # between the line at 200 and the tell that was due at 240
    told = run(10, 480, each=ev_before_tell)
    check("12 the timeline: a CI result at 3 h 50 min, after the line at 3 h 20 min and before the tell that was due at 4 h, holds it back; the next line (4 h 10 min) verifies the event and ends the stretch, nobody is told in the next 4 hours", told == [] and sent == [] and any(not l.get("pane_only") for l in lines(1)), (told, [(l["at"] - now0) / 60 for l in lines(1)]))
    told = run(490, 500)
    check("12 …and the stretch that starts at that line is told 4 h later, once", told == ["a1"] and len(sent) == 1 and (first_told() or 0) >= 250 + 240 and mt(1).get("busy_tell", {}).get("since") == at(250), (told, first_told(), mt(1).get("busy_tell")))

    # L2b: an event is verified only within the hour before the line that reads it (hourly.HOUR): after a skipped tick (a gap of 61 to 65 minutes) a CI result just after the previous line is an hour and a minute old at the next one,
    # which is still pane-only, stamps the audit over the event record and so lifts the hold, with the stretch unbroken (the one sentence of docs/stall-and-ladder.md)
    wipe(); put(1, act=370, log=[(50 * k, "pane") for k in range(1, 7)], last_activity={"at": now0 - 69 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"}); pane_busy("team-back")
    t_line = now0 - 7 * MIN                                             # 363 minutes after the activity: 63 minutes after the line at 300, 62 minutes after the event at 301
    held = BT.due(NR.load_all(None), "a1", t_line, lambda w, p: False, None, 4.0)
    hourly(t_line)
    new_line = lines(1)[-1]
    after = BT.due(NR.load_all(None), "a1", t_line, lambda w, p: False, None, 4.0)
    check("12 a skipped tick: a CI result 62 minutes before the next line is not verified by it (the line is pane-only), the line stamps the audit over the event record, and the stretch it extends (63 minutes after the line before, within the gap) is told: before the line the event held the tell back",
          held is None and new_line["at"] == t_line and new_line.get("pane_only") is True and new_line["kind"] == "audit" and LA.read(rd(1))["kind"] == "audit" and LA.read(rd(1))["at"] == t_line
          and after is not None and after["since"] == now0 - 370 * MIN and after["lines"] == 7, (held, new_line, LA.read(rd(1)), after))
    wipe(); put(1, act=370, log=[(50 * k, "pane") for k in range(1, 7)], last_activity={"at": now0 - 59 * MIN - 7 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"}); pane_busy("team-back")
    hourly(t_line)
    check("12 …and the same event 59 minutes before the line is verified by it (within the hour): the line is not pane-only and ends the stretch", lines(1)[-1].get("pane_only") is not True and "CI failed on PR 5" in lines(1)[-1]["text"] and BT.due(NR.load_all(None), "a1", t_line, lambda w, p: False, None, 4.0) is None, lines(1)[-1])

    # L3: a log that has rolled past the activity: the length told is the one the lines show
    wipe(); put(1, act=2000, log=[(1600 + 50 * k, "pane") for k in range(8)])
    r = due_rows()
    check("12 a log that has rolled past the activity (eight lines, the oldest 6 h 40 min old, the activity 33 h back): the stretch still counts from the activity for the once, but its length is the one the lines show", r is not None and r["since"] == now0 - 2000 * MIN and r["shown"] == now0 - 400 * MIN and r["lines"] == 8, r)
    tick(now0)
    check("12 …the message and the History line say about 6 hours, never about 33", S0()[0] == "a1" and "about 6 hours" in S0()[2] and "33 hours" not in S0()[2] and history(1) == ["team-back's item has had only a busy pane for its hourly audit lines for about 6 hours: home-main was told"]
          and mt(1).get("busy_tell", {}).get("since") == now0 - 2000 * MIN, (S0()[2], history(1), mt(1).get("busy_tell")))
    check("12 …and it is told once: the window moving on reads no new stretch", tick(now0 + 5 * MIN) == [] and len(sent) == 1)
    wipe(); put(1, act=400, log=SEVEN)
    r = due_rows()
    check("12 a log that still holds every line since the activity: what the lines show is the stretch itself (shown is since)", r is not None and r["shown"] == r["since"] == now0 - 400 * MIN, r)
    wipe(); put(1, act=900, log=[(500, "idle")] + [(550 + 50 * k, "pane") for k in range(7)])
    r = due_rows()
    check("12 a rolled log whose stretch was restarted by a line that verified something else: it counts from that line, which is itself shown", r is not None and r["since"] == r["shown"] == now0 - 900 * MIN + 500 * MIN and r["lines"] == 7, r)
    wipe(); put(1, mover="beta-main", act=2000, log=[(1600 + 50 * k, "pane") for k in range(8)])
    r = BT.due(NR.load_all(None), "a1", now0, lambda w, p: True, None, 4.0)
    check("12 a front agent's item keeps counting from its last real activity (its length is the activity's, the lines are not the measure)", r is not None and r["kind"] == "front" and r["shown"] == r["since"] == now0 - 2000 * MIN, r)

    # ================================================================ 13. a config that still carries the retired [ladder] keys (main_hours, silence): the rule tells exactly as before, once each
    # The ladder's old four-hour hand-up is gone and its key is read by nothing; with the keys present (and the ladder on) a long busy stretch tells -main once for a background mover and the front agent itself once for a front agent's item, and nothing else tells.
    _cfg.CFG["ladder"] = {"enabled": True, "main_hours": 1, "silence": True}
    try:
        wipe(); put(1, act=0); pane_busy("team-back")
        told = run(10, 230)
        check("13 with [ladder] main_hours = 1 and silence = true present, nobody is told before 4 h (the retired key does not make the rule, or anything else, tell sooner)", told == [] and sent == [], (told, sent))
        check("13 …at 4 h the -main agent is told, once", tick(at(240)) == ["a1"] and len(sent) == 1 and S0()[1] == U["home-main"], sent)
        run(250, 480)
        check("13 …and at 6 h and 8 h still only that one message (once per stretch)", len(sent) == 1 and mt(1).get("busy_tell", {}).get("kind") == "main", (sent, mt(1).get("busy_tell")))
        wipe(); put(1, mover="beta-main", act=0); pane_busy("beta-main")
        told = run(10, 230)
        check("13 a front agent's item with the keys present: nobody is told before 4 h", told == [] and sent == [], (told, sent))
        check("13 …at 4 h the front agent itself is told, once, never -main", tick(at(240)) == ["a1"] and len(sent) == 1 and S0()[1] == U["beta-main"] and to_main() == [], sent)
        run(250, 480)
        check("13 …and nothing more at 6 h and 8 h", len(sent) == 1, sent)
    finally: _cfg.CFG.pop("ladder", None)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_audit_recheck():
    """Scenario test for what the audit model is shown of a wait, and for the send-time recheck (audit_run.stored_wait_text, recheck_fresh, already_satisfied) — fixture items with fake names, a fake `claude`
binary, messages replaced by a recorder; no live store, no network, no server.

Covers: the message of a model call shows the item's stored wait (the date it ends on, its kind, a wake, a hold) in plain words, or "none"; an older-than-page finding about a wait the item already stores
(the date the finding asks for is the stored one, the steps say another in words, the project page is newer than the last write) is dropped just before it is told, with a line on the record (`rechecked`) and in
the summary, and nobody is told; the same item with a different stored date is still told; an item that stores no wait is still told; an item that changed between the decision and the send (read again through
`Env.item_of`) drops the finding; an item that cannot be read, or whose read fails, is told as before; a kind that is not in the recheck's list is never dropped; next-done and a closed item are dropped when
the live item shows it.

    tests/run-suite audit_runs        → exit 0 / 1"""
    import json, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="auditrecheck-"); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))

    toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for key, val in (("agent", "falcon-audit"), ("builder", "falcon-engineer"), ("main", "falcon-main")):
        toml, n = re.subn(rf"(?m)^{key} = \"my-[a-z]+\"", f"{key} = \"{val}\"", toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "state"): (T / d).mkdir(parents=True)
    (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

    from stackshot.core import config as _cfg; from stackshot.audit import audit_run as AR
    _cfg.CFG["audit"]["pattern_review"] = "off"
    H = 3600; now = time.time()
    BID = 9301; SID = f"board#{BID}"; GID = f"a{BID}"; SID7 = f"board#{BID + 6}"      # a fake item number: the shown id and the store id are made from it
    OWNER = "00000000-0000-4000-8000-000000000001"
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    # ---- the fake `claude`: logs what it was started with, answers as the control file says (one answer per item id)
    CTL, CALLS = T / "fake-control.json", T / "fake-calls.jsonl"
    (T / "fake_claude.py").write_text(f'''import sys, os, json, re
ctl = json.load(open({str(CTL)!r}))
stdin = sys.stdin.read()
open({str(CALLS)!r}, "a").write(json.dumps({{"stdin": stdin}}) + "\\n")
m = re.search(r"^Item (board#\\d+):", stdin, re.M)
ans = ctl.get("answers", {{}}).get(m.group(1) if m else "", {{"finding": "no", "check": "", "reason": "", "fix": ""}})
print(json.dumps({{"type": "result", "subtype": "success", "is_error": False, "duration_ms": 10, "duration_api_ms": 5, "num_turns": 1, "result": json.dumps(ans),
                  "total_cost_usd": 0.001, "usage": {{"input_tokens": 10, "output_tokens": 5}}}}))
''')
    def fake(answers=None): CTL.write_text(json.dumps({"answers": answers or {}}))
    def calls(): return [json.loads(l) for l in CALLS.read_text().splitlines()] if CALLS.exists() else []
    _cfg.CFG["router"] = {"shadow": True, "command": [sys.executable, str(T / "fake_claude.py")], "timeout_seconds": 20, "login_shell": False}
    YES = lambda check, reason, fix: {"finding": "yes", "check": check, "reason": reason, "fix": fix}

    # ---- fixtures: fake sessions, fake items
    ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env(**kw):
        return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=kw.pop("page_of", lambda p: ("", None)), deliver=deliver, push=lambda to, text: (True, "ok"),
                      sessions=lambda: None, pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}},
                      orphans=lambda apply: {"checked": True, "applied": apply, "read": 0, "found": 0, "moved": [], "left": []}, **kw)
    def parked(i, **meta):
        """An item of a fake project, parked on a session, written 3 hours ago, with a step that says a date in words."""
        d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H, "confirmed": now - 3 * H,
             "written_at": now - 3 * H, "written_by": "home-agent",
             "metadata": {"owner": OWNER, "project": "projects/alpha", "state": "parked", "needs": ["home-agent"], "next": f"home-agent: answer the vendor, park this until {OLD}", **meta}}
        return f"a{i}", d
    import datetime as dt
    UTC = dt.timezone.utc
    D0 = dt.datetime.fromtimestamp(now, UTC) + dt.timedelta(days=30)         # the day the fake wait ends: near, so a finding that names it without a year means this one
    day = lambda n: D0 + dt.timedelta(days=n)
    stamp = lambda d, t="": d.strftime("%Y-%m-%d") + t
    say = lambda d: f"{d:%b} {d.day}th"                                          # how a finding words a day: "Mar 5th"
    DAY, OTHER, LATER, OLD = say(D0), say(day(1)), say(day(7)), f"{day(-14).month}/{day(-14).day}"
    FAR = D0.replace(year=D0.year + 5, day=min(D0.day, 28))
    DAY_FAR = say(FAR)
    STORED = {"until": stamp(D0, "T09:00"), "wait_kind": "time"}        # the wait the board holds
    PAGE = lambda p: (f"- {SID} answered the vendor; parked until {DAY}\n- other line", now - H) if p == "projects/alpha" else ("", None)
    ASK = YES("older-than-page", f"the page says it is parked until {DAY}; the item's steps say {OLD}", f"record the park until {DAY}")
    def rec_clear():
        for p in (T / "state/audit").glob("run-*.json"): p.unlink()
        if CALLS.exists(): CALLS.unlink()
        sent.clear()
    def go(items, **kw):
        rec_clear()
        for f in (T / "store/a").glob("*.json"): f.unlink()
        for gid, d in items.items(): (T / "store/a" / f"{gid[1:]}.json").write_text(json.dumps(d))       # the store the recheck reads when the environment names no `item_of`
        return AR.run(now=now, items=items, anchors={}, env=kw.pop("env_", None) or env(page_of=PAGE), rubric="rubric", store=T / "store", **kw)
    told = lambda cat: [t for to, t, fy in sent if to == "home-agent" and cat in t]
    oc = lambda rec: [f for f in rec["findings"] if f["category"] == "older-than-page"]
    LOG = T / "state/audit/findings-log.jsonl"
    log_rows = lambda: len(LOG.read_text().splitlines()) if LOG.exists() else 0

    # ---- 1. what the model is shown of a wait
    _, with_wait = parked(BID, **STORED, wake="2099-11-20")
    _, held = parked(2, hold="waiting for the vendor", until="2099-11-24")
    _, bare = parked(3)
    _, same = parked(4, until="2099-11-24", wait_kind="time", wake="2099-11-24")
    _, long_ = parked(5, until="2099-11-24" + "9" * 500, wake="x" * 500, wait_kind="time")
    check("the stored wait reads in plain words: its date, its kind and its wake", AR.stored_wait_text(with_wait) == f"ends on {stamp(D0, 'T09:00')} · kind time · wake 2099-11-20", AR.stored_wait_text(with_wait))
    check("a hold reads as a hold, with its words", AR.stored_wait_text(held) == "ends on 2099-11-24 · kind time · parked (waiting for the vendor)", AR.stored_wait_text(held))
    check("an item with no stored wait reads as none", AR.stored_wait_text(bare) == "none", AR.stored_wait_text(bare))
    check("a wake that is the date the wait ends on is not said twice", AR.stored_wait_text(same) == "ends on 2099-11-24 · kind time", AR.stored_wait_text(same))
    check("a long date or wake is clipped, not shown whole", len(AR.stored_wait_text(long_)) < 160, len(AR.stored_wait_text(long_)))
    check("the dates a text names are read as written (ISO, month name, slash) and nothing else", AR.dates_in("on 2099-11-23 or Nov 23rd or 11/16, not 13/45 or 4/5/6") == {(2099, 11, 23), (None, 11, 23), (None, 11, 16)}, AR.dates_in("on 2099-11-23 or Nov 23rd or 11/16, not 13/45 or 4/5/6"))

    # ---- 2. the item that already stores the wait: the finding is asked of the model, answered yes, and not told
    fake({SID: ASK})
    rec = go(dict([parked(BID, **STORED)]))
    check("a model call was made and its message shows the stored wait", len(calls()) == 1 and f"Stored wait (in the item's own fields, whatever the steps say): ends on {stamp(D0, 'T09:00')} · kind time" in calls()[0]["stdin"] and "the project page" in calls()[0]["stdin"], calls())
    check("the finding about a wait the item already stores is dropped at send time: nothing told, a line on the record", oc(rec) == [] and told("older-than-page") == []
          and [(d["id"], d["category"]) for d in rec.get("rechecked", [])] == [(SID, "older-than-page")] and stamp(D0, "T09:00") in rec["rechecked"][0]["why"], (rec["findings"], rec.get("rechecked"), sent))
    check("the summary says how many were dropped at send time", any("1 dropped at send time" in t for to, t, fy in sent if fy), sent)

    # ---- 2b. a dropped finding is no finding of the pattern review: three runs, the findings log holds no row of it
    _cfg.CFG["audit"]["pattern_review"] = "shadow"
    for _ in range(3):
        rec = go(dict([parked(BID, **STORED)]))
    check("a dropped finding never reaches the findings log (three daily runs) and the record shows it dropped each time", log_rows() == 0 and len(rec.get("rechecked", [])) == 1 and rec["pattern_review"]["read"] == 0, (log_rows(), rec.get("rechecked"), rec.get("pattern_review")))
    rec = go(dict([parked(BID, until=stamp(day(1), "T09:00"), wait_kind="time")]))
    check("a finding that is told still reaches the findings log", log_rows() == 1 and [f["id"] for f in oc(rec)] == [SID], (log_rows(), rec["findings"]))
    _cfg.CFG["audit"]["pattern_review"] = "off"

    # ---- 3. the same item with another stored date is still told
    rec = go(dict([parked(BID, until=stamp(day(1), "T09:00"), wait_kind="time")]))
    check("a different stored date: the finding is told to the mover and is on the record", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1 and "rechecked" not in rec, (rec["findings"], sent))

    # ---- 4. an item with no stored wait is still told
    rec = go(dict([parked(BID)]))
    check("no stored wait: the model's message says none", re.search(r"^Stored wait[^\n]*: none$", calls()[0]["stdin"], re.M) is not None, calls())
    check("no stored wait: the finding is told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1 and "rechecked" not in rec, (rec["findings"], sent))
    rec = go(dict([parked(BID, wake=stamp(D0, "T09:00"))]))
    check("a wake with no wait kind and no until is no stored wait: told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1 and "rechecked" not in rec, (rec["findings"], sent))

    # ---- 5. an item changed between the decision and the send
    snap = dict([parked(BID)])
    live = dict([parked(BID, **STORED)])
    rec = go(snap, env_=env(page_of=PAGE, item_of=lambda gid: live[gid]))
    check("the run read an item with no wait and the live item holds it by the send: dropped", oc(rec) == [] and told("older-than-page") == [] and len(rec.get("rechecked", [])) == 1, (rec["findings"], rec.get("rechecked"), sent))
    rec = go(dict([parked(BID, **STORED)]), env_=env(page_of=PAGE, item_of=lambda gid: dict([parked(BID)])[gid]))
    check("the run read the wait and the live item lost it: told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1, (rec["findings"], sent))
    rec = go(snap, env_=env(page_of=PAGE, item_of=lambda gid: None))
    check("a live item that cannot be read leaves the finding told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1 and "rechecked" not in rec, (rec["findings"], sent))
    def boom(gid): raise OSError("store gone")
    import contextlib, io
    with contextlib.redirect_stderr(io.StringIO()):
        rec = go(snap, env_=env(page_of=PAGE, item_of=boom))
    check("a read that fails leaves the finding told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1, (rec["findings"], sent))
    rec = go(snap, env_=env(page_of=PAGE, item_of=lambda gid: {}))
    check("a live item with no status is no closed item: the finding is told", [f["id"] for f in oc(rec)] == [SID] and len(told("older-than-page")) == 1 and "rechecked" not in rec, (rec["findings"], sent))

    # ---- 6. the recheck by itself: the findings it leaves alone and the other kinds it drops
    by = {SID: GID}
    fnd = lambda cat, detail=f"parked until {DAY}", fix=f"record the park until {DAY}": {"id": SID, "category": cat, "detail": detail, "fix": fix, "project": "projects/alpha", "mover": "home-agent", "source": "model"}
    satisfied = dict([parked(BID, **STORED)])
    seen = parked(BID)[1]
    kept, dropped = AR.recheck_fresh(env(item_of=lambda g: satisfied[g]), {GID: seen}, by, [fnd("ask-missing"), fnd("why-not-now"), fnd("older-than-page")])
    check("a kind that is not in the list is never dropped, even when the live item holds what it says", [f["category"] for f in kept] == ["ask-missing", "why-not-now"] and [d["category"] for d in dropped] == ["older-than-page"], (kept, dropped))
    closed = parked(BID, **STORED)[1]; closed["status"] = "completed"
    OTHERS = ("ask-missing", "wrong-needs", "unneeded-escalation", "obsolete-wait", "why-not-now", "goal-unclear", "mislabeled-state", "reads-as-wait", "wait-end", "stale", "stuck-elsewhere")
    kept, dropped = AR.recheck_fresh(env(item_of=lambda g: closed), {GID: seen}, by, [fnd(c) for c in OTHERS] + [fnd("next-done"), fnd("older-than-page")])
    check("with the live item closed, only the listed kinds are dropped: every other kind is told", [f["category"] for f in kept] == list(OTHERS) and sorted(d["category"] for d in dropped) == ["next-done", "older-than-page"], (kept, dropped))
    other = lambda detail, fix: AR.already_satisfied(fnd("older-than-page", detail, fix), satisfied[GID], seen, D0.year)
    check("the board-shaped finding (the page's date is the stored one, the steps say another) is dropped", other(f"the page says it is parked until {DAY}; the item's steps say {OLD}", f"record the park until {DAY}") != "")
    check("a finding that names a change of another kind with the date is not read as a wait finding", other(f"the page says it is done, parked until {DAY}", "tick the step") == "" and other(f"the page says the mover is now someone else, parked until {DAY}", "move it") == "")
    check("a finding that says the stored wait is wrong is told, however it words it", other(f"page says park until the PR merges, not until {DAY}", "change the wait") == ""
          and other(f"page says work starts now, the wait until {DAY} is off", "remove the wait") == "" and other(f"page says it was unparked; held until {DAY} per item", "unpark") == ""
          and other(f"the wait until {DAY} was lifted", "lift the hold") == "" and other(f"the wait until {DAY} is stale, wrong", "fix it") == "" and other(f"park until the review instead of {DAY}", "record it") == "")
    check("a finding that names a date the item does not store, or that names no date, is not dropped", other(f"parked until {OTHER}", "record it") == "" and other("the page says it is parked", "record the park") == "")
    check("a finding that names the stored date and another that the item never said is not dropped", other(f"parked until {DAY}, then until {LATER}", "record both") == "")
    check("a finding that names only the date the steps already say is not dropped", other(f"the item says parked until {OLD}", "record the park") == "")
    far = parked(BID, until=stamp(FAR, "T09:00"), wait_kind="time")[1]
    check("a finding that names a day without a year is not the same day in a far year", AR.already_satisfied(fnd("older-than-page", f"parked until {DAY_FAR}"), far, seen, D0.year) == "" and AR.already_satisfied(fnd("older-than-page"), satisfied[GID], seen, D0.year) != "")
    check("a finding that names the year too is matched on the year", AR.already_satisfied(fnd("older-than-page", f"parked until {stamp(FAR)}", "record the park"), far, seen, D0.year) != ""
          and AR.already_satisfied(fnd("older-than-page", f"parked until {stamp(FAR.replace(year=FAR.year + 1))}", "record the park"), far, seen, D0.year) == "")
    with_until = parked(BID, until=stamp(D0, "T09:00"))[1]; bare_wake = parked(BID, wake=stamp(D0, "T09:00"))[1]
    check("a date with no wait kind reads as a time wait and is dropped; a wake with no until and no kind stores no wait for the check", AR.already_satisfied(fnd("older-than-page"), with_until, seen, D0.year) != "" and AR.already_satisfied(fnd("older-than-page"), bare_wake, seen, D0.year) == "")
    check("a finding for an item that is closed now is dropped", AR.already_satisfied(fnd("next-done"), closed, None, D0.year) == "the item is closed now" and "closed" in AR.already_satisfied(fnd("older-than-page"), closed, None, D0.year))
    nostat = {"metadata": {}}
    check("an item with no status key keeps its finding", AR.already_satisfied(fnd("next-done"), nostat, None, D0.year) == "" and AR.already_satisfied(fnd("older-than-page"), nostat, None, D0.year) == "")
    cites = parked(BID, next=f"home-agent: wait for {SID7} to close")[1]; none = parked(BID, next="home-agent: build it")[1]
    check("next-done: dropped when no open step cites an item any more, told while one does", AR.already_satisfied(fnd("next-done"), none, cites, D0.year) != "" and AR.already_satisfied(fnd("next-done"), cites, cites, D0.year) == "")

    fails and print(f"{len(fails)} of {len(ran)} checks failed")
    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "audit_runs", [("audit", part_audit, []), ("audit_busy_tell", part_audit_busy_tell, []), ("audit_recheck", part_audit_recheck, [])])
