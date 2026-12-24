"""Scenario tests for the daily audit's reports (stackshot/tools/next_report.py, board_report.py, page_agent_report.py and registry_report.py, each run through stackshot/audit/audit.py as well), in four parts that each run in a process of their own (formerly the suites next_report, board_report, page_agent_report and registry_report). Fixture data in a temporary store and config, no live store, no network, no server process. The parts change the environment and the module state of the code under test, so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails. The set-up lines the parts share (the config, the check recorder, the store digest, the CLI runner) are written once below.

Part `next_report` - Scenario test for the daily audit's check of the Next rules (tools/next_report.py, audit.py next-check) — fixture data, no live store, no network, no server socket.

One open item per rule N1 to N7 that breaks it, one that breaks none, and a closed item that would break one: the check names each rule on the item that breaks it and no other, leaves the
closed item and the clean one out, reads a label such as `Status:` as no actor, accepts a role in parentheses, reads a parked item with no step as N6 with the parked-item words, and exempts his own
steps from N7. The tool changes no file (a digest of the store before and after), `--line` and `--json` agree with the listing, and `audit.py next-check` runs the same report.

Part `board_report` - Scenario test for the audit's board checks (tools/board_report.py, audit.py board-check) — fixture data, no live store, no network, no server socket.

The two kinds, each on the item that has it and on none other (an item on an agent that has gone quiet is no board check any more: it is the hourly audit line's, tests/audit_hourly_scenario.py): arbitrary-hold (a hold with no after, check, party, anchor or words of Oliver's and with words that name no
event; not one an open after item, needs external, Oliver's recorded words or an event in the wait basis holds) and mislabeled-state (stored state against the derived one, a your-call with no ask, an outside item with
no external in needs, a hold whose words wait on Oliver's decision or on an outside party; not a clean parked item). The tool changes no file (a digest of the store before and after), `--line`, `--json` and the listing agree, and
`audit.py board-check` runs the same report.

Part `page_agent_report` - Scenario test for the daily audit's page agent lines check (tools/page_agent_report.py, audit.py page-agents) — made-up pages and sessions, a fake `sala`, no live store, no network, no server.

A leftover is a name of a page's `agents:` map (user-facing or background), of a sub-page's `agent:` line or of its `display-name:` line that sala does not know. An `agents:` name is known when it is a live
session or an alias of one (an old name folding into a live one); a `display-name:` is known when a live session is named so, or its alias is, or a live session's own name starts with `<name>-` — an alias
that starts so does not excuse it (the page was not renamed when its sessions were). Retired, done and moved pages are skipped, so is a line that holds a session id. Each leftover names whom it goes to: the page's
own -main agent, else the top-level page's, else the scope's general one, the first that is live. Nothing is flagged when sala's session list cannot be read (no sala, a failing call, no fleet store) or lists no
session, and the report says so. `anchors.sala_live` is what it was (live names and aliases as one set), `sala_sessions` gives the two apart. The CLI is read only: `--line`, `--json`, the listing and `--sessions`
agree, and `audit.py page-agents` runs the same report.

Part `registry_report` - Scenario test for the daily audit's project registry check (tools/registry_report.py, `audit.py registry`, the registry stage of audit_run.py) — made-up pages, record, sessions and items; no live store, no network,
no server process (the page store is the plain markdown folder of a temporary config).

Covers: an empty project record is not checked at all and is silent (an instance that has not made its record would read every page as "no project"); a fixture store whose record was made by `adopt` and `create` then
broken one way at a time: a `type: project` page that no entry points at is flagged with the `adopt` command (and `--name`) as its fix, and a completed page, a note, a sub-page and a former page of a project are not;
a project whose page is gone from the store is flagged (not an archived one, not one whose read failed through the store's own getter, not one the registry still has, nothing when the published registry is empty); the
page stores' `get_strict` (a file or a gbrain call that fails raises, only a clean "not found" is no page); a page whose mirrored lines were edited (display-name, status, an agent the record lacks) is flagged with `mirror` as
its fix, and says which lines; a project with no page of this store whose agents sala does not know, and a pending agent sala does not know, are flagged with `agent-retire`, while an agent of a project with a page is
page_agent_report's line and not repeated, and a cut-short session list checks none; open items on a project id that is in neither the entries nor the id table (an id the id table knows, and a completed item, are not), and
open items on a key no project owns (a key a project owns as a sub-page or a former key is not, a no-project page's items are one line, not two); two live entries on one page (not when one is archived). No `parent:` check
(nothing in the registry reads the line). Each finding goes to its project's -main agent when sala knows it, else the page's fallbacks, and to nobody (the result is `unrouted`) when sala's list cannot be read. A source that
cannot be read (sala, the page store, the items) skips only its checks and says so. The CLI in a subprocess, `--line`, `--json` and the listing agree. The audit's run has its section in tests/audit_run_scenario.py.

    tests/run-suite audit_reports        -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share
def _boot(prefix, tweak=None):
    """A temporary config: the base config pointed into a scratch folder (`tweak(toml, tmp)` may change it before it is written), STACKSHOT_CONFIG and auth off, the checkout's stackshot and tools folders on sys.path.
    Returns (tmp, T)."""
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    if tweak: toml = tweak(toml, tmp)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
    return tmp, T


def _person(toml, tmp):
    import _instance
    return _instance.set_person(toml)


def _checker(limit):
    """The check recorder of a part: (ran, fails, check), a failure printed with up to `limit` characters of what was got."""
    ran = []; fails = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:limit]}" if got is not None else ""))
    return ran, fails, check


def _digest(T): return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((T / "store").glob("*/*.json"))}


def _run(*a):
    r = subprocess.run([sys.executable, *a], capture_output=True, text=True, env=dict(os.environ)); return r.returncode, r.stdout, r.stderr


# ================================================================ part next_report
def part_next_report():
    import hashlib, json, os, pathlib, re, subprocess, sys, time

    tmp, T = _boot("nrtest-", _person)
    (T / "store/a").mkdir(parents=True)

    from stackshot.tools import next_report as NR
    now = time.time(); OWNER = "00000000-0000-4000-8000-000000000001"
    def item(i, status="open", needs=None, **meta):
        base = {"owner": OWNER, "project": "projects/alpha"}
        if needs is not None: base["needs"] = needs
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status,
                                                         "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {**base, **meta}}))
    item(1, needs=["home-agent"], next="home-agent: build it")                                                                       # clean
    item(2, needs=["home-agent"], next="Status: waiting for CI\nhome-agent (builder): build it")                                     # N1: a label is no actor (the role in parentheses is fine)
    item(3, needs=["decision"], next="home-agent: look at the result", mover="Oliver")                                             # N2: waits on him, no step of his
    item(4, needs=["home-agent"], next="home-agent: wait for CI (builder at work since 23:28)",
         steps=[{"text": "home-agent: wait for CI", "status": "open"}])                                                           # N3 (and N7: a stamp): the old step left next unmarked
    item(5, needs=["home-agent"], next="home-agent: build it",
         steps=[{"text": "Oliver: pick A or B", "status": "done", "by": "home-agent", "at": NR.PART1_LIVE + 1000}, {"text": "home-agent: build it", "status": "open"}])        # N4
    item(6, needs=["home-agent"], next="Oliver: look at the page\nhome-agent: build it")                                              # N5: his open step, the item is not his
    item(7, needs=["home-agent"], next="")                                                                                         # N6: open, no step
    item(8, needs=["home-agent"], next="", hold=True, wake=now + 86400)                                                            # N6 held: the parked-item words
    item(9, needs=["home-agent"], next="home-agent: merged abc1234def and 12 tests passed")                                          # N7
    item(10, needs=["decision"], next="Oliver: decide whether to ship it", mover="Oliver")                                       # clean: his step is exempt, he is the mover
    item(12, needs=["home-agent"], next="home-agent: wait for CI and the deploy",
         steps=[{"text": "home-agent: wait for CI", "status": "dropped", "by": "home-agent", "at": now - 100}, {"text": "home-agent: wait for CI and the deploy", "status": "open"}])    # clean: a marked drop replaced by a longer step (note d)
    item(13, needs=["home-agent"], next="home-agent: build it",
         steps=[{"text": "Oliver: pick A or B", "status": "done", "by": "home-agent", "at": NR.PART1_LIVE - 1000}, {"text": "home-agent: build it", "status": "open"}])        # clean: ticked by a session before part 1 went live (history)
    item(14, needs=["decision"], after=["a11"], next="home-agent: look at the result", mover="Oliver")                            # N2: the item it waits after is closed, so it stands on him (the real after_open says so)
    item(15, needs=["decision"], next="", mover="Oliver")                                                                       # N2 only: waits on him with no step at all; N6 is not counted twice
    DONE_AT = NR.PART1_LIVE + 1000
    def his_step(**meta): return dict(needs=["home-agent"], next="home-agent: build it", steps=[{"text": "Oliver: pick A or B", "status": "done", "by": "home-agent", "at": DONE_AT}, {"text": "home-agent: build it", "status": "open"}], **meta)
    def said(tag, ts, checked=True): return [{"tag": tag, "quote": "go with A", "session": "s", "msg": "00000000-0000-4000-8000-0000000000aa", "ts": ts, "checked": checked}]
    item(16, **his_step(said=said("Acked-by", DONE_AT - 60)))                                                                     # clean: his checked Acked-by words before the mark
    item(17, **his_step(answers=[{"ts": DONE_AT - 60, "kind": "decision", "choice": "A", "via": "board"}]))                      # clean: his board answer before the mark
    item(18, **his_step(said=said("Acked-by", DONE_AT + 60), answers=[{"ts": DONE_AT + 60, "kind": "decision", "choice": "A", "via": "board"}]))     # clean: both records come after the mark; his later answer backs the step
    item(19, **his_step(said=said("Acked-by", DONE_AT - 60, checked=False) + said("Reported-by", DONE_AT - 60)))                  # N4: an unchecked Acked-by and a Reported-by are no answer
    item(20, **his_step(said=said("Suggested-by", DONE_AT - 60)))                                                                 # clean: his checked Suggested-by words before the mark
    item(11, status="completed", needs=[], next="", steps=[{"text": "Oliver: pick A", "status": "done", "by": "home-agent", "at": now - 100}], outcome="done")   # closed: left alone

    ran, fails, check = _checker(900)
    digest = lambda: _digest(T)
    d0 = digest()

    rep = NR.scan(NR.load_all(T / "store"))
    by = {}
    for f in rep["findings"]: by.setdefault(f["id"], []).append(f["rule"])
    rule = lambda i: sorted(set(by.get(f"board#{i}", [])))
    check("a clean item and the one with his own open step name no finding", rule(1) == [] and rule(10) == [], by)
    check("N1: `Status:` is no actor, a role in parentheses is fine", rule(2) == ["N1"], by)
    check("N2: the item waits on Oliver and no open step of his says what he is to do", rule(3) == ["N2"], by)
    check("N3: an open step that is an unmarked left-out step with words added; a marked drop replaced by a longer step stays quiet", "N3" in rule(4) and rule(12) == [], by)
    check("N4: his step marked done by a session since part 1 went live; one ticked before it is history", rule(5) == ["N4"] and rule(13) == [], by)
    check("N4 is quiet when the item carries his checked Acked-by words, or a board answer of his, before the mark (also a Suggested-by)", rule(16) == [] and rule(17) == [] and rule(20) == [], by)
    check("N4 still fires when no record exists (item 5), or when the record is an unchecked Acked-by or a Reported-by", rule(5) == ["N4"] and rule(19) == ["N4"], by)
    check("N4 counts his later answer: records that come after the mark (item 18) back the step", rule(18) == [], by)
    DAY = 86400.0
    n4 = lambda it: [r for r, _ in NR.check_item(it) if r == "N4"]
    marked = lambda **m: {"id": "30", "status": "open", "subject": "[home] pick", "metadata": {"owner": OWNER, **his_step(**m)}}
    late_answer = [{"ts": DONE_AT + 9 * DAY, "kind": "decision", "choice": "A", "via": "board"}]
    check("N4 (a): marked with his answer 9 days later, it flags before the answer and not after it",
          n4(marked()) == ["N4"] and n4(marked(answers=late_answer)) == [] and n4(marked(said=said("Acked-by", DONE_AT + 9 * DAY))) == [])
    check("N4 (b): his words before the mark leave no flag", n4(marked(answers=[{**late_answer[0], "ts": DONE_AT - 60}])) == [])
    check("N4 (c): no words of his before or after the mark still flags", n4(marked(answers=[])) == ["N4"] and n4(marked(said=[])) == ["N4"])
    check("N4 (d): an answer on a different item is not counted (item 5 flags while items 17 and 18 carry answers)", rule(5) == ["N4"] and rule(17) == [] and rule(18) == [], by)
    # a board of two members: an answer counts for the step of the member who gave it, never for the other member's step, before or after the mark
    from stackshot.core import config as _cfg  # noqa: PLC0415
    saved_members = list(_cfg.CFG["members"])
    try:
        _cfg.CFG["members"] = [*saved_members, {"name": "Pat", "emails": ["pat@example.invalid"]}]
        pat_step = {"text": "Pat: pick C", "status": "done", "by": "home-agent", "at": DONE_AT}
        two = lambda steps, **m: {"id": "31", "status": "open", "subject": "[home] pick", "metadata": {"owner": OWNER, "needs": ["home-agent"], "next": "home-agent: build it",
                                                                                                    "steps": [*steps, {"text": "home-agent: build it", "status": "open"}], **m}}
        oliver_step = his_step()["steps"][0]
        pats_answer = [{"ts": DONE_AT + 60, "kind": "decision", "choice": "A", "via": "board", "by": "Pat"}]
        olivers_answer = [{"ts": DONE_AT + 60, "kind": "decision", "choice": "A", "via": "board", "by": "Oliver"}]
        flagged = lambda it: sorted(d.removeprefix("his step was marked done by home-agent: ") for r, d in NR.check_item(it) if r == "N4")
        check("N4 (e): a later answer from another member does not count for his step; his own later answer does",
              n4(two([oliver_step], answers=pats_answer)) == ["N4"] and n4(two([oliver_step], answers=olivers_answer)) == [])
        check("N4 (f): a later answer on another step of the item (the other member's) does not count for this step",
              flagged(two([oliver_step, pat_step], answers=olivers_answer)) == ["Pat: pick C"] and flagged(two([oliver_step, pat_step], answers=pats_answer)) == ["Oliver: pick A or B"]
              and flagged(two([oliver_step, pat_step], answers=olivers_answer + pats_answer)) == [])
    finally:
        _cfg.CFG["members"] = saved_members

    check("N2 reads the real after links: an item whose `after` item is closed stands on him", rule(14) == ["N2"], by)
    check("N5: an open step of his on an item that does not wait on him", rule(6) == ["N5"], by)
    # a note he sent on his step (kind step-reply) waits for the session that takes the item to judge it: his lines it leaves open are no step the item waits on him for, until a day passes or the item is written since
    def noted(ts, updated, kind="step-reply"):
        return {"id": "90", "subject": "[home] noted", "description": "- A thing, finished when it works", "status": "open", "updated": updated, "state_updated": ts, "confirmed": ts,
                "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "mover": "home-agent", "next": "Oliver: also look at the page\nhome-agent: build it",
                             "answers": [{"ts": ts, "kind": kind, "text": "not yet, which page?", "via": "board", "step": "Oliver: look at the page"}]}}
    n5 = lambda it: [r for r, _w in NR.check_item(it) if r == "N5"]
    check("N5 is quiet for a note he just sent on his step: the item waits for the receiver's judgment, his open line is not a step it waits on him for", n5(noted(now - 60, now - 60)) == [], NR.check_item(noted(now - 60, now - 60)))
    check("…but speaks once the item was written after his note (the receiver acted and left his line open), when the note is more than a day old, and for a comment or a Done in its place",
          n5(noted(now - 60, now - 5)) == ["N5"] and n5(noted(now - 2 * 86400, now - 2 * 86400)) == ["N5"] and n5(noted(now - 60, now - 60, "comment")) == ["N5"], (n5(noted(now - 60, now - 5)), n5(noted(now - 2 * 86400, now - 2 * 86400)), n5(noted(now - 60, now - 60, "comment"))))
    # a board of two members: only the owner's own step-reply quiets N5; another member's does not, and a note dated in the future is no quiet
    saved_members = list(_cfg.CFG["members"])
    try:
        _cfg.CFG["members"] = [*saved_members, {"name": "Pat", "emails": ["pat@example.invalid"]}]
        def noted_by(who, ts=now - 60):
            it = noted(ts, ts)
            it["metadata"]["answers"][0]["by"] = who
            return it
        check("N5 (two members): another member's step-reply does not quiet the owner's flag; the owner's own does; a note dated in the future does not",
              n5(noted_by("Pat")) == ["N5"] and n5(noted_by("Oliver")) == [] and n5(noted_by("Oliver", now + 3600)) == ["N5"],
              (n5(noted_by("Pat")), n5(noted_by("Oliver")), n5(noted_by("Oliver", now + 3600))))
    finally:
        _cfg.CFG["members"] = saved_members
    check("N6: an open item with no open step, and a held one with the parked-item words",
          rule(7) == ["N6"] and rule(8) == ["N6"] and rule(15) == ["N2"] and any(f["id"] == "board#8" and "wake" in f["detail"] for f in rep["findings"]) and any(f["id"] == "board#7" and "no open step" in f["detail"] for f in rep["findings"]), rep["findings"])
    check("N7: a step that reads as a report", "N7" in rule(9) and "N7" in rule(4), by)
    check("a closed item is left as it is", "board#11" not in by, by)
    check("the counts: 19 open, 1 closed, 11 items break a rule", rep["open"] == 19 and rep["closed"] == 1 and rep["items"] == 11, (rep["open"], rep["closed"], rep["items"]))
    check("a finding carries id, project, mover, category and rule", all(set(f) >= {"id", "project", "mover", "category", "rule", "detail"} and f["category"] == "next rules" and f["project"] == "projects/alpha" for f in rep["findings"]), rep["findings"][:2])
    check("the check changes no file", digest() == d0, None)

    run = _run
    rc, out, err = run(os.path.join(STACK, "stackshot", "tools", "next_report.py"), "--store", str(T / "store"))
    check("the listing: one line per finding, then the counts line; exit 0", rc == 0 and out.count(" | N") == len(rep["findings"]) and "Next rules: 11 item(s) break a rule" in out, (rc, out[-400:], err[-300:]))
    rc, out, _ = run(os.path.join(STACK, "stackshot", "tools", "next_report.py"), "--store", str(T / "store"), "--line")
    check("--line gives the one line with the counts per rule", rc == 0 and out.strip().startswith("Next rules: 11 item(s) break a rule · N1 1 · N2 3 · N3 1 · N4 2 · N5 1 · N6 2 · N7 2"), out)
    rc, out, _ = run(os.path.join(STACK, "stackshot/audit/audit.py"), "next-check", "--json", "--store", str(T / "store"))
    js = json.loads(out) if rc == 0 else {}
    check("audit.py next-check --json runs the same report", js.get("findings") == rep["findings"] and js.get("rules") == rep["rules"], (rc, out[:300]))
    rc, _, err = run(os.path.join(STACK, "stackshot", "tools", "next_report.py"), "--store", str(T / "no-such"))
    check("a --store that is no folder: exit 2", rc == 2, (rc, err))
    check("…and nothing was written by any of it", digest() == d0, None)
    return ran, fails



# ================================================================ part board_report
def part_board_report():
    import hashlib, json, os, pathlib, re, subprocess, sys, time

    tmp, T = _boot("brtest-", _person)
    (T / "store/a").mkdir(parents=True); (T / "store2/a").mkdir(parents=True)

    from stackshot.tools import board_report as BR
    now = time.time(); OWNER = "00000000-0000-4000-8000-000000000001"; H = 3600
    iso = lambda ts: time.strftime("%Y-%m-%dT%H:%M", time.gmtime(ts))
    at = lambda ts: time.strftime("%Y-%m-%d %H:%M", time.gmtime(ts))
    WAKE = iso(now + 3 * 86400)
    def item(i, status="open", updated=None, wrote=None, by="home-agent", store="store", **meta):
        base = {"owner": OWNER, "project": "projects/alpha"}
        d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status, "updated": now - H if updated is None else updated,
             "state_updated": now - H, "confirmed": now - H, "metadata": {**base, **meta}}
        if wrote is not None: d["written_at"] = wrote; d["written_by"] = by
        (T / f"{store}/a/{i}.json").write_text(json.dumps(d))
    def doing(i, ago, **kw):                 # a doing item on a session, its expected_by a day out
        item(i, state="doing", needs=["home-agent"], next="home-agent: build it", expected_by=at(now + 30 * H), expected_reason="the build runs overnight", wrote=now - ago * H, updated=now - ago * H, **kw)

    doing(1, 8)                                                                                                                       # quiet 8 hours (no board finding; the hourly audit line's), a far expected_by does not excuse it
    doing(2, 1)                                                                                                                       # clean: written an hour ago
    item(3, state="doing", needs=["home-agent"], next="home-agent: build it", expected_by=at(now + 30 * H), expected_reason="the build runs overnight", wrote=now - H, by="migration", updated=now - 9 * H)         # quiet: the migration's stamp is no session write
    item(4, state="doing", needs=["home-agent"], next="home-agent: build it", expected_by=at(now + 30 * H), expected_reason="the build runs overnight", wrote=now - 9 * H, by="home-agent", updated=now - H)         # quiet: a server save moved `updated`, but the session stamp says 9 hours and that is what counts
    item(5, state="verifying", needs=["home-agent"], next="home-agent: check the result", wrote=now - 20 * H, updated=now - 20 * H)           # clean: verifying is a wait, not work
    item(6, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: check the phase", wrote=now - 20 * H, updated=now - 20 * H,
         wait_basis={"text": "the second phase ends after 2099-11-17", "wake": WAKE, "by": "home-agent", "at": now - 20 * H})              # clean: held, an event in its basis
    item(7, state="your-call", needs=["decision"], ask="Pick A or B?", mover="Oliver", next="Oliver: pick A or B", wrote=now - 20 * H, updated=now - 20 * H)       # clean: Oliver's, not an agent's
    item(8, state="doing", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: check the phase", wrote=now - H, updated=now - H,
         wait_basis={"text": "the second phase ends after 2099-11-17", "wake": WAKE, "by": "home-agent", "at": now - H})                    # mislabeled: doing while held
    item(9, state="your-call", needs=["decision"], mover="Oliver", next="Oliver: pick A or B", wrote=now - H, updated=now - H)             # mislabeled: your-call with no ask
    item(10, state="outside", needs=["home-agent"], next="home-agent: build it", wrote=now - H, updated=now - H)                              # mislabeled: outside with no external in needs
    item(9012, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: put it to him", wrote=now - H, updated=now - H,
         wait_basis={"text": "Oliver's decision on the vendor comes after 2026-11-20", "wake": WAKE, "by": "home-agent", "at": now - H})          # mislabeled: a hold whose words wait on Oliver's decision
    item(9020, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look at the answer", wrote=now - H, updated=now - H,
         wait_basis={"text": "waiting for a reply from the vendor, expected after 2026-11-20", "wake": WAKE, "by": "home-agent", "at": now - H})  # mislabeled: a hold whose words wait on an outside party
    item(13, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look at it later", wrote=now - H, updated=now - H)     # arbitrary: no event, no reason
    item(14, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: on Mon Nov 2nd check back", wrote=now - H, updated=now - H)     # arbitrary: only a date
    item(15, state="blocked", hold=True, needs=["home-agent"], after=["a9019"], next="home-agent: carry on", wrote=now - H, updated=now - H)     # clean: an open after item holds it
    item(16, state="outside", hold=True, needs=["external"], party="Acme", chase=at(now + 2 * 86400)[:10], wake=WAKE, next="home-agent: look at the answer", wrote=now - H, updated=now - H)     # clean: needs external, a party named
    item(17, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look again", wrote=now - H, updated=now - H,
         cap_ok={"wake": WAKE, "by": "Oliver", "quote": "park it until Monday"})                                                           # clean: his recorded words
    item(18, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: wait for board#9019 to land", wrote=now - H, updated=now - H)         # clean: the words name an item
    item(9019, state="doing", needs=["home-agent"], next="home-agent: build it", expected_by=at(now + 3 * H), expected_reason="the build runs", wrote=now - H, updated=now - H)         # the open item item 15 waits after (clean)
    item(21, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look again", wrote=now - H, updated=now - H)               # clean: only the anchor scoped to it holds it (anchors.json below)
    item(22, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look again", wait_kind="relay", wrote=now - H, updated=now - H)   # clean: a stored wait kind holds it
    item(23, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look again", check="read the log", wrote=now - H, updated=now - H)  # clean: a check holds it
    item(24, state="outside", hold=True, needs=["external"], party="Acme", chase=at(now + 2 * 86400)[:10], wake=WAKE, next="home-agent: waiting for the vendor reply", wrote=now - H, updated=now - H)   # clean: labeled outside, the vendor words are not second-guessed
    item(25, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: waiting for the vendor reply", wrote=now - H, updated=now - H,
         cap_ok={"wake": WAKE, "by": "Oliver", "quote": "park it until Monday"})                                                           # clean: on his recorded words, the vendor words are not second-guessed
    item(26, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: look again after the weekend", wrote=now - H, updated=now - H)     # arbitrary: "the weekend" is no event
    item(27, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: continue when ready", wrote=now - H, updated=now - H)             # arbitrary: "ready" is no event
    item(28, state="doing", needs=["home-agent"], after=["a9019"], next="home-agent: build it", expected_by=at(now + 30 * H), expected_reason="the build runs overnight", wrote=now - 10 * H, updated=now - 10 * H)   # mislabeled only: it reads as blocked, so it is not also idle
    item(29, state="doing", next="home-agent: build it", expected_by=at(now + 30 * H), expected_reason="the build runs overnight", wrote=now - 10 * H, updated=now - 10 * H, store="store2")   # store2: no session in needs, the project's fallback mover moves it
    item(30, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: read the counts", wrote=now - H, updated=now - H,
         wait_basis={"text": f"log collection ends {WAKE[:10]}", "wake": WAKE, "by": "home-agent", "at": now - H})                           # clean: a window park in the documented form
    item(31, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: read the counts", wrote=now - H, updated=now - H,
         wait_basis={"text": f"trial week {WAKE[:10]}", "wake": WAKE, "by": "home-agent", "at": now - H})                                    # clean: a basis with only a real date and no event word: the date is its reason
    item(32, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: read the counts", wrote=now - H, updated=now - H,
         wait_basis={"text": f"trial week 2026-02-30", "wake": WAKE, "by": "home-agent", "at": now - H})                                     # arbitrary: 2026-02-30 is no calendar date
    item(33, state="parked", hold=True, needs=["home-agent"], wake=WAKE, next="home-agent: read the counts", wrote=now - H, updated=now - H,
         wait_basis={"text": f"log collection ends {WAKE[:10]}", "wake": iso(now + 9 * 86400), "by": "home-agent", "at": now - H})        # arbitrary: the basis was written for another wake and is read without it
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/x/y/pull/1", "items": ["a21"], "added": now - H}]}))
    item(9011, status="completed", state="doing", needs=["home-agent"], next="", wrote=now - 40 * H, updated=now - 40 * H, outcome="done")   # closed: left alone

    ran, fails, check = _checker(900)
    digest = lambda: _digest(T)
    d0 = digest()

    from stackshot.tools import next_report as NR
    rep = BR.scan(NR.load_all(T / "store"), BR.load_anchors(T / "store"), now)
    by = {}
    for f in rep["findings"]: by.setdefault(f["id"], []).append(f["kind"])
    kind = lambda i: sorted(set(by.get(f"board#{i}", [])))
    check("no idle-on-agent kind: items 8, 8 and 9 hours old on a session are no board finding", kind(1) == [] and kind(3) == [] and kind(4) == [] and "idle-on-agent" not in BR.KINDS and not hasattr(BR, "IDLE_HOURS"), by)
    check("clean: written an hour ago, verifying, held, on Oliver", kind(2) == [] and kind(5) == [] and kind(6) == [] and kind(7) == [], by)
    check("mislabeled-state: doing while held, your-call with no ask, outside with no external in needs", kind(8) == ["mislabeled-state"] and kind(9) == ["mislabeled-state"] and kind(10) == ["mislabeled-state"], by)
    check("the doing-while-held finding says it is parked", any(f["id"] == "board#8" and "(it is parked)" in f["detail"] for f in rep["findings"]), rep["findings"])
    check("mislabeled-state: a hold whose words wait on Oliver's decision, and on an outside party", kind(9012) == ["mislabeled-state"] and kind(9020) == ["mislabeled-state"]
          and any(f["id"] == "board#9012" and "your-call" in f["detail"] for f in rep["findings"]) and any(f["id"] == "board#9020" and "outside" in f["detail"] for f in rep["findings"]), rep["findings"])
    dt = lambda i: [f["detail"] for f in rep["findings"] if f["id"] == f"board#{i}"]
    check("the findings say parked, never on hold: the decision words, the outside-party words and the arbitrary park each in the park's own words",
          any(d.startswith("parked while its words wait on Oliver's decision: that is your-call, not a park") for d in dt(9012))
          and any(d.startswith("parked while its words wait on an outside party: that is outside (needs external, party, chase), not a park") for d in dt(9020))
          and any(d.startswith("parked with ") and "; nothing holds it (no open after" in d for d in dt(13)) and not any("on hold" in f["detail"] or "hold:" in f["detail"] for f in rep["findings"]), rep["findings"])
    check("the clean line says no open item is parked for no reason, and the tool's own help says the same",
          BR.line({"items": 0, "kinds": {}}) == "Board checks: no open item is parked for no reason or in the wrong state" and "parked for no concrete reason" in subprocess.run([sys.executable, os.path.join(STACK, "stackshot", "tools", "board_report.py"), "--help"], capture_output=True, text=True).stdout.replace("\n", " "), None)
    check("arbitrary-hold: a hold whose words name no event, and one that names only a date", kind(13) == ["arbitrary-hold"] and kind(14) == ["arbitrary-hold"], by)
    check("a hold that something holds is no finding: an open after item, needs external with a party, Oliver's recorded words, an item in the words",
          kind(15) == [] and kind(16) == [] and kind(17) == [] and kind(18) == [], by)
    check("names_event: an item, a PR and a thing that ends are events; a date and vague words are not",
          BR.names_event("wait for board#9019") and BR.names_event("after PR 19 is live") and BR.names_event("the second phase ends 2099-11-17")
          and not BR.names_event("check back on Mon Nov 2nd") and not BR.names_event("look at it later") and not BR.names_event("parked, nothing holds it now"), None)
    check("a hold that only an anchor scoped to it, a wait kind or a check holds is no finding", kind(21) == [] and kind(22) == [] and kind(23) == [], by)
    check("an outside hold and one on his recorded words are not second-guessed from a 'waiting for the vendor reply' text", kind(24) == [] and kind(25) == [], by)
    check("arbitrary-hold: 'after the weekend' and 'when ready' name no event", kind(26) == ["arbitrary-hold"] and kind(27) == ["arbitrary-hold"], by)
    check("a window park in the documented form (wait_basis 'log collection ends <the wake day>') is no arbitrary-hold finding, nor is a basis with a real date and no event word ('trial week <the wake day>')", kind(30) == [] and kind(31) == [], by)
    check("…but a basis whose date is not on the calendar, and one written for another wake (read as no basis), are still arbitrary", kind(32) == ["arbitrary-hold"] and kind(33) == ["arbitrary-hold"], by)
    check("names_event: the taught form 'log collection ends <date>' names its event by the word ends", BR.names_event(f"log collection ends {WAKE[:10]}") and BR.names_event("trial week ends 2026-11-02"), None)
    check("dated_basis: a real date in the basis for the current wake counts; a fake date, no date or another wake's basis does not",
          BR.dated_basis({"wake": WAKE, "wait_basis": {"text": "trial week 2026-11-02", "wake": WAKE}}) and not BR.dated_basis({"wake": WAKE, "wait_basis": {"text": "trial week 2026-02-30", "wake": WAKE}})
          and not BR.dated_basis({"wake": WAKE, "wait_basis": {"text": "trial week soon", "wake": WAKE}}) and not BR.dated_basis({"wake": WAKE, "wait_basis": {"text": "trial week 2026-11-02", "wake": "2030-01-01"}}) and not BR.dated_basis({}), None)
    check("names_event: Monitor, Satisfied and Friends are no weekday or month, Friday is", BR.names_event("until Monitor") and BR.names_event("after Satisfied") and BR.names_event("when Friends reply")
          and not BR.names_event("until Friday") and not BR.names_event("after the weekend") and not BR.names_event("when ready"), None)
    check("a stored doing item that reads as blocked is a mislabeled-state finding only, not also idle", kind(28) == ["mislabeled-state"], by)
    BR._wt.FALLBACK_MOVER = lambda project: "home-fallback" if project == "projects/alpha" else ""
    rep2 = BR.scan(NR.load_all(T / "store2"), {}, now)
    check("an item with no mover of its own gets the project's fallback mover, and no board finding (its quiet is the hourly audit line's)", rep2["findings"] == [] and BR.mover_of(NR.load_all(T / "store2")["a29"]) == "home-fallback", rep2["findings"])
    BR._wt.FALLBACK_MOVER = None
    check("fallback_mover reads the registry and never raises: '' where the project names no agent", BR.fallback_mover("projects/alpha") == "", BR.fallback_mover("projects/alpha"))
    check("a closed item is left as it is", "board#9011" not in by, by)
    check("a clean item and the open after item name no finding", kind(2) == [] and kind(9019) == [], by)
    check("the counts: 31 open, 1 closed, 12 items with a finding, per kind 6 arbitrary, 6 mislabeled", rep["open"] == 31 and rep["closed"] == 1 and rep["items"] == 12
          and rep["kinds"] == {"arbitrary-hold": 6, "mislabeled-state": 6}, (rep["open"], rep["closed"], rep["items"], rep["kinds"]))
    check("a finding carries id, project, mover, category and kind, and names a session as mover", all(set(f) >= {"id", "project", "mover", "category", "kind", "detail"} and f["category"] == "board checks"
          and f["project"] == "projects/alpha" for f in rep["findings"]), rep["findings"][:2])
    check("the owner's names match whole and in their own case: a host called ae-box or a role ae-ops is not AE, a Japanese particle after オリバー still counts",
          BR._owner_rx().search("AE decides") and BR._owner_rx().search("オリバーの答えを待つ") and BR._owner_rx().search("Oliver's call")
          and not BR._owner_rx().search("ae-box is down") and not BR._owner_rx().search("ae-ops pick the lane") and not BR._owner_rx().search("shop pick"), None)
    check("the decision words hold for every alias: Oliver, AE and オリバー deciding, and a decision waiting on any of them",
          all(BR._decision_rx().search(t) for t in ("Oliver decided the lane", "AE will approve it", "オリバーが決定 decision", "waiting on AE", "waiting for Oliver", "the answer from オリバー"))
          and not BR._decision_rx().search("ae-ops pick the lane") and not BR._decision_rx().search("ae-box is down"), None)
    check("the decision words are whole words, not open stems: a pickup, a signup, a signal or a signature is no pick or sign-off, while picks, picked, signs, confirmed and answered still are",
          not any(BR._decision_rx().search(t) for t in ("give Oliver the pickup step", "Oliver signup flow", "Oliver signal", "Oliver signature page", "Oliver answerable queue", "Oliver approvable list"))
          and all(BR._decision_rx().search(t) for t in ("Oliver picks", "Oliver picked the lane", "Oliver signs off", "Oliver confirmed", "Oliver answered", "Oliver approves", "Oliver decides")), None)
    check("the check changes no file", digest() == d0, None)

    run = _run
    rc, out, err = run(os.path.join(STACK, "stackshot", "tools", "board_report.py"), "--store", str(T / "store"))
    check("the listing: one line per finding, then the counts line; exit 0", rc == 0 and len(re.findall(r" \| (?:arbitrary-hold|mislabeled-state) \| ", out)) == len(rep["findings"]) and "Board checks: 12 item(s)" in out, (rc, out[-400:], err[-300:]))
    rc, out, _ = run(os.path.join(STACK, "stackshot", "tools", "board_report.py"), "--store", str(T / "store"), "--line")
    check("--line gives the one line with the counts per kind", rc == 0 and out.strip() == "Board checks: 12 item(s) · arbitrary-hold 6 · mislabeled-state 6", out)
    rc, out, _ = run(os.path.join(STACK, "stackshot/audit/audit.py"), "board-check", "--json", "--store", str(T / "store"))
    js = json.loads(out) if rc == 0 else {}
    check("audit.py board-check --json runs the same report", js.get("kinds") == rep["kinds"] and [f["id"] for f in js.get("findings", [])] == [f["id"] for f in rep["findings"]], (rc, out[:300]))
    rc, _, err = run(os.path.join(STACK, "stackshot", "tools", "board_report.py"), "--store", str(T / "no-such"))
    check("a --store that is no folder: exit 2", rc == 2, (rc, err))
    rc, _, err = run(os.path.join(STACK, "stackshot/audit/audit.py"), "bogus")
    check("audit.py's usage names board-check", rc == 2 and "board-check" in err, (rc, err))

    check("nothing was written by any of it", digest() == d0, None)
    return ran, fails



# ================================================================ part page_agent_report
def part_page_agent_report():
    import json, os, pathlib, re, subprocess, sys

    def links(toml, tmp):
        toml, n = re.subn(r'(?m)^session_links = "[^"]*"', f'session_links = "{tmp}/fleet"', toml); assert n == 1
        return toml
    tmp, T = _boot("partest-", links)
    (T / "store").mkdir(); (T / "fleet").mkdir(); (T / "home").mkdir()

    # ---- a fake `sala`: prints the sessions file it is given, or fails, or prints nothing useful
    SESS = T / "sessions.json"
    (T / "fake_sala.sh").write_text(f'#!/bin/sh\nif [ -f {T}/sala-fails ]; then exit 3; fi\ncat {SESS}\n')
    os.chmod(T / "fake_sala.sh", 0o755)
    os.environ.update(STACKSHOT_SALA=str(T / "fake_sala.sh"), HOME=str(T / "home"))

    def row(name, *aliases): return {"name": name, "aliases": list(aliases), "state": "live"}
    LIVE = [row("acme-main", "acme-lead"), row("acme-builder"), row("beta-main", "beta-old-main"), row("gamma"), row("delta-front", "delta-lead"), row("zeta-main"), row("eta-front", "eta-main"),
            row("kappa-main"), row("lambda-main", "lambda-old-main"), row("lambda-builder")]
    def write_sessions(rows): SESS.write_text(json.dumps({"schema": 1, "sessions": rows}))
    write_sessions(LIVE)

    def page(session="", role="name", status="active", agents=None, back=None, **kw):
        if role == "agent": role, kw["page_mark"] = "mark", True          # a sub-page's own keeper mark
        if role == "name": return {"session": "", "name_line": session, "role": "", "status": status, "agents": agents, "back_agents": back, "title": kw.pop("title", ""), **kw}
        return {"session": session, "role": role, "status": status, "agents": agents, "back_agents": back, "title": kw.pop("title", ""), **kw}
    REG = {
        "projects/acme": page("acme", agents={"acme-main": "x", "acme-builder": "y", "acme-gone": "an agent that was renamed", "acme-gone-builder": "a builder that was retired"}, back={"acme-builder": "y", "acme-gone-builder": "z"}),
        "projects/beta": page("beta-old"),                                       # display-name: only an alias starts with it: flagged
        "projects/gamma": page("gamma"),                                         # a one-session project: a live session named so
        "projects/delta": page("delta-lead"),                                    # the display-name is an alias of a live session
        "projects/epsilon": page("epsilon-old", status="done", agents={"epsilon-gone": "x"}),   # retired: skipped
        "projects/zeta": page("zeta", agents={"zeta-main": "x"}),
        "projects/zeta/sub": page("zeta-gone", role="agent"),                    # a sub-page's agent: line naming nobody live
        "projects/eta": page("eta", agents={"eta-main": "an alias of a live session", "eta-extra": "a leftover"}),
        "projects/theta": page("theta", agents={"theta-old": "x"}),              # a leftover and no live -main agent anywhere
        "projects/iota": page("00000000-0000-4000-8000-0000000000b1", agents={"cse_0123abcd": "x"}),   # ids are no names
        "projects/kappa": page("kappa", agents={"kappa-main": "x"}),
        "projects/kappa/inherited": page("kappa", role="inherited"),             # inherited from the parent: not read again
        "projects/lambda": page("lambda-old", agents={"lambda-main": "x", "lambda-builder": "y"}, back={"lambda-builder": "y"}),   # the display-name is stale, only an alias starts with it
        "projects/moved-away": page("moved-old", title="Moved to projects/kappa"),
    }
    (T / "store/projects.json").write_text(json.dumps({"pages": REG}))
    import _stored_roles
    _stored_roles.backfill(T / "store")

    from stackshot.anchors import anchors as A; from stackshot.tools import page_agent_report as PAR
    ran, fails, check = _checker(900)
    def key(res): return sorted((f["page"], f["line"], f["name"]) for f in res["findings"])

    # ---- 1. sala_sessions and sala_live
    names, aliases = A.sala_sessions()
    check("sala_sessions gives the live names and the aliases apart", "acme-main" in names and "acme-lead" not in names and "acme-lead" in aliases and len(names) == len(LIVE), (sorted(names), sorted(aliases)))
    check("sala_live is the two as one set, as it was", A.sala_live() == names | aliases, A.sala_live())
    (T / "sala-fails").write_text("")
    check("a failing sala reads as None, for both", A.sala_sessions() is None and A.sala_live() is None, A.sala_sessions())
    (T / "sala-fails").unlink()
    SESS.write_text("not json")
    check("output that is no session list reads as None", A.sala_sessions() is None, A.sala_sessions())
    write_sessions(LIVE)

    # ---- 2. the leftovers
    res = PAR.read()
    want = [("projects/acme", "agents line", "acme-gone"), ("projects/acme", "agents line", "acme-gone-builder"), ("projects/beta", "display-name", "beta-old"),
            ("projects/eta", "agents line", "eta-extra"), ("projects/lambda", "display-name", "lambda-old"), ("projects/theta", "agents line", "theta-old"), ("projects/theta", "display-name", "theta"), ("projects/zeta/sub", "agent line", "zeta-gone")]
    check("the leftovers: gone agents (user-facing and background), a display-name only an alias starts with, a sub-page's agent: line", res["checked"] and key(res) == sorted(want), key(res))
    check("known names are no finding: a live session, an alias of one, a display-name that is a live name or an alias, a display-name with live sessions under it",
          not {"projects/gamma", "projects/delta", "projects/zeta", "projects/kappa", "projects/kappa/inherited"} & {f["page"] for f in res["findings"]}, key(res))
    check("a retired page, a moved one and a line that holds an id are skipped", not {"projects/epsilon", "projects/iota", "projects/moved-away"} & {f["page"] for f in res["findings"]}, key(res))
    check("the counts: live sessions and active pages read", res["sessions"] == len(LIVE) and res["pages"] == len(REG) - 2, (res["sessions"], res["pages"]))
    check("an alias keeps an agents: line alive (eta-main is an alias of eta-front)", ("projects/eta", "agents line", "eta-main") not in key(res), key(res))
    check("every finding says what fixes it", all(f["fix"] for f in res["findings"]), res["findings"])
    HB = {**REG, "projects/zeta/handed": {**page("zeta-main", role="inherited"), "legacy_session": "zeta-gone-two", "legacy_role": "agent"}}
    hb = PAR.scan(HB, A.sala_sessions())
    check("an inherited row is no sub-page mark: a leftover old-line field on it is not read, so the findings are the same as without it", key(hb) == sorted(want), key(hb))

    # ---- 3. whom it goes to
    to = {(f["page"], f["name"]): f["to"] for f in res["findings"]}
    check("a page's own -main agent when it is live", to[("projects/acme", "acme-gone")] == "acme-main" and to[("projects/lambda", "lambda-old")] == "lambda-main", to)
    check("a page with no agent of its own and no fallback is told to no one (the audit uses its own -main agent)", to[("projects/beta", "beta-old")] == "", to)
    check("a sub-page falls to the top-level page's -main agent", to[("projects/zeta/sub", "zeta-gone")] == "zeta-main", to)
    check("a front agent that is itself gone is no one to tell: the first live one after it, else none", to[("projects/theta", "theta-old")] == "", to)

    # ---- 4. nothing flagged when sala cannot be read, or lists nothing
    (T / "sala-fails").write_text("")
    res = PAR.read()
    check("sala unreadable: nothing flagged, and it says so", res["checked"] is False and res["findings"] == [] and "not readable" in res["note"], res)
    check("…and the one line says so", PAR.summary_line(res).startswith("Page agent lines: not checked") and "not readable" in PAR.summary_line(res), PAR.summary_line(res))
    (T / "sala-fails").unlink()
    write_sessions([])
    res = PAR.read()
    check("sala lists no session: nothing flagged, and it says so", res["checked"] is False and res["findings"] == [] and "no session" in res["note"], res)
    write_sessions([{"name": "", "aliases": ["a-lone-alias"]}])
    res = PAR.read()
    check("rows with no name count as no session", res["checked"] is False and res["findings"] == [], res)
    write_sessions(LIVE)
    check("an empty registry flags nothing", PAR.read({})["findings"] == [] and PAR.read({})["checked"] is True, PAR.read({}))

    # ---- 5. the CLI
    run = _run
    tool = os.path.join(STACK, "stackshot", "tools", "page_agent_report.py"); audit_py = os.path.join(STACK, "stackshot/audit/audit.py")
    rc, out, err = run(tool, "--json")
    js = json.loads(out) if rc == 0 else {}
    check("--json: the same report", rc == 0 and js.get("checked") is True and sorted((f["page"], f["line"], f["name"]) for f in js["findings"]) == sorted(want), (rc, out[:300], err[:300]))
    rc, out, _ = run(tool, "--line")
    check("--line: the one line", rc == 0 and out.strip() == "Page agent lines: 8 line(s) on 6 page(s)", out)
    rc, out, _ = run(tool)
    check("the listing: one line per finding with whom it goes to, then the counts", rc == 0 and len([l for l in out.splitlines() if " · tell " in l]) == 8 and "projects/acme · agents line · acme-gone · " in out
          and "tell acme-main" in out and "(no live -main agent" in out and out.splitlines()[-1].startswith("Page agent lines: 8 line(s) on 6 page(s)"), out)
    rc, out, _ = run(audit_py, "page-agents", "--line")
    check("audit.py page-agents runs the same report", rc == 0 and out.strip() == "Page agent lines: 8 line(s) on 6 page(s)", out)
    (T / "sala-fails").write_text("")
    rc, out, _ = run(audit_py, "page-agents")
    check("the CLI with sala unreadable: exit 0, no finding, says not checked", rc == 0 and "not checked" in out and " · tell " not in out, out)
    (T / "sala-fails").unlink()
    copy = T / "copy.json"; copy.write_text(json.dumps({"schema": 1, "sessions": [r for r in LIVE if r["name"] != "acme-builder"]}))
    rc, out, _ = run(tool, "--sessions", str(copy), "--json")
    js = json.loads(out) if rc == 0 else {}
    check("--sessions reads the sessions from a file instead of sala", rc == 0 and js.get("sessions") == len(LIVE) - 1 and ("projects/acme", "agents line", "acme-builder") in {(f["page"], f["line"], f["name"]) for f in js["findings"]}, out[:300])
    rc, out, _ = run(tool, "--sessions", str(T / "no-such.json"), "--line")
    check("a --sessions file that is not there reads as not readable", rc == 0 and out.startswith("Page agent lines: not checked"), out)
    rc, _, err = run(audit_py, "bogus")
    check("audit.py's usage names page-agents", rc == 2 and "page-agents" in err, (rc, err))
    check("the registry file is as it was (read only)", json.loads((T / "store/projects.json").read_text())["pages"] == REG, None)

    # ---- 8. a list cut short: mass-unknown names are refused, a few unknowns pass
    def many(n, prefix="mu"):
        return {f"projects/{prefix}{i}": {"session": f"{prefix}{i}", "role": "name", "status": "active", "agents": {f"{prefix}{i}-main": "x"}, "back_agents": {}} for i in range(n)}
    BIG = many(40)
    cut = ({f"mu{i}-main" for i in range(6)}, set())                                   # 34 of 40 names unknown: the list is cut short
    r = PAR.scan(BIG, cut)
    check("a mass-unknown list is refused: nothing flagged, not checked, the note says the list looks partial", r["checked"] is False and r["findings"] == [] and "partial" in r["note"] and PAR.summary_line(r).startswith("Page agent lines: not checked"), r)
    few = ({f"mu{i}-main" for i in range(40) if i >= 3} | {f"mu{i}" for i in range(40)}, set())   # 3 of 40 agent names unknown (the display-names are live): the real shape
    r = PAR.scan(BIG, few)
    check("a few unknowns pass: they are flagged", r["checked"] is True and sorted(f["name"] for f in r["findings"]) == ["mu0-main", "mu1-main", "mu2-main"], r)
    under_min = ({f"mu{i}-main" for i in range(1)} | {f"mu{i}" for i in range(4)}, set())   # 3 of 4 agent names unknown, but under the minimum: the cap does not apply
    r = PAR.scan(many(4), under_min)
    check("under the minimum of unknown names the cap does not apply, whatever the share", r["checked"] is True and len(r["findings"]) == 3, r)
    named = [{"page": PAR.PAGE_BOARDS, "line": line, "name": "mu-dup", "fix": "f"} for line in (PAR.LINE_BOARDS, PAR.LINE_NAME)]
    for label, sess in (("unreadable", None), ("empty", (set(), set())), ("partial", cut)):
        r = PAR.scan(BIG, sess, boards=named)
        check(f"the two board name findings need no session list: kept when it is {label}", r["checked"] is False and r["findings"] == named, r)
    def flat(n):
        return {f"projects/fl{i}": {"session": "", "role": "inherited", "status": "active", "agents": {f"fl{i}-main": "x"}, "back_agents": {}} for i in range(n)}
    r = PAR.scan(flat(40), ({f"fl{i}-main" for i in range(30)}, set()))                 # 10 of 40 names unknown: a quarter exactly, not over it
    check("exactly the share is not over it: 10 of 40 passes", r["checked"] is True and len(r["findings"]) == 10, (r["checked"], len(r["findings"]), r["note"]))
    r = PAR.scan(flat(40), ({f"fl{i}-main" for i in range(29)}, set()))                 # 11 of 40 unknown: over a quarter
    check("just over the share is refused: 11 of 40", r["checked"] is False and r["findings"] == [] and "11 of 40" in r["note"], (r["checked"], r["note"]))
    check("the threshold is a module constant: a quarter, from 10 names", PAR.UNKNOWN_SHARE == 0.25 and PAR.UNKNOWN_MIN == 10, (PAR.UNKNOWN_SHARE, PAR.UNKNOWN_MIN))

    # ---- 9. a project page with items and no agents map (the the replay of a page that moved)
    import time
    NOW = time.time(); DAY = 86400
    def it(i, project, status="open", age=1):
        return {"id": str(i), "status": status, "updated": NOW - age * DAY, "state_updated": NOW - age * DAY, "metadata": {"project": project}}
    def proj(agents=None, back=None, typ="project", **kw): return {"session": "", "role": "", "status": kw.pop("status", "active"), "type": typ, "agents": agents, "back_agents": back, "title": kw.pop("title", ""), **kw}
    NREG = {
        "projects/example-three": proj(),                                                                         # the moved page: type project, no agents map, items
        "projects/staffed": proj({"staffed-main": "x"}),
        "projects/hub": proj({"hub-main": "x"}),
        "projects/hub/sub": proj(),                                                                    # a sub-page: its agents are on the page above
        "projects/retired": proj(status="archived"),
        "projects/memo": proj(typ="note"),
        "projects/empty": proj(),                                                                      # no items at all
        "projects/stale": proj(),                                                                      # one completed item, long ago
        "projects/touched": proj(),                                                                    # no open item, one completed 3 days ago
        "projects/bgonly": proj({"bgonly-builder": "builds"}, {"bgonly-builder": "builds"}),           # a live background agent is the lead: no front agent of its own is no fault
        "projects/bgdead": proj({"bgdead-builder": "builds"}, {"bgdead-builder": "builds"}),           # its only background agent is gone: no lead
    }
    NITEMS = [it(1, "projects/example-three"), it(2, "projects/example-three"), it(3, "projects/example-three", "completed", 5), it(4, "projects/staffed"), it(5, "projects/hub/sub"), it(6, "projects/retired"), it(7, "projects/memo"),
              it(8, "projects/stale", "completed", 90), it(9, "projects/touched", "completed", 3), it(10, "projects/bgonly"), it(11, "example-three"), it(12, "projects/bgdead")]      # item 11 names the page by its bare slug
    NSESS = lambda: ({"staffed-main", "hub-main", "bgonly-builder"}, set())
    gaps = lambda r: {f["page"]: f for f in r["findings"] if f["line"] in ("no agents map", "no lead")}
    res = PAR.read(NREG, NSESS, NITEMS, NOW)
    g = gaps(res)
    check("an agentless project page with open items is flagged: the example-three case", "projects/example-three" in g and g["projects/example-three"]["line"] == "no agents map" and g["projects/example-three"]["name"] == "3 open items", g)
    check("…its text says the items have no contact, and what to do", "no lead" in g["projects/example-three"]["fix"] and "background agent" in g["projects/example-three"]["fix"] and "agents map" not in g["projects/example-three"]["fix"] and "-main" not in g["projects/example-three"]["fix"], g["projects/example-three"])
    check("…and its line fits the audit's 'page · line · name · fix' with the fix under its clip", len(g["projects/example-three"]["fix"]) <= 240 and " · " not in g["projects/example-three"]["fix"], len(g["projects/example-three"]["fix"]))
    check("a page with only a live background agent has a lead: not flagged, the configured front is its contact", "projects/bgonly" not in g, g)
    check("a page whose only background agent is gone has no lead: flagged as no lead", g.get("projects/bgdead", {}).get("line") == "no lead" and g["projects/bgdead"]["name"] == "1 open item", g)
    check("a project with no open item but one touched in the last days is flagged, in those words", g.get("projects/touched", {}).get("name") == "1 item touched in 30 days", g)
    check("not flagged: staffed, a sub-page, a retired page, a note, no items, only old completed items", not {"projects/staffed", "projects/hub", "projects/hub/sub", "projects/retired", "projects/memo", "projects/empty", "projects/stale"} & set(g), sorted(g))
    check("exactly the three are flagged, and nothing else changed in the leftovers", sorted(g) == ["projects/bgdead", "projects/example-three", "projects/touched"] and [f for f in res["findings"] if f["line"] != "agents line"] == list(g.values()), key(res))
    check("a flagged page gets its recipient like any line (the field is there; '' when no agent is live)", all("to" in f for f in res["findings"]), res["findings"])
    NREG2 = {**NREG, "projects/example-three": proj({"example-three-main": "keeps it"})}
    check("after the agents map with a -main agent is added, the page is not flagged", "projects/example-three" not in gaps(PAR.read(NREG2, NSESS, NITEMS, NOW)), gaps(PAR.read(NREG2, NSESS, NITEMS, NOW)))
    check("the same page with the type changed to note is not flagged", "projects/example-three" not in gaps(PAR.read({**NREG, "projects/example-three": proj(typ="note")}, NSESS, NITEMS, NOW)))
    check("the type is read case-insensitively", "projects/example-three" in gaps(PAR.read({**NREG, "projects/example-three": proj(typ="Project")}, NSESS, NITEMS, NOW)))
    check("the items of a sub-page count for the page above it", "projects/hub" not in gaps(PAR.read(NREG, NSESS, NITEMS, NOW)) and PAR.item_counts(NITEMS, NREG, NOW)["projects/hub"]["open"] == 1, PAR.item_counts(NITEMS, NREG, NOW).get("projects/hub"))
    check("an item of another page's name: no agentless page gets another's items", PAR.item_counts([it(1, "projects/other")], NREG, NOW).get("projects/example-three") is None)
    r1 = PAR.read({"projects/example-three": proj()}, NSESS, [it(1, "projects/example-three")], NOW)
    check("one open item reads '1 open item'", gaps(r1)["projects/example-three"]["name"] == "1 open item", gaps(r1))
    check("sala unreadable: this kind is carried with the others (none)", PAR.read(NREG, lambda: None, NITEMS, NOW)["findings"] == [], PAR.read(NREG, lambda: None, NITEMS, NOW))
    check("without items given nothing is flagged by it", not gaps(PAR.scan(NREG, NSESS())), gaps(PAR.scan(NREG, NSESS())))
    (T / "store/projects.json").write_text(json.dumps({"pages": NREG})); (T / "store/a").mkdir()
    import _stored_roles
    _stored_roles.backfill(T / "store")
    for n, ti in enumerate(NITEMS, 1): (T / f"store/a/{n}.json").write_text(json.dumps({**ti, "id": str(n)}))
    write_sessions([row("staffed-main"), row("hub-main"), row("bgonly-builder")])
    rc, out, err = run(tool, "--json")
    js = json.loads(out) if rc == 0 else {}
    check("the CLI reads the items of the store: --json carries the same three", rc == 0 and sorted({f["page"] for f in js["findings"]}) == ["projects/bgdead", "projects/example-three", "projects/touched"], (rc, out[:400], err[:300]))
    rc, out, _ = run(audit_py, "page-agents")
    check("the listing shows the line with its page, kind, count and fix", rc == 0 and "projects/example-three · no agents map · 3 open items · its items have no lead" in out and out.splitlines()[-1].startswith("Page agent lines: 4 line(s) on 3 page(s)"), out)
    # ---- 10. a page is an agentless project when no front agent is listed for it, whatever its name line says (a one-session project lists its session as its one front agent)
    def one(name, role="name", **kw): return {"session": name if role != "name" else "", "name_line": name if role == "name" else "", "role": role if role != "agent" else "mark", "page_mark": role == "agent", "status": kw.pop("status", "active"), "type": "project", "agents": kw.pop("agents", None), "back_agents": kw.pop("back", None), "title": kw.pop("title", "")}
    SREG = {
        "projects/harbor": one("harbor", agents={"harbor-main": "x", "harbor-builder": "y"}, back={"harbor-builder": "y"}),    # a project with its -main agent
        "projects/harbor/web": one("solo"),                                             # a sub-page is none
        "projects/solo": one("solo-site", agents={"solo-site": "the session"}),            # a one-session project: its session is its one front agent
        "projects/gear": one("gear-design"),                                                   # a name line alone lists nobody
        "projects/lantern": one("harbor-lantern"),
        "projects/gone-name": one("gone-name"),
        "projects/no-session": one(""),                                                       # no session of its own at all
        "projects/id-session": one("00000000-0000-4000-8000-0000000000b1"),                  # a session id on the name line is no name
        "projects/agent-line": one("solo-site", role="agent"),                                # an agent: line is no agent
        "projects/bg-keeper": one("bgk", agents={"bgk-builder": "builds"}, back={"bgk-builder": "builds"}),   # background agents only
    }
    SITEMS = [it(i, k) for i, k in enumerate(SREG, 1)]
    SLIVE = lambda: ({"harbor-main", "harbor-builder", "solo-site", "gear-design", "harbor-lantern", "bgk", "bgk-builder"}, set())
    rs = PAR.read(SREG, SLIVE, SITEMS, NOW)
    sg = {f["page"]: f for f in rs["findings"] if f["line"] in ("no agents map", "no lead")}
    check("a project that lists a front agent is not flagged, a sub-page neither, whatever the name lines say", not {"projects/solo", "projects/harbor", "projects/harbor/web"} & set(sg), sorted(sg))
    check("a name line alone (live or not), no session, a session id and an agent: line are flagged as no agents map", all(sg.get(k, {}).get("line") == "no agents map" for k in ("projects/gear", "projects/lantern", "projects/gone-name", "projects/no-session", "projects/id-session", "projects/agent-line")), sorted(sg))
    check("a page with a live background agent only (no -main agent, no front agent of its own) has a lead: not flagged", "projects/bg-keeper" not in sg, sorted(sg))
    check("exactly those six are flagged", sorted(sg) == ["projects/agent-line", "projects/gear", "projects/gone-name", "projects/id-session", "projects/lantern", "projects/no-session"], sorted(sg))
    check("no finding names a session of another project any more", not [f for f in rs["findings"] if f["line"] == "other project's session"])
    SREG2 = {**SREG, "projects/lantern": one("harbor-lantern", agents={"lantern-main": "keeps it"})}
    check("…and a flagged page clears when it lists a front agent", "projects/lantern" not in {f["page"] for f in PAR.read(SREG2, lambda: (SLIVE()[0] | {"lantern-main"}, set()), SITEMS, NOW)["findings"] if f["line"] != "agents line"}, None)
    check("a flagged page with no items is not flagged (items are still the condition)", "projects/lantern" not in {f["page"] for f in PAR.read(SREG, SLIVE, [], NOW)["findings"]})
    check("moved and superseded pages are skipped by the one shared predicate", all(not PAR.active(one("x", status=st)) for st in ("moved", "superseded", "archived")) and not PAR.active(one("x", title="Moved to elsewhere")) and PAR.active(one("x")))
    import io, contextlib
    err = io.StringIO()
    with contextlib.redirect_stderr(err): rr = PAR.read(SREG, SLIVE, 5, NOW)
    check("items that cannot be read: one note on stderr, no such finding, the leftovers still made", "board items could not be read" in err.getvalue() and err.getvalue().count("\n") == 1 and not [f for f in rr["findings"] if f["line"] in ("no agents map", "no lead")] and rr["checked"] is True, (err.getvalue(), rr["findings"]))
    check("a parent: key on an entry makes no sub-page here, as in rename_page.py (one rule: projects.agent_gap)", PAR.agentless("projects/no-session", {**SREG["projects/no-session"], "parent": "projects/harbor"}, SREG, PAR.item_counts(SITEMS, SREG, NOW)) is not None)
    err = io.StringIO()
    with contextlib.redirect_stderr(err): PAR.read(SREG, SLIVE, SITEMS, NOW)
    check("items that read: no note", err.getvalue() == "", err.getvalue())
    # ---- 11. one configured front serves every project: a project is flagged for what is wrong with its lead, a name sala lost is flagged once
    LREG = {
        "projects/lead-only": one("lead-only", agents={"lead-only-builder": "builds and merges"}, back={"lead-only-builder": "builds and merges"}),   # no -main agent at all, a live lead
        "projects/no-lead": one("no-lead", agents={"no-lead-builder": "builds and merges"}, back={"no-lead-builder": "builds and merges"}),             # items to build, its only agent is not live
        "projects/stale": one("stale", agents={"stale-main": "keeps it", "stale-ghost": "was renamed"}),                                              # a name the registry no longer knows
        "projects/stale-both": one("stale-ghost", role="agent", agents={"stale-ghost": "was renamed", "stale-main": "keeps it"}),                          # the same name on the agent: line and the map
    }
    LLIVE = lambda: ({"lead-only-builder", "stale-main"}, set())
    LITEMS = [it(i, k) for i, k in enumerate(("projects/lead-only", "projects/no-lead", "projects/stale"), 1)]
    rl = PAR.read(LREG, LLIVE, LITEMS, NOW)
    lg = {f["page"]: f for f in rl["findings"] if f["line"] in ("no agents map", "no lead")}
    check("a project with no -main agent but a live lead is not flagged", "projects/lead-only" not in lg and not [f for f in rl["findings"] if f["page"] == "projects/lead-only"], rl["findings"])
    check("a project with items to build and no live lead is flagged as no lead, with the fix that names only that", lg.get("projects/no-lead", {}).get("line") == "no lead" and "-main" not in lg["projects/no-lead"]["fix"] and "agents map" not in lg["projects/no-lead"]["fix"], lg)
    check("…and no finding of the check advises adding an agents map with a -main agent", not [f for f in rl["findings"] if "-main" in f["fix"] or "add the agents map" in f["fix"]], rl["findings"])
    st = [f for f in rl["findings"] if f["page"] == "projects/stale"]
    check("a page naming a session the registry no longer knows: one stale-name finding for it", [(f["line"], f["name"]) for f in st] == [("agents line", "stale-ghost")], st)
    sb = [f for f in PAR.read(LREG, LLIVE, LITEMS, NOW)["findings"] if f["page"] == "projects/stale-both" and f["name"] == "stale-ghost"]
    check("…once, though the page names it on the map and on its agent: line", len(sb) == 1, sb)
    # ---- 12. the configured front ([front] agent) listed on no active page: one finding, so a page move cannot strand the projects that have no front of their own unseen
    from stackshot.core import config as _cfgf
    FREG = {"projects/alpha": one("alpha", agents={"alpha-main": "keeps it"}), "projects/old": one("old", agents={"old-front": "was the front"}, status="retired")}
    FLIVE = ({"alpha-main", "old-front"}, set())
    def front_findings(value, reg=FREG):
        saved = dict(_cfgf.CFG.get("front") or {})
        try:
            _cfgf.CFG["front"] = {**saved, "agent": value}
            return [f for f in PAR.scan(reg, FLIVE)["findings"] if f["line"] == "configured front"]
        finally:
            _cfgf.CFG["front"] = saved
    ff = front_findings("gone-front")
    check("the configured front listed on no page: exactly one finding, naming it and what fixes it", len(ff) == 1 and ff[0]["page"] == "[front] agent" and ff[0]["name"] == "gone-front" and "no page lists it as a front agent" in ff[0]["fix"] and "[front] agent" in ff[0]["fix"], ff)
    check("…a page that lists it only while retired does not count", len(front_findings("old-front")) == 1)
    check("the configured front that an active page lists as a front agent: no finding", not front_findings("alpha-main"), front_findings("alpha-main"))
    check("no [front] agent set: no finding", not front_findings(""), front_findings(""))
    # the board's own record (roster) names the front where no page lists it: the live lookup's answer (contact_main, sole_front with the live registry) reaches it, so the report makes no finding for it
    from stackshot.core import roster as _R
    from stackshot.projects import roster_read as _RD
    def roster_with(front_agent=None):
        rec = {"proj-a": {"name": "alpha", "page": "projects/alpha", "agents": {"alpha-main": {"front": True, "mandate_line": "talks to the member", "role": "front"}}}}
        fields = {"front": front_agent} if front_agent else {}
        return _R.build_roster("lab-home", rec, {"projects/alpha": {"agents": {}, "back_agents": {}}}, {}, fields=fields)
    real_load = _RD.load_roster
    try:
        _RD.load_roster = lambda: roster_with("front-a")
        check("the configured front that no page lists but the roster names: no finding", not front_findings("front-a"), front_findings("front-a"))
        check("…also when its only page is retired", not front_findings("front-a", {"projects/old": one("old", agents={"front-a": "was the front"}, status="retired")}), front_findings("front-a", {"projects/old": one("old", agents={"front-a": "was the front"}, status="retired")}))
        _RD.load_roster = lambda: roster_with()
        check("the configured front that neither a page nor the roster names: the finding stays", len(front_findings("front-a")) == 1, front_findings("front-a"))
        check("…a front listed only on a retired page and not in the roster: the finding stays", len(front_findings("old-front")) == 1, front_findings("old-front"))
        check("…a front an active page lists, the roster silent: no finding", not front_findings("alpha-main"), front_findings("alpha-main"))
    finally:
        _RD.load_roster = real_load
    return ran, fails



# ================================================================ part registry_report
def part_registry_report():
    import _stored_roles
    import hashlib, json, logging, os, pathlib, re, subprocess, sys
    def quiet(toml, tmp):
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
        toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
        return toml
    tmp, T = _boot("rgreport-", quiet)
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home").mkdir()
    os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet", HOME=str(T / "home")); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/ops", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    BRAIN = T / "brain"
    def page(rel, front, body="# x\n"):
        q = BRAIN / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n" + body, encoding="utf-8")
    def text(rel): return (BRAIN / (rel + ".md")).read_text(encoding="utf-8")
    logging.disable(logging.INFO)
    ran, fails, check = _checker(900)
    def tool(script, *args):
        r = subprocess.run([sys.executable, f"{STACK}/{script}"] + list(args), capture_output=True, text=True, env=os.environ, cwd=str(T))
        return r.returncode, r.stdout, r.stderr

    # ---- the pages: nothing is a project yet
    page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Oliver\n  home-sparrow-docs: keeps the docs\n"
                              "  background:\n    home-sparrow-engineer: builds and merges\nstatus: active")
    page("projects/beta.md", "type: project\ntitle: Beta\ndisplay-name: home-beta\nagents:\n  home-beta-main: does it\nstatus: active")      # never adopted
    page("projects/beta/sub.md", "type: project\ntitle: Beta sub\nparent: projects/beta")
    page("projects/done.md", "type: project\ntitle: Done\ndisplay-name: home-done\nstatus: completed")                                        # retired, never adopted
    page("projects/plain-note.md", "type: note\ntitle: A note")
    page("projects/drifty.md", "type: project\ntitle: Drifty\ndisplay-name: home-drifty\nagents:\n  home-drifty-main: does it\nstatus: active")
    page("projects/extra.md", "type: project\ntitle: Extra\ndisplay-name: home-extra\nagents:\n  home-extra-main: does it\nstatus: active")
    page("projects/vanish.md", "type: project\ntitle: Vanish\ndisplay-name: home-vanish\nagents:\n  home-vanish-main: does it\nstatus: active")
    page("projects/arch.md", "type: project\ntitle: Arch\ndisplay-name: home-arch\nstatus: completed")
    page("projects/twin.md", "type: project\ntitle: Twin\ndisplay-name: home-twin\nstatus: active")
    page("projects/alpha/okchild.md", "type: note\ntitle: Child\nparent: projects/alpha")

    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import project_verbs as pv; from stackshot.router import page_debt; from stackshot.anchors import anchors as anc
    from stackshot.tools import registry_report as rr
    p.cmd_registry(quiet=True)
    IO = page_debt.PlainIO()
    def ents(): return pr.entries()
    def reg(): return prj.registry_raw()
    LIVE = ({"home-sparrow-main", "home-sparrow-docs", "home-sparrow-engineer", "home-beta-main", "home-drifty-main", "home-extra-main", "home-vanish-main", "home-pl-main"}, set())
    def getter(key): return IO.get(key)
    def run(**kw):
        a = dict(ents=ents(), reg=reg(), sessions=LIVE, items=[], pending={}, page_get=getter)
        a.update(kw); return rr.scan(**a)
    def pv_err_read(fn):
        try: fn(); return False
        except OSError: return True
    def by(res, line): return [f for f in res["findings"] if f["line"] == line]
    def pages_of(res, line): return sorted(f["page"] for f in by(res, line))

    # ---- 1. an empty record is not checked, and is silent
    res = run()
    check("empty record: not checked, silent, no finding (every page would read as a page with no project)", res["checked"] is False and res.get("silent") is True and res["findings"] == [], res)
    check("empty record: read() says the same on the live sources", rr.read(sessions=lambda: LIVE, items=[], pending={})["silent"] is True)

    # ---- 2. the record is made: alpha, drifty, extra, vanish, arch, twin adopted; a project with no page
    for k, n in (("alpha", "home-sparrow"), ("drifty", "home-drifty"), ("extra", "home-extra"), ("vanish", "home-vanish"), ("arch", "home-arch"), ("twin", "home-twin")):
        pv.adopt(f"projects/{k}", by="home-sparrow-main", io=IO, now="2026-11-06T01:00:00Z")
    _stored_roles.backfill(T / "store", BRAIN, recorded_only=True)          # adopt takes no agent from a page: the record lists the ones the fixture pages name
    ID = {e["name"]: pid for pid, e in ents().items()}
    PL = pv.create("home-pl", "home", by="home-sparrow-main", io=IO, now="2026-11-06T01:10:00Z")["project"]
    pv.agent_add(PL, "home-pl-main", True, "talks to Oliver", by="home-sparrow-main", io=IO, now="2026-11-06T01:11:00Z")
    pv.agent_add(PL, "home-pl-gone", False, "was renamed", by="home-sparrow-main", io=IO, now="2026-11-06T01:12:00Z")
    p.cmd_registry(quiet=True)
    res = run()
    check("a clean store: the record is checked; the only problems are the ones built in below (nothing about alpha, which mirrors its entry)", res["checked"] is True and res["projects"] == len(ents())
          and not [f for f in res["findings"] if f["page"] == "projects/alpha"], res["findings"])

    # ---- 3. a page with no project
    npp = by(res, rr.LINE_NO_PROJECT)
    check("no project: an active type-project page no entry points at is flagged, with the adopt command as the fix", [f["page"] for f in npp] == ["projects/beta"] and "tools/project.py adopt projects/beta" in npp[0]["fix"], npp)
    check("no project: the fix names --name for a page whose name line is missing, invalid or taken", "--name" in npp[0]["fix"], npp[0]["fix"])
    check("no project: …not a completed page, a note, a sub-page, nor a page that has an entry", all(f["page"] not in ("projects/done", "projects/plain-note", "projects/beta/sub", "projects/alpha") for f in npp))
    pr.update(lambda E: E[ID["home-twin"]].setdefault("former_keys", []).append("projects/beta"))
    check("no project: a page that is a project's former page is not flagged either (it has a history)", by(run(), rr.LINE_NO_PROJECT) == [])
    pr.update(lambda E: E[ID["home-twin"]]["former_keys"].remove("projects/beta"))
    check("no project: …and back again once it is not", pages_of(run(), rr.LINE_NO_PROJECT) == ["projects/beta"])
    drill = {"type": "project", "status": "active", "title": "drill marker"}
    marks = ["projects/demo-drill-20990101-000000-1", "projects/demo-drill-20990101-000000-12"]
    near = ["projects/fire-drill", "projects/demo-drill-2", "projects/demo-drill-20990101-000000", "projects/demo-drill-20990101-000000-1-notes"]
    check("no project: a drill's own marker page (…-drill-<run stamp>-<n>) is not flagged", pages_of(run(reg={**reg(), **{k: drill for k in marks}}), rr.LINE_NO_PROJECT) == ["projects/beta"])
    check("no project: …a page that only looks like one is still flagged", pages_of(run(reg={**reg(), **{k: drill for k in near}}), rr.LINE_NO_PROJECT) == sorted(["projects/beta", *near]))

    # ---- 4. page lines that differ
    check("drift: a store that mirrors its record has none", by(run(), rr.LINE_DRIFT) == [], by(run(), rr.LINE_DRIFT))
    page("projects/drifty.md", text("projects/drifty").split("---\n")[1].replace("display-name: home-drifty", "display-name: home-drift-edit").replace("status: active", "status: paused").rstrip("\n"))
    p.cmd_registry(quiet=True)
    dr = by(run(), rr.LINE_DRIFT)
    check("drift: an edit to a mirrored line is flagged on that page, naming the lines, with mirror as the fix and the project", [f["page"] for f in dr] == ["projects/drifty"] and "display-name" in dr[0]["name"]
          and f"tools/project.py mirror {ID['home-drifty']}" in dr[0]["fix"] and dr[0]["project"] == ID["home-drifty"], dr)
    check("drift: …the check wrote nothing (the page keeps the edit)", "home-drift-edit" in text("projects/drifty"))
    pv.mirror(ID["home-drifty"], IO)
    check("drift: after the mirror writes the record's lines again, it is gone", by(run(), rr.LINE_DRIFT) == [])
    page("projects/extra.md", text("projects/extra").split("---\n")[1].replace("  home-extra-main: does it\n", "  home-extra-main: does it\n  home-extra-added: an agent only the page knows\n").rstrip("\n"))
    p.cmd_registry(quiet=True)
    ex = by(run(), rr.LINE_DRIFT)
    check("drift: an agent the page lists and the record lacks is not read, so it is no difference", ex == [], ex)
    page("projects/extra.md", text("projects/extra").split("---\n")[1].replace("  home-extra-added: an agent only the page knows\n", "").rstrip("\n"))
    p.cmd_registry(quiet=True)

    # ---- 5. a project whose page is gone
    os.remove(BRAIN / "projects/vanish.md"); p.cmd_registry(quiet=True)
    gone = by(run(), rr.LINE_GONE)
    check("gone: a project whose page is in neither the registry nor the page store is flagged, with its id and how to restore or make the page", [f["page"] for f in gone] == ["projects/vanish"] and gone[0]["project"] == ID["home-vanish"]
          and "mirror" in gone[0]["fix"] and "--make-page" in gone[0]["fix"], gone)
    os.remove(BRAIN / "projects/arch.md"); p.cmd_registry(quiet=True)
    check("gone: an archived project's missing page is not a problem", "projects/arch" not in pages_of(run(), rr.LINE_GONE), pages_of(run(), rr.LINE_GONE))
    def failing(key):
        if key == "projects/vanish": raise OSError("the store could not be reached")
        return IO.get(key)
    res_f = run(page_get=failing)
    check("gone: a page whose read fails is not gone (a read that fails says nothing), and the note says a page could not be read", "projects/vanish" not in pages_of(res_f, rr.LINE_GONE) and "could not be read" in res_f["note"], (pages_of(res_f, rr.LINE_GONE), res_f["note"]))
    ghost = {**reg(), "projects/vanish": {"type": "project", "status": "active", "title": "Vanish"}}
    check("gone: a page the registry still has is not gone (a registry that lags is one witness, not two)", "projects/vanish" not in pages_of(run(reg=ghost), rr.LINE_GONE))
    res_n = run(page_get=None)
    check("page store unreadable: pages and mirrors are skipped with a note, the other checks still run", not by(res_n, rr.LINE_GONE) and not by(res_n, rr.LINE_DRIFT) and "page store is not readable" in res_n["note"] and by(res_n, rr.LINE_NO_PROJECT), res_n["note"])

    # ---- 5b. a read that fails, and a registry that was not published
    ok_p = BRAIN / "projects/unreadable.md"; ok_p.mkdir(parents=True, exist_ok=True)       # a directory where the file should be: the read fails, the page is not "missing"
    check("page store: get_strict says (None, None) for a page that is not there and raises for a read that failed", IO.get_strict("projects/never-was") == (None, None) and pv_err_read(lambda: IO.get_strict("projects/unreadable")))
    ok_p.rmdir()
    import json as _json; from stackshot.projects import rename_page as _rpg
    _real_gb = _rpg.gb
    def _fake_gb(answer, rc=0):
        return lambda args, stdin=None, slug=None: (rc, answer)
    try:
        _rpg.gb = _fake_gb(_json.dumps({"content": "---\ntype: project\n---\n", "revision": "r1"}))
        ok_c = page_debt.GbrainIO().get_strict("projects/x")
        _rpg.gb = _fake_gb(_json.dumps({"error": "page_not_found", "message": "Page not found: projects/x"}), 1)
        ok_n = page_debt.GbrainIO().get_strict("projects/x")
        bad = []
        for ans, rc in (("", 1), ("gbrain: connection refused", 1), (_json.dumps({"error": "database is locked"}), 1), ("not json at all", 0)):
            _rpg.gb = _fake_gb(ans, rc)
            bad.append(pv_err_read(lambda: page_debt.GbrainIO().get_strict("projects/x")))
        def _boom(args, stdin=None, slug=None): raise subprocess.TimeoutExpired("gbrain", 1)
        _rpg.gb = _boom
        bad.append(pv_err_read(lambda: page_debt.GbrainIO().get_strict("projects/x")))
    finally:
        _rpg.gb = _real_gb
    check("gbrain store: get_strict gives the page, and (None, None) only for a clean 'not found'; an empty answer, a refused connection, any other error, text that is no JSON and a timeout raise (the old get read them all as no page)",
          ok_c[1] == "r1" and ok_n == (None, None) and all(bad), (ok_c, ok_n, bad))
    (BRAIN / "projects/vanish.md").mkdir()           # a directory where the page file should be
    res_u = run(page_get=page_debt.PlainIO().get_strict)
    (BRAIN / "projects/vanish.md").rmdir()
    check("gone: a page whose read fails through the store's own getter is not gone (the failure is recorded) and the note says so", "projects/vanish" not in pages_of(res_u, rr.LINE_GONE) and "could not be read" in res_u["note"], (pages_of(res_u, rr.LINE_GONE), res_u["note"]))
    res_e = run(reg={})
    check("gone: with an empty published registry no page is gone (nothing says the pages exist, or do not), and the note says so", not by(res_e, rr.LINE_GONE) and "page registry is empty" in res_e["note"], res_e["note"])

    # ---- 6. agents on no live session
    ag = by(run(), rr.LINE_AGENT)
    check("agents: an agent of a project with no page of this store that sala does not know is flagged with agent-retire (and agent-rename), named by the project's name; the live one is not",
          [(f["name"], f["page"]) for f in ag] == [("home-pl-gone", "home-pl")] and f"agent-retire {PL} home-pl-gone" in ag[0]["fix"] and "agent-rename" in ag[0]["fix"] and ag[0]["project"] == PL, ag)
    prj.add_pending(ID["home-sparrow"], "home-sparrow-wait", {"front": False, "role": "w", "mandate_line": "pending"}, by="home-sparrow-main", at="2026-11-05T00:00:00Z")
    ag2 = by(run(pending=prj._pending_all()), rr.LINE_AGENT)
    check("agents: a pending agent sala does not know is flagged, with its agent-retire fix and the 'page line was never written' reason", any(f["name"] == "home-sparrow-wait" and "pending agent" in f["fix"] and "agent-retire" in f["fix"] for f in ag2), ag2)
    check("agents: …a mirrored agent of a project with a page is page_agent_report's line, not repeated here", not any(f["name"] in ("home-extra-main", "home-vanish-main", "home-sparrow-docs") for f in ag2) and not any(f["name"].startswith("home-drifty") for f in ag2))
    live2 = (LIVE[0] | {"home-pl-gone", "home-sparrow-wait"}, set())
    check("agents: sessions sala lists (or an alias of one) are known", by(run(sessions=live2, pending=prj._pending_all()), rr.LINE_AGENT) == [])
    res_a = run(sessions=(LIVE[0], {"home-pl-gone"}))
    check("agents: an alias counts as known", "home-pl-gone" not in {f["name"] for f in by(res_a, rr.LINE_AGENT)})
    res_s = run(sessions=None); res_e = run(sessions=(set(), set()))
    check("agents: sala's list unreadable or empty: no agent is checked, the note says so, the other checks still run", not by(res_s, rr.LINE_AGENT) and "not readable" in res_s["note"] and not by(res_e, rr.LINE_AGENT) and "lists no session" in res_e["note"] and by(res_s, rr.LINE_NO_PROJECT))
    big = {f"home-pl-agent{i}": {"front": False, "mandate_line": "x"} for i in range(12)}
    pr.update(lambda E: E[PL]["agents"].update(big))
    res_p = run(sessions=({"home-pl-main", "home-pl-gone", "home-sparrow-main"}, set()))
    check("agents: a session list that does not know most names is cut short: no agent is flagged and the note says so (page_agent_report's guard)", not by(res_p, rr.LINE_AGENT) and "looks partial" in res_p["note"], (res_p["note"], len(by(res_p, rr.LINE_AGENT))))
    pr.update(lambda E: [E[PL]["agents"].pop(n) for n in big])

    # ---- 7. items
    LONELY = "prj_0000a10e"
    _d = json.loads((T / "store/project-record.json").read_text()); _d["ids"][LONELY] = "projects/lonely"; (T / "store/project-record.json").write_text(json.dumps(_d))   # an id in the id table with no entry
    IT = [
        {"gid": "1", "status": "open", "metadata": {"project": "projects/alpha", "project_id": ID["home-sparrow"]}},
        {"gid": "2", "status": "open", "metadata": {"project": "projects/old", "project_id": "prj_0000d00d"}},
        {"gid": "3", "status": "open", "metadata": {"project": "projects/old", "project_id": "prj_0000d00d"}},
        {"gid": "4", "status": "open", "metadata": {"project": "projects/nobody"}},
        {"gid": "5", "status": "completed", "metadata": {"project": "projects/nobody-either"}},
        {"gid": "6", "status": "open", "metadata": {"project": "projects/alpha/okchild"}},
        {"gid": "7", "status": "open", "metadata": {"project": "projects/beta"}},
        {"gid": "8", "status": "open", "metadata": {"project": "projects/nobody"}},
        {"gid": "9", "status": "open", "metadata": {"project": "projects/lonely", "project_id": LONELY}},
        {"gid": "10", "status": "completed", "metadata": {"project": "projects/old", "project_id": "prj_0000d00d"}},
    ]
    res_i = run(items=IT)
    idf, keyf = by(res_i, rr.LINE_ID), by(res_i, rr.LINE_KEY)
    check("items: an id the record's id table knows (a project with no entry) is no problem, and a completed item with an unknown id is none either: only the two open items on prj_0000d00d are named", len(idf) == 1 and idf[0]["name"] == "prj_0000d00d on 2, 3", idf)
    check("items: items that store a project id no entry has are one line, naming the id and the items, with re-file as the fix", len(idf) == 1 and "prj_0000d00d" in idf[0]["name"] and "2" in idf[0]["name"] and "3" in idf[0]["name"] and "update" in idf[0]["fix"], idf)
    check("items: open items on a key no project owns are one line per key with their count; a completed item, a sub-page of a project and a no-project page's items (that page has its own line) are not", [f["page"] for f in keyf] == ["projects/nobody"]
          and "2 open items" in keyf[0]["name"] and "adopt projects/nobody" in keyf[0]["fix"], keyf)
    check("items: …the board items unreadable skips only the item checks, with a note", not by(run(items=None), rr.LINE_ID) and "items could not be read" in run(items=None)["note"])

    # ---- 8. two projects on one page
    pr.update(lambda E: E.__setitem__("prj_0000c0de", {**json.loads(json.dumps(E[ID["home-twin"]])), "name": "home-twin-two"}))
    two = by(run(), rr.LINE_TWO)
    check("two on one page: two entries that point at one page are one line naming both, with archive or move-page as the fix", len(two) == 1 and two[0]["page"] == "projects/twin" and "prj_0000c0de" in two[0]["name"] and ID["home-twin"] in two[0]["name"]
          and "archive" in two[0]["fix"] and "move-page" in two[0]["fix"], two)
    pr.update(lambda E: E["prj_0000c0de"].update(status="archived"))
    check("two on one page: …but not when one of the two is archived (it keeps the pointer as history)", by(run(), rr.LINE_TWO) == [])
    pr.update(lambda E: E.pop("prj_0000c0de"))
    check("two on one page: …and none once the stray is gone", by(run(), rr.LINE_TWO) == [])

    # ---- 9b. a [[router.watch]] or [[router.quiet]] row whose agent is not on its page
    from stackshot.core import config as _cfgm
    _saved_router = dict(_cfgm.CFG.get("router") or {})
    try:
        _cfgm.CFG["router"] = {**_saved_router, "watch": [{"page": "projects/alpha", "anchor": "github:o/r#1", "agent": "home-sparrow-gone"}, {"page": "projects/alpha", "anchor": "github:o/r#2", "agent": "home-sparrow-engineer"},
                                                         {"page": "projects/alpha", "anchor": "github:o/r#3", "agent": "home-sparrow-main"}],
                               "quiet": [{"page": "projects/alpha", "agent": "home-sparrow-gone"}]}
        res_r = run(ov=prj.registry())          # as read() does: the agents are the ones the record lays on the pages
        rw = by(res_r, rr.LINE_WATCH); rq = by(res_r, rr.LINE_QUIET)
        check("router rows: a watch row whose agent is not on its page is listed, once, in the plain wording; a row naming a background or a front agent of the page is not",
              [(f["page"], f["name"]) for f in rw] == [("projects/alpha", "home-sparrow-gone")] and rw[0]["fix"].startswith("watch row for projects/alpha names home-sparrow-gone, which is not on the page"), rw)
        check("router rows: a quiet row whose agent is not on its page is listed the same way", [(f["page"], f["name"]) for f in rq] == [("projects/alpha", "home-sparrow-gone")] and rq[0]["fix"].startswith("quiet row for projects/alpha names"), rq)
    finally:
        _cfgm.CFG["router"] = _saved_router
    check("router rows: with no rows nothing is listed", not by(run(), rr.LINE_WATCH) and not by(run(), rr.LINE_QUIET))

    # ---- 10. who is told
    OV = anc.registry()
    def routed(live, **kw):
        res = run(sessions=(live, set()), **kw)
        return {(f["line"], f["page"]): f["to"] for f in rr.route(res, ents(), OV, (live, set()))["findings"]}, res
    to, _ = routed(LIVE[0] | {"home-pl-gone"}, items=IT)
    check("routing: a finding on a project goes to that project's -main agent when sala knows it", to.get((rr.LINE_GONE, "projects/vanish")) == "home-vanish-main", to)
    check("routing: a page with no project has no agents (its page's list is not read), so it names nobody and the audit uses its own -main agent", to.get((rr.LINE_NO_PROJECT, "projects/beta")) == "", to)
    to2, _ = routed(LIVE[0] - {"home-vanish-main"}, items=IT)
    check("routing: a project whose -main agent sala does not know goes to a fallback sala knows, or to nobody (the audit then uses its own -main agent), never to the gone name", to2.get((rr.LINE_GONE, "projects/vanish")) in ("",) + tuple(LIVE[0]) and to2.get((rr.LINE_GONE, "projects/vanish")) != "home-vanish-main", to2)
    to3, _ = routed(LIVE[0])
    check("routing: a project with no page tells its own front agent when sala knows it", to3.get((rr.LINE_AGENT, "home-pl")) == "home-pl-main", to3)

    res_un = rr.route(run(sessions=None, items=IT), ents(), OV, None)
    res_em = rr.route(run(sessions=(set(), set()), items=IT), ents(), OV, (set(), set()))
    check("routing: when sala's list cannot be read, or lists no session, nobody is known to be live: every finding has an empty recipient and the result is marked unrouted (the audit sends nothing)",
          res_un["findings"] and res_un["unrouted"] is True and all(f["to"] == "" for f in res_un["findings"]) and res_em["unrouted"] is True and all(f["to"] == "" for f in res_em["findings"]), (res_un["unrouted"], res_em["unrouted"]))
    check("routing: …with a list sala gave, the result is not unrouted", rr.route(run(items=IT), ents(), OV, LIVE)["unrouted"] is False)
    res_rd = rr.read(ents=ents(), reg=reg(), ov=OV, sessions=lambda: None, items=IT, pending={}, page_get=getter)
    check("read: sala unreadable gives the findings with no recipient and the not-checked note for the agents only", res_rd["unrouted"] is True and res_rd["findings"] and "not readable" in res_rd["note"] and by(res_rd, rr.LINE_NO_PROJECT), res_rd["note"])

    # ---- 11. the lines the audit carries
    res_c = run(items=IT)
    check("summary line: the count of problems and pages, and the note when there is one", rr.summary_line(res_c).startswith("Project registry: ") and f"{len(res_c['findings'])} problem(s)" in rr.summary_line(res_c))
    check("summary line: a check that was not made says so", rr.summary_line({"checked": False, "note": "the project record has no projects", "findings": []}) == "Project registry: not checked (the project record has no projects)")
    check("line_of: page · problem · name · fix", rr.line_of(res_c["findings"][0]).count(" · ") == 3)

    # ---- 12. the CLI: audit.py registry, in a subprocess on the same store
    SESS = T / "sessions.json"
    SESS.write_text(json.dumps({"schema": 1, "sessions": [{"name": n, "aliases": [], "state": "live"} for n in sorted(LIVE[0])]}))
    rec_before = (T / "store/project-record.json").read_bytes()
    rc, out, err = tool("stackshot/audit/audit.py", "registry", "--sessions", str(SESS))
    check("cli: the listing has one line per problem, with whom it goes to, then the counts; exit 0", rc == 0 and "projects/beta · page with no project · " in out and "tools/project.py adopt projects/beta" in out
          and "Project registry: " in out.splitlines()[-1] and " · tell " in out, (rc, out[:600], err[:300]))
    rc, out2, err = tool("stackshot/audit/audit.py", "registry", "--line", "--sessions", str(SESS))
    check("cli: --line is the one line the audit carries", rc == 0 and out2.startswith("Project registry: ") and len(out2.strip().splitlines()) == 1, (rc, out2, err[:300]))
    rc, out3, err = tool("stackshot/audit/audit.py", "registry", "--json", "--sessions", str(SESS))
    try: js = json.loads(out3)
    except ValueError: js = {}
    check("cli: --json is the whole report, and it agrees with the line", rc == 0 and js.get("checked") is True and f"{len(js['findings'])} problem(s)" in out2 and all("to" in f and "fix" in f for f in js["findings"]), (rc, out3[:300], err[:300]))
    check("cli: it is read only: the record is as it was", (T / "store/project-record.json").read_bytes() == rec_before)
    rc, out4, err = tool("stackshot/audit/audit.py", "registry", "--sessions", str(T / "no-such-file.json"))
    check("cli: a sessions file that cannot be read is a check not made for the agents (a note), not a failure", rc == 0 and "Project registry: " in out4, (rc, out4[:300], err[:300]))
    rc, out5, err = tool("stackshot/audit/audit.py", "nonsense")
    check("cli: audit.py's usage names the registry verb", rc == 2 and "registry [--line|--json]" in err, (rc, err[:300]))
    return ran, fails



PARTS = {"next_report": part_next_report, "board_report": part_board_report, "page_agent_report": part_page_agent_report, "registry_report": part_registry_report}
MARK = "@@audit_reports part"
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--part":
        name = sys.argv[2]; assert name in PARTS, name
        ran, fails = PARTS[name]()
        print(f"{MARK} {name} {len(ran)} {len(fails)}"); sys.stdout.flush()
        os._exit(0)      # as the suites always ended: nothing a thread of the part left behind holds the process; _scratch removes the folders first
    total = bad = 0
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], stdout=subprocess.PIPE, text=True)
        seen = [l for l in r.stdout.splitlines() if l.startswith(MARK + " ")]
        print("\n".join(l for l in r.stdout.splitlines() if not l.startswith(MARK + " ")))
        if r.returncode != 0 or len(seen) != 1:
            print(f"FAIL part {name} did not end cleanly (exit {r.returncode})"); bad += 1; continue
        _, _, _, n, f = seen[0].split(); total += int(n); bad += int(f)
        print(f"part {name}: {int(n) - int(f)}/{n} checks passed")
    if bad:
        print(f"\n{bad} failures in {total} checks"); sys.exit(1)
    print(f"ok: audit reports scenario, {total} checks")
