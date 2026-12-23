"""Stages and pages of the daily audit.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite audit_stages  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_audit_his_move():
    """Scenario test for the audit's checks on an item the person moves (audit_checks: check_stale, date_only_wait, clock_only_wait, dates_findings, filing_findings, check_step_passed; audit_run.finding_route).
Fixture items, no live store, no network, no model call.

  1  the clock, the date and the stale checks read a member's item as they read a session's: each finding is the front agent's (to_front), says what is wrong in plain words and what to do, and a session's finding is unchanged
  2  a step of his that opens with a date and a clock time that is over, with no write since, is a `step-time-passed` finding; a write since, a time ahead, a parked item, another party's step and a session's step are none
  3  where each goes: the project's front agent, held, never marked for the person and never the builder; sent once
  4  a board of settled items (parked, answered, dated ahead and parked, closed, plain work) is no finding at all

    tests/run-suite audit_stages         -> exit 0 / 1"""
    import datetime as dt, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="dates-"); T = pathlib.Path(tmp)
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
    for d in ("store/a", "brain/projects", "fleet/a", "state"): (T / d).mkdir(parents=True)
    (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

    from stackshot.core import config as _cfg; from stackshot.audit import audit; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
    _cfg.CFG["audit"]["pattern_review"] = "off"      # this suite holds the run to its other stages: the pattern review has its own suite (pattern_review_scenario)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    from stackshot.audit import audit_overview as AO
    def AO_group(kind): return AO.group_of("filing", kind) == "filing"

    H = 3600; now = time.time()
    ZONE_HOURS = 4
    if min((now + ZONE_HOURS * 3600) % 86400, 86400 - (now + ZONE_HOURS * 3600) % 86400) < 600: now -= 900     # not within ten minutes of a local midnight
    ZONE = dt.timezone(dt.timedelta(hours=ZONE_HOURS)); OWNER = "00000000-0000-4000-8000-000000000001"
    local = lambda ts: dt.datetime.fromtimestamp(ts, ZONE).strftime("%Y-%m-%dT%H:%M")
    day_of = lambda ts: local(ts)[:10]
    HIM = "Oliver"
    def item(i, status="open", wrote_ago=1.0, **meta):
        w = now - wrote_ago * H
        d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status, "updated": w, "written_at": w, "written_by": "home-agent",
             "state_updated": w, "confirmed": w, "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}
        return f"a{i}", d
    def his(i, nxt, **kw): return item(i, mover=HIM, next=f"{HIM}: {nxt}", **kw)
    def ses(i, nxt, **kw): return item(i, state="doing", needs=["home-agent"], next=f"home-agent: {nxt}", **kw)
    PARK = {"text": "the window opens later", "wake": "x", "by": "home-agent", "at": now}
    ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env():
        return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None,
                      pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
    def filing(*pairs):
        fs, _flags = AC.filing_findings(dict(pairs), {}, now, env()); return fs
    def dates(*pairs): return AC.dates_findings(dict(pairs), {}, now, env())
    from stackshot.tools import next_report as _nr
    sid = lambda g: _nr.shown(f"a{g}")      # the id as the board shows it
    def cats(fs, gid): return sorted(f["category"] for f in fs if f["id"] == sid(gid))
    def one(fs, gid, cat): return next((f for f in fs if f["id"] == sid(gid) and f["category"] == cat), None)
    in6 = local(now + 6 * H); in30 = local(now + 30 * H)

    # ---- 1. the clock, date and stale checks on his item and on a session's
    fs = filing(his(1, "after 23:59, check and close"), ses(2, "after 23:59, check and close"))
    f1, f2 = one(fs, 1, "why-not-now"), one(fs, 2, "why-not-now")
    check("1 no wake: 'after 23:59, check and close' is a why-not-now finding on his move, as on a session's", f1 is not None and f2 is not None, fs)
    check("1 …his is the front agent's, in words about his move, and its fix says park, reword or clear", f1 and f1.get("to_front") is True and "move" in f1["detail"] and "nothing is for him to do before then" in f1["detail"]
          and f1["fix"] == AC.HIS_PARK_FIX and "park it until that time" in f1["fix"] and "clear the step as done" in f1["fix"], f1)
    check("1 …the session's finding is as it was: no to_front, the read-as-doing words, the clock fix", f2 and "to_front" not in f2 and f2["detail"].startswith("read as doing with no wake") and f2["fix"] == AC.CLOCK_WAIT_FIX, f2)
    fs = filing(his(3, f"at {in6[-5:]} run the nightly check and report", wake=in6), ses(4, f"at {in6[-5:]} run the nightly check and report", wake=in6), his(5, f"at {in6[-5:]} run the nightly check and report", state="your-step", step="run it", wake=in6))
    f3, f4 = one(fs, 3, "why-not-now"), one(fs, 4, "why-not-now")
    check("1 with a wake: the date-only wait is a finding on his move, as on a session's", f3 is not None and f4 is not None, fs)
    check("1 …his names the wake and the hours, goes to the front agent, with the park fix", f3 and f3.get("to_front") is True and "hours away" in f3["detail"] and in6 in f3["detail"] and f3["fix"] == AC.HIS_PARK_FIX, f3)
    check("1 …the session's is as it was", f4 and "to_front" not in f4 and f4["detail"].startswith("read as doing, but its wake") and f4["fix"] == AC.DATE_ONLY_FIX, f4)
    check("1 …a step of his stored as your-step is read the same", one(fs, 5, "why-not-now") is not None, cats(fs, 5))
    fs = filing(his(6, "after 23:59, check and close", hold=True, wait_basis=PARK, wake=in30), his(7, "after 23:59, check and close", needs=["decision"], ask="ok?"), his(8, "after 23:59, check and close", wake=in6, state="parked"))
    check("1 a parked item of his, and a decision of his, are no why-not-now finding", not [f for f in fs if f["category"] == "why-not-now"], fs)
    dt_, passes = dates(item(10, wrote_ago=5, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now - 2 * H)),            # his, past its wake, no write since
                        item(11, wrote_ago=1, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now - 2 * H)),            # a write since the wake
                        item(12, wrote_ago=5, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now + 2 * H)),            # wake ahead
                        item(13, wrote_ago=5, mover=HIM, state="your-call", needs=["decision"], ask="pick one", wake=local(now - 2 * H), next=f"{HIM}: pick"),      # a pending decision
                        item(14, wrote_ago=5, state="doing", needs=["home-agent"], next="home-agent: build it", wake=local(now - 2 * H)))                       # a session's
    check("1 stale: his item past its wake with no write is found; a write since, a wake ahead and a pending decision are not", sorted(f["id"] for f in dt_) == sorted([sid(10), sid(14)]), dt_)
    d10, d14 = one(dt_, 10, "stale"), one(dt_, 14, "stale")
    check("1 …his goes to the front agent with its own fix; the session's is as it was", d10 and d10.get("to_front") is True and d10["fix"] == AC.HIS_STALE_FIX and d14 and "to_front" not in d14 and d14["fix"] == AC.FIX["stale"], (d10, d14))

    # ---- 2. a step of his whose time is over
    past = f"{day_of(now - 3 * 86400)} 17:00"
    future = f"{day_of(now + 3 * 86400)} 17:00"
    fs = filing(his(20, f"{past} call the clinic", wrote_ago=96),                                         # a dated step, three days over, nothing written since
                his(21, f"{past} call the clinic", wrote_ago=1),                                          # written after the moment
                his(22, f"{future} call the clinic", wrote_ago=96),                                       # the time is ahead
                his(23, f"{past} call the clinic", wrote_ago=96, hold=True, wait_basis=PARK, wake=in30),    # parked
                ses(24, f"{past} call the clinic", wrote_ago=96),                                         # a session's step
                item(25, wrote_ago=96, mover=HIM, next=f"{HIM}: call the clinic\nhome-agent: {past} check the log"),     # another party's dated step
                his(26, "call the clinic and say hello", wrote_ago=96),                                   # no time named
                item(27, wrote_ago=96, mover=HIM, state="your-step", step="call", next=f"{HIM}: {past} call the clinic"))      # his step, stored as one
    check("2 his past dated step with no write since is a step-time-passed finding (also when stored as your-step)", one(fs, 20, "step-time-passed") is not None and one(fs, 27, "step-time-passed") is not None, fs)
    p20 = one(fs, 20, "step-time-passed")
    check("2 …its words: his name, the time that is over, no write since; the fix: ask him, then clear, reword or park", p20 and "step opens with a time that is over" in p20["detail"] and past in p20["detail"] and "nothing says he did it" in p20["detail"]
          and p20["fix"] == AC.HIS_PASSED_FIX and "ask him whether he did it" in p20["fix"] and "clear the step as done" in p20["fix"] and p20.get("to_front") is True, p20)
    check("2 a write since the moment, a time ahead, a parked item, a session's step, another party's step and a step with no time are none", not [f for g in (21, 22, 23, 24, 25, 26) for f in fs if f["id"] == sid(g) and f["category"] == "step-time-passed"], [(f["id"], f["category"]) for f in fs])
    check("2 the weekday form (always the next such weekday, never over) is no step-time-passed finding", not [f for f in filing(his(28, "Thu 17:00 call the clinic", wrote_ago=96)) if f["category"] == "step-time-passed"], None)
    check("2 an hour's grace: a step whose time began ten minutes ago is not asked about", not [f for f in filing(his(29, f"{local(now - 600)[:10]} {local(now - 600)[-5:]} call the clinic", wrote_ago=96)) if f["category"] == "step-time-passed"], None)

    # ---- 3. where they go
    routed = [f for f in (one(fs, 20, "step-time-passed"), f1, f3, d10) if f]
    check("3 the four findings on his move exist to be routed", len(routed) == 4, routed)
    for f in routed:
        to, marked, held = AR.finding_route(f, env())
        check(f"3 {f['category']} on his move goes to the front agent, held, never marked for him, never the builder ({to}, {marked}, {held})", to == "alpha-main" and marked is False and held is True, (to, marked, held))
        check(f"3 {f['category']} on his move is sent once", AR.once_only(f) is True, f)
    to, marked, held = AR.finding_route(f2, env()) if f2 else ("", None, None)
    check("3 a session's finding goes to that session as it did", to == "home-agent" and marked is False and held is False, (to, marked, held))
    check("3 the audit's overview lists the new check as a filing audit", AO_group("step-time-passed"), None)

    # ---- 4. no new noise on a board of settled items
    settled = [
        his(40, "call the clinic", wrote_ago=3), his(41, f"{future} call the clinic", hold=True, wait_basis=PARK, wake=local(now + 3 * 86400), wait_kind="relay", wait_event="the clinic"), his(42, "pick one", state="your-call", needs=["decision"], ask="A or B?"),
        his(43, f"{past} call the clinic", wrote_ago=1), ses(44, "build it"), item(45, needs=["home-agent"], next=f"home-agent: at {in6[-5:]} run it", wake=in6, hold=True, wait_basis=PARK, wait_kind="relay", wait_event="the vendor"), his(46, "sign the form", wrote_ago=30),
        item(47, status="completed", wrote_ago=200, mover=HIM, next=f"{HIM}: {past} call the clinic", outcome="done"), his(48, "call the clinic", wrote_ago=5, wake=local(now + 2 * H)),
        item(49, wrote_ago=2, mover=HIM, state="your-step", step="sign", next=f"{HIM}: sign the form"), his(50, "review the draft", wrote_ago=0.2), ses(51, "fix the retry loop and check the log"),
    ]
    ff = filing(*settled); dd, pp = dates(*settled)
    check(f"4 a board of {len(settled)} settled items gives {len(ff) + len(dd)} findings from the filing and the dates passes", not ff and not dd and not pp, (ff, dd))

    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: audit his-move scenario, {len(ran)} checks")


def part_audits_page():
    """Scenario test for the Audits page (GET /audits) and the side panel's audit card, on a temp state dir: no live store, no network, the cue replaced by a recorder.

