"""Small audit passes and the findings they make.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite audit_findings  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_mover_load():
    """Scenario test for the load rule (audit_checks.mover_load_findings, read by audit_run.dates_pass): a session that holds more than 8 open items with a step of its own and has written none of them for more
than 60 minutes is flagged ONCE, in one finding, before its items go idle one by one. Fixture items, messages replaced by recorders, no live store, no network, no model call.

  1  the rule: 9 own-step items, the newest write 70 minutes ago: ONE finding for the session, listing the 5 idle longest (next, then waiting behind) with the rest counted; the same 9 written 30 minutes ago: none;
     exactly 8 items idle 70 minutes: none; 9 items of which 4 are parked on a time or wait on the person: 5 count, none
  2  the split: the finding names the project's engineer with the shortest queue and suggests handing the oldest idle items to it; with no other engineer it says so; nothing is moved
  3  the send: to the project's lead (a front agent's through the page key), never to the person or the overloaded session, once; a second pass sends nothing; after the session writes and falls quiet again it is sent again
  4  separate findings: two sessions of one board give two findings; the same session on two boards gives one for each board; the person as a mover is never flagged

    tests/run-suite audit_findings         -> exit 0 / 1"""
    import datetime as dt, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="moverload-"); T = pathlib.Path(tmp)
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
    (T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: the pane registry is a folder of ours
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "state", "state2"): (T / d).mkdir(parents=True)
    (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

    from stackshot.core import config as _cfg; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
    H = 3600; MIN = 60; now = time.time()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import members as _members; from stackshot.github import ghsync as _gh
    PERSON = _members.first().name      # the person the example instance names
    BD = _gh.id_prefix()                # the board word an item id is written with
    def item(i, ago, mover="session-a", **meta):
        """An open item the mover moves with a step of its own, last written `ago` seconds ago."""
        meta = {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/project-x", "state": "doing", "needs": [mover], "mover": mover, "next": f"{mover}: build it", **meta}
        return f"a{i}", {"id": str(i), "subject": f"[work] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - ago, "state_updated": now - ago,
                         "confirmed": now - ago, "written_at": now - ago, "written_by": mover, "metadata": meta}
    ZONE = dt.timezone(dt.timedelta(hours=4))      # the instance timezone pinned above (Asia/Dubai, no DST)
    def parked(i, ago, mover="session-a"): return item(i, ago, mover, state="parked", hold=True, wake=dt.datetime.fromtimestamp(now + 5 * H, ZONE).strftime("%Y-%m-%dT%H:%M"), cap_ok=True, next=f"{mover}: later")
    def waits_on_person(i, ago, mover="session-a"):
        k, d = item(i, ago, mover, state="your-call", needs=["decision"], ask="Decide: pick one", next=f"{PERSON}: pick"); d["metadata"]["mover"] = PERSON
        return k, d
    def build(*pairs): return dict(pairs)
    def nine(ago_of_newest, n=9, mover="session-a", first=1):
        """n own-step items: the newest written `ago_of_newest` seconds ago, the others one hour apart further back."""
        return [item(first + k, ago_of_newest + k * H, mover) for k in range(n)]

    ROLES = {"session-a": {"role": "background"}, "session-b": {"role": "background"}, "session-c": {"role": "background"}, "project-x-main": {"role": "front"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env(**kw):
        kw.setdefault("pages", lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})      # the server is never asked here
        kw.setdefault("engineers", lambda p: ["session-a", "session-b", "session-c"])
        return AR.Env(roles=ROLES, fallback=lambda p: "project-x-main", builder=lambda p: "session-b", page_of=lambda p: ("", None), deliver=kw.pop("deliver", deliver),
                      push=lambda to, text: (True, "ok"), sessions=lambda: None, **kw)
    def clear_state(d="state"):
        for p in (T / d / "audit").glob("*.json"): p.unlink()
        sent.clear()
    def load_pass(items, at=None, e=None):
        sent.clear()
        return AR.dates_pass(now=now if at is None else at, items=items, anchors={}, env=e or env())
    def load_of(items, e=None):
        fn = getattr(AC, "mover_load_findings", None)      # a build without the rule finds none, so every check below reads that as it stands
        return fn(items, now, e or env()) if fn else []
    def first_of(items, e=None): return (load_of(items, e) or [{"detail": "", "mover": ""}])[0]      # the first finding, or an empty one the checks then fail on
    loads = lambda: [(to, t) for to, t, _f in sent if "mover-load" in t]

    # ---- 1. the rule
    clear_state()
    r = load_pass(build(*nine(70 * MIN)))
    check("1 nine own-step items, the newest written 70 minutes ago: ONE finding for the session, sent once", r["findings"] == 1 and r["fresh"] == 1 and len(loads()) == 1, (r, sent))
    text = loads()[0][1] if loads() else ""
    check("1 it says what is wrong (9 open items, nothing written for 70 minutes) and why it matters (the items behind it wait)",
          "session-a holds 9 open items" in text and "written nothing on any of them for 70 minutes" in text and "the items behind it wait" in text, text)
    ids = re.findall(rf"{BD}#\d+", text.split("Idle longest", 1)[-1])
    check("1 the 5 idle longest are named in order, the first as next and the rest as waiting behind, and the other 4 are counted",
          ids == [f"{BD}#9", f"{BD}#8", f"{BD}#7", f"{BD}#6", f"{BD}#5"] and "next " + f"{BD}#9" in text and "waiting behind: " + f"{BD}#8" in text and "and 4 more" in text, (ids, text))
    check("1 an item id is always written with its board word, never a bare number", not re.search(r"(?<![\w#])#\d+|\bitem \d+\b", text), text)
    clear_state()
    r = load_pass(build(*nine(30 * MIN)))
    check("1 the same nine items with a write 30 minutes ago: no finding (the session is not quiet)", r["findings"] == 0 and loads() == [] and len(load_of(build(*nine(70 * MIN)))) == 1, (r, sent))
    r = load_pass(build(*nine(70 * MIN, n=8)))
    check("1 exactly 8 items idle 70 minutes: no finding (more than 8 is the line), and a ninth item makes one", r["findings"] == 0 and len(load_of(build(*nine(70 * MIN, n=8)))) == 0 and len(load_of(build(*nine(70 * MIN, n=9)))) == 1, r)
    mixed = build(*nine(70 * MIN, n=5), parked(20, 70 * MIN), parked(21, 71 * MIN), waits_on_person(22, 72 * MIN), waits_on_person(23, 73 * MIN))
    check("1 nine items of which two are parked on a time and two wait on the person: 5 count, no finding; with four own-step items more there is one that counts 9",
          load_of(mixed) == [] and len(load_of(build(*mixed.items(), *nine(70 * MIN, n=4, first=30)))) == 1 and "holds 9 open items" in first_of(build(*mixed.items(), *nine(70 * MIN, n=4, first=30)))["detail"], load_of(mixed))
    exactly_60 = load_of(build(*nine(60 * MIN)))
    check("1 a session quiet for exactly 60 minutes is not yet flagged, 61 minutes is", exactly_60 == [] and len(load_of(build(*nine(61 * MIN)))) == 1, exactly_60)

    # ---- 2. the split
    f = first_of(build(*nine(70 * MIN), item(40, 10 * MIN, "session-b"), item(41, 10 * MIN, "session-b"), item(42, 10 * MIN, "session-b")))
    check("2 it names the engineer with the shortest queue in the project (session-c has none, session-b has 3) and suggests handing the oldest idle items to it",
          "session-c has the shortest queue in projects/project-x (0 open items): hand the oldest idle items to it." in f["detail"], f["detail"])
    f = first_of(build(*nine(70 * MIN), item(40, 10 * MIN, "session-c")), env(engineers=lambda p: ["session-a", "session-b", "session-c"]))
    check("2 a queue of one still beats a longer one: session-b (0) over session-c (1)", "session-b has the shortest queue" in f["detail"], f["detail"])
    f = first_of(build(*nine(70 * MIN)), env(engineers=lambda p: ["session-a"]))
    check("2 with no other engineer in the project it says so", "No other engineer is listed in projects/project-x" in f["detail"] and "has the shortest queue" not in f["detail"], f["detail"])
    f = first_of(build(*nine(70 * MIN)), env(engineers=lambda p: ["session-a", PERSON]))
    check("2 the person is never named as the engineer", PERSON not in f["detail"] and "No other engineer" in f["detail"], f["detail"])
    src = build(*nine(70 * MIN)); snap = json.dumps(src, sort_keys=True); load_of(src); load_pass(src)
    check("2 the audit only says it: no item is moved or written", json.dumps(src, sort_keys=True) == snap and all(v["metadata"]["mover"] == "session-a" for v in src.values()))
    reg = {"projects/project-x": {"agents": {"session-a": "lead, builds", "session-b": "builds", "project-x-main": "front"}, "back_agents": {"session-a": "lead, builds", "session-b": "builds"}}}
    f = load_of(build(*nine(70 * MIN)), AR.Env(roles=ROLES, fallback=lambda p: "project-x-main", registry=lambda: reg, page_of=lambda p: ("", None), sessions=lambda: None))
    check("2 read from the project record (its background agents), the engineer is the other background agent, never the front agent", f and "session-b has the shortest queue" in f[0]["detail"] and "project-x-main" not in f[0]["detail"], f)

    # ---- 3. the send
    clear_state()
    r1 = load_pass(build(*nine(70 * MIN)))
    check("3 it goes to the project's -main agent through its page key (unmarked), never to the person or the overloaded session",
          [to for to, _t in loads()] == ["projects/project-x"] and "[for " not in loads()[0][1] and PERSON not in loads()[0][0] and "session-a" != loads()[0][0], sent)
    sent.clear()
    r2 = AR.dates_pass(now=now + 10 * MIN, items=build(*nine(80 * MIN)), anchors={}, env=env())
    check("3 the same state ten minutes on: no second send (the record keeps the first one's stamps)", r2["fresh"] == 0 and r2["repeats"] == 1 and sent == [], (r2, sent))
    sent.clear()
    r2b = AR.dates_pass(now=now + 14 * H, items=build(*nine(14 * H + 70 * MIN)), anchors={}, env=env())
    check("3 …nor after hours of the same silence: it is sent once, not reminded or escalated", sent == [] and r2b["fresh"] == 0, (r2b, sent))
    # the session writes on one of its items: the finding ends; it goes quiet again: sent again
    w = now + 20 * H
    wrote = build(*nine(70 * MIN)); k, d = item(3, 0); d["written_at"] = d["updated"] = w; wrote[k] = d
    sent.clear(); AR.dates_pass(now=w + 5 * MIN, items=wrote, anchors={}, env=env())
    check("3 a write on any one of its items ends the finding: it is off the record and nothing is sent", sent == [] and not [f for f in json.loads((T / "state/audit/dates.json").read_text())["findings"] if f["category"] == "mover-load"], sent)
    sent.clear(); r3 = AR.dates_pass(now=w + 75 * MIN, items=wrote, anchors={}, env=env())
    check("3 …and when the session has written nothing for more than an hour again, it is sent again", r3["fresh"] == 1 and len(loads()) == 1 and "written nothing on any of them for 75 minutes" in loads()[0][1], (r3, sent))
    sent.clear(); AR.dates_pass(now=w + 85 * MIN, items=wrote, anchors={}, env=env())
    check("3 …and again not twice", sent == [], sent)
    # a write after the send that is the session's own other item (not the oldest one): the finding comes back fresh when it falls quiet, not held back by the item it names
    clear_state(); load_pass(build(*nine(70 * MIN)))
    later = build(*nine(70 * MIN)); k, d = item(1, 0); d["written_at"] = d["updated"] = now + 30 * MIN; later[k] = d      # the newest of the nine, not the one the finding names
    sent.clear(); r4 = AR.dates_pass(now=now + 30 * MIN + 75 * MIN, items=later, anchors={}, env=env())
    check("3 a write on another of its items after the send counts as the session writing: the finding is sent again once it is quiet again", r4["fresh"] == 1 and len(loads()) == 1, (r4, sent))
    clear_state(); load_pass(build(*nine(70 * MIN)))
    e_none = env(); sent.clear()
    rd = AR.dates_pass(now=now + 5 * MIN, items=build(*nine(75 * MIN)), anchors={}, env=e_none, dry=True)
    check("3 a dry pass sends nothing", sent == [] and rd["dry"] is True and rd["repeats"] == 1, rd)
    clear_state()
    r = load_pass(build(*nine(70 * MIN)), e=env(deliver=lambda to, text, fyi=False: (False, "[500] down")))
    check("3 a message no one received leaves the finding without a send stamp: the next pass sends it again", not any(f.get("sent") for f in json.loads((T / "state/audit/dates.json").read_text())["findings"])
          and AR.dates_pass(now=now + 10 * MIN, items=build(*nine(80 * MIN)), anchors={}, env=env())["fresh"] == 1)

    # ---- 4. separate findings
    clear_state()
    two = build(*nine(70 * MIN), *nine(100 * MIN, mover="session-b", first=50))
    r = load_pass(two)
    check("4 two sessions of one board: two findings, one message line each, each with its own count and items",
          r["findings"] == 2 and len(loads()) == 1 and sum(t.count("mover-load") for _to, t in loads()) == 2
          and "session-a holds 9" in loads()[0][1] and "session-b holds 9" in loads()[0][1] and "written nothing on any of them for 100 minutes" in loads()[0][1], (r, sent))
    sent.clear()
    person = build(*[item(60 + k, (100 + k) * MIN, PERSON) for k in range(10)], *nine(70 * MIN))
    r = load_pass(person); fa = load_of(person)
    check("4 the person as a mover is never flagged, however many items he holds and however long they sit; the session beside him still is",
          [f["mover"] for f in fa] == ["session-a"] and r["findings"] == 1 and PERSON not in " ".join(t for _to, t in loads()), (fa, sent))
    # a second board: its own state, its own record, its own finding
    _cfg.CFG["paths"]["state"] = f"{tmp}/state2"
    try:
        sent.clear(); r = AR.dates_pass(now=now, items=build(*nine(70 * MIN)), anchors={}, env=env())
        second = json.loads((T / "state2/audit/dates.json").read_text())
    finally:
        _cfg.CFG["paths"]["state"] = f"{tmp}/state"
    check("4 the same session on a second board gets a finding of that board's own, sent and recorded there",
          r["fresh"] == 1 and len(loads()) == 1 and [f["category"] for f in second["findings"]] == ["mover-load"], (r, sent))
    first = json.loads((T / "state/audit/dates.json").read_text())
    check("4 …and the first board's record is not touched by it", [f["category"] for f in first["findings"]] == ["mover-load"] and first["findings"][0]["detail"].startswith("session-a holds 9"), first)

    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: mover load scenario, {len(ran)} checks")


def part_red_minutes():
    """Scenario test for the red-minutes number (audit/red_minutes.py, service/audit_ticks._red_minutes_tick, audit.status()["red_minutes"], the Red minutes table of the Audits page): per board and per day, the minutes the