Covers, from the findings log and the run records the audits already write (audit_overview.py):
  * the page with findings: the paces, the eight groups in order each with its number of audits and its findings in the last 24 hours (the older finding left out), a dash ("not logged") for the two
    groups that keep no findings log, the newest findings first with a link to each item, the runs table, the page's note; text from the log is escaped;
  * the page without findings (a log with nothing in it, no run record): plain empty lines and no error text; the findings log off; the audit off;
  * the card's shortlist in the side panel: the same rows, a dash and never a zero for a group that keeps no log, and the card's name a link to the page;
  * Audit now in both places: two buttons, one script, one POST /audit/now (the same route, the same refusals), the page's disabled while a run is in progress;
  * GET /audit/status carries the card's rows the script draws;
  * signed out: the board's sign-in first, as for every page.

    tests/run-suite audit_stages        → exit 0 / 1"""
    import html as _html, json, os, pathlib, re, sys, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="audpage-test-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects", "state/audit"): (T / d).mkdir(parents=True)
    (T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

    from stackshot.core import config; from stackshot.audit import audit; from stackshot.audit import audit_overview as ov
    config.CFG["audit"]["at"] = "05:00"; config.CFG["audit"]["pattern_review"] = "shadow"      # the findings log is kept whatever the review says; section 6 runs the page with the review off
    D = T / "state/audit"; LOG = D / "findings-log.jsonl"
    NOW = time.time()
    def row(ago, source, id_, kind, detail="detail", agent="the-agent"): return {"at": NOW - ago, "source": source, "id": id_, "kind": kind, "agent": agent, "project": "projects/x", "detail": detail}
    def write_log(rows): LOG.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    def text_of(html):
        """The words of a page: no style, no script, no tags."""
        h = re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", "", html)
        return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", h)))
    NAMES = ["Silence", "Filing", "Wording", "Dates", "Proof and patterns", "Pages and agents", "Fleet and services", "Text and rules"]

    from stackshot.web import server
    from stackshot.web import publish as _web_publish
    from stackshot.service import runner as runner_svc
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.audit import audit as _audit_mod
    from stackshot.web.auth import signin as _signin
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient
    posts = []
    _audit_mod.cue = lambda reason: (posts.append(reason), (202, "audit cued to falcon-audit"))[1]

    # ---- 1. the catalog and the counts, before any page
    check("the catalog: eight groups in the order the page lists them; the two that report to a machine or to CI keep no findings log", [g["name"] for g in ov.GROUPS] == NAMES
          and [g["log"] for g in ov.GROUPS] == [True] * 6 + [False, False])
    check("group_of: a finding's kind says its group; `stale` is the dates pass's by its source; a kind no group lists is None",
          ov.group_of("run", "stuck-elsewhere") == "filing" and ov.group_of("filing", "board checks:why-not-now") == "filing" and ov.group_of("run", "next rules:N3") == "wording"
          and ov.group_of("silence", "stale") == "silence" and ov.group_of("dates", "stale") == "dates" and ov.group_of("run", "proof-wait") == "proof" and ov.group_of("run", "older-than-page") == "pages"
          and ov.group_of("run", "no-such-kind") is None)
    from stackshot.audit import audit_checks; from stackshot.audit import audit_run
    KINDS = set(audit_checks.FIX) | set(audit_checks.CHECKS_CODE) | set(audit_checks.CHECKS_FILING) | set(audit_checks.CHECKS_DATES) | set(audit_run.CHECKS_MODEL) | {"proof-wait"}
    check("every finding category the audits can write (the FIX table and the CHECKS_* tables, plus proof-wait) maps to a group, whichever pass wrote it",
          len(KINDS) >= 14 and all(ov.group_of(src, k) is not None for k in KINDS for src in ("run", "silence", "filing", "dates")), sorted(k for k in KINDS if ov.group_of("run", k) is None))
    check("a category with a sub-kind (`next rules:N3`, `board checks:why-not-now`) keeps its group", all(ov.group_of("run", f"{k}:x") == ov.group_of("run", k) for k in KINDS if k != "stale"))
    _at = config.CFG["audit"].get("at")
    config.CFG["audit"]["at"] = "hourly"; _hourly_times = ov.overview()["times"]
    config.CFG["audit"]["at"] = ["05:00", "20:00"]; _twice_times = ov.overview()["times"]
    if _at is None: config.CFG["audit"].pop("at", None)
    else: config.CFG["audit"]["at"] = _at
    check("the page's run times: `at = \"hourly\"` lists the 24 top-of-hour times, a list lists its own", _hourly_times == [f"{h:02d}:00" for h in range(24)] and _twice_times == ["05:00", "20:00"], (_hourly_times, _twice_times))
    def _modes():
        return {k: ov._mode(k) for k in ("hourly_line", "hand_idle", "busy_tell", "balance")}
    _saved = dict(config.CFG.get("audit", {}))
    try:
        config.CFG["audit"].pop("hourly_line", None); config.CFG["audit"].pop("hand_idle", None); config.CFG["audit"].pop("busy_tell", None); config.CFG["audit"].pop("balance", None)
        m_default = _modes()
        config.CFG["audit"]["hourly_line"] = False; m_noline = _modes()
        config.CFG["audit"]["hourly_line"] = True; config.CFG["audit"]["hand_idle"] = False; config.CFG["audit"]["busy_tell"] = False; m_nohand = _modes()
    finally:
        config.CFG["audit"].clear(); config.CFG["audit"].update(_saved)
    check("the audit modes: all four are on by default; the idle hand-over and the busy stretch tell read off without the hourly line they work from (the line off leaves the balancer on), and off when their own switches are off",
          m_default == {"hourly_line": "on", "hand_idle": "on", "busy_tell": "on", "balance": "on"} and m_noline == {"hourly_line": "off", "hand_idle": "off", "busy_tell": "off", "balance": "on"}
          and m_nohand == {"hourly_line": "on", "hand_idle": "off", "busy_tell": "off", "balance": "on"}, (m_default, m_noline, m_nohand))
    check("the Silence group lists the busy stretch tell at the ten-minute pace beside the idle hand-over (the row the tick has, in the page's own pattern: its mode key, its pace, no name of its own to translate)",
          [(n, p_, k) for n, p_, k in ov.GROUPS[0]["audits"] if n in ("idle hand-over", "busy stretch tell")] == [("idle hand-over", ov.EVERY_TEN, "hand_idle"), ("busy stretch tell", ov.EVERY_TEN, "busy_tell")], ov.GROUPS[0]["audits"])
    check("item_path: a numbered id is /items/<n>, a temporary id keeps its prefix, any other shape is no link", ov.item_path(f"board#{12}") == "12" and ov.item_path(f"board-tmp-x#{7}") == "board-tmp-x-7"
          and ov.item_path(f"board-tmp-X#{7}") is None and ov.item_path("elsewhere#3") is None and ov.item_path("12") is None)

    # ---- 2. the page with findings
    write_log([row(600, "silence", f"board#{11}", "stale"), row(1200, "filing", f"board#{12}", "stuck-elsewhere", "waits on a thing that closed"),
               row(1300, "filing", f"board#{13}", "board checks:why-not-now"), row(1400, "run", f"board#{14}", "ask-missing"), row(1500, "run", f"board#{15}", "next rules:N2"),
               row(1600, "dates", f"board#{16}", "stale"), row(1700, "run", f"board#{17}", "proof-wait"), row(1800, "run", f"board#{18}", "older-than-page"),
               row(1900, "run", f"board-tmp-q#{9}", "stuck-elsewhere", "<script>alert(1)</script> & more"),
               row(90000, "filing", f"board#{19}", "stuck-elsewhere", "older than a day"), {"at": NOW - 60, "source": "run", "id": "", "kind": "stale"}])
    (D / "run-2026-02-23.json").write_text(json.dumps({"started": NOW - 5000, "finished": NOW - 4300, "items_read": 41, "findings": [{"id": "a"}, {"id": "b"}], "calls": {"made": 6}}))
    check("counts: per group in the last 24 hours, the older finding and the row without an id left out, None for the two groups with no log",
          ov.counts(NOW) == {"silence": 1, "filing": 3, "wording": 2, "dates": 1, "proof": 1, "pages": 1, "fleet": None, "text": None}, ov.counts(NOW))
    with _page_files.whole(TestClient(server.mcp.http_app())) as c:
        r = c.get("/audits")
        h = r.text; w = text_of(h)
        check("GET /audits: 200 as HTML, not cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers.get("cache-control") == "no-store", (r.status_code, r.headers))
        check("the page: the title, an h1 'Audits' and the three paces", "<title>Audits ·" in h and h.count("<h1>Audits</h1>") == 1
              and all(x in w for x in ("Every minute", "Every 10 minutes", "05:00")), w[:400])
        check("the groups: eight folds in the catalog's order, each with its number of audits", re.findall(r'<details class="audg"><summary><span class="agn"><b>([^<]+)</b>', h) == NAMES
              and re.findall(r'<span class="anum">(\d+) audits</span>', h) == [str(len(g["audits"])) for g in ov.GROUPS] and "59 audits in 8 groups." in w, re.findall(r'<span class="anum">(\d+) audits', h))
        nums = re.findall(r'<span class="anum(?: hit)?">((?:\d+ found)|not logged|log off)</span>', h)
        check("the groups' findings in 24 hours from the log: 1, 3, 2, 1, 1, 1, and 'not logged' (never a zero) for the two that keep no log", nums == ["1 found", "3 found", "2 found", "1 found", "1 found", "1 found", "not logged", "not logged"], nums)
        check("a group with findings is marked (hit), a group without a log is not", h.count('<span class="anum hit">') == 6 and "0 found" not in h)
        fe = re.findall(r'<div class="af">(.*?)</div></div>', h)
        check("the latest findings: the ten newest of the last 24 hours (nine here, the older one left out), newest first, each item linked to its page",
              len(fe) == 9 and 'href="/items/11"' in fe[0] and 'href="/items/12"' in fe[1] and "waits on a thing that closed" in fe[1] and "older than a day" not in h
              and 'href="/items/board-tmp-q-9"' in h, [x[:80] for x in fe])
        check("the findings' words from the log are escaped, not run", "<script>alert(1)</script>" not in h and "&lt;script&gt;alert(1)&lt;/script&gt; &amp; more" in h)
        check("the findings line says how many in the last 24 hours and the pass that made each", "9 in the last 24 hours" in w and all(x in w for x in (" · silence · ", " · filing · ", " · dates · ", " · daily run · ")))
        check("a finding's link text is the item's id as the log writes it", re.findall(r'<div class="af"><a href="/items/[^"]+">([^<]+)</a>', h)[:2] == [f"board#{11}", f"board#{12}"]
              and f'href="/items/board-tmp-q-9">board-tmp-q#{9}</a>' in h, re.findall(r'<div class="af"><a[^>]*>([^<]+)</a>', h))
        check("the runs: the record's start, its length, items read, findings and calls", re.search(r"<tr><td>[^<]+</td><td>700 s</td><td>41</td><td>2</td><td>6</td></tr>", h) is not None
              and "No audit has run yet." not in h, re.findall(r"<tr>.*?</tr>", h)[:3])
        check("what a dash means is behind the Groups heading's \"?\"", re.search(r'<span class="xp-pop" id="xp-audit-groups"[^>]*>[^<]*shows a dash on the card and &quot;not logged&quot; here, not a zero\.</span>', h) is not None)
        check("no error text on the page", not re.search(r"Traceback|[Ee]rror|[Ee]xception|undefined|\bNone\b|\bNaN\b", w), w)

        # ---- 3. the card
        cd = h[h.find('<div id="audit"'):]; cd = cd[:cd.find("</div>") + 6]
        check("the card: its name is a link to the Audits page, the Audit now text link beside it", '<b class="lbl mh"><a class="nm" href="/audits">Audits ↗</a><button type="button" id="audit-now">Audit now</button></b>' in cd, cd[:300])
        rows = re.findall(r'<span class="lbl">([^<]+)</span><span class="val a-n">(\d+)</span><span class="val a-n( hit)?(?: a-none" title="[^"]*)?">([^<]+)</span>', cd)
        check("the card's shortlist: each group with its number of audits and its findings in 24 hours, the same numbers as the page",
              [(a, int(b), d) for a, b, _, d in rows] == [(g["name"], len(g["audits"]), n) for g, n in zip(ov.GROUPS, ["1", "3", "2", "1", "1", "1", "–", "–"])], rows)
        check('the card: a dash, never a zero, for Fleet and services and Text and rules; a group with findings is marked (hit); a "?" under the list says what the dash means',
              [d for *_, d in rows][-2:] == ["–", "–"] and sum(1 for x in rows if x[2]) == 6 and cd.count('<span class="val a-n a-none" title="A dash means the group keeps no findings log.">–</span>') == 2 and "a-cq" not in cd
              and "– keeps no findings log" not in cd and ">0</span><span" not in cd.replace('class="val a-n">0', ""), cd)
        check("the card's header cells name its columns", '<span class="a-h">audits</span><span class="a-h">found, 24 h</span>' in cd)
        check("the card and the status endpoint say the same: GET /audit/status has the card's rows",
              c.get("/audit/status").json()["card"] == {"groups": [{"name": g["name"], "audits": len(g["audits"]), "found": n} for g, n in zip(ov.GROUPS, [1, 3, 2, 1, 1, 1, None, None])], "note": "– keeps no findings log"})

        # ---- 4. Audit now in both places
        check("Audit now twice: the card's text link and the page's button, each a real button; the page's has the .b look and a message line of its own",
              h.count('id="audit-now"') == 1 and h.count('id="audit-now-page"') == 1 and '<button type="button" class="b" id="audit-now-page">Audit now</button>' in h
              and 'id="audit-page-msg"' in h and h.count(">Audit now</button>") == 2)
        aj = re.search(r"<script>(\(function\(\)\{var E=document\.getElementById\('audit'\).*?)</script>", h, re.S)
        check("one script drives both: it finds both buttons and both message lines, and has the one cue that POSTs /audit/now (no other route)",
              aj is not None and aj.group(1).count("fetch('/audit/now'") == 1 and "document.getElementById('audit-now-page')" in aj.group(1) and "document.getElementById('audit-page-msg')" in aj.group(1)
              and "B.forEach(function(b){b.addEventListener('click',function(){if(!b.disabled)cue()})})" in aj.group(1) and "/audit/start" not in aj.group(1), aj and aj.group(1)[:200])
        r1 = c.post("/audit/now")
        check("the buttons' one route: POST /audit/now cues the audit with the same answer, as the card's always did", r1.status_code == 202 and r1.text == "audit cued to falcon-audit" and posts == ["button"], (r1.status_code, r1.text, posts))
        (D / "run-2026-02-24.json").write_text(json.dumps({"started": time.time() - 60, "finished": None, "findings": []}))
        hr = c.get("/audits").text
        check("a run in progress: both buttons are disabled (the card's and the page's), the card says since when", '<button type="button" class="b" id="audit-now-page" disabled>' in hr
              and 'id="audit-now" disabled>' in hr and "Audit running since" in hr, re.findall(r'<button[^>]*audit-now[^>]*>', hr))
        (D / "run-2026-02-24.json").unlink()

        # ---- 5. the page without findings
        write_log([]); (D / "run-2026-02-23.json").unlink()
        r = c.get("/audits"); h = r.text; w = text_of(h)
        check("without findings: 200, 'No findings in the last 24 hours.' and 'No audit has run yet.' as plain lines, every logged group at 0 found, the two others still 'not logged'",
              r.status_code == 200 and "No findings in the last 24 hours." in w and "No audit has run yet." in w
              and re.findall(r'<span class="anum(?: hit)?">((?:\d+ found)|not logged|log off)</span>', h) == ["0 found"] * 6 + ["not logged"] * 2, w[:600])
        check("without findings: no error text, no finding rows, no table", not re.search(r"Traceback|[Ee]rror|[Ee]xception|undefined|\bNone\b|\bNaN\b", w) and 'class="af"' not in h and "<table>" not in h, w)
        check("without findings: the card shows zeros for the logged groups and dashes for the others", re.findall(r'<span class="val a-n">([^<]+)</span><span class="val a-n">([^<]+)</span>', h)[:1] == [("12", "0")]
              and h.count('<span class="val a-n a-none" title="A dash means the group keeps no findings log.">–</span>') == 2)
        LOG.unlink()
        r = c.get("/audits")
        check("no findings log file at all: the same page, still no error", r.status_code == 200 and "No findings in the last 24 hours." in r.text and "Traceback" not in r.text)

        # ---- 5b. a damaged log: the good lines still count, nothing fails
        good = [row(600, "silence", f"board#{21}", "stale"), row(700, "filing", f"board#{22}", "stuck-elsewhere", "kept")]
        LOG.write_bytes(("".join(json.dumps(x) + "\n" for x in good) + "\n" + "this is text, not JSON\n" + "[1, 2, 3]\n").encode("utf-8")
                        + b"\n" + json.dumps(row(800, "dates", f"board#{23}", "stale")).encode("utf-8") + b'\n{"at": 1, "x": "\xe2\x82')
        dmg = {"silence": 1, "filing": 1, "wording": 0, "dates": 1, "proof": 0, "pages": 0, "fleet": None, "text": None}
        check("a damaged log (a blank line, a line that is not JSON, one that is JSON but no finding, a last line torn mid-character): the good lines still count", ov.counts(NOW) == dmg, ov.counts(NOW))
        check("read_findings and audit_run.read_log skip the damaged lines and keep the good ones",
              [x["id"] for x in ov.read_findings(NOW - 86400)] == [f"board#{21}", f"board#{22}", f"board#{23}"] and len(audit_run.read_log(NOW - 86400)) == 3, [x["id"] for x in ov.read_findings(NOW - 86400)])
        r = c.get("/audits"); h = r.text
        check("a damaged log: GET /audits is 200 with the good findings listed, newest first, and no error text",
              r.status_code == 200 and re.findall(r'<div class="af"><a href="/items/\d+">([^<]+)</a>', h) == [f"board#{21}", f"board#{22}", f"board#{23}"] and not re.search(r"Traceback|[Ee]rror|[Ee]xception", text_of(h)), (r.status_code, h[-300:]))
        r = c.get("/audit/status")
        check("a damaged log: GET /audit/status is 200 and the card counts the good lines", r.status_code == 200 and [g["found"] for g in r.json()["card"]["groups"]] == [1, 1, 0, 1, 0, 0, None, None], (r.status_code, r.text[:300]))
        LOG.unlink()

        # ---- 5c. the page only reads: a state folder with no audit folder stays without one
        import shutil
        shutil.rmtree(D)
        r = c.get("/audits")
        check("a fresh state directory: GET /audits renders (no audits yet) and makes no audit folder", r.status_code == 200 and "No findings in the last 24 hours." in r.text and not D.exists(), (r.status_code, D.exists()))
        ov.read_findings(NOW - 86400); ov.counts(NOW); ov.card(NOW); ov.overview(NOW); audit.runs(); audit.running(NOW); audit.status(NOW)
        check("reading the findings log, the run records and the status with no audit folder makes none", not D.exists(), D.exists())
        D.mkdir()

        # ---- 5d. what the page does with odd data: escaping, the row cap, the day's bounds, one read, a time no date holds, a line separator in a finding
        write_log([row(100 + i, "run", f"board#{40 + i}", "ask-missing", f"finding {i}", agent=("<b>bold</b>" if i == 0 else "an-agent")) for i in range(12)]
                  + [row(-3600, "filing", f"board#{60}", "stuck-elsewhere", "from the future")])
        check("until bounds the day: a row after `until` (a clock ahead of this one) is neither counted nor listed", ov.counts(NOW)["filing"] == 0 and ov.counts(NOW)["wording"] == 12
              and all(x["detail"] != "from the future" for x in ov.read_findings(NOW - 86400, NOW)) and any(x["detail"] == "from the future" for x in ov.read_findings(NOW - 86400)),
              (ov.counts(NOW), len(ov.read_findings(NOW - 86400, NOW))))
        reads = []; real_read = ov.read_findings
        ov.read_findings = lambda *a, **k: (reads.append(a), real_read(*a, **k))[1]
        try:
            r = c.get("/audits"); h = r.text; w = text_of(h)
        finally:
            ov.read_findings = real_read
        check("the page lists at most ten findings and says how many there were in all", r.status_code == 200 and h.count('class="af"') == 10 and "12 in the last 24 hours" in w and "from the future" not in h, (h.count('class="af"'), w[:300]))
        check("the findings log is read once for the page, the groups' counts and the side panel's card", len(reads) == 1, len(reads))
        cd = h[h.find('<div id="audit"'):]; cd = cd[:cd.find("</div>") + 6]
        check("the card and the page's groups say the same number from that one read", '<span class="lbl">Wording</span><span class="val a-n">10</span><span class="val a-n hit">12</span>' in cd
              and re.findall(r'<span class="anum(?: hit)?">(\d+ found)</span>', h)[2] == "12 found", cd[:600])
        check("an agent name from the log is escaped on the page, never run as markup", "<b>bold</b>" not in h and "&lt;b&gt;bold&lt;/b&gt;" in h, [x[:100] for x in re.findall(r'<div class="am">.*?</div>', h)][:2])
        check("item_path takes ASCII digits only and a whole id: no other script's digits, no newline after the number, no trailing or doubled dash in a temporary prefix",
              ov.item_path("board#\u0661\u0662") is None and ov.item_path(f"board#{12}\n") is None and ov.item_path(f"board-tmp-x-#{7}") is None and ov.item_path(f"board-tmp-x--y#{7}") is None
              and ov.item_path(f"board-tmp-x-y#{7}") == "board-tmp-x-y-7", (ov.item_path("board#\u0661\u0662"), ov.item_path(f"board-tmp-x-#{7}")))
        check("the Audit now button on the page is really hidden when the script hides it (the .b look sets display, so the hidden attribute needs its own rule)", "#audit-now-page[hidden]{display:none}" in h)
        check("a group's summary has a disclosure marker that turns when it opens", "details.audg .agn b::before{content:'▸'" in h and "details.audg[open] .agn b::before{transform:rotate(90deg)}" in h)
        LOG.write_bytes((json.dumps(row(60, "filing", f"board#{71}", "stuck-elsewhere", "one\u2028two\u0085three\u2029four"), ensure_ascii=False) + "\n"
                         + json.dumps(row(70, "run", f"board#{72}", "ask-missing", "next"), ensure_ascii=False) + "\n").encode("utf-8"))
        check("a line separator inside a finding (U+2028, U+0085, U+2029) does not split its row: the overview, audit_run.read_log and prune_log read it whole",
              ov.counts(NOW)["filing"] == 1 and ov.counts(NOW)["wording"] == 1 and len(audit_run.read_log(NOW - 86400)) == 2, (ov.counts(NOW), len(audit_run.read_log(NOW - 86400))))
        audit_run.prune_log(NOW)
        check("pruning the log keeps both rows and the text of the one with the separators", [x["detail"] for x in audit_run.read_log(NOW - 86400)] == ["one\u2028two\u0085three\u2029four", "next"] and len(ov.read_findings(NOW - 86400)) == 2,
              [x["detail"] for x in audit_run.read_log(NOW - 86400)])
        LOG.unlink()
        # the paces' last-run words: the clock for today, the date and clock for another day; a time no date can hold is a dash and the page still renders
        real_runner = runner_svc.status
        # a last run 5 seconds ago reads as a clock only while the page renders on the same local day as that second: a local midnight inside those few seconds
        # would print a date (the zone of this test is Asia/Dubai, UTC+4), so within 30 seconds of one the check waits it out (a minute at most)
        _into_day = (time.time() + 4 * 3600) % 86400
        if _into_day < 30 or _into_day > 86400 - 30: time.sleep(30 - _into_day if _into_day < 30 else 86400 - _into_day + 30)
        try:
            runner_svc.status = lambda: {"ticks": [{"name": "filing_tick", "last_run": time.time() - 5}]}
            today = text_of(c.get("/audits").text)
            runner_svc.status = lambda: {"ticks": [{"name": "filing_tick", "last_run": time.time() - 3 * 86400}]}
            old = text_of(c.get("/audits").text)
            runner_svc.status = lambda: {"ticks": [{"name": "filing_tick", "last_run": 1e300}]}
            (D / "run-2026-02-25.json").write_text('{"started": 1e300, "finished": 1e300, "items_read": 3, "findings": []}')
            far = c.get("/audits")
        finally:
            runner_svc.status = real_runner
        said = r"Checks filing, dates and audit lines\. "      # what the pace looks at, in its popup; the last run follows it on the card
        check("the ten-minute pace says its last run as the clock today", re.search(said + r"last \d\d:\d\d ", today) is not None, re.findall(r"Every 10 minutes.{0,90}", today))
        check("... and with its date for a run of another day", re.search(said + r"last [A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2}(?:st|nd|rd|th)(?: \d{4})? \d\d:\d\d ", old) is not None, re.findall(r"Every 10 minutes.{0,90}", old))
        check("a time no date can hold (1e300 in the runner's record and in a run record): the page answers 200 and draws a dash", far.status_code == 200 and re.search(said + "last – ", text_of(far.text)) is not None, (far.status_code, far.text[:200]))
        (D / "run-2026-02-25.json").unlink()

        # ---- 6. the pattern review off: the log is written all the same, so the page counts and says nothing of an off log
        config.CFG["audit"]["pattern_review"] = "off"
        write_log([row(3600, "silence", f"board#{1}", "stale"), row(3600, "filing", f"board#{2}", "ask-missing")])
        r = c.get("/audits"); h = r.text; w = text_of(h)
        nums6 = re.findall(r'<span class="anum(?: hit)?">((?:\d+ found)|not logged|log off)</span>', h)
        check("the review off: the log is read all the same, so the groups show their counts and none says 'log off'", r.status_code == 200 and ov.log_kept() and nums6 == ["1 found", "0 found", "1 found", "0 found", "0 found", "0 found", "not logged", "not logged"], nums6)      # silence, then the group of ask-missing, then four with none
        check("the review off: the page has no note about an off log, in the groups' help, the feed or the card", "The findings log is off" not in w and '<p class="anote">' not in h and '<span class="a-cn">' not in h and "log off" not in w, [x for x in ("The findings log is off", '<p class="anote">', '<span class="a-cn">', "log off") if x in h or x in w])
        config.CFG["audit"]["pattern_review"] = "shadow"; LOG.unlink()
        # the display for a board whose log truly cannot be written stays, behind log_kept()
        _kept = ov.log_kept; ov.log_kept = lambda: False
        try:
            r = c.get("/audits"); h = r.text; w = text_of(h)
            check("a log that cannot be written (log_kept False): every group says so, the feed says findings are not listed, no count anywhere",
                  r.status_code == 200 and re.findall(r'<span class="anum">((?:\d+ found)|not logged|log off)</span>', h) == ["log off"] * 6 + ["not logged"] * 2
                  and "The findings log is off." in w and "found</span>" not in h.replace("found, 24 h", ""), w[:600])
        finally:
            ov.log_kept = _kept

        # ---- 7. the audit off
        config.CFG["audit"]["enabled"] = False
        r = c.get("/audits"); h = r.text; w = text_of(h)
        check("the audit off: the page says so, has no Audit now button, and the card is hidden",
              r.status_code == 200 and "The audit is off" in w and 'id="audit-now-page"' not in h and '<div id="audit" class="pc audit"' in h and re.search(r'<div id="audit"[^>]*\bhidden>', h) is not None, w[:300])
        config.CFG["audit"]["enabled"] = True

        # ---- 8. signed out
        real_mode = _signin._auth_mode; _signin._auth_mode = (lambda: "google"); config.CFG["auth"]["ui_open"] = False
        try:
            r = c.get("/audits", follow_redirects=False)
            check("signed out: GET /audits asks for the board's sign-in first, as every page does, and shows no audit", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Faudits" and "Audits" not in r.text, (r.status_code, r.headers.get("location")))
            r = c.post("/audits", follow_redirects=False)
            check("the page takes GET only", r.status_code == 405, r.status_code)
        finally:
            _signin._auth_mode = real_mode; config.CFG["auth"]["ui_open"] = True

    _scratch.cleanup()
    if fails: print(f"FAILED: audits page scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)
    print(f"ok: audits page scenario, {len(ran)} checks")


_parts.main(__file__, "audit_stages", [("audit_his_move", part_audit_his_move, []), ("audits_page", part_audits_page, [])])