board's open items sat red, the band the activity line paints for an age over an hour (model/last_activity.py). Fixture items in memory and in a temporary store, a fake clock (every call is given its `now`), two boards
(the main one and one more folder of the boards folder), no live store, no network, no message.

  1  the predicate: items idle 30 minutes, 45 minutes, exactly 60 minutes, 61 minutes and 3 hours: only the last two are red, and the very same answer as the band the home row draws (band_of / is_red)
  2  what is not red: a held item, one that waits on an open item, one waiting on a date, a closed one, one on the owner's move, one with no activity record, one queued behind another; a red item is red the moment it is
  3  one sample adds red items x minutes since the last one to today; the first sample counts one step (10 minutes); the file keeps the count of red items now and the time of the sample
  4  a day rollover: the minutes of a sample go to the day the sample is taken on, the days stay apart
  5  a restart (the module read again, the file kept): the total goes on from the file; a gap over the cap counts one step, never the whole gap; a clock that stepped back adds nothing
  6  two boards: each board's file is its own, the reader names both with their own numbers; a board with no file reads zero
  7  the reader: today and the three days before it per board, the count of items red now, the time of the last sample; a board that was never sampled has none of these
  8  the file is kept 30 days and no more; a torn file reads as empty and the next sample writes it whole; the file is written through a rename, no stray temp file stays
  9  the sampler writes no item and sends no message (the store's files are byte for byte what they were, nothing was sent)
 10  the tick: `_red_minutes_tick` samples the board's own store into its own state file, stands still in a read-only copy, and `_silence_tick` runs it while the audit is off
 11  the machine-readable read: GET /audit/status carries `red_minutes`, and `audit.py red-minutes` prints the same
 12  the page: the Audits page shows the table, a board per row, today and the days before it, and the count red now
 13  a failing measure: the status route and the Audits page still answer, the route with an empty `red_minutes` and the error's class name, the page with the no-red-minutes text
 14  a state file holding infinity (1e999) in red, days and at reads as a finite, well-formed record

    tests/run-suite audit_findings       -> exit 0 / 1"""
    import datetime, hashlib, importlib, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="redmin-"); T = pathlib.Path(tmp)
    toml = _instance.set_person(_instance.apply(_instance.base_toml()))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n'      # the second board's folder, for this process and for the command below (the example's table is commented out)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", HOME=str(T / "home")); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects", "state", "home", "boards/second/store", "boards/second/state"): (T / d).mkdir(parents=True)
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
    (T / "boards/second/stackshot.toml").write_text(f'[paths]\nstore = "{tmp}/boards/second/store"\nstate = "{tmp}/boards/second/state"\n', encoding="utf-8")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

    from stackshot.core import config as _cfg, boards as _boards, readonly as _ro
    from stackshot.model import last_activity as LA
    try:
        from stackshot.audit import red_minutes as RM
    except Exception as e:      # on a tree without the module every check below fails, and says so once
        RM = None; print(f"FAIL red_minutes cannot be imported: {e!r}")
    class _Missing:
        def __getattr__(self, n): raise AttributeError(n)
    if RM is None: RM = _Missing()

    MIN = 60.0; H = 3600.0
    ZONE = datetime.timezone(datetime.timedelta(hours=4))      # the instance zone, Asia/Dubai
    def at(day, hh, mm): return datetime.datetime(2026, 3, day, hh, mm, tzinfo=ZONE).timestamp()
    NOW = at(10, 12, 0)
    def item(act, mover="home-peer", status="open", **meta):
        """An open doing item on `mover` whose last activity was `act` minutes before NOW (None: no record)."""
        base = {"state": "doing", "needs": [mover], "mover": mover, "next": f"{mover}: do the thing"}
        if act is not None: base["last_activity"] = {"at": NOW - act * MIN, "kind": "update", "what": "x"}
        base.update(meta)
        return {"id": "1", "subject": "[work] an item", "status": status, "updated": NOW, "metadata": base}
    def red(items, now=NOW, **kw): return RM.red_ids(items, now, **kw)
    def write(p, st): p.write_text(json.dumps(st))

    # ---- 1. the predicate
    ages = {"b1": 30, "b2": 45, "b3": 60, "b4": 61, "b5": 180}
    items = {gid: item(a) for gid, a in ages.items()}
    check("1 idle 30, 45, 60, 61 and 180 minutes: only the last two are red", red(items) == ["b4", "b5"], red(items))
    check("1 exactly an hour is amber, a second more is red, in the band the row draws",
          not LA.is_red(item(60), NOW) and LA.is_red(item(60 + 1 / 60), NOW) and LA.band_of({"at": NOW - 3600}, NOW) == "warn" and LA.band_of({"at": NOW - 3601}, NOW) == "bad")
    check("1 a time with a fraction is read in whole seconds, as the page's data-at is", LA.band_of({"at": NOW - 3600.9}, NOW) == LA.band_of({"at": float(int(NOW - 3600.9))}, NOW))

    # ---- 2. what is not red
    many = {"c1": item(180, hold=True), "c2": item(180, after=["c9"]), "c3": item(180, until="2026-03-12"), "c4": item(180, status="closed"), "c5": item(180, mover="Oliver"),
            "c6": item(None), "c7": item(180), "c8": item(180), "c9": item(10)}
    got = red(many)
    check("2 hold, an open item it waits on, a date wait, closed, the owner's move and no record are not red", got == ["c7", "c8"], got)
    check("2 an item queued behind another is not red", red(many, queue={"c7": "c9"}) == ["c8"], red(many, queue={"c7": "c9"}))
    check("2 a record dated ahead of the clock is no record", red({"d1": item(-500)}) == [])

    # ---- 3. a sample
    P = T / "state" / "red-minutes.json"
    two = {"r1": item(90), "r2": item(200)}
    s = RM.sample(P, two, NOW)
    check("3 the first sample counts one step (10 minutes) for each red item", s["days"].get("2026-03-10") == 20.0 and s["red"] == 2 and s["at"] == NOW, s)
    s = RM.sample(P, two, NOW + 10 * MIN)
    check("3 the next sample adds the minutes since the last", s["days"]["2026-03-10"] == 40.0, s)
    s = RM.sample(P, two, NOW + 15 * MIN)
    check("3 a shorter gap adds that gap", s["days"]["2026-03-10"] == 50.0, s)
    check("3 the file holds the same", json.loads(P.read_text())["days"]["2026-03-10"] == 50.0 and json.loads(P.read_text())["red"] == 2)

    # ---- 4. a day rollover
    P.unlink()
    late = at(10, 23, 55)
    RM.sample(P, two, late)
    s = RM.sample(P, two, at(11, 0, 5))
    check("4 a sample after midnight goes to the new day, the old day keeps its own minutes", s["days"] == {"2026-03-10": 20.0, "2026-03-11": 20.0}, s)

    # ---- 5. a restart
    P.unlink()
    RM.sample(P, two, NOW); RM.sample(P, two, NOW + 10 * MIN)
    RM = importlib.reload(RM) if not isinstance(RM, _Missing) else RM
    s = RM.sample(P, two, NOW + 20 * MIN)
    check("5 after a restart the total goes on from the file", s["days"]["2026-03-10"] == 60.0, s)
    s = RM.sample(P, two, NOW + 20 * MIN + 3 * H)
    check("5 a gap over the cap (a stopped server) counts one step, not the gap", s["days"]["2026-03-10"] == 80.0, s)
    s = RM.sample(P, two, NOW + 20 * MIN + 3 * H - 5 * MIN)
    check("5 a clock that stepped back adds nothing", s["days"]["2026-03-10"] == 80.0, s)

    # ---- 6 and 7. two boards, the reader
    P.unlink()
    P2 = T / "boards/second/state/red-minutes.json"
    RM.sample(P, two, NOW); RM.sample(P, two, NOW + 10 * MIN)                                    # main: two red items, 40 minutes today
    RM.sample(P2, {"s1": item(70)}, NOW); RM.sample(P2, {"s1": item(80)}, NOW + 10 * MIN)       # second: one red item, 20 minutes
    v = RM.view(NOW + 10 * MIN)
    b = v["boards"]
    check("6 both boards are named, each with its own numbers", len(b) == 2 and sorted(x["today"] for x in b.values()) == [20.0, 40.0], v)
    check("7 per board: red now, today and the three days before it, the time of the last sample",
          all(set(x) >= {"red_now", "today", "days", "sampled_at"} and len(x["days"]) == 4 for x in b.values()) and sorted(x["red_now"] for x in b.values()) == [1, 2], v)
    mainb = [x for x in b.values() if x["today"] == 40.0][0]
    check("7 the days run from today back: today's date first, then the three before", list(mainb["days"]) == ["2026-03-10", "2026-03-09", "2026-03-08", "2026-03-07"] and mainb["days"]["2026-03-10"] == 40.0
          and mainb["days"]["2026-03-09"] == 0.0 and mainb["sampled_at"] == NOW + 10 * MIN, mainb)
    P2.unlink()
    v = RM.view(NOW + 10 * MIN)
    check("7 a board that was never sampled reads zero and says so", sorted(x["today"] for x in v["boards"].values()) == [0.0, 40.0] and [x["sampled_at"] for x in v["boards"].values() if x["today"] == 0.0] == [None], v)

    # ---- 8. the file
    P.unlink()
    old = {(datetime.date(2026, 3, 10) - datetime.timedelta(days=d)).isoformat(): 5.0 for d in range(45)}
    write(P, {"v": 1, "at": NOW - 10 * MIN, "red": 1, "days": old})
    s = RM.sample(P, two, NOW)
    check("8 the file keeps 30 days", len(s["days"]) == 30 and "2026-03-10" in s["days"] and "2026-02-09" in s["days"] and "2026-02-08" not in s["days"], sorted(s["days"])[:3])
    for torn in ("{not json", "[]", json.dumps({"days": "x", "at": "y"}), json.dumps({"days": {"2026-03-10": "many", "bad": 3}, "at": NOW - 10 * MIN})):
        P.write_text(torn)
        try: s = RM.sample(P, two, NOW); ok = s["days"].get("2026-03-10") in (20.0, 20) and json.loads(P.read_text())["red"] == 2
        except Exception as e: ok = False; s = repr(e)
        check(f"8 a torn file ({torn[:20]}) reads as empty and is written whole", ok, s)
    check("8 no temp file stays beside the file", sorted(p.name for p in P.parent.iterdir() if "red-minutes" in p.name) == ["red-minutes.json"], [p.name for p in P.parent.iterdir()])

    # ---- 9. nothing written to an item, nobody told
    for i, a in (("1", 90), ("2", 200), ("3", 10)):
        it = item(a); it["id"] = i; (T / f"store/a/{i}.json").write_text(json.dumps(it))
    def tree(p): return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(p.glob("*/*.json"))}
    before = tree(T / "store")
    from stackshot.service import messaging as _messaging, audit_ticks as AT
    from stackshot.web import server, wiring
    sent = []
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
    P.unlink(missing_ok=True)
    out = AT._red_minutes_tick(now=NOW)
    out2 = AT._red_minutes_tick(now=NOW + 10 * MIN)
    check("10 the tick samples the board's store into its own state file", out2 is not None and json.loads(P.read_text())["days"].get("2026-03-10") == 40.0 and json.loads(P.read_text())["red"] == 2, P.read_text() if P.exists() else "no file")
    check("9 the store's files are byte for byte what they were and nothing was sent", tree(T / "store") == before and sent == [], (sent, tree(T / "store") == before))
    _ro._RO = True
    try:
        P.unlink(missing_ok=True); r = AT._red_minutes_tick(now=NOW)
        check("10 a read-only copy samples nothing and writes no file", r is None and not P.exists(), r)
    finally: _ro._RO = False
    _cfg.CFG["audit"]["enabled"] = False
    try:
        AT._silence_tick()
        check("10 the audit tick samples even while the audit is off", P.exists())
    finally: _cfg.CFG["audit"]["enabled"] = True
    try: AT._red_minutes_tick(now=NOW, items={"x": "not an item"}); ok = True
    except Exception as e: ok = False
    check("10 the tick raises nothing on a store it cannot read", ok)

    # ---- 14. a state file holding infinity (1e999) reads as a finite, well-formed record
    inf_p = T / "inf-state.json"
    inf_p.write_text('{"v": 1, "at": 1e999, "red": 1e999, "days": {"2026-03-10": 1e999, "2026-03-09": 5, "2026-03-08": -1e999}}')
    try: rec = RM.load(inf_p); err = None
    except Exception as e: rec = {}; err = repr(e)
    check("14 load() of a file with 1e999 in red, days and at raises nothing and reads them as zero, the finite day kept", err is None and rec == {"v": 1, "at": 0.0, "red": 0, "days": {"2026-03-09": 5.0}}, (err, rec))
    try: json.dumps(rec, allow_nan=False); ok = True
    except ValueError: ok = False
    check("14 the record loaded from such a file is JSON-clean (no infinity)", ok, rec)

    # ---- 11. the machine-readable read
    import subprocess
    cli = subprocess.run([sys.executable, "-m", "stackshot.audit.audit", "red-minutes"], capture_output=True, text=True, cwd=STACK, env=dict(os.environ), timeout=120)
    try: cj = json.loads(cli.stdout)
    except ValueError: cj = {}
    check("11 `audit.py red-minutes` prints the numbers as JSON, one entry per board", cli.returncode == 0 and len(cj.get("boards", {})) == 2 and "today" in list(cj["boards"].values())[0], (cli.returncode, cli.stdout[:200], cli.stderr[-200:]))
    from starlette.testclient import TestClient
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    with TestClient(server.mcp.http_app()) as c:
        r = c.get("/audit/status")
        check("11 GET /audit/status carries red_minutes, one entry per board", r.status_code == 200 and len(r.json().get("red_minutes", {}).get("boards", {})) == 2, r.text[:300])
        # ---- 12. the page
        now = time.time(); P.unlink(missing_ok=True)
        RM.sample(P, two, now)
        h = c.get("/audits").text
        w = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", h)))
        check("12 the Audits page has the Red minutes table with a row for each board", "Red minutes" in w and h.count('class="rmrow"') == 2, w[:300])
        check("12 the table says the count red now and today's minutes for the board that was sampled", re.search(r'class="rmrow">.*?<td class="rmnow">2</td><td>20 min</td>', h) is not None, re.findall(r'class="rmrow">.*?</tr>', h))
        check("12 no error text on the page", not re.search(r"Traceback|undefined|\bNone\b|\bNaN\b", w), w)
        # ---- 13. a failing measure never takes the status or the page down
        real_view = RM.view
        def boom(*a_, **k_): raise RuntimeError("measure failed")
        RM.view = boom
        try:
            class _R:  # what a request that raised answers: a 500, so the checks below fail instead of the run
                status_code = 500; text = ""
                def json(self): return {}
            try: r = c.get("/audit/status")
            except Exception as e: r = _R(); r.text = repr(e)
            try: h = c.get("/audits")
            except Exception as e: h = _R(); h.text = repr(e)
        finally: RM.view = real_view
        check("13 with the measure failing, GET /audit/status still answers 200 and says so in red_minutes", r.status_code == 200 and r.json().get("red_minutes") == {"boards": {}, "error": "RuntimeError"} and "enabled" in r.json(), (r.status_code, r.text[:300]))
        check("13 with the measure failing, the Audits page still answers 200 and shows the no-red-minutes text", h.status_code == 200 and "No red minutes have been recorded yet." in h.text and 'class="rmrow"' not in h.text, (h.status_code, h.text[-300:]))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_folded_open():
    """Scenario test for the folded-open rule (audit/folded_open.py, service/audit_ticks._folded_tell_tick, run from the ten-minute audit tick; the daily run lists what is still open): an open item whose own words
say it was folded into another item that exists (an open line of next, a step status line, the newest timeline lines of its own mover), or whose open step names an item completed with outcome done since, tells its
mover once. The rule has no key of its own and is the same on every board where `[audit] enabled` is true. Fixture items in a temporary store (numbers 7 and 9 are made up), a fake clock, no live store, no network,
no message really sent.

  1  a folded line is flagged once: the mover alone is told, the text names the other item and its state and the two ways out, one History line, the item is not edited; a second tick says nothing; a changed
     named item is told again
  2  the same with Korean wording
  3  a negation reads nothing (English and Korean)
  4  a completed item never fires
  5  a named item that does not exist, or the item itself, reads nothing
  6  a step that names an item completed (done) after it was written is flagged; a step that waits on it, an item completed another way or before the step reads nothing
  7  two boards (two names): the rule fires on both, with the same text
  8  an audit that is off does nothing; the ten-minute tick runs the rule
  9  words that only quote the phrase read nothing: the description, a timeline line another writer wrote, a code span, a pull request number
  10 a parked item with a folded phrase is flagged; a parked item with a step on a completed item is not
  12 review fixes (front agent, glued ids, Korean verb forms, English phrases, done-elsewhere wording)
  11 the daily run's summary lists the still-open ids

Every rule that a guard decides is a probe that returns whether the rule held, run twice: as the code is (it must hold) and with that one guard reverted (it must fail)."""
    import io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="foldedopen-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml = _instance.set_person(toml)
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/g", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
    NAMES = ("home-main", "builder-a", "builder-b")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = float(int(time.time()))
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    AGENTS = {"home-main": "the front", "builder-a": "builds the code", "builder-b": "builds and releases the code"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-main", "status": "active", "board": [], "board_open": 0,
                                                                                     "agents": AGENTS, "back_agents": {n: m for n, m in AGENTS.items() if not n.endswith("-main")}}}}))
    back = "".join(f"    {n}: {m}\n" for n, m in AGENTS.items() if not n.endswith("-main")); front = "".join(f"  {n}: {m}\n" for n, m in AGENTS.items() if n.endswith("-main"))
    (T / "brain/projects/alpha.md").write_text(f"---\ntitle: projects/alpha\ndisplay-name: home-main\nagents:\n{front}  background:\n{back}---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
    (T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    MIN = 60.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server, wiring
    from stackshot.service import audit_ticks as audit_ticks_svc, messaging as _messaging, fleet_events as fleetev
    from stackshot.service import handoff as handoff_svc, telling
    from stackshot.service import answer as answer_svc, event_activity as event_activity_svc, wait_fixes as _wait_fixes_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.core import config as _cfg, board_names as _bn
    from stackshot.github import ghsync as _gh
    from stackshot.waits import stall as ST
    from stackshot.audit import audit_run as AR
    try:
        from stackshot.audit import folded_open as FO
    except ImportError:
        FO = None
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    telling.PUSH = [sys.executable, "-c", "pass"]
    class _Clock:
        t = None
        def __getattr__(self, n): return getattr(time, n)
        def time(self): return time.time() if self.t is None else self.t
    CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = _wait_fixes_svc.time = audit_ticks_svc.time = CLK
    _cfg.CFG["audit"]["pattern_review"] = "off"
    _cfg.CFG["audit"]["mode"] = "script"
    sent = []
    def fake_tell(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); return None
    telling.tell_woken = fake_tell
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append(("message", to, text, "message")), "delivered to " + to)[1]
    fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", "", "", "flag"))
    handoff_svc.handoff_status = lambda who, idx=None: ("idle", now0 - 3600)
    handoff_svc.handoff_pane = lambda who, idx=None: ""

    def put(i, mover="builder-a", status="open", act=90, description=DESC, **meta):
        """An item on `mover`; its last real activity was `act` minutes before now0 (a completed one: when it was completed)."""
        base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
        base.update(meta)
        at = now0 - act * MIN
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                           "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
    def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def wipe():
        for p_ in (T / "store/g").glob("*.json"): p_.unlink()
        sent.clear()
    def tick(at=None, env=None):
        """One pass of the folded-open tell at `at` (default now0) → the ids told ([] when the pass does not exist)."""
        at = now0 if at is None else at
        CLK.t = at
        try: return audit_ticks_svc._folded_tell_tick(now=at, env=env)
        except AttributeError: return None
        finally: CLK.t = None
    def to(name): return [x for x in sent if x[1] == U[name]]
    def history(i): return [e["text"] for e in ST.log_of(mt(i))]
    def found(i=7, front=None):
        try: return [f for f in FO.folded_findings({f"g{p.stem}": json.loads(p.read_text()) for p in (T / "store/g").glob("*.json")}, now0, None, front) if f["gid"] == f"g{i}"]
        except Exception: return None
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()
    def mutated(patches, probe):
        old = [(o, n, getattr(o, n)) for o, n, _v in patches]
        for o, n, v in patches: setattr(o, n, v)
        try: return probe()
        finally:
            for o, n, v in old: setattr(o, n, v)
    def rule(name, probe, patches):
        """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
        try: held = probe()
        except Exception as e_: held = f"raised {e_!r}"
        check(name, held is True, held)
        if FO is None: return
        for o_, n_, _v in patches: getattr(o_, n_)
        try: broke = mutated(patches, probe)
        except Exception as e_: broke = f"raised {e_!r}"
        check(name + " [reverted: the check fails]", broke is not True, broke)
    def silent(text, other_status="open", **kw):
        """Item 7 says `text` in its next; item 9 stands as given → nothing is told and nothing is found."""
        wipe(); put(9, mover="builder-b", status=other_status, **kw); put(7, next=f"builder-a: {text}")
        return tick() == [] and sent == [] and found() == []

    # ================================================================ 1. a folded line is flagged once
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
    before = mt(7)["next"]
    got = tick()
    told = to("builder-a")
    check("1 item 7 is flagged", got == ["g7"], got)
    check("1 the mover alone is told, once, as a stall notice", len(told) == 1 and len(sent) == 1 and told[0][3] == "stall", sent)
    text = told[0][2] if told else ""
    check("1 the tell says what was read, the other item and its state", _gh.shown("g9") in text and "folded into item 9" in text and "still open" in text, text)
    check("1 the tell gives the two ways out", "complete this item as superseded by" in text and "reword the step" in text, text)
    check("1 one History line says what the audit read", len([h for h in history(7) if "folded into" in h and _gh.shown("g9") in h]) == 1, history(7))
    check("1 the item is not edited: open, its next as written", rd(7)["status"] == "open" and mt(7)["next"] == before, rd(7)["status"])
    n_sent = len(sent)
    check("1 the second tick says nothing", tick(now0 + 10 * MIN) == [] and len(sent) == n_sent and len(history(7)) == 1, (sent, history(7)))
    put(8, mover="builder-b")
    d = rd(7); d["metadata"]["next"] = "builder-a: folded into item 8, close once 8 ships"; (T / "store/g/7.json").write_text(json.dumps(d))
    check("1 a changed named item is told again", tick(now0 + 20 * MIN) == ["g7"] and len(sent) == n_sent + 1, sent)
    check("1 nobody but the mover is told", all(x[1] == U["builder-a"] for x in sent), sent)

    # ================================================================ 2. Korean wording
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud56d\ubaa9\uc73c\ub85c \ud569\ucce4\uc74c, 9\uac00 \ub05d\ub098\uba74 \ub2eb\uae30")
    got = tick()
    check("2 a Korean folded line is flagged once and the mover is told", got == ["g7"] and len(to("builder-a")) == 1 and tick(now0 + 10 * MIN) == [] and len(sent) == 1, (got, sent))
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud56d\ubaa9\uc740 7\ubc88 \ud56d\ubaa9\uacfc \uc911\ubcf5\ub428 \ub2eb\uae30")
    check("2 a Korean duplicate line is flagged", tick() == ["g7"], sent)
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: do the thing", work=[{"agent": "builder-a", "text": "item 9 \uc5d0 \ud761\uc218\ub428", "state": "in progress", "ts": now0 - 30 * MIN}])
    check("2 a status line is read too", tick() == ["g7"], (found(), mt(7)))

    # ================================================================ 3. a negation reads nothing
    check("3 'not folded into' reads nothing", silent("not folded into item 9, keep going"))
    check("3 'no longer' reads nothing", silent("no longer merged into item 9, keep going"))
    check("3 'instead of' reads nothing", silent("instead of superseded by item 9, ship it here"))
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: item 9 \ud569\uccd0\uc9c0\uc9c0\u0020\uc54a\uc74c")
    check("3 a Korean negation reads nothing", tick() == [] and sent == [], sent)
    rule("3 the guard decides it", lambda: silent("not folded into item 9, keep going"), [(FO, "_negated", lambda *a, **k: False)] if FO else [])

    # ================================================================ 4. a completed item never fires
    wipe(); put(9, mover="builder-b"); put(7, status="completed", next="builder-a: folded into item 9", outcome="done")
    check("4 a completed item with the phrase reads nothing", tick() == [] and sent == [] and found() == [], sent)

    # ================================================================ 5. no such item, or itself
    check("5 a named item that does not exist reads nothing", silent("folded into item 99, close once it ships"))
    wipe(); put(7, next="builder-a: folded into item 7")
    check("5 the item itself reads nothing", tick() == [] and sent == [])

    # ================================================================ 6. a step on a completed item
    wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9")
    got = tick(); text = to("builder-a")[0][2] if to("builder-a") else ""
    check("6 a step naming an item completed (done) after it was written is flagged", got == ["g7"] and len(to("builder-a")) == 1, (got, sent))
    check("6 the tell says which item, with what outcome, and when", _gh.shown("g9") in text and "completed (done)" in text and "tick or drop the step" in text, text)
    check("6 the second tick says nothing", tick(now0 + 10 * MIN) == [], sent)
    check("6 a step that waits on it reads nothing", silent("waits on item 9 to finish", other_status="completed", act=30, outcome="done"))
    check("6 'after' reads as a wait", silent("after item 9, verify the export", other_status="completed", act=30, outcome="done"))
    check("6 an item completed another way reads nothing", silent("verify the export on item 9", other_status="completed", act=30, outcome="dropped"))
    check("6 an item completed before the step was written reads nothing", silent("verify the export on item 9", other_status="completed", act=200, outcome="done"))
    rule("6 the wait words decide it", lambda: silent("waits on item 9 to finish", other_status="completed", act=30, outcome="done"), [(FO, "_is_wait", lambda line: False)] if FO else [])

    # ================================================================ 7. two boards
    texts = {}
    for name in ("alpha", "beta"):
        _bn_old = _bn._own_name; _bn._own_name = lambda name=name: name
        try:
            wipe(); put(9, mover="builder-b"); put(7, next=f"builder-a: folded into {name}#9, close once 9 ships")
            got = tick(); texts[name] = to("builder-a")[0][2] if to("builder-a") else ""
            check(f"7 board {name}: flagged once", got == ["g7"] and len(sent) == 1, (got, sent))
        finally: _bn._own_name = _bn_old
    check("7 the text is the same on both boards", texts.get("alpha", "x").replace("projects/alpha", "P").replace("alpha", "<b>") == texts.get("beta", "y").replace("projects/alpha", "P").replace("beta", "<b>") and bool(texts.get("alpha")), texts)

    # ================================================================ 8. audit off; the tick runs it
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
    _cfg.CFG["audit"]["enabled"] = False
    try: r = audit_ticks_svc._silence_tick()
    finally: _cfg.CFG["audit"]["enabled"] = True
    check("8 an audit that is off does nothing", r is None and sent == [] and "folded_tell" not in mt(7) and history(7) == [], (r, sent))
    with _Err() as e8:
        try: audit_ticks_svc._silence_tick()
        except Exception as ex: print(ex)
    check("8 the ten-minute tick tells the mover", any(x[1] == U["builder-a"] and "folded into item 9" in x[2] for x in sent), (sent, e8.text[-400:]))

    # ================================================================ 9. quoting the phrase
    wipe(); put(9, mover="builder-b"); put(7, description="- A thing\n- It was folded into item 9 once, then split again\n- Done when done")
    check("9 a description that only quotes the phrase reads nothing", tick() == [] and sent == [])
    wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 60 * MIN, "by": "builder-b", "text": "folded into item 9"}])
    check("9 a timeline line another writer wrote reads nothing", tick() == [] and sent == [])
    wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 60 * MIN, "by": "builder-a", "text": "folded into item 9"}])
    check("9 a timeline line its own mover wrote is read", tick() == ["g7"], found())
    wipe(); put(9, mover="builder-b"); put(7, timeline=[{"at": now0 - 90 * MIN, "by": "builder-a", "text": "folded into item 9"}] + [{"at": now0 - (50 - i) * MIN, "by": "builder-a", "text": f"worked on step {i}"} for i in range(3)])
    check("9 only the newest three timeline lines are read", tick() == [] and sent == [])
    check("9 a code span reads nothing", silent("see the `folded into item 9` note, keep going"))
    check("9 a pull request number is no item", silent("merged into PR #9 by the release step"))
    check("9 'merged into main' names no item", silent("merged into main (item 9 is the release)"))

    # ================================================================ 10. parked
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships", hold=True)
    check("10 a parked item with a folded phrase is flagged", tick() == ["g7"], (mt(7).get("hold"), found()))
    wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9", hold=True)
    check("10 a parked item with a step on a completed item is not flagged", tick() == [] and sent == [])

    # ================================================================ 12. review fixes: a front agent, an id glued to a particle, Korean verb forms only, the English phrases, the done-elsewhere wording
    def flagged(text, **kw):
        """Item 7 says `text` in its next, item 9 is open → was it told (once)?"""
        wipe(); put(9, mover="builder-b"); put(7, next=f"builder-a: {text}", **kw)
        return tick() == ["g7"] and len(to("builder-a")) == 1
    wipe(); put(9, mover="builder-b"); put(7, mover="home-main", next="home-main: folded into #9, close once 9 ships")
    import stackshot.audit.audit_run as _arun
    check("12 a front agent's item is not told", tick(env=_arun.Env(front=lambda who, project: who == "home-main")) == [] and sent == [], sent)
    check("12 ...the pure rule skips a mover the front test names", found(front=lambda who, project: who == "home-main") == [] and len(found()) == 1, found())
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into #9, close once 9 ships")
    check("12 ...and an item of a builder still is", tick() == ["g7"], sent)
    check("12 an id glued to the Korean 'into' particle is flagged", flagged("#9\uc73c\ub85c\u0020\ud569\uccd0\uc84c\uc74c, close it"))
    check("12 ...and with a space", flagged("#9 \uc73c\ub85c\u0020\ud569\uccd0\uc84c\uc74c, close it"))
    check("12 a Korean noun phrase reads nothing: integration tests", silent("item 9 \ud1b5\ud569\u0020\ud14c\uc2a4\ud2b8 " + "\ub9c8\ubb34\ub9ac"))
    check("12 ...replacement plan", silent("item 9 \ub300\uccb4\u0020\ubc29\uc548 " + "\uac80\ud1a0"))
    check("12 ...duplicate check", silent("item 9 \uc911\ubcf5\u0020\uac80\uc0ac " + "\ud558\uae30"))
    check("12 a Korean verb form is flagged: integrated", flagged("item 9 \ud1b5\ud569\ub428"))
    check("12 ...replaced", flagged("item 9 \ub300\uccb4\ub428"))
    check("12 ...duplicated", flagged("item 9 \uc911\ubcf5\ub428"))
    check("12 'continued from' is no fold", silent("item 9 \uc5d0\uc11c\u0020\uc774\uc5b4 " + "\uc791\uc5c5"))
    check("12 'covered by #9 tests' reads nothing", silent("covered by #9 tests, ship it"))
    check("12 'replaced by item 9' reads nothing", silent("replaced by item 9 in the next release"))
    check("12 'duplicate of' and 'superseded by' still read", flagged("duplicate of item 9, close it") and flagged("superseded by item 9, close it"))
    wipe(); put(9, mover="builder-b", status="completed", act=30, outcome="done"); put(7, act=90, next="builder-a: verify the export on item 9")
    tick(); text = to("builder-a")[0][2] if to("builder-a") else ""; hist = " ".join(history(7))
    check("12 the done-elsewhere tell says the step may already be done, never 'folded' or 'superseded'", "may already be done" in text and "tick or drop" in text and "folded" not in text and "superseded" not in text, text)
    check("12 ...and so does its History line", "may already be done" in hist and "tick or drop" in hist and "folded" not in hist and "superseded" not in hist, hist)

    # ================================================================ 11. the daily listing
    wipe(); put(9, mover="builder-b"); put(7, next="builder-a: folded into item 9, close once 9 ships")
    fs = found(); line = AR.folded_text(fs) if hasattr(AR, "folded_text") else ""
    check("11 the summary segment lists the still-open ids", _gh.shown("g7") in line and AR.folded_text([]) == "" if hasattr(AR, "folded_text") else False, line)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_open_item_text():
    """Scenario test for the open items' text (tools/open_item_text.py) — fixture data, no live store, no network, no server socket.

Open items with a /mockup/<n> link in the description, in the next, in a stored step and in the ask; a closed item with a link (never printed); an item with two links and a repeated one
(each printed once, sorted by number, not by text); an item with no link. The listing prefixes each line with the item id and leaves the closed item out; --links prints only the
distinct links found in ANY string of an open item's JSON (wait basis, work, said, subject, ... held items too), matched loosely on purpose (a prefix match: `/mockup/120x` is `/mockup/120`,
which only keeps a page longer; case-insensitive; ASCII digits; `/mockup/019` is `/mockup/19`). It fails closed: a store that is no folder (--store, or the configured one) exits 2 with nothing
on stdout; an item file that cannot be parsed exits 3 with the count on stderr and the other items' links still printed; a store with nothing matching prints nothing and exits 0; the tool writes no file.

    tests/run-suite audit_findings        → exit 0 / 1"""
    import hashlib, json, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="oittest-"); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))

    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
    (T / "store/a").mkdir(parents=True)
    (T / "empty").mkdir()

    from stackshot.tools import next_report as NR
    sid = lambda n: NR.shown(f"a{n}")          # the id as the tool prints it
    now = time.time()
    def item(i, status="open", description="- A thing, finished when it works", **meta):
        base = {"project": "projects/alpha", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": description, "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": base}))
    item(1, description="- Looks like https://sala.example/mockup/7 in the page\n- second line")                          # a link in the description
    item(2, next="home-agent: check /mockup/12 before the release")                                                      # a link in next
    item(3, needs=["decision"], ask="Decide: pick a layout /mockup/5 · Recommend: A · Stakes: none · By: no date")         # a link in the ask
    item(4, next="home-agent: compare /mockup/30 and /mockup/9", steps=[{"text": "home-agent: compare /mockup/30 and /mockup/9", "status": "open"}, {"text": "home-agent: open /mockup/9 again", "status": "open"}])   # two links, one repeated
    item(5, description="- Nothing to see here", next="home-agent: build it")                                              # no link
    item(6, status="completed", description="- Done. Was at /mockup/99", next="", ask="/mockup/98")                       # closed: never printed
    item(7, next="home-agent: see /mockup/12 and /mockup/120x and /mockups/3")                                          # the same link as a2; `/mockup/120x` is deliberately read as `/mockup/120` (a prefix match: it can only keep a page longer, never drop one in use); `/mockups/3` is no link

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def digest(): return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((T / "store").glob("*/*.json"))}
    d0 = digest()
    def run(*a):
        r = subprocess.run([sys.executable, *a], capture_output=True, text=True, env=dict(os.environ)); return r.returncode, r.stdout, r.stderr
    TOOL = os.path.join(STACK, "stackshot", "tools", "open_item_text.py")

    rc, out, err = run(TOOL, "--store", str(T / "store"))
    lines = out.splitlines()
    check("the listing exits 0 with an id-prefixed line per line of text", rc == 0 and all(re.match(r"board#\d+: \S", ln) for ln in lines) and len(lines) > 0, (rc, out, err[-300:]))
    check("a link in the description is printed under its item", any(ln.startswith(sid(1) + ": ") and "/mockup/7 in the page" in ln for ln in lines), lines)
    check("a second description line is printed too", sid(1) + ": - second line" in lines, lines)
    check("a link in next is printed", any(ln.startswith(sid(2) + ": ") and "/mockup/12" in ln for ln in lines), lines)
    check("a link in the ask is printed", any(ln.startswith(sid(3) + ": ") and "/mockup/5 " in ln for ln in lines), lines)
    check("a step text repeated in next is printed once", sum(sid(4) + ": home-agent: compare /mockup/30 and /mockup/9" == ln for ln in lines) == 1, lines)
    check("an item with no link still lists its text", sid(5) + ": home-agent: build it" in lines, lines)
    check("the closed item prints nothing", not any(sid(6) in ln or "/mockup/99" in ln or "/mockup/98" in ln for ln in lines), lines)

    rc, out, err = run(TOOL, "--links", "--store", str(T / "store"))
    check("--links: each distinct link once, sorted by number, nothing else; closed item's links absent",
          rc == 0 and out.splitlines() == ["/mockup/5", "/mockup/7", "/mockup/9", "/mockup/12", "/mockup/30", "/mockup/120"], (rc, out, err[-300:]))

    rc, out, _ = run(TOOL, "--links", "--store", str(T / "empty"))
    check("a store with nothing: no output, exit 0 (--links)", rc == 0 and out == "", (rc, out))
    rc, out, _ = run(TOOL, "--store", str(T / "empty"))
    check("a store with nothing: no output, exit 0 (listing)", rc == 0 and out == "", (rc, out))
    rc, out, err = run(TOOL, "--store", str(T / "no-such"))
    check("a --store that is no folder: exit 2", rc == 2 and out == "", (rc, out, err))
    rc, out, _ = run(TOOL, "--links")
    check("with no --store it reads [paths] store of the config (the fixture's, holding the same items)", rc == 0 and out.splitlines()[:2] == ["/mockup/5", "/mockup/7"], (rc, out))
    # ---- the fail-closed cases: each in a store of its own (raw JSON, so a field can hold any shape)
    def put(store, i, **fields):
        d = T / store / "a"; d.mkdir(parents=True, exist_ok=True)
        (d / f"{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- x", "status": "open", "metadata": {"project": "projects/alpha"}, **fields}))
    def links_of(store, *extra):
        rc, out, err = run(TOOL, "--links", "--store", str(T / store), *extra); return rc, out.splitlines(), err

    put("w", 1, metadata={"project": "projects/alpha", "wait_basis": {"text": "waits on /mockup/41 review"}})
    put("w", 2, metadata={"project": "projects/alpha", "work": [{"text": "built /mockup/42"}, {"text": "none"}]})
    put("w", 3, metadata={"project": "projects/alpha", "said": [{"msg": "see /mockup/43", "quote": "and /mockup/44"}]})
    put("w", 4, subject="[home] about /mockup/45")
    put("w", 5, metadata={"project": "projects/alpha", "hold": "wake", "wake": "2099-01-01", "options": [{"label": "A", "line": "/mockup/46"}]})   # a held item is open
    put("w", 6, status="completed", subject="/mockup/97", metadata={"project": "projects/alpha", "work": [{"text": "/mockup/96"}]})                    # closed: never
    rc, got, err = links_of("w")
    check("--links finds a link only in wait_basis, work[], said[] (msg and quote), subject, and a held item's options",
          rc == 0 and got == [f"/mockup/{n}" for n in (41, 42, 43, 44, 45, 46)], (rc, got, err))

    put("p", 1, description="- see /mockup/50.\n- or (/mockup/51) or /mockup/52?x=1 or /mockup/53#top or https://sala.example.com/mockup/54/view")
    put("p", 2, description="- fullwidth /mockup/７８ and /mockup/٧ are no link")
    put("p", 3, description="- /mockup/019 and /mockup/19 and /mockup/0019, upper /Mockup/60 and /MOCKUP/61 and /mockup/0 and /mockup/00")
    rc, got, err = links_of("p")
    check("a link before . ) ?x # or inside a URL with a host is found; fullwidth and arabic-indic digits are not; leading zeros fold; case is ignored; output is lowercase",
          rc == 0 and got == ["/mockup/0", "/mockup/19"] + [f"/mockup/{n}" for n in (50, 51, 52, 53, 54, 60, 61)], (rc, got, err))

    put("o", 1, metadata=None)
    put("o", 2, description=["a", "/mockup/70"], metadata={"project": "projects/alpha", "steps": "not a list", "next": 5, "ask": {"x": "/mockup/71"}})
    put("o", 3, description=None, metadata={"project": "projects/alpha", "steps": [None, "x", {"text": None}, {"text": "/mockup/72"}]})
    rc, got, err = links_of("o")
    check("--links with metadata null, a non-string description, steps not a list, odd step entries: no crash, links still found",
          rc == 0 and got == ["/mockup/70", "/mockup/71", "/mockup/72"], (rc, got, err[-300:]))
    rc, out, err = run(TOOL, "--store", str(T / "o"))
    check("the listing copes with the same odd shapes", rc == 0 and "Traceback" not in err, (rc, out, err[-300:]))

    # the configured store is missing: exit 2, one stderr line, empty stdout
    bad_toml = (T / "stackshot.toml").read_text(encoding="utf-8").replace(f'store = "{tmp}/store"', f'store = "{tmp}/no-such-store"'); assert "no-such-store" in bad_toml
    (T / "bad.toml").write_text(bad_toml, encoding="utf-8")
    r = subprocess.run([sys.executable, TOOL, "--links"], capture_output=True, text=True, env={**os.environ, "STACKSHOT_CONFIG": f"{tmp}/bad.toml"})
    check("a configured store that is missing: exit 2, nothing on stdout, one line on stderr", r.returncode == 2 and r.stdout == "" and len(r.stderr.strip().splitlines()) == 1, (r.returncode, r.stdout, r.stderr))
    (T / "afile").write_text("x")
    rc, out, err = run(TOOL, "--links", "--store", str(T / "afile"))
    check("a --store that is a file, not a folder: exit 2, empty stdout", rc == 2 and out == "", (rc, out, err))

    # unparseable item files: exit 3, the count on stderr, the other items' links still printed
    put("u", 1, description="- /mockup/80")
    (T / "u/a/2.json").write_text("{ not json")
    (T / "u/a/3.json").write_text("[1, 2]")                         # parses, but is no item
    (T / "u/a/notes.json").write_text("{ not json")                  # not an item file name: ignored as everywhere else
    rc, got, err = links_of("u")
    check("unparseable item files: exit 3, the count on stderr, the readable items' links still printed",
          rc == 3 and got == ["/mockup/80"] and err.strip().startswith("2 item file(s)"), (rc, got, err))
    rc, out, err = run(TOOL, "--store", str(T / "u"))
    check("...also in the listing mode", rc == 3 and f"{sid(1)}: - /mockup/80" in out and "2 item file(s)" in err, (rc, out, err))
    if os.geteuid() != 0:
        put("v", 1, description="- /mockup/81"); (T / "v/b").mkdir(); (T / "v/b/1.json").write_text("{}"); os.chmod(T / "v/b", 0)
        try: rc, got, err = links_of("v")
        finally: os.chmod(T / "v/b", 0o755)
        check("a folder of the store that cannot be listed: exit 3, the other links printed", rc == 3 and got == ["/mockup/81"], (rc, got, err))

    put("c", 1, description="- see https://board.example.invalid/canvas/169 and /mockup/7 and /canvas/0170")
    put("c", 2, status="completed", description="- /canvas/300")                                                                                      # closed: never
    rc, got, err = links_of("c")
    check("--links: a /canvas/<n> link counts beside /mockup/<n>, /mockup/ ones first, each sorted by number, closed items left out", rc == 0 and got == ["/mockup/7", "/canvas/169", "/canvas/170"], (rc, got, err))

    check("…and nothing was written by any of it", digest() == d0, None)

    print(("ok" if not fails else "FAILED") + f": open_item_text scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "audit_findings", [("mover_load", part_mover_load, []), ("red_minutes", part_red_minutes, []), ("folded_open", part_folded_open, []), ("open_item_text", part_open_item_text, [])])
