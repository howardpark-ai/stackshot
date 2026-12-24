"""The wait passes: the end of a wait, the wait loop and the words that tell a wait.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite wait_passes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_wait_end():
    """tests/wait_passes_scenario.py: an open item whose next line waits in words for something nothing tells the item has happened (wait_end.py).

The ten-minute filing pass reads the lines of an open item's next that say "wait for board#N to close", "once other/repo#7 merges", "when hp-box is back online", "wait for the reply in <link>", and finds the ones
the item stores no wait for (no `after`, event wait, anchor wait or step proof). Where the server can set the wait with certainty it does (`service/wait_fixes._wait_end_fix`, a History line, one message to the mover), and where
it cannot it asks the mover a specific question; a wait for an event no type reports goes to the builder once. Checked against a scratch store and config (no port, no real server, no model call, no network):

  1  detect     each kind of gap, and what is no gap: a negated wait, an "or", several items, another session's step, the owner's step, a held item, an item that already names the wait
  2  findings   the wait-end finding names the line and what to say; the settle window; modes fix | ask | off; the event-missing finding goes to the builder
  3  fix        the pass sets `after`, an event wait (pull request, machine), an anchor wait, a step proof, a backstop day: stored waiting, the mover as mover, History, one message
  4  send back  clear_after, clear_wait and step_proof "none" are the mover's no: the server leaves that line alone, a changed line is a new fact
  5  never      nothing closed, no ask written, an item the owner moves or a front agent's item is left alone, at most ten fixes a pass, a second pass changes nothing
  6  after      a line the server fixed is not asked about again once the wait ended; a stored day that is no date is no backstop; a refused gate leaves the anchors list as it was;
             the facts are built once per pass; an odd or missing [audit] key reads as the default
  7  handled     a line the server fixed or the mover sent back does not hide a new waiting line; one item's failure is skipped; a project-wide anchor; the backstop guard
  8  whole step  a handled step is its whole text (a new continuation line or an edited first line is new); an item line stays handled when its target closes; broad words of other lines stay
  9  same step   a handled step stays handled when the facts read it differently later (a bare #n no longer anchored, a machine with no fleet view): one key, the step's hash
  10 unwoken     a waiting item nothing wakes (needs external with a bare ask_by and no wait_kind, relay-like and anchor-like; no date at all; an end date nobody reads) is a wait-end finding whose fix line, written as
                 it stands, repairs it; the neighbors something does wake stay quiet; a date that passed a day ago is asked about, never one of today; an item the owner moves is routed as asking nothing of him

    tests/run-suite wait_passes        -> exit 0 / 1"""
    import datetime as dt, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    tmp = _scratch.mkdtemp(prefix="waitend-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-echo-main")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now = time.time()
    DAY, HOUR = 86400.0, 3600.0
    ZONE_OFFSET = 4 * HOUR
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("9000"); (T / "store/anchors.json").write_text("{}")
    OLD = now - 3 * HOUR                          # an item last written three hours ago: past the settle window
    DESC = "- A thing, finished when it works"
    def item(i, nxt, mover="team-back", status="open", updated=None, picker=None, **meta):
        if picker: meta["mover"] = picker      # the stored mover of a wait: who picks it up when it ends (`mover` here is the session in needs)
        up = OLD if updated is None else updated
        d = {"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": up, "written_at": up, "written_by": mover,
             "state_updated": up, "confirmed": up,
             "metadata": {"owner": U["home-front"], "project": "projects/alpha", "state": "doing", "needs": [mover], "next": nxt, **meta}}
        (T / f"store/g/{i}.json").write_text(json.dumps(d))
        return f"g{i}", d
    def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
    mt = lambda i: rd(i)["metadata"]
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR; from stackshot.model import model as MODEL; from stackshot.waits import server_fixes as SF; from stackshot.waits import wait_end as WE; from stackshot.core import config as CFG; from stackshot.waits import watchers as WATCH
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.service import wait_gates as wait_gates_svc, released as released_svc
    from stackshot.service import update as _update_svc
    from stackshot.web.tools import update as _wt_update
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import event_waits as evwaits_svc
    from stackshot.service import telling
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.front_sender = lambda who: False
    wait_gates_svc._evwait_preread = lambda kind, phrase: None                       # no GitHub call
    released_svc._own_repo = lambda: "acme/widgets"
    BOXES = {"hp-box": ("hp-box", {}), "hp-up": ("hp-up", {"puller": time.time()})}
    evwaits_svc.evw_boxes = lambda: dict(BOXES)
    from stackshot.fleet import liveness as LV
    LV.puller_online = lambda rec: bool(rec)
    BACK = "team-back"
    log = lambda i: [e["text"] for e in ((mt(i).get("stall") or {}).get("log") or [])]
    ROLES = {"team-back": {"role": "background"}, "home-other": {"role": "background"}, "home-front": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env(**kw): return AR.Env(roles=ROLES, fallback=lambda p: "home-front", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None,
                                 pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}}, **kw)
    FIXING = dict(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=_wait_fixes_svc._wait_end_facts)
    def wipe(): (T / "state/audit/filing.json").unlink(missing_ok=True); sent.clear()
    def cats(findings, cat): return sorted(re.sub(r"\D", "", f["id"]) for f in findings if f["category"] == cat)
    def store_items(): return {f"g{p.stem}": json.loads(p.read_text()) for p in (T / "store/g").glob("*.json")}

    # ================================================================ 1. detect
    FACTS = WE.Facts(machines={"hp-box": "hp-box", "hp-up": "hp-up"}, online=frozenset({"hp-up"}), own_repo="acme/widgets", released=frozenset(),
                     item_prs=lambda gid: (), item_anchors=lambda gid: (), anchor_url=lambda u: u.startswith("https://github.com/"))
    OPEN = {"board#" "812": "g812", "board#" "813": "g813"}
    def gaps(nxt, mover="team-back", state="alive", **meta):
        i = 8001
        _gid, d = item(i, nxt, mover, **meta)
        return WE.item_gaps("g8001", d["metadata"], mover, state, FACTS, lambda ref: OPEN.get(ref, ""), lambda a, b: a == b, now)
    g = gaps("team-back: wait for board#" "812 to close, then write the summary")
    check("1 an open item the line waits for, named in no after: an after fix", len(g) == 1 and g[0].kind == WE.ITEM and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"], g)
    g = gaps("team-back: wait for board#" "812 to close, then write the summary", after=["g812"])
    check("1 …an item that already names it in after is no gap", g == [], g)
    g = gaps("team-back: wait for board#" "812 or board#" "813 to close")
    check("1 …an alternative is a question, not a fix", len(g) == 1 and g[0].kind == WE.ITEM and g[0].plan == {} and "alternative" in g[0].evidence, g)
    g = gaps("team-back: wait for board#" "812 and board#" "813 to close")
    check("1 …two items are a question", len(g) == 1 and g[0].plan == {} and "several" in g[0].evidence, g)
    g = gaps("team-back: write the notes\nteam-back: wait for board#" "812 to close")
    check("1 …a line among other open work is a question (an item waits only wholly)", len(g) == 1 and g[0].plan == {} and "other work" in g[0].evidence, g)
    g = gaps("team-back: wait for board#" "999 to close")
    check("1 …a closed or unknown item is nothing to wait for", g == [], g)
    g = gaps("home-other: wait for board#" "812 to close")
    check("1 …another session's step is not read", g == [], g)
    g = gaps(f"{_own_members.first_name()}: wait for board#" "812 to close")
    check("1 …nor is the owner's", g == [], g)
    g = gaps("team-back: do not wait for board#" "812 to close; write the summary now")
    check("1 …a negated wait is no wait", g == [], g)
    g = gaps("team-back: wait for board#" "812 to close", hold=True)
    check("1 …a held item is never touched", g == [], g)
    g = gaps("team-back: once other/repo#7 is merged, write the summary")
    check("1 pull request: the line is the item's only step, so an event wait pr_merged on the repository named", len(g) == 1 and g[0].kind == WE.PR and g[0].plan.get("op") == "event" and g[0].plan["phrase"] == "pr_merged other/repo#7", g)
    g = gaps("team-back: wait for acme/widgets#7 to be released")
    check("1 …an own-repository release is pr_released", len(g) == 1 and g[0].plan.get("phrase") == "pr_released acme/widgets#7", g)
    g = gaps("team-back: wait for other/repo#7 to be released")
    check("1 …a repository release.sh does not release is waited on for its merge", len(g) == 1 and g[0].plan.get("phrase") == "pr_merged other/repo#7", g)
    g = gaps("team-back: write the notes\nteam-back: wait for other/repo#7 to merge")
    check("1 …a pure wait step among other work gets a step proof, not an item wait", len(g) == 1 and g[0].plan.get("op") == "proof" and g[0].plan["proof"] == "pr_merged other/repo#7" and g[0].plan["pos"] == 2, g)
    g = gaps("team-back: wait for #7 to merge")
    check("1 …a bare #n the item is not anchored to is a question naming the form", len(g) == 1 and g[0].plan == {} and "owner/repo#7" in g[0].evidence, g)
    g = gaps("team-back: wait for other/repo#7 and other/repo#8 to merge")
    check("1 …two pull requests are a question", len(g) == 1 and g[0].plan == {}, g)
    g = gaps("team-back: wait for other/repo#7")
    check("1 …a pull request with no merge or release word is no gap (the line may wait for anything about it)", g == [], g)
    g = gaps("team-back: wait for other/repo#7 to be merged and released")
    check("1 …one that names both is a question: which one ends the wait is the mover's to say", len(g) == 1 and g[0].plan == {} and "whether" in g[0].evidence, g)
    g = gaps("team-back: wait for hp-box to come back online")
    check("1 machine: a box_online event wait on the fleet name", len(g) == 1 and g[0].kind == WE.BOX and g[0].plan.get("phrase") == "box_online hp-box", g)
    g = gaps("team-back: wait for hp-up to come back online")
    check("1 …a machine online now: the wait has already ended, a question and no fix", len(g) == 1 and g[0].plan == {} and "already ended" in g[0].evidence, g)
    g = gaps("team-back: wait for hp-nope-1 to come back online")
    check("1 …a machine the server does not know is a question that lists the machines", len(g) == 1 and g[0].plan == {} and "hp-box" in g[0].evidence, g)
    g = gaps("team-back: wait for the reply in https://github.com/acme/widgets/issues/5")
    check("1 link: an anchor wait on the link", len(g) == 1 and g[0].kind == WE.URL and g[0].plan.get("op") == "anchor" and g[0].plan["url"].endswith("/issues/5"), g)
    g = gaps("team-back: ship PR #7")
    check("1 delivery: a step that is only `ship PR #7` gets its proof", len(g) == 1 and g[0].kind == WE.DELIVERY and g[0].plan == {"op": "proof", "proof": "pr_released acme/widgets#7", "pos": 1}, g)
    g = gaps("team-back: ship PR #7 and then tell the users about it")
    check("1 …a delivery inside a longer step is a question", len(g) == 1 and g[0].kind == WE.DELIVERY and g[0].plan == {}, g)
    g = gaps("team-back: wait for the nightly run to finish")
    check("1 an event no type reports: a gap of the event kind, never a fix", len(g) == 1 and g[0].kind == WE.EVENT and g[0].plan == {} and "scheduled job" in g[0].cls, g)
    g = gaps("team-back: write the summary")
    check("1 a step that waits for nothing is no gap", g == [], g)
    w = gaps("x", state="waiting", wait_kind="event", wait_event="pr_merged other/repo#7", mover="team-back", needs=[])
    check("1 a stored event wait with no backstop gets a backstop day", len(w) == 1 and w[0].kind == WE.STORED and w[0].plan == {"op": "backstop"}, w)
    w = gaps("x", state="waiting", wait_kind="event", wait_event="pr_merged other/repo#7", mover="team-back", until="2099-01-01", needs=[])
    check("1 …a stored event wait whose until is its backstop has none to fix (the wait's end date is read from until, not only from ask_by and wake)", w == [], w)
    w = gaps("x", state="waiting", wait_kind="event", wait_event="pr_merged other/repo#7", mover="team-back", until="someday", needs=[])
    check("1 …an until that is no date is no backstop: the stored event wait is asked for one", len(w) == 1 and w[0].plan == {"op": "backstop"}, w)
    w = gaps("x", state="waiting", wait_kind="event", wait_event="nonsense words", mover="team-back", ask_by="2099-01-01", needs=[])
    check("1 …a stored event the server cannot read is a question", len(w) == 1 and w[0].plan == {}, w)
    w = gaps("x", state="waiting", wait_kind="event", wait_event="job_run nightly", mover="team-back", ask_by="2099-01-01", needs=[])
    check("1 …a stored job_run wait (no type reports it) goes to the builder", len(w) == 1 and w[0].kind == WE.EVENT, w)
    check("1 tokens: a changed line is a new token, a kind is read back from it", WE.token("item", "a1", "team-back: wait for board#" "1") != WE.token("item", "a1", "team-back: wait for board#" "1 to close") and WE.kind_of_token(WE.token("pr", "x#1", "t")) == "pr")

    # ================================================================ 2. findings
    item(9101, "team-back: wait for board#" "9102 to close, then write the summary")
    item(9102, "home-other: build the thing")
    S = {"g9101": rd(9101), "g9102": rd(9102)}
    fs, _fl = AC.filing_findings(S, {}, now, env())
    w101 = [f for f in fs if f["category"] == "wait-end" and f["id"].endswith("9101")]
    check("2 the wait-end finding names the line, what is missing and what to say", len(w101) == 1 and "waits for" in w101[0]["detail"] and "no `after`" in w101[0]["detail"] and "after=" in w101[0]["fix"], fs)
    check("2 …and replaces the generic reads-as-wait finding for the same line", not [f for f in fs if f["category"] == "reads-as-wait" and f["id"].endswith("9101")], fs)
    fresh = {"g9101": rd(9101)}; fresh["g9101"]["updated"] = fresh["g9101"]["written_at"] = fresh["g9101"]["state_updated"] = now - 600
    fs, _fl = AC.filing_findings({**S, **fresh}, {}, now, env())
    check("2 a mover still at work on its next (written ten minutes ago) is left alone before the pass fixes anything", not [f for f in fs if f["category"] == "wait-end"], fs)
    orig_mode = CFG.audit_wait_end
    try:
        CFG.audit_wait_end = lambda: "ask"
        fs, _fl = AC.filing_findings({**S, **fresh}, {}, now, env())
        check("2 [audit] wait_end = ask: the question goes at once, as a finding with no fix", len([f for f in fs if f["category"] == "wait-end"]) == 1 and not [f for f in fs if f.get("gap")], fs)
        CFG.audit_wait_end = lambda: "off"
        fs, _fl = AC.filing_findings(S, {}, now, env())
        check("2 [audit] wait_end = off: the rule finds nothing", not [f for f in fs if f["category"] in ("wait-end", "event-missing")], fs)
    finally:
        CFG.audit_wait_end = orig_mode
    item(9103, "team-back: wait for the nightly run to finish and then report")
    fs, _fl = AC.filing_findings({"g9103": rd(9103)}, {}, now, env())
    em = [f for f in fs if f["category"] == "event-missing"]
    check("2 an event no type reports: an event-missing finding for the builder, and no wait-end question to the mover", len(em) == 1 and em[0].get("to") == CFG.audit_builder() and "event type" in em[0]["fix"] and not [f for f in fs if f["category"] == "wait-end"], fs)
    wipe()
    r = AR.filing_pass(now=now, items={"g9103": rd(9103)}, anchors={}, env=env())
    n_sent = len([m for m in sent if m[0] == CFG.audit_builder() and "event-missing" in m[1]])
    r = AR.filing_pass(now=now + 12 * HOUR, items={"g9103": rd(9103)}, anchors={}, env=env())
    r = AR.filing_pass(now=now + 40 * HOUR, items={"g9103": rd(9103)}, anchors={}, env=env())
    check("2 …it is sent to the builder once and never repeated or escalated", n_sent == 1 and len([m for m in sent if m[0] == CFG.audit_builder() and "event-missing" in m[1]]) == 1, [(m[0], m[1][:100]) for m in sent])
    check("2 nothing is set on the item and the pass writes nothing for it", "after" not in mt(9103) and mt(9103).get("state") == "doing" and not log(9103), mt(9103))

    # ================================================================ 3. fix: the pass sets the wait
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9201, "team-back: wait for board#" "9202 to close, then write the summary")
    item(9202, "home-other: build the thing")
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    m = mt(9201)
    check("3 after: the pass sets after on the item it waits for", m.get("after") == ["g9202"], m)
    check("3 …the item waits on an item's close, with the picker stored as mover and no old key", MODEL.derive(rd(9201)).state == MODEL.WAITING and m.get("mover") == BACK and m.get("wait_kind") == "item", m)
    check("3 …a backstop day is set (now plus cap_days), and the stored phase is waiting on an item", bool(ab_(m)) and (m.get("phase"), m.get("waits_on")) == ("waiting", "item"), m)
    check("3 …History has one line saying what was set and how to send it back", len(log(9201)) == 1 and "after=" in log(9201)[0] and "clear_after" in log(9201)[0], log(9201))
    check("3 …the fix is recorded, and the wait-end finding is not sent (the message is the audit's retired)", any(SF.mark_tokens(m, SF.WAIT_END)) and not [x for x in sent if "· wait-end ·" in x[1]], (m.get(SF.MARK), sent))
    check("3 …one fyi message to the mover names the item and the way back", len([x for x in sent if x[0] == BACK]) == 1 and sent[0][2] is True and "clear_after" in sent[0][1] and "9201" in sent[0][1], sent)
    check("3 …the record says what the pass did", [re.sub(r"\D", "", x) for x in r.get("wait_end", {}).get("fixed", [])] == ["9201"], r)
    check("3 …nothing closed and no ask written", rd(9201)["status"] == "open" and not mt(9201).get("ask") and not mt(9201).get("needs") == ["decision"], mt(9201))
    sent.clear()
    r = AR.filing_pass(now=now + 600, items=store_items(), anchors={}, env=env(**FIXING))
    check("3 a second pass changes nothing and sends nothing about it", r["fresh"] == 0 and not [x for x in sent if x[0] == BACK] and len(log(9201)) == 1 and not r["wait_end"]["fixed"], (r, sent))

    item(9211, "team-back: wait for other/repo#7 to be merged, then write the summary")
    item(9212, "team-back: wait for hp-box to come back online")
    item(9213, "team-back: wait for the reply in https://github.com/acme/widgets/issues/5")
    item(9214, "team-back: write the notes\nteam-back: wait for other/repo#8 to merge")
    item(9215, "team-back: ship PR #9")
    item(9216, "x", needs=[], wait_kind="event", wait_event="pr_merged other/repo#7", picker=BACK, state=None)
    for i in (9211, 9212, 9213, 9214, 9215, 9216):
        mt_ = rd(i); mt_["metadata"].pop("state", None) if i == 9216 else None; (T / f"store/g/{i}.json").write_text(json.dumps(mt_))
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    check("3 pull request: an event wait pr_merged on the pull request, picker stored as mover", mt(9211).get("wait_kind") == "event" and mt(9211).get("wait_event") == "pr_merged other/repo#7" and mt(9211).get("mover") == BACK and MODEL.derive(rd(9211)).state == MODEL.WAITING, mt(9211))
    check("3 machine: a box_online event wait", mt(9212).get("wait_kind") == "event" and mt(9212).get("wait_event") == "box_online hp-box", mt(9212))
    check("3 link: an anchor wait, with the link added to the anchors scoped to the item", mt(9213).get("wait_kind") == "anchor" and mt(9213).get("wait_anchor", "").endswith("/issues/5")
          and any(e["url"].endswith("/issues/5") and "g9213" in (e.get("items") or []) for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])), (mt(9213), (T / "store/anchors.json").read_text()))
    check("3 step proof: the step carries its proof and the item stays alive", list((mt(9214).get("step_proof") or {}).values()) == ["pr_merged other/repo#8"] and MODEL.derive(rd(9214)).state == MODEL.ALIVE, mt(9214))
    check("3 delivery: a step that is only `ship PR #9` gets its proof", list((mt(9215).get("step_proof") or {}).values()) == ["pr_released acme/widgets#9"], mt(9215))
    check("3 a stored event wait with no backstop gets one", bool(ab_(mt(9216))) and mt(9216).get("wait_event") == "pr_merged other/repo#7" and len(log(9216)) == 1 and "backstop" in log(9216)[0], (mt(9216), log(9216)))
    check("3 each fix has a History line and a record", all(len(log(i)) == 1 and SF.mark_tokens(mt(i), SF.WAIT_END) for i in (9211, 9212, 9213, 9214, 9215, 9216)), [(i, log(i)) for i in (9211, 9212, 9213, 9214, 9215, 9216)])
    check("3 …the mover gets one message for all the items", len([x for x in sent if x[0] == BACK]) == 1 and all(str(i) in sent[0][1] for i in (9211, 9212, 9213, 9214, 9215, 9216)), sent)

    # ================================================================ 4. send back
    sent.clear()
    _update_svc._update("g9201", sender=BACK, clear_after=True, clear_wait=True, mover=BACK)
    check("4 clear_after sends the server's after back: the line is recorded as declined and no longer marked", not mt(9201).get("after") and any(SF.declined(mt(9201), SF.WAIT_END, t) for t in [WE.token("item", "board#" "9202", "team-back: wait for board#" "9202 to close, then write the summary")] + list((mt(9201).get(SF.DECLINED) or {}).get(SF.WAIT_END, []))) and not SF.mark_tokens(mt(9201), SF.WAIT_END), mt(9201))
    fix_len = len(log(9201))
    r = AR.filing_pass(now=now + 900, items=store_items(), anchors={}, env=env(**FIXING))
    check("4 …the next pass leaves that line alone and asks nothing about it", not mt(9201).get("after") and len(log(9201)) == fix_len and not [x for x in sent if "9201" in x[1] and "wait-end" in x[1]], (mt(9201), sent))
    d9201 = rd(9201); d9201["metadata"]["next"] = "team-back: wait for board#" "9202 to close, then write the final summary"; (T / "store/g/9201.json").write_text(json.dumps(d9201))      # a legacy line: a write of this shape is refused now
    r = AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(**FIXING))
    check("4 …a changed line is a new fact: the server sets the wait again", mt(9201).get("after") == ["g9202"], mt(9201))
    _update_svc._update("g9212", sender=BACK, clear_wait=True, mover=BACK)
    check("4 clear_wait sends a server-set event wait back: declined, wait gone", not mt(9212).get("wait_kind") and any(t.startswith("box:") for t in (mt(9212).get(SF.DECLINED) or {}).get(SF.WAIT_END, [])), mt(9212))
    r = AR.filing_pass(now=now + 900, items=store_items(), anchors={}, env=env(**FIXING))
    check("4 …and is not set again", not mt(9212).get("wait_kind"), mt(9212))
    _update_svc._update("g9215", sender=BACK, step_proof=[{"step": 1, "proof": "none"}])
    check("4 step_proof none sends a server-set proof back: no proof, declined", not mt(9215).get("step_proof") and any(t.startswith("delivery:") for t in (mt(9215).get(SF.DECLINED) or {}).get(SF.WAIT_END, [])), mt(9215))
    r = AR.filing_pass(now=now + 900, items=store_items(), anchors={}, env=env(**FIXING))
    check("4 …and is not set again", not mt(9215).get("step_proof"), mt(9215))

    # ================================================================ 5. never
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9301, f"{_own_members.first_name()}: wait for board#" "9302 to close", mover=_own_members.first_name(), needs=[_own_members.first_name()])
    item(9302, "home-other: build the thing")
    item(9303, "home-front: wait for board#" "9302 to close", mover="home-front", needs=["home-front"])
    item(9304, "team-back: wait for board#" "9302 to close", hold=True, wake=(dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).strftime("%Y-%m-%d"))
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    check("5 an item the owner moves, a front agent's item and a held item are not touched", all(not mt(i).get("after") and not log(i) for i in (9301, 9303, 9304)), [(i, mt(i)) for i in (9301, 9303, 9304)])
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9400, "home-other: build the thing")
    for k in range(12):
        item(9410 + k, "team-back: wait for board#" "9400 to close, then report")
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    done = [k for k in range(12) if mt(9410 + k).get("after")]
    check("5 at most ten fixes a pass", len(done) == WE.FIX_CAP and len(r["wait_end"]["fixed"]) == WE.FIX_CAP, (len(done), r.get("wait_end")))
    r = AR.filing_pass(now=now + 600, items=store_items(), anchors={}, env=env(**FIXING))
    check("5 …the rest wait for the next pass", len([k for k in range(12) if mt(9410 + k).get("after")]) == 12, [k for k in range(12) if mt(9410 + k).get("after")])
    check("5 a fix closes nothing and writes no ask on any item", all(rd(9410 + k)["status"] == "open" and not mt(9410 + k).get("ask") for k in range(12)))
    try:
        CFG.audit_wait_end = lambda: "ask"
        for p in (T / "store/g").glob("*.json"): p.unlink()
        item(9501, "team-back: wait for board#" "9502 to close, then report"); item(9502, "home-other: build the thing")
        wipe()
        r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
        check("5 [audit] wait_end = ask: the question is sent and nothing is set", not mt(9501).get("after") and [x for x in sent if "wait-end" in x[1] and x[0] == BACK], (mt(9501), sent))
    finally:
        CFG.audit_wait_end = orig_mode

    # ================================================================ 6. after the fix, a stored day that is no date, a refused gate, one set of facts, an odd key
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9601, "team-back: wait for other/repo#31 to be merged, then write the summary")
    before = rd(9601)
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    fixed = rd(9601)
    check("6 setup: the pass set an event wait on the pull request and marked the line", mt(9601).get("wait_event") == "pr_merged other/repo#31" and SF.mark_tokens(mt(9601), SF.WAIT_END), mt(9601))
    back_alive = json.loads(json.dumps(before)); back_alive["metadata"][SF.MARK] = fixed["metadata"][SF.MARK]; back_alive["metadata"]["next"] = fixed["metadata"]["next"]
    (T / "store/g/9601.json").write_text(json.dumps(back_alive))             # the wait ended (the pull request merged): alive again, the same open line, the server's mark kept
    check("6 …the wait ended: the item is alive again with the line unchanged", MODEL.derive(rd(9601)).state == MODEL.ALIVE and mt(9601)["next"] == before["metadata"]["next"], mt(9601))
    wipe()
    fs, _fl = AC.filing_findings(store_items(), {}, now + 4 * HOUR, env(**FIXING))
    check("6 a line the server already fixed is no gap when the item is alive again: no wait-end finding", not [f for f in fs if f["category"] in ("wait-end", "event-missing")], fs)
    r1 = AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(**FIXING))
    r2 = AR.filing_pass(now=now + 16 * HOUR, items=store_items(), anchors={}, env=env(**FIXING))
    check("6 …two passes later still no question to the mover or the builder, and nothing changed on the item", not [x for x in sent if "9601" in x[1]] and not r1["wait_end"]["fixed"] and not r2["wait_end"]["fixed"]
          and not mt(9601).get("wait_kind") and not log(9601), (sent, r1.get("wait_end"), r2.get("wait_end")))
    d = rd(9601); d["metadata"]["next"] = "team-back: wait for other/repo#32 to be merged, then write the summary"; (T / "store/g/9601.json").write_text(json.dumps(d))
    fs, _fl = AC.filing_findings(store_items(), {}, now + 4 * HOUR, env(**FIXING))
    check("6 …a changed line is a new fact: it is a gap again", [f["category"] for f in fs if f["id"].endswith("9601")].count("wait-end") == 1, fs)

    for p in (T / "store/g").glob("*.json"): p.unlink()
    ISO = re.compile(r"^\d{4}-\d\d-\d\d")
    item(9611, "x", needs=[], wait_kind="event", wait_event="pr_merged other/repo#7", picker=BACK, ask_by="nonsense")
    d = rd(9611); d["metadata"].pop("state", None); (T / "store/g/9611.json").write_text(json.dumps(d))
    item(9612, "team-back: wait for board#" "9613 to close, then report", wake="sometime")
    item(9613, "home-other: build the thing")
    item(9614, "team-back: wait for the reply in https://github.com/acme/widgets/issues/9", wake="whenever")
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    check("6 a stored ask_by that is no date is no backstop: the pass writes a real day and says so", ISO.match(str(ab_(mt(9611)))) and len(log(9611)) == 1 and ab_(mt(9611)) in log(9611)[0], (mt(9611), log(9611)))
    check("6 …an item wait set beside a wake that is no date gets a real backstop day", mt(9612).get("after") == ["g9613"] and ISO.match(str(ab_(mt(9612)))), mt(9612))
    check("6 …an anchor wait too", mt(9614).get("wait_kind") == "anchor" and ISO.match(str(ab_(mt(9614)))), mt(9614))
    check("6 …and none of them is left as a wait nothing can end", all(WATCH.can_end(mt(i)) for i in (9611, 9612, 9614)), [mt(i) for i in (9611, 9612, 9614)])
    item(9615, "x", needs=[], wait_kind="event", wait_event="pr_merged other/repo#7", picker=BACK, wake="2099-01-01")
    d = rd(9615); d["metadata"].pop("state", None); (T / "store/g/9615.json").write_text(json.dumps(d))
    wipe()
    r = AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(**FIXING))
    check("6 a wake that is a date is the backstop as it stands (nothing to fix)", wk_(mt(9615)) == "2099-01-01" and not ab_(mt(9615)) and not log(9615), mt(9615))

    for p in (T / "store/g").glob("*.json"): p.unlink()
    GONE = time.strftime("%Y-%m-%d", time.gmtime(now - 26 * DAY))
    item(9616, "team-back: wait for board#" "9617 to close, then report", ask_by=GONE)
    item(9617, "home-other: build the thing")
    item(9618, "team-back: wait for the reply in https://github.com/acme/widgets/issues/11", wake=GONE)
    item(9619, "team-back: wait for other/repo#9 to be merged, then write the summary", ask_by=GONE, wake=GONE)
    item(9620, "team-back: wait for board#" "9617 to close, then report", ask_by="2099-01-01")
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    for i, kind in ((9616, "item"), (9618, "anchor"), (9619, "event")):
        m = mt(i)
        check(f"6 a passed ask_by or wake is no backstop for the wait the pass sets ({kind}): the cap day takes its place and the old date goes", m.get("wait_kind") == kind and str(_WT.stored_until(m)) > GONE
              and (WATCH.backstop_epoch(m) or 0) > now and not m.get("ask_by") and not m.get("wake"), m)
        check(f"6 …History names the new day, and the wait has not ended as it was set ({kind})", len(log(i)) == 1 and str(_WT.stored_until(m)) in log(i)[0] and GONE not in log(i)[0] and not WATCH.due(rd(i), now, ["g9617"]), (log(i), m))
    check("6 an ask_by still to come is the backstop as it stands", mt(9620).get("wait_kind") == "item" and mt(9620).get("ask_by") == "2099-01-01" and not _WT.stored_until(mt(9620)), mt(9620))

    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9621, "team-back: wait for the reply in https://github.com/acme/widgets/issues/21")
    anchors_before = (T / "store/anchors.json").read_text()
    real_wow = wait_gates_svc._watch_on_write
    def refusing(*a, **k): raise ToolError("Refused: the wait is refused by a later gate")
    wait_gates_svc._watch_on_write = refusing
    # the anchors lock: the anchor wait reads, adds and saves the list in one hold of it, and a refused gate's undo reads and saves it in one hold too (the item lock is held all the while: item, then anchors)
    from stackshot.core import xlock as _xl
    from stackshot.anchors import anchors as _ANC
    EV, GEN = [], [0]
    real_acq, real_load, real_add, real_save = _xl.XLock.acquire, _ANC.load, _ANC.add, _ANC.save
    def acq_rec(self, *a, **k):
        got = real_acq(self, *a, **k)
        if got and self.name == "anchors": GEN[0] += 1
        return got
    def noting(name, real):
        def f(*a, **k):
            EV.append((name, _xl.holds("anchors"), _xl.holds("item"), GEN[0])); return real(*a, **k)
        return f
    def hold_problems():
        """Every save of the anchors file was made with the anchors lock and the item lock held, and in the same hold as the load before it (the read, the change and the save are one hold)."""
        bad = []
        for i, (name, held, item_held, gen) in enumerate(EV):
            if name == "save":
                before = [e for e in EV[:i] if e[0] == "load"]
                if not (held and item_held and before and before[-1][1] and before[-1][3] == gen): bad.append((i, EV[max(0, i - 2):i + 1]))
            if name == "add" and not (held and item_held): bad.append((i, EV[i]))
        return bad
    def recording(run):
        EV.clear(); _xl.XLock.acquire, _ANC.load, _ANC.add, _ANC.save = acq_rec, noting("load", real_load), noting("add", real_add), noting("save", real_save)
        try: return run()
        finally: _xl.XLock.acquire, _ANC.load, _ANC.add, _ANC.save = real_acq, real_load, real_add, real_save
    try:
        wipe()
        r = recording(lambda: AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING)))
    finally:
        wait_gates_svc._watch_on_write = real_wow
    refused_ev = list(EV)
    check("6 a gate that refuses after the anchor was added leaves the item as it was", not mt(9621).get("wait_kind") and not mt(9621).get("wait_anchor") and not log(9621) and not SF.mark_tokens(mt(9621), SF.WAIT_END), mt(9621))
    check("6 …and the anchors list as it was", json.loads((T / "store/anchors.json").read_text()) == json.loads(anchors_before), (T / "store/anchors.json").read_text())
    check("6 …the add and its undo are two saves of the anchors file, each made with the anchors lock held after the item lock, and each in the one hold with its load (a dropped lock fails here)",
          [e[0] for e in refused_ev].count("save") == 2 and [e[0] for e in refused_ev].count("add") == 1 and not hold_problems(), (refused_ev, hold_problems()))
    wipe()
    r = recording(lambda: AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(**FIXING)))
    check("6 …and with the gate working the add is one save, made with the anchors lock held after the item lock, in one hold with its load", [e[0] for e in EV].count("save") == 1 and [e[0] for e in EV].count("add") == 1 and not hold_problems(), (list(EV), hold_problems()))
    check("6 …and with the gate working the same pass sets the wait and the anchor", mt(9621).get("wait_kind") == "anchor"
          and any(e["url"].endswith("/issues/21") for e in json.loads((T / "store/anchors.json").read_text()).get("projects/alpha", [])), (mt(9621), (T / "store/anchors.json").read_text()))

    # the facts are built once per pass, and a pull request lookup is made only for a line that names one
    for p in (T / "store/g").glob("*.json"): p.unlink()
    for k in range(6):
        item(9630 + k, "team-back: write the notes, then report" if k % 2 else "team-back: wait for board#" "9640 to close, then report")
    item(9640, "home-other: build the thing"); item(9641, "team-back: wait for other/repo#41 to be merged")
    calls = {"facts": 0, "prs": 0}
    def counting_facts():
        calls["facts"] += 1
        f = _wait_fixes_svc._wait_end_facts()
        def prs(gid): calls["prs"] += 1; return f.item_prs(gid)
        return WE.Facts(machines=f.machines, online=f.online, own_repo=f.own_repo, released=f.released, item_prs=prs, item_anchors=f.item_anchors, anchor_url=f.anchor_url)
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=counting_facts))
    check("6 filing_findings builds the facts once for all the open items", calls["facts"] == 1, calls)
    check("6 …and asks for the pull requests an item is anchored to only for the one line that names a bare or foreign pull request", calls["prs"] <= 1, calls)
    def failing_facts(): raise RuntimeError("fleet view unreadable")
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=failing_facts))
    check("6 …facts that cannot be read leave the rule reading the items themselves, not the whole pass failing", [f for f in fs if f["category"] == "wait-end"], fs)

    # an odd or missing [audit] key reads as the default
    real_get = CFG.get
    def with_audit(**vals):
        def get(sect, key=None, *a, **k):
            if sect == "audit" and key in vals: return vals[key]
            return real_get(sect, key, *a, **k)
        return get
    try:
        for odd in (None, "", 5, True, ["fix"], "BOGUS", " Off "):
            CFG.get = with_audit(wait_end=odd)
            want = "off" if odd == " Off " else "fix"
            if CFG.audit_wait_end() != want: check(f"6 [audit] wait_end = {odd!r} reads as {want}", False, CFG.audit_wait_end())
        check("6 [audit] wait_end: missing, empty, a number, a boolean, a list or an unknown word read as fix; the mode word is case and space blind", True)
        for odd, want in ((None, 60.0), ("", 60.0), (True, 60.0), ("x", 60.0), (-3, 60.0), ("30", 30.0), (0, 0.0), (float("nan"), 60.0)):
            CFG.get = with_audit(wait_end_settle_minutes=odd)
            if CFG.audit_wait_end_settle_minutes() != want: check(f"6 [audit] wait_end_settle_minutes = {odd!r} reads as {want}", False, CFG.audit_wait_end_settle_minutes())
        check("6 [audit] wait_end_settle_minutes: missing, empty, a boolean, a word, a negative number or NaN read as 60; a number or numeric text as given", True)
        CFG.get = with_audit(wait_end="BOGUS", wait_end_settle_minutes="x")
        item(9650, "team-back: wait for board#" "9651 to close, then report"); item(9651, "home-other: build the thing")
        fs, _fl = AC.filing_findings({"g9650": rd(9650), "g9651": rd(9651)}, {}, now, env())
        check("6 …and a pass with both odd still finds the gap", len([f for f in fs if f["category"] == "wait-end"]) == 1, fs)
    finally:
        CFG.get = real_get

    # ================================================================ 7. a handled line does not hide a new one; one item's failure; a project-wide anchor; the backstop guard
    for p in (T / "store/g").glob("*.json"): p.unlink()
    PR_LINE = "team-back: wait for other/repo#31 to be merged, then write the summary"
    VENDOR = "team-back: wait for the vendor to answer, then reply"
    item(9701, PR_LINE + "\n" + VENDOR)
    item(9702, VENDOR)
    item(9703, PR_LINE)
    fs, _fl = AC.filing_findings({"g9701": rd(9701)}, {}, now, env(**FIXING))
    first = [f for f in fs if f["category"] == "wait-end"]
    check("7 setup: the pull request line is a wait-end gap, and the vendor line (a kind the rule has no fix for) reads as a wait", len(first) == 1 and "other/repo#31" in first[0]["detail"]
          and any(f["category"] == "reads-as-wait" and "vendor" in f["detail"] for f in fs), fs)
    check("7 …the generic finding speaks only of the vendor line while the rule words the other", not any(f["category"] == "reads-as-wait" and "other/repo#31" in f["detail"] for f in fs), fs)
    tokens = [g.token for g in WE.item_gaps("g9701", mt(9701), "team-back", "alive", _wait_fixes_svc._wait_end_facts(), lambda ref: "", lambda a, b: a == b, now)]
    check("7 setup: one token for the pull request line", len(tokens) == 1, tokens)
    d = rd(9701); SF.mark(d["metadata"], SF.WAIT_END, tokens[0]); (T / "store/g/9701.json").write_text(json.dumps(d))        # the server fixed that line (the wait since ended)
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    mine = [f for f in fs if f["id"].endswith("9701")]
    check("7 a line the server fixed and a new unrelated waiting line: the new line still gets reads-as-wait", [f["category"] for f in mine] == ["reads-as-wait"] and "vendor" in mine[0]["detail"], mine)
    check("7 …and nothing is said of the handled line", not any("other/repo#31" in f["detail"] for f in mine), mine)
    d = rd(9701); d["metadata"].pop(SF.MARK); SF.decline(d["metadata"], SF.WAIT_END, tokens[0]); (T / "store/g/9701.json").write_text(json.dumps(d))
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    mine = [f for f in fs if f["id"].endswith("9701")]
    check("7 a line the mover sent back is handled the same way", [f["category"] for f in mine] == ["reads-as-wait"] and "vendor" in mine[0]["detail"], mine)
    check("7 the vendor line alone is a reads-as-wait finding", [f["category"] for f in fs if f["id"].endswith("9702")] == ["reads-as-wait"], fs)
    d = rd(9703); SF.mark(d["metadata"], SF.WAIT_END, WE.item_gaps("g9703", mt(9703), "team-back", "alive", _wait_fixes_svc._wait_end_facts(), lambda ref: "", lambda a, b: a == b, now)[0].token)
    (T / "store/g/9703.json").write_text(json.dumps(d))
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    check("7 the handled line alone gives nothing", not [f for f in fs if f["id"].endswith("9703")], fs)

    # one item's failure is skipped, the rest of the pass goes on
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9711, "team-back: wait for the reply in https://github.com/acme/widgets/issues/11"); item(9712, "team-back: wait for board#" "9713 to close, then report"); item(9713, "home-other: build the thing")
    item(9714, "x", needs=[], wait_kind="anchor", picker=BACK, state=None)
    d = rd(9714); d["metadata"].pop("state", None); (T / "store/g/9714.json").write_text(json.dumps(d))
    def raising_anchors(gid): raise RuntimeError("anchors file unreadable")
    def bad_facts():
        f = _wait_fixes_svc._wait_end_facts()
        return WE.Facts(machines=f.machines, online=f.online, own_repo=f.own_repo, released=f.released, item_prs=f.item_prs, item_anchors=raising_anchors, anchor_url=f.anchor_url)
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=bad_facts))
    check("7 a Facts whose item_anchors raises: the item that asks for it (a stored anchor wait) is skipped, the pass goes on and finds the other items", not [f for f in fs if f["id"].endswith("9714")]
          and len([f for f in fs if f["category"] == "wait-end"]) >= 1, fs)

    # a project-wide anchor for the link already exists: the add is a no-op and the undo changes nothing
    for p in (T / "store/g").glob("*.json"): p.unlink()
    from stackshot.anchors import anchors as ANC
    LINK = "https://github.com/acme/widgets/issues/12"
    st = {}; ANC.add(st, "projects/alpha", [LINK], None, by="team-back"); ANC.save(st)
    wide = json.loads((T / "store/anchors.json").read_text())
    item(9721, f"team-back: wait for the reply in {LINK}")
    real_wow = wait_gates_svc._watch_on_write
    wait_gates_svc._watch_on_write = refusing
    try:
        wipe()
        r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    finally:
        wait_gates_svc._watch_on_write = real_wow
    check("7 a project-wide anchor already on the list: a refused gate leaves it, and the item as it was", json.loads((T / "store/anchors.json").read_text()) == wide and not mt(9721).get("wait_kind"), mt(9721))
    wipe()
    r = AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(**FIXING))
    no_added = lambda d: {p: [{k: v for k, v in e.items() if k != "added"} for e in es] for p, es in d.items()}       # an add of an anchor that is there renews its `added` (anchors.add), and nothing else
    check("7 …and the same pass with the gate working sets the anchor wait without adding a second anchor (the entry that was there stays project-wide, its `added` renewed)", mt(9721).get("wait_kind") == "anchor"
          and no_added(json.loads((T / "store/anchors.json").read_text())) == no_added(wide), (mt(9721), (T / "store/anchors.json").read_text()))

    # a backstop day that would not end the wait is refused, not recorded as a fix
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9731, "x", needs=[], wait_kind="event", wait_event="pr_merged other/repo#7", picker=BACK)
    d = rd(9731); d["metadata"].pop("state", None); (T / "store/g/9731.json").write_text(json.dumps(d))
    real_can_end = WATCH.can_end
    WATCH.can_end = lambda meta: False
    try:
        wipe()
        r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    finally:
        WATCH.can_end = real_can_end
    check("7 a backstop that does not make the wait endable is refused: nothing written, no record of a fix", not ab_(mt(9731)) and not log(9731) and not SF.mark_tokens(mt(9731), SF.WAIT_END) and not r["wait_end"]["fixed"], (mt(9731), r.get("wait_end")))

    # ================================================================ 8. a handled step is its whole text; a handled item line stays handled when its target closes; broad words of other lines
    def toks_of(i, items_open=lambda ref: ""):
        return [g.token for g in WE.item_gaps(f"g{i}", mt(i), "team-back", "alive", _wait_fixes_svc._wait_end_facts(), items_open, lambda a, b: a == b, now)]
    def mark_all(i, toks, how="mark"):
        d = rd(i)
        for t in toks: (SF.mark if how == "mark" else SF.decline)(d["metadata"], SF.WAIT_END, t)
        (T / f"store/g/{i}.json").write_text(json.dumps(d))
    def mine_of(i, extra=None):
        fs, fl = AC.filing_findings({**store_items(), **(extra or {})}, {}, now, env(**FIXING))
        return [f for f in fs if f["id"].endswith(str(i))], [x for x in fl if x["id"].endswith(str(i))]

    for p in (T / "store/g").glob("*.json"): p.unlink()
    PR_LINE = "team-back: wait for other/repo#31 to be merged, then write the summary"
    SUB = "  also wait for the vendor to answer"
    item(9801, PR_LINE)
    t = toks_of(9801)
    check("8 setup: the pull request line has one gap", len(t) == 1, t)
    mark_all(9801, t)
    check("8 …handled, it gives nothing", not mine_of(9801)[0], mine_of(9801))
    d = rd(9801); d["metadata"]["next"] = PR_LINE + "\n" + SUB; (T / "store/g/9801.json").write_text(json.dumps(d))
    got, _x = mine_of(9801)
    check("8 a continuation line added under a handled step is a new fact: the step is read again", got and any(f["category"] in ("wait-end", "reads-as-wait") for f in got), got)
    t2 = toks_of(9801)
    check("8 …its token is not the old one (the token covers the whole step)", t2 and t2[0] != t[0], (t, t2))
    mark_all(9801, t2)
    check("8 a handled step with its continuation gives nothing", not mine_of(9801)[0], mine_of(9801))
    d = rd(9801); d["metadata"]["next"] = PR_LINE + "\n  also wait for the vendor to reply"; (T / "store/g/9801.json").write_text(json.dumps(d))
    check("8 …and an edit of the continuation only is a new fact again", mine_of(9801)[0], mine_of(9801))

    d = rd(9801); d["metadata"]["next"] = "team-back: wait for other/repo#31 to be merged, then write the final summary"; (T / "store/g/9801.json").write_text(json.dumps(d))
    check("8 a handled step whose first line is edited is a new fact", [f["category"] for f in mine_of(9801)[0]].count("wait-end") == 1, mine_of(9801))

    # the item-kind line: marked, then its target closes
    for p in (T / "store/g").glob("*.json"): p.unlink()
    ITEM_LINE = "team-back: wait for board#" "9812 to close, then write the summary"
    isopen = lambda ref: "g9812" if str(ref).endswith("9812") else ""
    for how in ("mark", "decline"):
        for p in (T / "store/g").glob("*.json"): p.unlink()
        item(9811, ITEM_LINE); item(9812, "home-other: build the thing")
        t = toks_of(9811, isopen)
        check(f"8 setup ({how}): the item line has one gap while its target is open", len(t) == 1 and t[0].startswith(WE.ITEM), t)
        mark_all(9811, t, how)
        closed = rd(9812); closed["status"] = "closed"
        got, _x = mine_of(9811, {"g9812": closed})
        check(f"8 an item line the server fixed ({how}) and whose target has closed: the item is alive again and nothing is asked about the line", MODEL.derive(rd(9811), now, lambda x: False).state == MODEL.ALIVE and not got, got)
        got, _x = mine_of(9811, {"g9812": closed})
        d = rd(9811); d["metadata"]["next"] += "\nteam-back: wait for the vendor to answer, then reply"; (T / "store/g/9811.json").write_text(json.dumps(d))
        got, _x = mine_of(9811, {"g9812": closed})
        check(f"8 …and a new waiting line beside it ({how}) still gets its own reads-as-wait finding", [f["category"] for f in got] == ["reads-as-wait"] and "vendor" in got[0]["detail"], got)

    # two handled steps and one new
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9821, PR_LINE + "\nteam-back: wait for hp-box to come back online\nteam-back: wait for the vendor to answer, then reply")
    tt = [x for x in toks_of(9821) if x.startswith((WE.PR, WE.BOX))]
    check("8 setup: the pull request and the machine lines have a gap each", len(tt) == 2, toks_of(9821))
    mark_all(9821, tt)
    got, _x = mine_of(9821)
    check("8 two handled steps and one new: only the new line gets a finding", [f["category"] for f in got] == ["reads-as-wait"] and "vendor" in got[0]["detail"], got)

    # the broad words of the other lines are kept
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9831, PR_LINE + "\nteam-back: send the notes when they are ready")
    tt = [x for x in toks_of(9831) if x.startswith(WE.PR)]
    mark_all(9831, tt)
    got, flags = mine_of(9831)
    check("8 a handled step leaves the broad-word candidates of the other lines (a flag for the model check), not a finding", not got and flags and flags[0]["words"], (got, flags))
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9832, PR_LINE)
    mark_all(9832, [x for x in toks_of(9832) if x.startswith(WE.PR)])
    got, flags = mine_of(9832)
    check("8 …and with no other line there is no flag", not got and not flags, (got, flags))

    # ================================================================ 9. a handled step stays handled when the facts read differently later (an empty Facts)
    EMPTY = lambda: WE.Facts()
    anch = WE.Facts(machines={"hp-box": "hp-box"}, online=frozenset(), own_repo="acme/widgets", released=frozenset(), item_prs=lambda gid: ("other/repo#7",), item_anchors=lambda gid: (), anchor_url=lambda u: False)
    def first_tokens(i, facts, kinds):
        return [g.token for g in WE.item_gaps(f"g{i}", mt(i), "team-back", "alive", facts, lambda ref: "", lambda a, b: a == b, now) if g.token.startswith(kinds)]
    for label, i, line, kinds in (("a bare #n the item is anchored to", 9901, "team-back: wait for #7 to merge, then write the summary", (WE.PR,)),
                                  ("a machine the fleet view knows", 9902, "team-back: wait for hp-box to come back online", (WE.BOX,))):
        for p in (T / "store/g").glob("*.json"): p.unlink()
        item(i, line)
        fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=EMPTY))
        check(f"9 setup ({label}): with an empty Facts the line is a wait-end question", [f["category"] for f in fs if f["id"].endswith(str(i))].count("wait-end") == 1, fs)
        tk = first_tokens(i, anch, kinds)
        check(f"9 setup: with the facts it was fixed under, the line has a token", len(tk) == 1, tk)
        mark_all(i, tk)
        wipe()
        fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=EMPTY))
        check(f"9 {label}, marked, read with an empty Facts: no finding", not [f for f in fs if f["id"].endswith(str(i))], fs)
        r = AR.filing_pass(now=now + 4 * HOUR, items=store_items(), anchors={}, env=env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=EMPTY))
        check(f"9 …and no message, no fix, nothing written", not [x for x in sent if str(i) in x[1]] and not r["wait_end"]["fixed"] and not mt(i).get("wait_kind") and not log(i), (sent, r.get("wait_end")))
        d = rd(i); d["metadata"].pop(SF.MARK); SF.decline(d["metadata"], SF.WAIT_END, tk[0]); (T / f"store/g/{i}.json").write_text(json.dumps(d))
        fs, _fl = AC.filing_findings(store_items(), {}, now, env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=EMPTY))
        check(f"9 {label}, sent back by the mover, read with an empty Facts: no finding", not [f for f in fs if f["id"].endswith(str(i))], fs)

    # ================================================================ 10. a waiting item nothing wakes, and a date that passed
    for p in (T / "store/g").glob("*.json"): p.unlink()
    (T / "store/anchors.json").write_text("{}")
    from zoneinfo import ZoneInfo
    TODAY = dt.datetime.fromtimestamp(now, ZoneInfo("Asia/Dubai")).date()
    day = lambda n: (TODAY + dt.timedelta(days=n)).isoformat()
    SCOPED = "https://github.com/acme/widgets/issues/61"
    OWN = _own_members.first_name()
    def waiting(i, updated=None, keep_state="", **meta):
        """A waiting item as the connector wrote the real ones: no stored state (unless asked for), no needs of the helper's, only the fields given."""
        item(i, meta.pop("nxt", "team-back: take the answer when it comes"), updated=updated, **meta)
        d = rd(i); m = d["metadata"]
        if keep_state: m["state"] = keep_state
        else: m.pop("state", None)
        if "needs" not in meta: m.pop("needs", None)
        (T / f"store/g/{i}.json").write_text(json.dumps(d))
        return d
    waiting(9801, needs=["external"], ask_by=day(-26))                                      # relay-like, the real shape: no wait_kind, nothing but a passed ask_by
    waiting(9802, needs=["external"], ask_by=day(-22), wait_anchor=SCOPED)                    # anchor-like, naming its link
    waiting(9803, needs=["external"], ask_by=day(-22))                                      # anchor-like: the link is only scoped to the item
    waiting(9804, keep_state="parked", needs=["team-back"], ask_by=day(9), mover="team-back")      # a day still ahead that nothing reads, on a session's parked item
    waiting(9805, needs=["external"])                                                       # no date at all
    waiting(9806, keep_state="verifying", end=day(-3), proof="the page loads", needs=["team-back"])          # a verifying item's end date that no watcher reads
    waiting(9807, keep_state="parked", needs=["team-back"])                                      # parked with no day
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": SCOPED, "items": ["g9803", "g9825"], "added": now - DAY}]}))
    # the neighbors something does wake
    waiting(9820, needs=["external"], wait_kind="relay", wait_event="the badge", ask_by=day(3))       # a watched relay wait
    waiting(9821, until=day(3), needs=["team-back"])                                              # a date as the wait
    waiting(9822, hold=True, wake=day(3), needs=["team-back"])                                     # a hold the old pass wakes
    waiting(9823, hold=True, wake=day(0), needs=["team-back"])                                     # …due today: the pass is about to take it
    waiting(9824, hold=True, after=["g9830"], needs=["team-back"])                                  # an open item ahead: its close releases this one
    waiting(9825, hold=True, needs=["team-back"])                                                 # held with an anchor scoped to it
    waiting(9826, hold=True, recycle="pane home-other", needs=["team-back"])                        # a pane recycle ends it
    waiting(9827, needs=["external"], check="pr_merged other/repo#5", ask_by=day(5))                 # a done check closes it
    waiting(9828, needs=["external"], ask_by=day(5), nxt="team-back: release PR #" "5")              # a step the proof pass ticks
    waiting(9829, needs=["decision"], ask="Decide: go? · Recommend: yes", ask_by=day(-5))            # the owner's move, so not waiting
    item(9830, "home-other: build the thing", mover="home-other")
    item(9831, "team-back: build the thing", ask_by=day(-5))                                       # alive: it waits on nothing
    def found(i, facts=None):
        d = rd(i); _gid = f"g{i}"
        fs, _fl = AC.filing_findings(store_items(), {}, now, env(**({"wait_facts": facts} if facts else FIXING)))
        return [f for f in fs if f["id"].endswith(str(i)) and f["category"] == "wait-end"]
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    got = {int(i): [f for f in fs if f["category"] == "wait-end" and f["id"].endswith(i)] for i in cats(fs, "wait-end")}
    check("10 exactly the items nothing wakes are found", sorted(got) == [9801, 9802, 9803, 9804, 9805, 9806, 9807], sorted(got))
    f1 = (got.get(9801) or [{}])[0]
    check("10 relay-like: the finding says the passed ask_by is read by nothing", "nothing wakes" in f1.get("detail", "") and f"ask_by {day(-26)} (that day has passed)" in f1.get("detail", "") and "no wait_kind" in f1.get("detail", ""), f1)
    check("10 …its fix line names the relay write, date first", f1.get("fix", "").startswith('update(until="YYYY-MM-DD", wait_kind="relay", wait_event=') and len(f1.get("fix", "")) <= 160, f1.get("fix"))
    check("10 anchor-like with a stored link: the anchor write names it", 'wait_kind="anchor"' in got[9802][0]["fix"] and SCOPED in got[9802][0]["fix"] and "wait_event=" in got[9802][0]["fix"], got[9802])
    check("10 …and with the link only scoped to the item", 'wait_kind="anchor"' in got[9803][0]["fix"] and SCOPED in got[9803][0]["fix"], got[9803])
    check("10 an ask_by still ahead that nothing reads is found too, and is not called passed", f"ask_by {day(9)}" in got[9804][0]["detail"] and "passed" not in got[9804][0]["detail"], got[9804])
    check("10 no date at all", "no date" in got[9805][0]["detail"], got[9805])
    check("10 a verifying item's end date", f"end {day(-3)} (that day has passed)" in got[9806][0]["detail"] and got[9806][0]["fix"] == 'update(until="YYYY-MM-DD", wait_reason="<why that day>")', got[9806])
    check("10 none carries a fix the server makes", all(not f.get("gap") for v in got.values() for f in v), got)
    check("10 the items the owner picks up keep him as mover in the finding (routing decides who hears)", got[9801][0]["mover"] == OWN and got[9804][0]["mover"] == "team-back", (got[9801], got[9804]))
    # the old wake pass standing down: its date and its `after` count no more
    def stood_down():
        f = _wait_fixes_svc._wait_end_facts()
        return f._replace(old_off=True)
    check("10 with the old wake pass stood down, a held wake and an open `after` end nothing", found(9822, stood_down) and found(9824, stood_down) and not found(9820, stood_down) and not found(9821, stood_down) and not found(9825, stood_down),
          [found(9822, stood_down), found(9824, stood_down), found(9825, stood_down)])
    saved_old = _wait_fixes_svc._item_read._old_wait_off
    try:
        _wait_fixes_svc._item_read._old_wait_off = lambda: True
        check("10 …and the server's facts carry that switch", _wait_fixes_svc._wait_end_facts().old_off is True)
    finally:
        _wait_fixes_svc._item_read._old_wait_off = saved_old
    for i, was in ((9827, "a done check"), (9828, "a step proof")):
        d = rd(i); d["metadata"]["ask_by"] = day(-5); (T / f"store/g/{i}.json").write_text(json.dumps(d))
        f_ = found(i)
        check(f"10 an item {was} may end whose date passed is asked about as overdue, not as one nothing wakes", len(f_) == 1 and "passed more than a day ago" in f_[0]["detail"], f_)
        d["metadata"]["ask_by"] = day(5); (T / f"store/g/{i}.json").write_text(json.dumps(d))
    waiting(9808, updated=now - 600, needs=["external"], ask_by=day(-1))
    check("10 …an item written ten minutes ago is not asked about yet, and is after the settle window", not found(9808) and [f for f in AC.filing_findings({"g9808": rd(9808)}, {}, now + HOUR, env(**FIXING))[0] if f["category"] == "wait-end"], found(9808))
    (T / "store/g/9808.json").unlink()
    # routing: nothing marked for the owner; once for an item he picks up
    mine = {f"g{i}": rd(i) for i in (9801, 9802, 9804)}
    wipe()
    r = AR.filing_pass(now=now, items=mine, anchors={}, env=env(**FIXING))
    msgs = [(to, text) for to, text, _fyi in sent if "wait-end" in text]
    check("10 delivered: the owner's pick-up item goes to the project's builder, the session's own to it", {to for to, text in msgs if "9801" in text} == {"alpha-builder"} and {to for to, text in msgs if "9804" in text} == {"team-back"} and any("9802" in text for _to, text in msgs), msgs)
    check("10 …nothing is marked for the owner or sent to him", not [m for m in sent if m[0] == OWN or m[1].startswith("[for")], sent)
    check("10 …the message carries the fix", any('update(until="YYYY-MM-DD", wait_kind="relay"' in text for _to, text in msgs), msgs)
    check("10 …and nothing is written on the items", all(rd(int(g[1:])) == d for g, d in mine.items()), "changed")
    sent.clear()
    AR.filing_pass(now=now + 600, items=mine, anchors={}, env=env(**FIXING))
    check("10 a second pass sends nothing", not [m for m in sent if "wait-end" in m[1]], sent)
    later = []
    for h in (13, 26, 39, 52, 65, 78, 91, 104):
        sent.clear(); AR.filing_pass(now=now + h * HOUR, items=mine, anchors={}, env=env(**FIXING)); later += [(to, t) for to, t, _f in sent]
    check("10 the owner's pick-up item is told once and never again; a session's is reminded a bounded number of times, then quiet", not [t for _to, t in later if "9801" in t]
          and all(1 <= len([t for _to, t in later if n in t]) <= AR.REMIND_TRIES + 2 for n in ("9802", "9804")) and not [m for m in sent if "9804" in m[1] or "9802" in m[1]] and not [to for to, _t in later if to == OWN], later)
    # a date that passed
    for p in (T / "store/g").glob("*.json"): p.unlink()
    (T / "store/anchors.json").write_text("{}")
    waiting(9841, until=day(-2), needs=["team-back"])                                           # a watched date wait that was not taken
    waiting(9842, hold=True, wake=day(-1), needs=["team-back"])                                   # a held wake the old pass did not take
    waiting(9843, needs=["external"], wait_kind="relay", wait_event="the badge", ask_by=day(-2))     # a watched relay wait the owner picks up, past its day
    waiting(9844, until=day(0), needs=["team-back"])                                             # today: about to be taken
    waiting(9845, until=f"{day(0)}T00:01", needs=["team-back"])
    waiting(9846, until=day(1), needs=["team-back"])
    waiting(9847, needs=["external"], wait_kind="anchor", wait_anchor=SCOPED, until=day(2), ask_by=day(-9))      # the date that stands (until) is ahead
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    check("10 a date that passed a day or more ago is found; one of today or ahead is not", cats(fs, "wait-end") == ["9841", "9842", "9843"], [(f["id"], f["detail"]) for f in fs if f["category"] == "wait-end"])
    f41 = [f for f in fs if f["category"] == "wait-end" and f["id"].endswith("9841")][0]
    check("10 …the finding names the date and the two writes", f"until {day(-2)} passed" in f41["detail"] and 'update(until="YYYY-MM-DD", next=' in f41["fix"] and "clear_wait=true" in f41["fix"] and f41["mover"] == "team-back", f41)
    midnight = dt.datetime.combine(TODAY, dt.time(), ZoneInfo("Asia/Dubai")).timestamp()
    at = lambda t: cats(AC.filing_findings({"g9846": rd(9846)}, {}, t, env(**FIXING))[0], "wait-end")
    over = midnight + 2 * DAY                                       # 9846 waits to tomorrow: its whole day is over at the midnight after it
    check("10 …a day-only date counts as passed only once its whole day is over", at(over - 60) == [] and at(over + 60) == ["9846"], (at(over - 60), at(over + 60)))
    def held_all(): return _wait_fixes_svc._wait_end_facts()._replace(paused=True)
    check("10 while every wake is held, no date is called passed", cats(AC.filing_findings(store_items(), {}, now, env(wait_facts=held_all))[0], "wait-end") == [])
    saved_paused = WATCH.paused
    try:
        WATCH.paused = lambda: True
        check("10 …and the server's facts carry the pause", _wait_fixes_svc._wait_end_facts().paused is True)
    finally:
        WATCH.paused = saved_paused
    wipe()
    AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    check("10 the owner's pick-up goes to the builder, never to him", [to for to, t, _f in sent if "9843" in t] == ["alpha-builder"] and not [m for m in sent if m[0] == OWN or m[1].startswith("[for")], sent)
    d = rd(9841); SF.decline(d["metadata"], SF.WAIT_END, WE.overdue_gap(d["metadata"], WE.Facts(), now).token); (T / "store/g/9841.json").write_text(json.dumps(d))
    check("10 a finding the mover sent back is not asked again; a new date that passes is", not found(9841), found(9841))
    d["metadata"]["until"] = day(-3); (T / "store/g/9841.json").write_text(json.dumps(d))
    check("10 …", found(9841))
    # a stored kind with nothing to end it, on an item the owner picks up, is found as a question too
    for p in (T / "store/g").glob("*.json"): p.unlink()
    waiting(9851, needs=["external"], wait_kind="relay", wait_event="the badge")                    # a stored relay kind with no day: nothing wakes it
    waiting(9852, needs=["external"], wait_kind="relay", wait_event="the badge", wake=day(3))         # …with a wake the old pass takes: not the owner-moved item's finding
    waiting(9853, needs=["external"], wait_kind="event", wait_event="pr_merged other/repo#9", picker=OWN)      # …an event wait with no backstop: the server adds one on a session's item, never on this one
    waiting(9854, wait_kind="event", wait_event="pr_merged other/repo#9", mover="team-back", needs=["team-back"])
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    check("10 a stored kind nothing ends is found whoever picks it up; one the old pass wakes stays quiet for the owner's", "9851" in cats(fs, "wait-end") and "9853" in cats(fs, "wait-end") and "9852" not in cats(fs, "wait-end"), cats(fs, "wait-end"))
    check("10 …with no server fix on the owner's pick-up, and the fix kept for the session's", not [f for f in fs if f["id"].endswith(("9851", "9853")) and f.get("gap")] and [f for f in fs if f["id"].endswith("9854") and f.get("gap")], fs)
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    check("10 …the pass writes nothing on the owner's pick-up items", not mt(9851).get("until") and not mt(9853).get("until") and not log(9853) and mt(9854).get("until"), (mt(9851), mt(9853), mt(9854)))
    # the write each fix line names repairs the item
    for p in (T / "store/g").glob("*.json"): p.unlink()
    (T / "store/anchors.json").write_text("{}")
    waiting(9861, needs=["external"], ask_by=day(-26))
    waiting(9862, needs=["external"], ask_by=day(-22), wait_anchor=SCOPED)
    waiting(9863, needs=["external"], mover="team-back")
    waiting(9864, keep_state="verifying", end=day(-3), proof="the page loads", needs=["team-back"])
    waiting(9865, keep_state="parked", needs=["team-back"])
    waiting(9866, keep_state="blocked", after=["g9867"], needs=["team-back"])
    item(9867, "home-other: build the thing", status="completed", mover="home-other")
    waiting(9868, until=day(-2), needs=["team-back"])
    waiting(9869, hold=True, wake=day(-2), needs=["team-back"])
    waiting(9870, needs=["external"], wait_kind="relay", wait_event="the badge", ask_by=day(-2))           # a relay wait past its day
    waiting(9871, needs=["external"], wait_kind="anchor", wait_anchor=SCOPED, wait_event="the reply", until=day(-2))      # an anchor wait past its day
    waiting(9872, until=day(-3), needs=["team-back"])                                              # …cleared instead of re-dated
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": SCOPED, "items": ["g9862", "g9871"], "added": now - DAY}]}))
    ahead = day(5)                                                # inside the wait cap: the writes pass with no word of the owner's
    fill = {"YYYY-MM-DD": ahead, "<the news>": "the vendor's reply", "<what it brings>": "the vendor's reply", "<why that day>": "the vendor replies only then", "<link>": SCOPED, "<you>": "team-back", "<what you do that day>": "read the vendor's reply"}
    fs, _fl = AC.filing_findings(store_items(), {}, now, env(**FIXING))
    FIXED = (9861, 9862, 9863, 9864, 9865, 9866, 9868, 9869, 9870, 9871, 9872)
    check("10 setup: each of the eleven is found", cats(fs, "wait-end") == [str(i) for i in FIXED], cats(fs, "wait-end"))
    check("10 no fix line is longer than a finding keeps", all(len(f["fix"]) <= 160 for f in fs if f["category"] == "wait-end"), [(f["id"], len(f["fix"])) for f in fs if f["category"] == "wait-end"])
    for i in FIXED:
        f = [f for f in fs if f["category"] == "wait-end" and f["id"].endswith(str(i))]
        if not f: continue
        line = f[0]["fix"]
        for k, v in fill.items(): line = line.replace(k, v)
        calls = re.findall(r"update\(([^()]*)\)", line)
        last = (calls[-1] if i == 9866 else calls[0]) if calls else ""      # the blocked item's line names two writes: the second one needs no other item
        kw = {k: v for k, v in re.findall(r'(\w+)="([^"]*)"', last)}
        if i == 9872:
            kw = {"clear_wait": True}                       # the other write its line names
        try:
            out = _wt_update.stackshot_update(f"g{i}", sender="team-back", **kw)
        except Exception as e:  # noqa: BLE001
            out = str(e)
        check(f"10 {i}: the write its fix line names is accepted", out.startswith("updated board#"), (f[0]["fix"], kw, out))
        after_fs = AC.filing_findings({**store_items()}, {}, now + 2 * HOUR, env(**FIXING))[0]
        check(f"10 {i}: …and the finding is gone, the item waiting to a day something reads or no longer waiting", not [x for x in after_fs if x["category"] == "wait-end" and x["id"].endswith(str(i))]
              and (MODEL.derive(rd(i)).state != MODEL.WAITING if i == 9872 else bool(WATCH.watches(rd(i)) or _WT.wake_value(mt(i)))), (mt(i), [x for x in after_fs if x["id"].endswith(str(i))]))

    # an item a board check already reports gets one line about it, which also names the write
    for p in (T / "store/g").glob("*.json"): p.unlink()
    (T / "store/anchors.json").write_text("{}")
    waiting(9881, keep_state="parked", hold=True, needs=["team-back"], nxt="team-back: later")                      # arbitrary-hold: held, no day, nothing wakes it
    waiting(9882, keep_state="parked", hold=True, wake=day(-3), needs=["team-back"], nxt="team-back: later")        # arbitrary-hold, and its day passed
    waiting(9883, keep_state="parked", hold=True, wait_kind="time", needs=["team-back"], nxt="team-back: later", mover="team-back")      # a stored kind nothing ends: the rule's finding as it always was
    GENERIC = AC.FIX["board checks"]
    def about(i, at=now):
        return [f for f in AC.filing_findings(store_items(), {}, at, env(**FIXING))[0] if f["id"].endswith(str(i)) and f["category"] in ("board checks", "wait-end")]
    for i, write in ((9881, 'update(until="YYYY-MM-DD", wait_reason="<why that day>")'), (9882, 'update(until="YYYY-MM-DD", next="<you>: <what you do that day>") for a new day, or clear_wait=true if the wait is over')):
        f_ = about(i)
        check(f"10 {i}: one finding, the board check's, its fix naming the write and keeping its own advice", [x["category"] for x in f_] == ["board checks"] and f_[0]["detail"].startswith("arbitrary-hold: ") and f_[0]["fix"] == f"{write}, or {GENERIC}" and not f_[0].get("gap"), f_)
    f_ = about(9883)
    check("10 a stored kind nothing ends keeps its own wait-end line beside the board check, whose fix is as it was", sorted(x["category"] for x in f_) == ["board checks", "wait-end"] and [x["fix"] for x in f_ if x["category"] == "board checks"] == [GENERIC], f_)
    waiting(9884, updated=now - 600, keep_state="parked", hold=True, needs=["team-back"], nxt="team-back: later")      # the same shape, written ten minutes ago
    f_ = about(9884)
    check("10 within the settle window the board check keeps its own fix, and no wait-end line stands beside it", [x["category"] for x in f_] == ["board checks"] and f_[0]["fix"] == GENERIC, f_)

    # an alive item the owner or an outside party moves is not read for lines that wait: the server writes nothing on it and asks nothing about it
    for p in (T / "store/g").glob("*.json"): p.unlink()
    item(9891, "home-other: build the thing", mover="home-other")
    for i, who in ((9892, OWN), (9893, "an outside vendor"), (9894, "team-back")):
        d = item(i, f"{who}: wait for board#" "9891 to close, then report")[1]      # each line opens with the item's own mover: only who the mover is decides
        d["metadata"].update(mover=who, needs=[]); (T / f"store/g/{i}.json").write_text(json.dumps(d))
    alive = [i for i in (9892, 9893, 9894) if MODEL.derive(rd(i)).state == MODEL.ALIVE]
    got = cats(AC.filing_findings(store_items(), {}, now, env(**FIXING))[0], "wait-end")
    check("10 only the session's alive item is read for its waiting line", alive == [9892, 9893, 9894] and got == ["9894"], (alive, got, [MODEL.derive(rd(i)).state for i in (9892, 9893, 9894)]))

    # 11 a link the anchors tool does not take (a discussion) is never proposed as a wait_anchor: the one accept test is the anchors tool's own (anchors.anchor_id)
    from stackshot.anchors import anchors as _shape_anchors
    DISC, ISSUE = "https://github.com/example/repo/discussions/12", "https://github.com/example/repo/issues/7"
    SHAPE = WE.Facts(machines={}, online=frozenset(), own_repo="example/repo", released=frozenset(), item_prs=lambda gid: (),
                     item_anchors=lambda gid: (), anchor_url=lambda u: bool(_shape_anchors.anchor_id(_shape_anchors.split_fragment(u)[0])))
    fix_stored = WE._unwoken_fix({"state": "waiting", "wait_anchor": DISC, "needs": ["external"]}, SHAPE, "g8201")
    check("11 a stored discussion link is not proposed as wait_anchor; the fix is a dated wait", DISC not in fix_stored and 'wait_kind="anchor"' not in fix_stored and 'until="YYYY-MM-DD"' in fix_stored, fix_stored)
    fix_scoped = WE._unwoken_fix({"state": "waiting", "needs": ["external"]}, SHAPE._replace(item_anchors=lambda gid: (DISC,)), "g8202")
    check("11 …an external wait with only a discussion scoped to the item proposes no anchor", DISC not in fix_scoped and 'wait_kind="anchor"' not in fix_scoped, fix_scoped)
    gap_disc = WE.stored_gap({"wait_kind": "anchor"}, SHAPE._replace(item_anchors=lambda gid: (DISC,)), "g8203", now)
    check("11 …a stored anchor wait with only a discussion scoped to the item picks no anchor", gap_disc is not None and gap_disc.plan.get("op") != "anchor_pick" and DISC not in str(gap_disc.plan), gap_disc)
    gap_issue = WE.stored_gap({"wait_kind": "anchor"}, SHAPE._replace(item_anchors=lambda gid: (ISSUE,)), "g8204", now)
    check("11 …an issue link scoped to the item is still picked for the stored anchor wait", gap_issue is not None and gap_issue.plan.get("url") == ISSUE, gap_issue)
    fix_issue = WE._unwoken_fix({"state": "waiting", "wait_anchor": ISSUE, "needs": ["external"]}, SHAPE, "g8205")
    check("11 …a stored issue link is still proposed as the wait_anchor", f'wait_anchor="{ISSUE}"' in fix_issue, fix_issue)

    # 12 the leftovers of the review of 11: a refused link beside an accepted one, the external gate, the several-links placeholder, the stored-link pick's words, an unreadable facts read
    ISSUE2 = "https://github.com/example/repo/issues/8"
    EXT = {"state": "waiting", "needs": ["external"]}
    fix_mixed = WE._unwoken_fix({**EXT, "wait_anchor": DISC}, SHAPE._replace(item_anchors=lambda gid: (DISC, ISSUE)), "g8211")
    check("12 a refused stored link and a scoped refused plus accepted link: the fix proposes the accepted scoped link", f'wait_anchor="{ISSUE}"' in fix_mixed and DISC not in fix_mixed, fix_mixed)
    fix_two = WE._unwoken_fix(EXT, SHAPE._replace(item_anchors=lambda gid: (ISSUE, ISSUE2)), "g8212")
    check("12 …two accepted scoped links propose the <link> placeholder, not the first", 'wait_anchor="<link>"' in fix_two and ISSUE not in fix_two, fix_two)
    fix_noext = WE._unwoken_fix({"state": "waiting", "needs": ["team-back"]}, SHAPE._replace(item_anchors=lambda gid: (ISSUE,)), "g8213")
    check("12 …a wait that is not external proposes no anchor from the scoped links", 'wait_kind="anchor"' not in fix_noext and ISSUE not in fix_noext, fix_noext)
    gap_mixed = WE.stored_gap({"wait_kind": "anchor"}, SHAPE._replace(item_anchors=lambda gid: (DISC, ISSUE)), "g8214", now)
    check("12 a stored anchor wait with one accepted and one refused scoped link still picks the accepted one, and says a link was left out",
          gap_mixed is not None and gap_mixed.plan.get("url") == ISSUE and "one usable anchor" in gap_mixed.evidence and "1 other scoped link" in gap_mixed.evidence, gap_mixed)
    check("12 …the History line does not call it the item's only scoped anchor", "one usable scoped anchor" in WE.history(gap_mixed.plan, "", 0, "2099-01-01", "team-back") and "only" not in WE.history(gap_mixed.plan, "", 0, "2099-01-01", "team-back"), None)
    waiting(8215, needs=["external"], ask_by=day(-22), wait_anchor=ISSUE)
    got_unread = found(8215, failing_facts)
    check("12 facts that cannot be read still propose a stored issue link as the wait_anchor", len(got_unread) == 1 and f'wait_anchor="{ISSUE}"' in got_unread[0]["fix"], got_unread)

    # 13 a wait written only in a step's status line (its tag), in English or Korean, and the dated and the follow-up shapes of it (the Korean as \\u escapes: no Hangul in the source)
    for pth in (T / "store/g").glob("*.json"): pth.unlink()
    KO_HOLD, KO_AFTER, KO_WAIT, KO_MERGE, KO_UNTIL, KO_NONE = "\ubcf4\ub958", "\uc774\ud6c4", "\ub300\uae30", "\uba38\uc9c0", "\uae4c\uc9c0", "\ubd88\ud544\uc694"
    KO_STAGE = "\uc6d0\uc7a5 3\ub2e8\uacc4"
    def tagged(i, lines, tags, states=None, **meta):
        """An item whose open steps are `lines`, each with its status line from `tags` ("" for none): the steps as the update tool stores them."""
        st = [{"text": ln, "status": "open", "by": "", "at": 0, **({"tag": {"text": tg, "state": (states or {}).get(n, "in progress"), "ts": now}} if tg else {})} for n, (ln, tg) in enumerate(zip(lines, tags))]
        return item(i, "\n".join(lines), steps=st, **meta)
    def tgaps(i, mover="team-back"):
        return WE.item_gaps(f"g{i}", rd(i)["metadata"], mover, "alive", FACTS, lambda ref: OPEN.get(ref, ""), lambda a, b: a == b, now)
    # the real shape: two open steps, a Korean status line "held until the ledger stage 3 (item N)" on the first, no wait stored
    tagged(8301, ["team-back: write the ledger export", "team-back: then post the summary"], [f"{KO_HOLD}: {KO_STAGE} (item 812) {KO_AFTER}", ""])
    g = tgaps(8301)
    check("13 a Korean status line that holds the step until an open item, the other step only its follow-up: an after fix on that item",
          len(g) == 1 and g[0].kind == WE.ITEM and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"] and g[0].plan.get("src") == "tag", g)
    check("13 …its evidence names the status line, not a next line", bool(g) and "status line of step 1" in g[0].evidence and "next line" not in g[0].evidence, g)
    check("13 …its call is the update that sets the wait", bool(g) and WE.fix_call(g[0], "2099-01-01") == 'update(after=["board#' '812"])', g)
    tagged(8302, ["team-back: write the ledger export", "team-back: then post the summary"], ["held until / follows ledger stage 3 (item 812)", ""])
    g = tgaps(8302)
    check("13 the English status line \"held until / follows ... (item N)\" reads the same", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"], g)
    tagged(8303, ["team-back: write the ledger export", "team-back: then post the summary"], ["held until / follows ledger stage 3 (item 812)", "waiting too: item 812 first"])
    g = tgaps(8303)
    check("13 …a second step whose own words wait on the same item is a follow-up too", len(g) == 1 and g[0].plan.get("op") == "after", g)
    tagged(8304, ["team-back: post the summary to the channel", "team-back: write the ledger export"], ["", "held until / follows ledger stage 3 (item 812)"])
    g = tgaps(8304)
    check("13 …open work lined BEFORE the waiting step leaves it a question: the item cannot wait as a whole", len(g) == 1 and g[0].plan == {} and "other work" in g[0].evidence, g)
    tagged(8318, ["team-back: write the ledger export", "team-back: post the summary to the channel"], ["held until / follows ledger stage 3 (item 812)", ""])
    g = tgaps(8318)
    check("13 …but a step lined AFTER the waiting one cannot run before it: the item waits as a whole", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"], g)
    tagged(8305, ["team-back: write the ledger export", "home-other: review it"], ["held until / follows ledger stage 3 (item 812)", ""])
    check("13 …another session's open step is never a follow-up of this wait", [x.plan for x in tgaps(8305)] == [{}], tgaps(8305))
    tagged(8306, ["team-back: write the ledger export"], [f"{KO_HOLD}: (item 999) {KO_AFTER}"])
    check("13 a status line that names an item that is not open is no wait", tgaps(8306) == [], tgaps(8306))
    tagged(8307, ["team-back: write the ledger export"], [f"item 812 {KO_WAIT} {KO_NONE}"])
    check("13 …a Korean status line that says the wait is not needed is no wait", tgaps(8307) == [], tgaps(8307))
    tagged(8308, ["team-back: write the ledger export"], ["wait for item 812 to close"], states={0: "done"})
    check("13 …a status line whose step reads done is not read", tgaps(8308) == [], tgaps(8308))
    tagged(8309, ["team-back: write the ledger export"], ["blocked by item 812"], after=["g812"])
    check("13 …an item that stores the wait already is no gap", tgaps(8309) == [], tgaps(8309))
    # a step whose line is gone from next keeps its tag and reads dropped: the work was done, its status line is old
    d = item(8310, "team-back: ship the rest", steps=[{"text": "team-back: write method", "status": "open", "by": "", "at": 0, "tag": {"text": "write method blocked, waiting for item 812", "state": "in progress", "ts": now}},
                                                      {"text": "team-back: ship the rest", "status": "open", "by": "", "at": 0}])
    check("13 a step left open whose line is gone from next (it reads dropped) is not read for its status line", tgaps(8310) == [], tgaps(8310))
    # a pull request waited on in the status line
    tagged(8311, ["team-back: roll the fix out"], ["waiting for other/repo#7 to merge"])
    g = tgaps(8311)
    check("13 a status line that waits for another repository's pull request to merge: an event wait on its merge", len(g) == 1 and g[0].kind == WE.PR and g[0].plan.get("op") == "event" and g[0].plan["phrase"] == "pr_merged other/repo#7", g)
    check("13 …its call sets the event wait with a backstop day", bool(g) and WE.fix_call(g[0], "2099-01-01") == 'update(wait_kind="event", wait_event="pr_merged other/repo#7", until="2099-01-01")', g)
    tagged(8312, ["team-back: roll the fix out"], [f"other/repo#7 {KO_MERGE} {KO_WAIT}"])
    g = tgaps(8312)
    check("13 …the same in Korean (merge, wait)", len(g) == 1 and g[0].kind == WE.PR and g[0].plan.get("phrase") == "pr_merged other/repo#7", g)
    tagged(8313, ["team-back: write the notes", "team-back: roll the fix out"], ["", "waiting for other/repo#7 to merge"])
    g = tgaps(8313)
    check("13 …beside other work it is a question, never a proof that would tick the step done by the merge", len(g) == 1 and g[0].plan == {} and "other work" in g[0].evidence and "step_proof" not in g[0].evidence, g)
    # the words of next: Korean after an id, and the old English behaviour kept
    item(8314, f"team-back: item 812 {KO_AFTER} \ub0b4\ubcf4\ub0b4\uae30")
    check("13 a next line that says \"item 812\" is prose (only a status line reads that form)", tgaps(8314) == [], tgaps(8314))
    item(8315, f"team-back: board#" f"812 {KO_AFTER} \ub0b4\ubcf4\ub0b4\uae30")
    g = tgaps(8315)
    check("13 …with board#N it is an after fix", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan.get("src") is None, g)
    item(8316, f"team-back: board#" f"812 {KO_NONE}, \ub0b4\ubcf4\ub0b4\uae30")
    check("13 …and a Korean line that says no wait is needed is not", tgaps(8316) == [], tgaps(8316))
    # the live shapes of one afternoon (work line only, no wait stored), rebuilt as synthetic items: the status line in the words the movers wrote, the ids of this scratch board
    tagged(8320, ["team-back: find why the check missed the reply and fix it", "team-back: run the check on the case and report before and after"], ["Folds into ledger (board 812) st.1", ""])
    g = tgaps(8320)
    check("13 live shape A: a status line \"Folds into ledger (board N) st.1\" and a second step of the mover: an after fix on that item", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"] and g[0].plan.get("src") == "tag", g)
    tagged(8321, ["team-back: fix the panel rows"], ["Follows ledger stage 3 (board 812)"])
    g = tgaps(8321)
    check("13 live shape B: \"Follows ledger stage 3 (board N)\" on the only step: an after fix", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"], g)
    tagged(8322, [f"team-back: board#" f"812 \uc218\uc815\uc774 \ud569\uccd0\uc9c0\uba74 \uc794\uc190\uc9c8 PR\ub85c \ub9cc\ub4e4\uae30", "team-back: \uc794\uc190\uc9c8 PR\uc744 \uac80\uc99d\ud558\uace0 \ub9b4\ub9ac\uc2a4\ud558\uae30"], ["Held until ledger stage 3 decides", ""])
    g = tgaps(8322)
    check("13 live shape C: a Korean next line that waits for another item's fix to be merged (\"when it is merged\"), the status line naming no item, a second step of the mover: an after fix from the line", len(g) == 1 and g[0].plan.get("op") == "after" and g[0].plan["ids"] == ["g812"] and g[0].plan.get("src") is None, g)
    tagged(8323, ["team-back: start the follow-up PR"], [f"PR 785 {KO_MERGE} {KO_WAIT}; then the follow-up PR starts"], )
    check("13 live shape D: a status line that waits for a pull request merge by a bare number the item is not anchored to is a question naming the form, never a guess", [x.plan for x in tgaps(8323)] == [{}], tgaps(8323))
    # a status line that says HOW the work goes, or that a step is finished, is no wait on the item it names (present-tense waits only)
    NEG = [("implementing, following the board#" "812 approach", "English: following ... approach"),
           ("follows the pattern of board#" "812, writing the code now", "English: follows the pattern of"),
           ("folded into the work of board#" "812 already, testing it", "English: folded into the work of"),
           ("item 812 \uc218\uc815 \ud6c4 \uac80\uc99d \uc911", "Korean: verifying after fixing 812"),
           ("item 812 \uc774\ud6c4 \uc218\uc815 \uc644\ub8cc", "Korean: fix done after 812"),
           ("rebased after item 812 landed, verifying", "English: rebased after 812 landed"),
           ("item 812 \uc774\ud6c4 \uc791\uc5c5 \uc2dc\uc791\ud588\uc74c", "Korean: started the work after 812"),
           ("\uc5b4\uc81c item 812 \ud6c4\uc5d0 \ubc30\ud3ec\ud588\uace0 \uc9c0\uae08 \uac80\uc99d \uc911", "Korean: deployed after 812 yesterday, verifying now")]
    NEG += [("Finished after item 812 was closed", "finished after 812 was closed"), ("board 812 merged yesterday", "812 merged yesterday"),
            ("board 812 \ubcd1\ud569 \uc644\ub8cc, \uc9c0\uae08 \uac80\uc99d \uc911", "Korean: 812 merge done, verifying"), ("board 812 \uc774\ubbf8 \ubcd1\ud569\ub418\uc5c8\uace0 \uc791\uc5c5 \uc911", "Korean: 812 already merged, working")]
    NEG += [("Built the parser after item 812 changed the schema; verifying", "built ... after 812 changed"),
            ("Done after board 812 merged", "done after 812 merged"),
            ("Tested after board 812 landed", "tested after 812 landed"),
            ("Rebased after item 812, verifying", "a past word before a bare after")]
    for n_, (line_, what_) in enumerate(NEG):
        tagged(8330 + n_, ["team-back: write the code"], [line_])
        check(f"13 NEGATIVE ({what_}): a status line on a one-step item that only says how the work goes or that it is done sets no wait", tgaps(8330 + n_) == [], tgaps(8330 + n_))
    for n_, line_ in enumerate(["Fixed the parser, held until board " "812 merges", "Finished the draft, waiting for item " "812 to close", "Deployed to staging, blocked by board " "812",
                                "Not started, blocked by item " "812", "Not started yet, held until board " "812 closes", "Waiting for board " "812 (already in review)", "Waiting for item " "812 to be merged",
                                "Waiting for board " "812, built the rest", "Waiting on item " "812; tested the rest", "Blocked by board " "812, finished the draft", "Waiting for board " "812, done otherwise", "Waiting for board " "812. Done with the rest",
                                "Folds into ledger (board " "812), verified the rest", "Waiting for board " "812; fixed after board 813 merged", "Waiting for board " "812 - updated the rest"]):
        tagged(8350 + n_, ["team-back: write the code"], [line_])
        gg_ = tgaps(8350 + n_)
        check(f"13 …a past word of an EARLIER clause, a negated one, or an aside after the id does not hide the wait: {line_[:40]!r}", len(gg_) == 1 and gg_[0].plan.get("op") == "after", gg_)
    for n_, line_ in enumerate(["Follows ledger stage 3 (board " "812)", "Folds into ledger (board " "812) st.1", "blocked by board#" "812", "item 812 \uc218\uc815\uc774 \ud569\uccd0\uc9c0\uba74 \uc2dc\uc791", "item 812 \uae4c\uc9c0 \ub300\uae30"]):
        tagged(8340 + n_, ["team-back: write the code"], [line_])
        gg_ = tgaps(8340 + n_)
        check(f"13 …the present-tense waits still read: {line_[:30]!r} sets an after fix", len(gg_) == 1 and gg_[0].plan.get("op") == "after", gg_)
    # the dated words, the hint of an idle line: until a day within the cap, a day beyond it
    zone = CFG.tz(); soon = dt.datetime.fromtimestamp(now + 3 * DAY, zone); far = dt.datetime.fromtimestamp(now + 30 * DAY, zone)
    en = lambda d: d.strftime("%b ") + str(d.day)
    ko = lambda d: f"{d.month}\uc6d4 {d.day}\uc77c{KO_UNTIL} {KO_HOLD}"
    CAP = _WT.cap_days()
    h = WE.dated_wait(f"hold until {en(soon)}", now, zone, CAP)
    check("13 an English prose wait until a day within the cap days: a bare until with its reason", h.startswith(f'update(until="{soon.date().isoformat()}", wait_reason='), h)
    h = WE.dated_wait(ko(far), now, zone, CAP)
    check("13 …a Korean one beyond the cap days: a time wait with its basis", h.startswith(f'update(until="{far.date().isoformat()}", wait_kind="time", wait_basis='), h)
    pastday = dt.datetime.fromtimestamp(now - 100 * DAY, zone)
    check("13 dated_wait: a deadline ('by'), a day something happened ('on') and an 'after' give no park", all(WE.dated_wait(t_, now, zone, CAP) == "" for t_ in (f"Deployed on {en(soon)}, verifying", f"report by {en(soon)}", f"start after {en(soon)}", f"report by {soon.date().isoformat()}", f"{soon.month}\uc6d4 {soon.day}\uc77c \uc804\uae4c\uc9c0 \ubcf4\uace0")), None)
    check("13 …a day without a year that went by 100 days ago is no park: it does not roll to the next year", WE.dated_wait(f"hold until {en(pastday)}", now, zone, CAP) == "" and WE.dated_wait(f"till {en(pastday)}", now, zone, CAP) == "", None)
    fixed_now = dt.datetime(2026, 12, 14, 12, tzinfo=zone).timestamp()
    check("13 dated_wait: an explicit-year day in the past is no park, and never rolls to the next year", WE.dated_wait("hold until 2026-01-05", fixed_now, zone, CAP) == "" and WE.dated_wait("hold until 2025-12-20", fixed_now, zone, CAP) == "", None)
    check("13 …a day without a year more than half a year back rolls to the next one ('until Jan 13' said in December); one a few weeks back is past", WE.dated_wait("hold until Jan 13", fixed_now, zone, CAP).startswith('update(until="2027-01-13"') and WE.dated_wait("hold until Nov 20", fixed_now, zone, CAP) == "", WE.dated_wait("hold until Jan 13", fixed_now, zone, CAP))
    check("13 …'until' and 'till' with an ISO day still do", WE.dated_wait(f"hold till {soon.date().isoformat()}", now, zone, CAP).startswith("update(until="), None)
    check("13 …a day that has passed, or words with no day, give none", WE.dated_wait("hold until Jan 1", now + 400 * DAY, zone, CAP) == "" and WE.dated_wait("write it up", now, zone, CAP) == "", None)
    # a wait written "<N> days after <X> (<day>)": the wait word comes before the day, the day sits in brackets (item 386: "7 days after the change (Dec 21)")
    ko_chg, ko_n, ko_after = "\ubcc0\uacbd 7\uc77c \ub4a4", "7\uc77c \ub4a4", "\uc774\uc804 registry \ud30c\uc77c \uc0ad\uc81c"
    for txt_, iso_ in (("7 days after the change (Dec 21)", "2026-12-21"), ("wait 2 weeks after the merge [Dec 28], then delete the old file", "2026-12-28"), ("7 days after the change (21 Dec)", "2026-12-21"),
                       (ko_chg + " (12/21)", "2026-12-21"), (ko_chg + " (12\uc6d4 21\uc77c)", "2026-12-21"), (f"PR B \ubc18\uc601 {ko_n}(12\uc6d4 21\uc77c) {ko_after}", "2026-12-21"),
                       ("7 days after the change (2026-12-21)", "2026-12-21"), ("30 days after the change (Jan 13)", "2027-01-13")):
        got_ = WE.dated_wait(txt_, fixed_now, zone, CAP)
        check(f"13 dated_wait: {txt_[:40]!r} (the wait word, then the day in brackets) is a dated wait for {iso_}", got_.startswith(f'update(until="{iso_}"'), got_)
    check("13 …a day in brackets is far past the cap days: a time wait with its basis", WE.dated_wait("40 days after the change (Jan 22)", fixed_now, zone, CAP).startswith('update(until="2027-01-22", wait_kind="time", wait_basis='), None)
    check("13 …a bracketed day already past ('3 days after the release (Dec 11)') is no wait", WE.dated_wait("3 days after the release (Dec 11)", fixed_now, zone, CAP) == "", None)
    nonwait_ = ("since Dec 21, the export has run", "Due Dec 21", "the change shipped (Dec 21)", "the change shipped on Dec 21 (7 days after the report)", "7 days after the change", "PR 1249 merged 7 days ago (Dec 21)",
                "report 7 days after the change, by Dec 21", "Dec 21 (7 days after the change)", "release notes (Dec 21)", "before Dec 21", "check the log before Dec 21", "7 days after the change (Dec 21 is the deadline)",
                "\ubcc0\uacbd \ub4a4 \ubcf4\uace0 (12/21)", "12\uc6d4 21\uc77c \uc804\uae4c\uc9c0 \ubcf4\uace0", "12\uc6d4 21\uc77c \uc804", "12/21 \ubc30\ud3ec \ud6c4 \ud655\uc778", "\ubcc0\uacbd 7\uc77c \ub4a4 \ud655\uc778")
    check("13 …a sentence with a day that is no wait (a due day, 'since', a day something happened, a deadline, no day in brackets) still gives none", [t_ for t_ in nonwait_ if WE.dated_wait(t_, fixed_now, zone, CAP)] == [], [t_ for t_ in nonwait_ if WE.dated_wait(t_, fixed_now, zone, CAP)])
    tagged(8317, ["team-back: write the ledger export"], [f"wait until {en(soon)}"])
    hint =WE.idle_hint("g8317", mt(8317), "team-back", FACTS, lambda r: OPEN.get(r, ""), lambda a, b: a == b, now, zone, CAP)
    check("13 the hint of an item that waits for a day in its status line is the dated park", hint.startswith(f'update(until="{soon.date().isoformat()}"'), hint)
    hint = WE.idle_hint("g8301", mt(8301), "team-back", FACTS, lambda r: OPEN.get(r, ""), lambda a, b: a == b, now, zone, CAP)
    check("13 …and of the item that holds for another item it is the after call", hint == 'update(after=["board#' '812"])', hint)
    hint = WE.idle_hint("g8306", mt(8306), "team-back", FACTS, lambda r: OPEN.get(r, ""), lambda a, b: a == b, now, zone, CAP)
    check("13 …nothing for words that name no wait the server can set", hint == "", hint)
    # a CI / review / person wait in a status line (the shapes of live items that sat idle over an hour): a pull request named with a wait word and no merge or release word reads as a merge wait; wait words with no event are told with a hint
    KO_REV, KO_PASSED, KO_DEPLOY, KO_NEWW, KO_CONF, KO_IN = "\uac80\uc218", "\ud1b5\uacfc", "\ubc30\ud3ec", "\uc0c8", "\ud655\uc778", "\uc911"
    SHOP = FACTS._replace(item_prs=lambda gid: ["acme/shop#1247"])
    def sgaps(i, facts=FACTS): return WE.item_gaps(f"g{i}", rd(i)["metadata"], "team-back", "alive", facts, lambda ref: OPEN.get(ref, ""), lambda a, b: a == b, now)
    def shint(i, facts=FACTS): return WE.idle_hint(f"g{i}", mt(i), "team-back", facts, lambda r: OPEN.get(r, ""), lambda a, b: a == b, now, zone, CAP)
    tagged(8501, ["team-back: ship the fix"], [f"{KO_REV} {KO_PASSED}, {KO_DEPLOY} {KO_WAIT} (PR 1245)"])
    g = sgaps(8501)
    check("13 (a) review passed, deploy wait, a bare PR number: a pr question (old behaviour, unchanged)", len(g) == 1 and g[0].kind == WE.PR and g[0].plan == {} and "#1245" in g[0].evidence, g)
    tagged(8502, ["team-back: ship the fix"], [f"PR 1247 {KO_NEWW} {KO_REV}·CI {KO_WAIT}"])
    g = sgaps(8502)
    check("13 (b) a PR with a CI / review wait and no merge or release word is read: a pr question naming the form (a bare number)", len(g) == 1 and g[0].kind == WE.PR and g[0].plan == {} and "owner/repo#1247" in g[0].evidence and g[0].plan.get("src") is None, g)
    g = sgaps(8502, SHOP)
    check("13 (b) …the same line with the item anchored to that pull request is an event wait on its merge", len(g) == 1 and g[0].plan.get("op") == "event" and g[0].plan.get("phrase") == "pr_merged acme/shop#1247" and g[0].plan.get("src") == "tag", g)
    tagged(8503, ["team-back: ship the fix"], [f"{KO_WAIT} {KO_IN}: acme/shop#1247 CI"])
    g = sgaps(8503)
    check("13 (e) a wait opener ('waiting:') with an anchored pull request and CI: an event wait on its merge, the opener not stripped", len(g) == 1 and g[0].plan.get("op") == "event" and g[0].plan.get("phrase") == "pr_merged acme/shop#1247", g)
    check("13 (e) …its call is the update that sets the merge wait", bool(g) and WE.fix_call(g[0], "2099-01-01") == 'update(wait_kind="event", wait_event="pr_merged acme/shop#1247", until="2099-01-01")', g)
    tagged(8504, ["team-back: ship the fix"], ["waiting on acme/shop#1247 CI"])
    g = sgaps(8504)
    check("13 an English 'waiting on owner/repo#N CI' is read the same way", len(g) == 1 and g[0].plan.get("phrase") == "pr_merged acme/shop#1247", g)
    tagged(8505, ["team-back: update the docs", "team-back: ship the fix"], ["", "waiting on acme/shop#1247 CI"])
    g = sgaps(8505)
    check("13 …with other open work lined BEFORE it, the item cannot wait as a whole: a question", len(g) == 1 and g[0].plan == {} and "other work is open" in g[0].evidence, g)
    for n_, line_ in enumerate(["PR 1247 opened after CI", "reviewing PR 1247, CI green", "not waiting for PR 1247", "PR 1247 \ub300\uae30 \uc5c6\uc74c", "opened acme/shop#1247 for review"]):
        tagged(8510 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …a status line that names a PR with no present wait word is no wait: {line_[:34]!r}", sgaps(8510 + n_) == [], sgaps(8510 + n_))
    tagged(8520, ["team-back: ship the fix"], ["PR 1247 waiting for CI"]); mt_ = mt(8520); mt_["steps"][0]["tag"]["state"] = "done"
    check("13 …a status line of a done step is not read", WE.item_gaps("g8520", mt_, "team-back", "alive", FACTS, lambda r: "", lambda a, b: a == b, now) == [], None)
    # wait words no event can be named for: no gap, but the idle hint says what to set instead of leaving the wait in prose
    for n_, (line_, what) in enumerate([(f"CI {KO_WAIT}", "CI"), (f"{KO_NEWW} {KO_REV} {KO_WAIT}", "review"), (f"Kim {KO_CONF} {KO_WAIT}(1204)", "person")]):
        tagged(8530 + n_, ["team-back: ship the fix"], [line_])
        gg_, hh_ = sgaps(8530 + n_), shint(8530 + n_)
        check(f"13 ({what}) {line_!r} names no event the server can read: no gap", gg_ == [], gg_)
        want = 'update(needs=["<person>"], mover="<person>")' if what == "person" else 'update(wait_kind="event", wait_event="pr_merged <owner/repo>#N", until="YYYY-MM-DD")'
        check(f"13 ({what}) …its idle hint says what to set: {want[:34]}", hh_ == want, hh_)
    check("13 (b) the idle hint of a bare-number PR wait names the number, so the mover anchors it", shint(8502) == 'update(wait_kind="event", wait_event="pr_merged <owner/repo>#1247", until="YYYY-MM-DD")', shint(8502))
    check("13 (a) …and a deploy wait on a bare PR number keeps the hint it had: none (only a question)", shint(8501) == "", shint(8501))
    check("13 (e) …a wait the reader turns into an event gives that call, not the template", shint(8503, SHOP).startswith('update(wait_kind="event", wait_event="pr_merged acme/shop#1247"'), shint(8503, SHOP))
    # false hits: a status line that waits for nothing, 'held·ack' in a next line, a wait word of the past
    tagged(8540, ["team-back: held·ack on the notice"], ["verifying the patch"])
    check("13 'held·ack' in a next line of an item whose status is no wait: no gap and no hint", sgaps(8540) == [] and shint(8540) == "", (sgaps(8540), shint(8540)))
    for n_, line_ in enumerate(["waited for CI, then fixed it", "not waiting on anyone", "CI green, nothing to wait for", f"CI {KO_PASSED}", f"{KO_REV} {KO_WAIT} \uc5c6\uc74c"]):
        tagged(8545 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …no hint for a past, negated or finished wait: {line_[:30]!r}", sgaps(8545 + n_) == [] and shint(8545 + n_) == "", (sgaps(8545 + n_), shint(8545 + n_)))
    item(812, "home-other: build the thing", mover="home-other")
    tagged(8550, ["team-back: write the code"], ["Waiting for board " "812, which merged yesterday"])
    g = sgaps(8550)
    check("13 'Waiting for board N, which merged yesterday' is read as a wait before and after this change (old behaviour, noted only)", len(g) == 1 and g[0].plan.get("op") == "after", g)
    # the shapes of the ledger items: a status line that folds into / follows / is held until another item, and the Korean next that waits on a bare number
    tagged(8560, ["team-back: fix the check", "team-back: run it and report"], ["Folds into ledger (board " "812) st.1", ""])
    tagged(8561, ["team-back: fix the rows"], ["Follows ledger stage 3 (board " "812)"])
    check("13 'Folds into ledger (board N) st.1' and 'Follows ledger stage 3 (board N)' are still an after fix", [x.plan.get("op") for x in sgaps(8560)] == ["after"] and [x.plan.get("op") for x in sgaps(8561)] == ["after"], (sgaps(8560), sgaps(8561)))
    KO_FIX, KO_BECOMES = "\uc218\uc815\uc774", "\uba38\uc9c0\ub418\uba74"
    tagged(8562, [f"team-back: when the 1159 {KO_FIX} {KO_BECOMES}"], ["Held until ledger stage 3 decides"])
    check("13 a Korean next 'when the 1159 fix is merged' with the status 'Held until ledger stage 3 decides' (no item or PR named): no gap, as before", sgaps(8562) == [], sgaps(8562))
    shint_ = shint(8562)
    check("13 …and no hint of a CI / review / person wait either", "wait_kind" not in shint_ and "needs=" not in shint_, shint_)
    # a pull request first, its wait word in the NEXT comma clause (live: "PR 1249 <review passed>, <deploy wait>" on three items): the sentence holds both, so the line waits for the merge, in either order
    KO_DOING, KO_RUNNING = "\uc911", "\ub3c4\ub294"
    ANCH1249 = FACTS._replace(item_prs=lambda gid: ["acme/shop#1249"])
    tagged(8600, ["team-back: ship the fix"], [f"PR 1249 {KO_REV} {KO_PASSED}, {KO_DEPLOY} {KO_WAIT}"])
    g = sgaps(8600)
    check("13 (live) 'PR N <review passed>, <deploy wait>': a pr question naming the pull request (the deploy word is the release event)", len(g) == 1 and g[0].kind == WE.PR and g[0].plan == {} and "#1249" in g[0].evidence and "#1249" in g[0].evidence, g)
    g = sgaps(8600, ANCH1249)
    check("13 (live) …anchored to that pull request, an event wait on it (a repository with no release flow: its merge)", len(g) == 1 and g[0].plan.get("op") == "event" and g[0].plan.get("phrase") == "pr_merged acme/shop#1249", g)
    for n_, line_ in enumerate(["PR 1249 review passed, waiting for CI", "PR 1249 review passed, CI green, waiting", f"PR 1249 {KO_REV} {KO_PASSED}, {KO_WAIT}"]):
        tagged(8601 + n_, ["team-back: ship the fix"], [line_])
        g = sgaps(8601 + n_)
        check(f"13 …the wait word in a later comma clause of the sentence reads as a wait on the pull request: {line_[:40]!r}", len(g) == 1 and g[0].kind == WE.PR and "#1249" in g[0].evidence, g)
    tagged(8605, ["team-back: ship the fix"], ["waiting for CI, then review, PR 1249 is open"])
    check("13 …and the wait word in an EARLIER comma clause than the pull request too", len(sgaps(8605)) == 1 and sgaps(8605)[0].kind == WE.PR, sgaps(8605))
    # the sentence is the reach: a wait word of another sentence is no wait on the pull request
    for n_, line_ in enumerate(["waiting for CI. PR 1249 is open", "PR 1249 review passed; waiting for the nightly run", "PR 1249 review passed.\nWaiting for Kim's reply"]):
        tagged(8610 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …a wait word in ANOTHER sentence is no wait on the pull request: {line_[:40]!r}", sgaps(8610 + n_) == [], sgaps(8610 + n_))
    # must stay alive: work that runs, a wait that is past or negated, a pull request that is only the topic, a wait on a person
    tagged(8620, ["team-back: ship the fix"], [f"PR 1253 {KO_REV} {KO_DOING}, CI {KO_RUNNING} {KO_DOING}"])
    check("13 (live) 'PR N <review in progress>, <CI running>': no gap and no hint (a subagent runs on it)", sgaps(8620) == [] and shint(8620) == "", (sgaps(8620), shint(8620)))
    for n_, line_ in enumerate(["Waiting for CI to finish, PR 1247 merged already", "PR 1249 review passed, not waiting on anyone", f"PR 1249 {KO_REV} {KO_PASSED}, {KO_WAIT} \uc5c6\uc74c", "PR 1249 review passed, no longer waiting",
                                "PR 1249 review passed, the wait is over", "PR 1249 review passed, waiting done", "PR 1249 review passed, waiting for CI is finished"]):
        tagged(8621 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …a past or negated wait, or a merged pull request, is no wait on it: {line_[:44]!r}", sgaps(8621 + n_) == [], sgaps(8621 + n_))
    tagged(8630, ["team-back: ship the fix"], ["waiting for the 5pm sync with PR 1247 notes"])
    check("13 a pull request that is only the topic of what is waited for ('the 5pm sync with PR N notes') raises no gap: the object of the wait is the sync", sgaps(8630) == [], sgaps(8630))
    tagged(8631, ["team-back: ship the fix"], ["PR 1249 review passed, waiting for Kim's reply"])
    check("13 a wait on a person in another clause than the pull request is no merge wait; its hint is the person's", sgaps(8631) == [] and shint(8631) == 'update(needs=["<person>"], mover="<person>")', (sgaps(8631), shint(8631)))
    # a wait on a person named in the line, in the words of live items: 'wait <Name>'s ...', 'waits <Name> ...'; with no object ('waits ...') nothing says on what, so no hint
    for n_, line_ in enumerate(["0.5.2 published; wait Kim's install", "stage 2 live, waits Kim to install"]):
        tagged(8640 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …'wait <Name>' reads as a wait on a person: {line_[:36]!r} gives the person hint", sgaps(8640 + n_) == [] and shint(8640 + n_) == 'update(needs=["<person>"], mover="<person>")', (sgaps(8640 + n_), shint(8640 + n_)))
    for n_, line_ in enumerate(["stage 2 live; step 14 verified, waits ...", "stage 2 live; step 14 verified, waits", "did not wait Kim's install", "waited Kim's install already", "wait for it"]):
        tagged(8650 + n_, ["team-back: ship the fix"], [line_])
        check(f"13 …no object, a negated or past wait, or no name: no gap and no hint: {line_[:40]!r}", sgaps(8650 + n_) == [] and shint(8650 + n_) == "", (sgaps(8650 + n_), shint(8650 + n_)))
    # 13b the leftovers of the review of the sentence reading above: each protection of `_implicit_wait` and of the wait-on-a-person hint has a line that fails without it
    KO_NOT_DOING = "\uc548 \ud568"      # "not doing": '<deploy> <wait> not doing' = "not waiting for deploy"
    tagged(8660, ["team-back: ship the fix"], [f"PR 1249 {KO_REV} {KO_PASSED}, {KO_DEPLOY} {KO_WAIT} {KO_NOT_DOING}"])
    check("13b a status line that says 'not waiting for deploy' in Korean is no wait on the pull request it names, and gives no hint", sgaps(8660) == [] and shint(8660) == "", (sgaps(8660), shint(8660)))
    tagged(8661, ["team-back: ship the fix"], [f"item 812 {KO_WAIT} {KO_NOT_DOING}"])
    check("13b …nor a wait on an item (the same word list is read for an item)", sgaps(8661) == [], sgaps(8661))
    tagged(8662, ["team-back: ship the fix"], [f"PR 1249 {KO_REV} {KO_PASSED}, {KO_DEPLOY} {KO_WAIT}\uc548\ud568"])
    check("13b …written without the space too", sgaps(8662) == [], sgaps(8662))
    # the same two letters inside a longer word are no 'not doing': 'draft' and 'alternative' end in them, and 'together' starts with the second
    for n_, word_ in ((8710, "\uc2dc\uc548"), (8711, "\ub300\uc548")):
        tagged(n_, ["team-back: ship the fix"], [f"PR 1249 CI {KO_WAIT} {word_} \ud568\uaed8"])
        g = sgaps(n_)
        check(f"13b a wait on a pull request stays a wait when '{word_}' (ending in the letters of 'not') and 'together' follow: {word_!r}", len(g) == 1 and "#1249" in g[0].evidence, g)
    # a wait word is read in the sentence of the pull request it governs: with two pull requests in a line, the one whose sentence has no wait word is not named
    tagged(8663, ["team-back: ship the fix"], ["PR 1249 review passed. PR 1250 waiting for CI"])
    g = sgaps(8663)
    check("13b two pull requests, the wait word in the sentence of the second only: the gap names the second and not the first", len(g) == 1 and "#1250" in g[0].evidence and "#1249" not in g[0].evidence, g)
    tagged(8664, ["team-back: ship the fix"], ["PR 1249 waiting for CI; PR 1250 review passed"])
    g = sgaps(8664)
    check("13b …and the first when the wait word stands in its sentence", len(g) == 1 and "#1249" in g[0].evidence and "#1250" not in g[0].evidence, g)
    # a stop ends a sentence only before a space or the end: the dots of a version or a host name do not
    for n_, line_ in enumerate(["waiting for CI of 0.5.2 build, PR 1249 is open", "waiting for CI on example.com, PR 1249 is open"]):
        tagged(8665 + n_, ["team-back: ship the fix"], [line_])
        check(f"13b a dot inside a version or a host name does not end the sentence: {line_[:44]!r} still waits on the pull request", len(sgaps(8665 + n_)) == 1 and sgaps(8665 + n_)[0].kind == WE.PR, sgaps(8665 + n_))
    # a pull request that is the topic of what is waited for: each word after it, and each word before it, on its own
    for n_, w_ in enumerate(["description", "body", "thread", "comments", "title", "diff", "discussion", "labels"]):
        tagged(8670 + n_, ["team-back: ship the fix"], [f"waiting for the PR 1247 {w_}"])
        check(f"13b 'waiting for the PR N {w_}': the topic of the wait, no gap on the pull request", sgaps(8670 + n_) == [], sgaps(8670 + n_))
    for n_, w_ in enumerate(["with", "about", "regarding", "re"]):
        tagged(8680 + n_, ["team-back: ship the fix"], [f"waiting for the call {w_} PR 1247"])
        check(f"13b 'waiting for the call {w_} PR N': the topic of the wait, no gap on the pull request", sgaps(8680 + n_) == [], sgaps(8680 + n_))
    # a wait that is over, in each word of `_WAIT_OVER`
    for n_, w_ in enumerate(["over", "ended", "cleared", "lifted"]):
        tagged(8690 + n_, ["team-back: ship the fix"], [f"PR 1249 review passed, the wait {w_}"])
        check(f"13b 'the wait {w_}' is no wait on the pull request", sgaps(8690 + n_) == [], sgaps(8690 + n_))
    # a wait on a person that names CI or a review is still a wait for the merge (the exemption is for the person's word alone)
    tagged(8695, ["team-back: ship the fix"], ["PR 1249 open, waiting for Kim to approve the CI run"])
    g = sgaps(8695)
    check("13b a wait on a person in another clause that names CI or a review stays a wait on the pull request", len(g) == 1 and g[0].kind == WE.PR and "#1249" in g[0].evidence, g)
    # 'wait <Product>' is no wait on a person (a name is told from a product by the list `_NOT_PERSON`; any other capitalised word after 'wait' still is one)
    for n_, line_ in enumerate(["wait Docker", "wait Docker to start", "waits Redis restart"]):
        tagged(8700 + n_, ["team-back: ship the fix"], [line_])
        check(f"13b 'wait <product>' gives no person hint: {line_!r}", shint(8700 + n_) == "", shint(8700 + n_))
    # the pass sets it, through the same gates as a next line, and says the status line in History
    for pth in (T / "store/g").glob("*.json"): pth.unlink()
    item(812, "home-other: build the thing"); item(813, "home-other: build another thing")
    tagged(8401, ["team-back: write the ledger export", "team-back: then post the summary"], [f"{KO_HOLD}: {KO_STAGE} (item 812) {KO_AFTER}", ""])
    wipe()
    r = AR.filing_pass(now=now, items=store_items(), anchors={}, env=env(**FIXING))
    m = mt(8401)
    check("13 the filing pass sets after from the status line", m.get("after") == ["g812"] and m.get("wait_kind") == "item" and m.get("mover") == BACK, m)
    check("13 …History says the status line of the step", len(log(8401)) == 1 and "status line of step 1" in log(8401)[0] and "after=" in log(8401)[0], log(8401))
    sent.clear()
    r = AR.filing_pass(now=now + 600, items=store_items(), anchors={}, env=env(**FIXING))
    check("13 …a second pass changes nothing", len(log(8401)) == 1 and not r["wait_end"]["fixed"], (r, log(8401)))

    # 14 the REAL texts of the items that sat idle with their wait only in words (item 1183). Each check below is one of two kinds, said in its name:
    #   "replay": the step lines and the status line are the text the board stored for that item at that hour (read back from the board's own history, 2026-12-14), as \\u escapes;
    #   "shape": the words are real but the state around them is a stand-in (said beside the check). Not recoverable, so not replayed: the text owner-board item 2750 had at 12:39 (the history of that
    #   board is not readable from here; only its hourly audit line is known, and it is in audit_hourly_scenario.py), and what items 1177, 1182 and 1183 were anchored to when they carried the PR 1249 line.
    for pth in (T / "store/g").glob("*.json"): pth.unlink()
    from stackshot.core import board_names as _bn
    SALA, ENG = "team-back", "team-front"
    R_OPEN = {"north#1159": "g1159", "north#1166": "g1166", "north#1161": "g1161", "board#" "1166": "g1166"}      # as the reader writes a ref: the board's own name (below), "board" on a board with none (the shape check of 8701)
    for n_ in (1159, 1161, 1166): item(n_, f"{SALA}: open work", mover=SALA)
    own_name_was = _bn._own_name
    _bn._own_name = lambda: "north"        # the board the texts come from names its items "north#N"; the scratch board has no name of its own
    def rgaps(i, mover=SALA, facts=FACTS): return WE.item_gaps(f"g{i}", rd(i)["metadata"], mover, "alive", facts, lambda ref: R_OPEN.get(ref, ""), lambda a, b: a == b, now)
    def is_after(g, gid, src): return len(g) == 1 and g[0].kind == WE.ITEM and g[0].plan.get("op") == "after" and g[0].plan["ids"] == [gid] and g[0].plan.get("src") == src
    try:
        # item 1159: three steps of the sala back agent; a status line on the first, the other two its follow-ups; no wait stored (it was stored at 15:30, after the mover was told)
        tagged(1159, ["team-back: \uc0ac\uc6a9\uc790\uc758 \uc2e4\uc81c \ucc44\ud305 \uae30\ub85d\uacfc /api/chat \uacb0\uacfc\ub85c \uc138 \ud589\uc774 \ub0a8\uace0 11:28 \uc694\uccad\uc774 \ube60\uc9c0\ub294 \uc6d0\uc778\uc744 \ucc3e\uc544 \uace0\uce58\uace0, \uc0ac\uc6a9\uc790 \ud654\uba74\uacfc \uac19\uc740 \ub370\uc774\ud130\ub85c \ud589\uc774 \ub9de\uac8c \ub098\uc624\ub294\uc9c0 \ud655\uc778\ud558\uae30",
                      "team-back: 13:01 \uc694\uccad(#1157)\uc5d0 \ud589\uc774 \uc5c6\ub294 \uc774\uc720\ub97c \uc0ac\uc6a9\uc790 \ucc44\ud305 \uae30\ub85d\uc5d0\uc11c \ucc3e\uc544 \uace0\uce58\uae30",
                      "team-back: \uc0ac\uc6a9\uc790\uac00 \uc815\ud55c \ubc29\ud5a5\ub300\ub85c 13:01 \uc694\uccad \ud589\uacfc 01:34 \ud589 \ubb38\uc81c\ub97c \uace0\uce58\uac70\ub098 \uc0c8 \uc124\uacc4\uc5d0 \ub123\uae30"],
               ["Follows ledger stage 3 (board " "1166)", "", ""], mover=SALA)
        g = rgaps(1159)
        check("14 replay item 1159 (14:27): the status line 'Follows ledger stage 3 (board N)' with two follow-up steps of the same mover is an after fix on the ledger item", is_after(g, "g1166", "tag"), g)
        # item 1161: the Korean next line that waits for another item's fix to be merged, a status line that names nothing
        L1161 = ["team-back: north#1159 \uc218\uc815\uc774 \ud569\uccd0\uc9c0\uba74 \uc794\uc190\uc9c8\uc744 \ud55c PR\ub85c \ub9cc\ub4e4\uc5b4 \uac80\uc99d\ud558\uace0 \ub9b4\ub9ac\uc2a4\ud558\uae30",
                 "team-back: \uc794\uc190\uc9c8\uc744 \ud55c PR\ub85c \ub9cc\ub4e4\uc5b4 \uac80\uc99d\ud558\uace0 \ub9b4\ub9ac\uc2a4\ud558\uae30"]
        tagged(1161, L1161, ["Held until ledger stage 3 decides", ""], mover=SALA)
        g = rgaps(1161)
        check("14 replay item 1161 (14:27): 'north#1159 <fix> <when merged> ...' with the status 'Held until ledger stage 3 decides': an after fix on item 1159, from the line", is_after(g, "g1159", None), g)
        item(1161, L1161[0], mover=SALA)
        g = rgaps(1161)
        check("14 replay item 1161 (12:39, the single next line, no steps, no status line): the same after fix on item 1159", is_after(g, "g1159", None), g)
        # item 1163: it had a status line (the brief of this work said it had none; the board's history shows 'Folds into ledger (board 1166) st.1' from 15:01 and 'Cadence answered; fix rides on PR 785' before)
        L1163 = ["team-back: other#2752\uc758 delivered \uac80\uc0ac\uac00 08:30 \ub2f5\uc744 \uc65c \ubabb \uc54c\uc544\ubd24\ub294\uc9c0 \uae30\ub85d\uc73c\ub85c \ucc3e\uace0, \ud654\uba74\uc5d0 \uadf8\ub824\uc9c0\ub294 \uc21c\uac04 \ub2e4\uc2dc \ubcf4\ub3c4\ub85d(anchor\ucc98\ub7fc) \uace0\uce58\uace0, \uc774 \uc0ac\ub840\ub85c \ud655\uc778\ud558\uae30",
                 "team-back: run sala chat delivered on m-00000001 with the #1159 fix and report before/after"]
        tagged(1163, L1163, ["Folds into ledger (board " "1166) st.1", ""], mover=SALA)
        g = rgaps(1163)
        check("14 replay item 1163 (15:01 to 16:06): 'Folds into ledger (board N) st.1' on step 1 and a second step of the same mover: an after fix on the ledger item, from the status line", is_after(g, "g1166", "tag"), g)
        check("14 …its call is the update that sets the wait (the board writes its own name)", bool(g) and WE.fix_call(g[0], "2099-01-01") == 'update(after=["north#1166"])', g)
        tagged(1163, L1163, ["Cadence answered; fix rides on PR 785", ""], mover=SALA)
        g = rgaps(1163)
        check("14 replay item 1163 (12:55): 'Cadence answered; fix rides on PR 785' (a bare PR number the item is not anchored to, no wait word) is no wait: no gap", g == [], g)
        tagged(1163, L1163, ["Folds into ledger (board " "1166) st.1", ""], mover=SALA)
    finally:
        _bn._own_name = own_name_was
    # the same item 1163 and 1159 lines, the old way the board was named: the id word 'board' alone must still do
    tagged(8701, ["team-back: fix it", "team-back: report"], ["Folds into ledger (board " "1166) st.1", ""], mover=SALA)
    check("14 shape: the item 1163 status line on a board that has no name of its own is the same after fix", is_after(rgaps(8701), "g1166", "tag"), rgaps(8701))
    # a date written in text only (item 386, 14:07 to 15:13; the board stored until=2026-12-21 at 15:13, after the mover was told)
    d386 = dt.datetime(2026, 12, 14, 10, tzinfo=zone).timestamp()
    L386 = "team-front: PR B \ubc18\uc601 7\uc77c \ub4a4(12\uc6d4 21\uc77c) \uc774\uc804 registry \ud30c\uc77c \uc0ad\uc81c\ud558\uace0 \uacb0\uacfc\ub97c \uc774 \ud56d\ubaa9\uc5d0 \uc801\uae30"
    T386 = "7\uc77c \ub4a4 \uc61b \ud30c\uc77c \uc0ad\uc81c \ub300\uae30 (12\uc6d4 21\uc77c)"
    tagged(386, [L386], [T386], mover="team-eng")
    # NOT asserted: today's reader does not read this wording as a dated wait (item 386 stayed idle until the board server stored until=2026-12-21 by hand). The step line has no wait
    # word at all (the day is in a bracket and followed by "before"); the status text has a wait word before the day, with the day in a bracket. _DATE_KO reads neither. Reported with this change; no check here until the reader is changed.
    check("14 control for item 386: the same day written in a form the reader does read ('<m> <d> until, wait') is the dated park", WE.dated_wait("12\uc6d4 21\uc77c\uae4c\uc9c0 \ub300\uae30", d386, zone, CAP).startswith('update(until="2026-12-21"'), WE.dated_wait("12\uc6d4 21\uc77c\uae4c\uc9c0 \ub300\uae30", d386, zone, CAP))
    L386b = "team-front: \ub9c8\uc9c0\ub9c9 \ud30c\uc77c \uc77d\uae30(12\uc6d4 11\uc77c 11:35)\ub85c\ubd80\ud130 3\uc77c\uc774 \uc9c0\ub098 0\uc774\ubbc0\ub85c PR B(1164)\ub97c \ucd5c\uc2e0 main\uc5d0 \ub9de\ucdb0 \uac80\ud1a0\ud558\uace0 \ubc18\uc601\ud558\uae30"
    check("14 replay item 386 (step 44, a day of the past in the line, no wait): no park", WE.dated_wait(L386b, d386, zone, CAP) == "", WE.dated_wait(L386b, d386, zone, CAP))
    # the PR-first status lines (items 1182, 1183, 1177 carried 'PR 1249 <review passed>, <deploy wait>' with the wait only in words)
    L1182 = ["team-front: do what message m-00000002 asks, then close this with the result",
             "team-front: 1177 \ube4c\ub354\uac00 1163 \uc0ac\ub840\ub97c \uc7ac\ud604 \uc2dc\ud5d8\uc5d0 \ub123\uace0, \ub77c\uc774\ube0c \ubcf4\ub4dc\ub97c \uc77d\uc740 \ub4a4 \uc774 \ud56d\ubaa9\uc744 \ub2eb\uae30"]
    T1249 = "PR 1249 \uac80\uc218 \ud1b5\uacfc, \ubc30\ud3ec \ub300\uae30"
    tagged(1182, L1182, [T1249, ""], mover=ENG)
    g = rgaps(1182, ENG)
    check("14 replay item 1182 (21:20): 'PR 1249 <review passed>, <deploy wait>' with a second step of the mover and no anchor: a pr question naming #1249", len(g) == 1 and g[0].kind == WE.PR and g[0].plan == {} and "#1249" in g[0].evidence, g)
    g = rgaps(1182, ENG, ANCH1249)
    check("14 shape: …the same item anchored to a pull request 1249 (what it was anchored to is not recorded): an event wait on it", len(g) == 1 and g[0].kind == WE.PR and g[0].plan.get("op") == "event" and g[0].plan.get("phrase") == "pr_merged acme/shop#1249", g)
    T1251 = "PR 1251·1252 \ubc30\ud3ec \uae30\ub2e4\ub9ac\ub294 \uc911"
    tagged(1170, ["team-front: founder-view \ud654\uba74\uc5d0\uc11c Acme \ud56d\ubaa9\uacfc brain-page \ud398\uc774\uc9c0\uac00 \uc77d\ud788\ub294\uc9c0 \uc9c1\uc811 \uc77d\uc5b4 \ud655\uc778\ud558\uace0, \uce94\ubc84\uc2a4 1·2 \ub9c1\ud06c\ub97c \uc815\ub9ac\ud558\uae30",
                  "team-front: \uc774 \ubcf4\ub4dc\uc758 \uc5f0\ub77d·front \uc5d0\uc774\uc804\ud2b8\ub97c \uc815\ud558\uace0 \ub0a8\uc740 \uc774\ub984 \uc815\ub9ac(north#33)\uc640 SM \uacf5\uac1c \ubc94\uc704 \uc810\uac80\uc744 \ub9c8\uce58\uae30"], [T1251, ""], mover=ENG)
    g = rgaps(1170, ENG, FACTS._replace(item_prs=lambda gid: ["acme/shop#1251"]))
    check("14 shape (the words of item 1170 at 20:54, whose stored state had an event wait beside them): 'PR 1251·1252 <deploy> <waiting>' anchored to one of the two: an event wait on a pull request", len(g) == 1 and g[0].kind == WE.PR, g)

    print(f"{'FAILED' if fails else 'ok'}: wait end scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


def part_wait_loop():
    """Scenario test for the minute wait-loop walk (waits/wait_loop.py, audit/wait_loops.py, service/audit_ticks._loop_tick): a ring of items that wait on each other is found within a minute and told to the movers.
Fixture items staged in a scratch store, messages replaced by recorders, no live store, no network, no model call.

  1  the ring finder on plain data: a ring of two, of three and of one (an `after` on itself); a ring written in words (an open step that waits for another item) beside an `after`; an acyclic chain, a link to a closed item and a link
     to an item that does not exist are no ring; a step that names its own item is no wait; the fingerprint is the same for the same ring under either name of a link and differs for another ring; the answer does not depend on the order the
     items are read; a part with more than one ring is told as the shortest ring through the newest link; the newest link is the one written last, the higher item number settling a tie
  2  the walk on a staged store: a link-link ring of two, of three and a link-words ring are each found, and one finding goes to each item's mover, naming the ring, the newest link and what to do; nothing is found in a chain, a closed target
     or a missing target, and nothing is written for them
  3  the newest link: the link of the item written last is the one named, whichever item number it has; the time a link was first seen is kept in the walker's own file and a write to an item later does not make its old link new
  4  told once: a ring that stands is not told again the next minute, nor because its items were written; it is told again on the audit's re-tell cadence, as a later try; a ring that changes is told at once; a ring that ended leaves the
     record and is told afresh when it comes back
  5  the pass: a dry run sends and writes nothing; a daily run in progress stands the pass still; the cap on one pass's messages; a failed delivery is tried again; a quiet board reads no item whole and writes nothing; the store walk reads a
     file again only when it changed
  6  the server's tick: it stands still when the audit is off or in agent mode, and runs the pass through the server's own message function; it is a paced, board-gated tick of the fleet group, after the hand-back tick
  7  the weekly report: the loops found in the week are one line of the refusal report, the week before beside it, and no line when there were none
  8  what is a wait: a step's words link two items only where the item is what is waited for ("after merging, post the result on <item>" is none, "wait for <item>" is one); a done step is no wait; the item lines of a list of
     waits make a link in mode all and none in mode any; two items of different letters that share a number are told apart (the issue letter's is the one a `board#N` names), in the walk and in the telling; the shortest
     ring through the newest link is the one told

    tests/run-suite wait_passes        → exit 0 / 1"""
    import datetime as dt, json, os, pathlib, random, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="waitloop-"); T = pathlib.Path(tmp)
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

    from stackshot.core import config as _cfg; from stackshot.audit import audit; from stackshot.audit import audit_run as AR; from stackshot.audit import wait_loops as WL
    from stackshot.waits import wait_loop as L
    H = 3600; now = time.time()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    CREATOR = "00000000-0000-4000-8000-000000000001"
    def item(i, status="open", wrote=None, after=None, nxt="home-agent: build it", letter="a", **meta):
        """One item <letter>{i} (a by default): open, waiting behind `after` (a list of ids), its next line `nxt`, last written `wrote` (an epoch)."""
        m = {"owner": CREATOR, "project": "projects/alpha", "state": "blocked" if after else "doing", "needs": ["home-agent"], "next": nxt, **meta}
        if after: m["after"] = list(after)
        d = {"id": str(i), "subject": f"[home] item {letter}{i}", "description": "- A thing, finished when it works", "status": status, "updated": now - 9 * H if wrote is None else wrote,
             "state_updated": now - 9 * H, "confirmed": now - 9 * H, "metadata": m}
        if wrote is not None: d["written_at"] = wrote; d["written_by"] = "home-agent"
        return f"{letter}{i}", d
    STORE = T / "store"
    def put(*pairs):
        """Stage the store: exactly these items (the folder is emptied first); the walker's file cache is dropped, a rewrite within one clock tick of the same size would otherwise read as unchanged."""
        for p in STORE.glob("*/*.json"): p.unlink()
        for k, d in pairs: (STORE / k[0]).mkdir(exist_ok=True); (STORE / k[0] / f"{k[1:]}.json").write_text(json.dumps(d))
        WL._CACHE.clear()
    ROLES = {"home-agent": {"role": "background"}, "other-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
    sent = []
    def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
    def env(**kw):
        return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=kw.pop("deliver", deliver), sessions=lambda: None, **kw)
    AUD = T / "state/audit"
    def clear_state():
        if AUD.is_dir():
            for p in AUD.glob("*"): p.unlink()
        sent.clear(); WL._CACHE.clear()
    def rec(): return json.loads((AUD / WL.RECORD_FILE).read_text())
    def msgs_text(): return "\n".join(t for _to, t, _f in sent)
    def lines_of(text): return [l for l in text.splitlines() if l.startswith("board#")]
    def loop_ids(lp): return [lk.src for lk in lp.links]

    # ---- 1. the ring finder on plain data
    def raw_of(**spec):
        """{id: (status, after, words)}: spec value (after ids, words ids, status)."""
        out = {}
        for k, v in spec.items():
            after, words, status = (list(v) + [(), (), "open"][len(v):])[:3] if isinstance(v, (tuple, list)) else ((), (), "open")
            out[k] = (status, tuple(after), tuple(words))
        return out
    SHOWN = lambda *ids: {f"board#{g[1:]}": g for g in ids}
    def find(raw, stamp=None):
        e = L.links(raw, SHOWN(*raw))
        return e, L.loops(e, stamp) if stamp else L.loops(e)
    e, lps = find(raw_of(a1=(("a2",),), a2=(("a1",),)))
    check("1 a ring of two: one loop of two links, each item once", len(lps) == 1 and sorted(loop_ids(lps[0])) == ["a1", "a2"] and len(lps[0].links) == 2 and all(lk.form == L.AFTER for lk in lps[0].links), lps)
    e, lps = find(raw_of(a1=(("a2",),), a2=(("a3",),), a3=(("a1",),)))
    check("1 a ring of three, and in link order (each link's dst is the next link's src)", len(lps) == 1 and len(lps[0].links) == 3 and all(lps[0].links[i].dst == lps[0].links[(i + 1) % 3].src for i in range(3)), lps)
    e, lps = find(raw_of(a1=(("a1",),)))
    check("1 an `after` on itself is a ring of one", len(lps) == 1 and len(lps[0].links) == 1 and lps[0].links[0].src == lps[0].links[0].dst == "a1", lps)
    e, lps = find(raw_of(a1=((), ("board#" "1",))))
    check("1 a step that names its own item is no wait: no link, no ring", e == {} and lps == [], (e, lps))
    e, lps = find(raw_of(a1=(("a2",), ()), a2=((), ("board#" "1",))))
    check("1 a ring written in words on one side: an `after` and a step that waits, each link with its own form", len(lps) == 1 and sorted(lk.form for lk in lps[0].links) == [L.AFTER, L.WORDS], lps)
    e, lps = find(raw_of(a1=((), ("board#" "2",)), a2=((), ("board#" "1",))))
    check("1 a ring written in words on both sides", len(lps) == 1 and all(lk.form == L.WORDS for lk in lps[0].links), lps)
    e, lps = find(raw_of(a1=(("a2",), ("board#" "2",)), a2=(("a1",),)))
    check("1 a link written both ways is one link, and the `after` form stands", len(lps) == 1 and e[("a1", "a2")] == L.AFTER, (e, lps))
    e, lps = find(raw_of(a1=(("a2",),), a2=(("a3",),), a3=((), (), "open")))
    check("1 an acyclic chain is no ring", lps == [] and len(e) == 2, (e, lps))
    e, lps = find(raw_of(a1=(("a2",),), a2=(("a1",),), a3=(("a1",),)))
    check("1 an item that waits on a ring but is not in it is no part of it", len(lps) == 1 and sorted(loop_ids(lps[0])) == ["a1", "a2"], lps)
    e, lps = find(raw_of(a1=(("a2",),), a2=(("a1",), (), "completed")))
    check("1 a link to a closed item is no link, so no ring", lps == [] and e == {}, (e, lps))
    e2, lps2 = find(raw_of(a1=(("a9",),), a2=(("a1",),)))
    check("1 a link to an item that does not exist is no link, so no ring", lps2 == [] and ("a1", "a9") not in e2 and ("a2", "a1") in e2, (e2, lps2))
    e, lps = find(raw_of(a1=((), ("board#" "2",), "completed"), a2=((), ("board#" "1",))))
    check("1 a closed item waits on nothing: the words of its steps are no link", lps == [] and ("a1", "a2") not in e, (e, lps))
    r1 = find(raw_of(a1=(("a2",),), a2=(("a1",),)))[1][0]; r2 = find(raw_of(a1=((), ("board#" "2",)), a2=((), ("board#" "1",))))[1][0]; r3 = find(raw_of(a1=(("a2",),), a2=(("a3",),), a3=(("a1",),)))[1][0]
    check("1 the fingerprint names the ring, not the form of its links, and another ring has another", r1.fingerprint == r2.fingerprint and r1.fingerprint != r3.fingerprint and len(r1.fingerprint) == 6, (r1.fingerprint, r2.fingerprint, r3.fingerprint))
    base = {"a1": (("a2",), ()), "a2": (("a3",), ()), "a3": (("a1",), ()), "a4": (("a1",), ()), "a5": (("a6",), ()), "a6": (("a5",), ())}
    want = None; same = True
    for seed in range(8):
        ks = list(base); random.Random(seed).shuffle(ks)
        raw = {k: ("open", *base[k]) for k in ks}
        got = [(tuple(lp.links), lp.fingerprint) for lp in L.loops(L.links(raw, SHOWN(*raw)), lambda s, d: 0.0)]
        want = want or got; same = same and got == want
    check("1 the answer does not depend on the order the items are read (and the lowest item numbers come first)", same and [len(x[0]) for x in want] == [3, 2], want)
    chord = raw_of(a1=(("a2", "a3"),), a2=(("a3",),), a3=(("a1", "a2"),))
    e, _ = find(chord)
    lps = L.loops(e, lambda s, d: 5.0 if (s, d) == ("a1", "a3") else 1.0)
    check("1 a part with more than one ring is told as the shortest ring through the newest link", len(lps) == 1 and lps[0].newest == L.Link("a1", "a3", L.AFTER) and loop_ids(lps[0]) == ["a1", "a3"], lps)
    lps = L.loops(e, lambda s, d: 5.0 if (s, d) == ("a3", "a2") else 1.0)
    check("1 …through another link when that is the newest", lps[0].newest.src == "a3" and lps[0].newest.dst == "a2" and loop_ids(lps[0]) == ["a3", "a2"], lps)
    e, _ = find(raw_of(a1=(("a2",),), a2=(("a1",),)))
    check("1 the newest link is the one with the latest stamp", L.loops(e, lambda s, d: 9.0 if s == "a1" else 1.0)[0].newest.src == "a1" and L.loops(e, lambda s, d: 9.0 if s == "a2" else 1.0)[0].newest.src == "a2")
    check("1 …and a tie goes to the higher item number, whichever order the items came", L.loops(e, lambda s, d: 3.0)[0].newest.src == "a2" and L.loops(dict(reversed(list(e.items()))), lambda s, d: 3.0)[0].newest.src == "a2")
    long = {f"a{i}": (("a%d" % (i + 1),), ()) for i in range(1, 3000)}; long["a3000"] = (("a1",), ())
    raw = {k: ("open", *v) for k, v in long.items()}
    check("1 a ring of three thousand is found without reaching the recursion limit", len(L.loops(L.links(raw, SHOWN(*raw)))[0].links) == 3000)
    it_words = item(1, nxt="home-agent: wait for board#" "2 to close, then ship it")[1]
    check("1 reads: the words of an open step that waits on an item are a link, a plain line is none, a closed item reads nothing",
          L.reads(it_words) == ((), ("board#" "2",)) and L.reads(item(1, nxt="home-agent: build it")[1]) == ((), ()) and L.reads(item(1, status="completed", after=["a2"])[1]) == ((), ()), L.reads(it_words))
    check("1 reads: the `after` list and the item lines of a list of waits are links, each id once", L.reads(item(1, after=["a2", "a2", "a3"])[1])[0] == ("a2", "a3"))

    # ---- 2. the walk on a staged store
    clear_state()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a1"]))
    r = WL.loop_pass(now=now, env=env())
    fs = rec()["findings"]
    check("2 a link-link ring of two is found: one loop, one finding for each of its two items, all of the category", r["loops"] == 1 and r["fresh"] == 2 and r["found"] == 1 and sorted(f["id"] for f in fs) == ["board#" "1", "board#" "2"]
          and all(f["category"] == "wait-loop" for f in fs), (r, fs))
    check("2 …told to the movers: one message to the session that moves both, a line for each item", len(sent) == 1 and sent[0][0] == "home-agent" and sorted(l.split(" ")[0] for l in lines_of(sent[0][1])) == ["board#" "1", "board#" "2"], sent)
    txt = sent[0][1]
    check("2 …headed as a wait loop check, lines as '<id> · <check> · <evidence> · <fix>'", re.match(r"\[stackshot\] Wait loop check .+: 2 item\(s\) for you", txt) and all(len(l.split(" · ")) == 4 for l in lines_of(txt)), txt)
    check("2 …naming the ring (the newest link's item first, back to it) and the newest link", "board#" "2 → board#" "1 → board#" "2" in txt and "newest link: board#" "2's wait on board#" "1 (an after link, written " in txt, txt)
    l1 = next(l for l in lines_of(txt) if l.startswith("board#" "1 ")); l2 = next(l for l in lines_of(txt) if l.startswith("board#" "2 "))
    check("2 …and what to do: the item that holds the newest link is told to end its own wait, the other to ask its mover", "end your wait on board#" "1 (clear its `after`)" in l2 and "board#" "2's mover ends its wait on board#" "1" in l1, (l1, l2))
    check("2 …no machine and no fleet tool named in what is told", not re.search(r"sala|hp-", txt, re.I), txt)
    check("2 the record is <state>/audit/wait-loops.json, shaped like the filing pass's, and no run record", (AUD / "wait-loops.json").exists() and rec()["items_read"] == 2 and all(f.get("sent") for f in fs) and audit.runs() == [] and audit.last() is None, rec())
    check("2 the loop is one row of the loop log: its fingerprint and its items in ring order", [(x["fp"], x["items"]) for x in WL.read_log()] == [(r1.fingerprint, ["board#" "2", "board#" "1"])], WL.read_log())

    clear_state()
    put(item(11, wrote=now - 3 * H, after=["a12"]), item(12, wrote=now - 2 * H, after=["a13"]), item(13, wrote=now - H, after=["a11"]))
    r = WL.loop_pass(now=now, env=env())
    check("2 a link-link ring of three is found, and its three items are told", r["loops"] == 1 and r["fresh"] == 3 and len(lines_of(msgs_text())) == 3 and "board#" "13 → board#" "11 → board#" "12 → board#" "13" in msgs_text(), (r, msgs_text()))

    clear_state()
    put(item(21, wrote=now - 3 * H, after=["a22"]), item(22, wrote=now - H, nxt="home-agent: wait for board#" "21 to close, then ship it"))
    r = WL.loop_pass(now=now, env=env())
    txt = msgs_text()
    check("2 a link-words ring (one side waits only in its step's words) is found and both items are told", r["loops"] == 1 and r["fresh"] == 2 and sorted(f["id"] for f in rec()["findings"]) == ["board#" "21", "board#" "22"], (r, txt))
    check("2 …the newest link is the words one, said as such, and the fix says to reword the step", "newest link: board#" "22's wait on board#" "21 (a step that waits in words, written " in txt and "reword its step as the action to take now" in txt, txt)

    clear_state()
    put(item(31, wrote=now - H, after=["a32"]), item(32, wrote=now - H, after=["a33"]), item(33, wrote=now - H),                      # an acyclic chain
        item(34, wrote=now - H, after=["a35"]), item(35, status="completed", wrote=now - H, after=["a34"], outcome="done"),            # the target closed
        item(36, wrote=now - H, after=["a99"]), item(37, wrote=now - H, after=["a36"]),                                               # the target missing
        item(38, wrote=now - H, nxt="home-agent: wait for board#" "39 to close"), item(39, wrote=now - H, nxt="home-agent: wait for board#" "40 to close"),   # a chain in words
        item(40, wrote=now - H, nxt="home-agent: wait for board#" "98 to close"))                                                       # in words, the target missing
    r = WL.loop_pass(now=now, env=env())
    check("2 an acyclic chain, a closed target and a missing target are not reported (also in words), and nothing is sent", r["loops"] == 0 and r["fresh"] == 0 and sent == [] and r["links"] >= 5, (r, sent))
    check("2 …and no record and no log row is written for them", not (AUD / "wait-loops.json").exists() and WL.read_log() == [], os.listdir(AUD))

    clear_state()
    put(item(41, wrote=now - H, after=["a41"]))
    r = WL.loop_pass(now=now, env=env())
    check("2 an item that waits on itself is a ring of one: told, as its own wait", r["loops"] == 1 and r["fresh"] == 1 and "board#" "41's wait on itself" in msgs_text() and "end your wait on board#" "41" in msgs_text(), (r, msgs_text()))

    # ---- 3. the newest link, and when a link was first seen
    clear_state()
    put(item(1, wrote=now - H, after=["a2"]), item(2, wrote=now - 5 * H, after=["a1"]))
    WL.loop_pass(now=now, env=env())
    check("3 the link of the item written last is the newest, whichever item number it has (a lower number here)", "newest link: board#" "1's wait on board#" "2" in msgs_text() and "board#" "1 → board#" "2 → board#" "1" in msgs_text(), msgs_text())
    seen = json.loads((AUD / "wait-links.json").read_text())["seen"]
    check("3 the first-seen stamps are kept in the walker's own file: a link already standing counts from the last write of its item", set(seen) == {"a1>a2", "a2>a1"} and abs(seen["a1>a2"] - (now - H)) < 1 and abs(seen["a2>a1"] - (now - 5 * H)) < 1, seen)
    sent.clear()
    put(item(1, wrote=now - H, after=["a2"]), item(2, wrote=now + 600, after=["a1"]))      # a2 is written afterwards: its old link does not become the new one
    WL.loop_pass(now=now + 900, env=env())
    seen2 = json.loads((AUD / "wait-links.json").read_text())["seen"]
    check("3 a write to an item later does not make its standing link new: the stamps are as first seen", seen2 == seen and sent == [], (seen2, sent))
    clear_state()
    put(item(1, wrote=now - 5 * H, after=["a2"]), item(2, wrote=now - 5 * H, after=["a1"]))
    WL.loop_pass(now=now, env=env())
    sent.clear(); WL.loop_pass(now=now + 60, env=env())
    put(item(1, wrote=now - 5 * H, after=["a2"]), item(2, wrote=now + 120, after=["a1"]), item(3, wrote=now + 130, after=["a2"]))     # a third item joins
    r = WL.loop_pass(now=now + 120, env=env())
    check("3 an item that waits on the ring but is no part of it changes nothing: the ring is the same ring, and told no more", r["loops"] == 1 and sent == [] and r["repeats"] == 2, (r, sent))
    put(item(1, wrote=now - 5 * H, after=["a2"]), item(2, wrote=now - 5 * H, after=["a1"]))
    WL.loop_pass(now=now + 180, env=env())
    check("3 a link that is gone leaves the stamps", set(json.loads((AUD / "wait-links.json").read_text())["seen"]) == {"a1>a2", "a2>a1"}, json.loads((AUD / "wait-links.json").read_text()))

    # ---- 4. told once
    clear_state()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a1"]))
    WL.loop_pass(now=now, env=env()); first = rec(); sent.clear()
    r = WL.loop_pass(now=now + 60, env=env())
    check("4 a ring that stands is not told again the next minute", sent == [] and r["fresh"] == 0 and r["repeats"] == 2 and r["found"] == 0, (r, sent))
    check("4 …and its record is as it was (the first send's stamps stand)", rec() == first, rec())
    put(item(1, wrote=now + 100, after=["a2"], nxt="home-agent: still blocked"), item(2, wrote=now + 100, after=["a1"], nxt="home-agent: still blocked"))
    r = WL.loop_pass(now=now + 120, env=env())
    check("4 …nor because its items were written: a write is no new ring, only the re-tell cadence sends it again", sent == [] and r["fresh"] == 0 and r["repeats"] == 2, (r, sent))
    RH = _cfg.audit_remind_hours() * 3600
    r = WL.loop_pass(now=now + RH - 60, env=env())
    check("4 …not before the re-tell hours have passed", sent == [] and r["fresh"] == 0, (r, sent))
    r = WL.loop_pass(now=now + RH + 60, env=env())
    check("4 …and again once they have, worded as a later try", r["fresh"] == 2 and len(sent) == 1 and "second try" in sent[0][1], (r, sent))
    check("4 …with the count of tries on the record", sorted(f["tries"] for f in rec()["findings"]) == [2, 2], rec()["findings"])
    check("4 …a ring told again is not a new ring: the log has one row", len(WL.read_log()) == 1, WL.read_log())
    clear_state()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a1"]))
    WL.loop_pass(now=now, env=env()); sent.clear()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a3"]), item(3, wrote=now - H, after=["a1"]))      # the ring changes: the third item joins it
    r = WL.loop_pass(now=now + 60, env=env())
    check("4 a ring that changes (an item joins it) is another ring and is told at once, to all three", r["fresh"] == 3 and r["found"] == 1 and len(sent) == 1 and len(lines_of(sent[0][1])) == 3 and "board#" "3" in sent[0][1], (r, sent))
    check("4 …and the first ring's findings left the record", sorted(f["id"] for f in rec()["findings"]) == ["board#" "1", "board#" "2", "board#" "3"] and len({f["detail"].split(":")[0] for f in rec()["findings"]}) == 1, rec()["findings"])
    sent.clear()
    put(item(1, wrote=now - 3 * H), item(2, wrote=now - H), item(3, wrote=now - H))                                      # the ring ends
    r = WL.loop_pass(now=now + 120, env=env())
    check("4 a ring that ended leaves the record and sends nothing", r["loops"] == 0 and sent == [] and rec()["findings"] == [], (r, rec()["findings"]))
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a3"]), item(3, wrote=now - H, after=["a1"]))      # and it comes back
    r = WL.loop_pass(now=now + 180, env=env())
    check("4 …and is told afresh when it comes back", r["fresh"] == 3 and r["found"] == 1 and len(sent) == 1, (r, sent))
    check("4 …counted again in the log (a ring that came back is a ring found)", len(WL.read_log()) == 3, WL.read_log())

    # ---- 5. the pass
    clear_state()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a1"]))
    rd = WL.loop_pass(now=now, env=env(), dry=True)
    check("5 a dry run lists the findings and sends and writes nothing", rd["dry"] is True and len(rd["detail"]) == 2 and sent == [] and not list(AUD.glob("*")), (rd.keys(), os.listdir(AUD)))
    (AUD / f"run-{dt.date.fromtimestamp(now):%Y-%m-%d}-050000.json").write_text(json.dumps({"started": now - 60, "finished": None, "findings": []}))
    rs = WL.loop_pass(now=now, env=env())
    check("5 a daily run in progress: the pass skips, sends nothing and writes nothing", rs == {"skipped": "a daily run is in progress"} and sent == [] and not (AUD / "wait-loops.json").exists() and not (AUD / "wait-links.json").exists(), rs)
    check("5 …and a dry run is never refused for a running one", WL.loop_pass(now=now, env=env(), dry=True)["dry"] is True)
    clear_state()
    failing = lambda to, text, fyi=False: (False, "[500] down")
    WL.loop_pass(now=now, env=env(deliver=failing))
    check("5 a message no one received leaves its findings without a send stamp", not any(f.get("sent") for f in rec()["findings"]) and len(rec()["findings"]) == 2, rec()["findings"])
    r = WL.loop_pass(now=now + 60, env=env())
    check("5 …so the next minute tells the ring", r["fresh"] == 2 and len(sent) == 1 and all(f.get("sent") for f in rec()["findings"]), (r, sent))
    check("5 …and the ring is one row of the log, not two", len(WL.read_log()) == 1, WL.read_log())
    clear_state()
    real_cap = WL.LOOP_CAP; WL.LOOP_CAP = 3
    put(*[p for n in (1, 3, 5) for p in (item(n, wrote=now - 3 * H, after=[f"a{n + 1}"]), item(n + 1, wrote=now - H, after=[f"a{n}"]))])          # three rings of two: six findings
    try:
        r = WL.loop_pass(now=now, env=env())
        check("5 the cap: one pass sends at most LOOP_CAP findings, and the rest are not recorded as sent", r["fresh"] == 3 and r.get("held") == 3 and len(rec()["findings"]) == 3 and sum(len(lines_of(t)) for _to, t, _f in sent) == 3, (r, rec()["findings"]))
        sent.clear(); r = WL.loop_pass(now=now + 60, env=env())
        check("5 …and the next minute sends the others", r["fresh"] == 3 and r["repeats"] == 3 and sum(len(lines_of(t)) for _to, t, _f in sent) == 3 and len(rec()["findings"]) == 6, (r, rec()["findings"]))
    finally:
        WL.LOOP_CAP = real_cap
    clear_state()
    put(item(1, wrote=now - H), item(2, wrote=now - H))
    calls = []; real_row = WL.row_of
    WL.row_of = lambda d: (calls.append(1), real_row(d))[1]
    try:
        WL.loop_pass(now=now, env=env())
        n1 = len(calls)
        WL.loop_pass(now=now + 60, env=env())
        check("5 the store walk reads a file again only when it changed: a quiet board is parsed once", n1 == 2 and len(calls) == 2, (n1, len(calls)))
        p2 = STORE / "a/2.json"; d2 = json.loads(p2.read_text()); d2["metadata"]["after"] = ["a1"]; p2.write_text(json.dumps(d2))
        WL.loop_pass(now=now + 120, env=env())
        check("5 …a changed file is read again, and an unchanged one is not", len(calls) == 3, len(calls))
        p2.unlink()
        r = WL.loop_pass(now=now + 180, env=env())
        check("5 …a file that is gone leaves the walk", r["items"] == 1 and "a2" not in WL._CACHE[str(T / "store")], r)
    finally:
        WL.row_of = real_row
    check("5 a quiet board writes no record and no log, only (when links stand) the walker's own stamp file", not (AUD / "wait-loops.json").exists() and WL.read_log() == [])
    (STORE / "a/9.json").write_text("{not json"); (STORE / "a/x.json").write_text("{}")
    check("5 a file that does not parse is left out of the walk", WL.loop_pass(now=now + 240, env=env())["items"] == 1)
    (STORE / "a/9.json").unlink(); (STORE / "a/x.json").unlink()

    # ---- 6. the server's tick
    from stackshot.web import server      # imports the wiring that installs the service hooks
    from stackshot.service import audit_ticks as audit_ticks_svc
    from stackshot.service import messaging as _messaging
    from stackshot.service import runner as _runner
    clear_state()
    put(item(1, wrote=now - 3 * H, after=["a2"]), item(2, wrote=now - H, after=["a1"]))
    msgs = []
    real_msg = _messaging._message
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (msgs.append((to, text, sender, auth, origin, fyi)), "delivered to " + to)[1]
    try:
        _cfg.CFG["audit"]["enabled"] = False
        check("6 the tick stands still while the audit is off", audit_ticks_svc._loop_tick() is None and msgs == [])
        _cfg.CFG["audit"]["enabled"] = True; _cfg.CFG["audit"]["mode"] = "agent"
        check("6 …and in agent mode (the rollback)", audit_ticks_svc._loop_tick() is None and msgs == [])
        _cfg.CFG["audit"]["mode"] = "script"
        res = audit_ticks_svc._loop_tick()
        check("6 with the audit on it walks the store and sends through the server's own message function, as the audit's sender, from a script",
              res is not None and res["loops"] == 1 and msgs and all(m[2] == "stackshot audit" and m[3] == "server" and m[5] is False for m in msgs), (res, msgs[:1]))
        n = len(msgs)
        audit_ticks_svc._loop_tick()
        check("6 the next tick sends nothing new", len(msgs) == n)
    finally:
        _messaging._message = real_msg
    tbl = [t for t in _runner.ticks()]
    names = [t.name for t in tbl]
    lt = tbl[names.index("loop_tick")] if "loop_tick" in names else None
    check("6 the runner has a loop tick: in the fleet group, paced, board-gated, right after the hand-back tick", lt is not None and lt.group == "fleet" and lt.board is True and names.index("loop_tick") == names.index("handback_tick") + 1,
          [(t.name, t.group) for t in tbl])

    # ---- 7. the weekly report
    from stackshot.tools import refusal_report as RR
    clear_state()
    today = dt.datetime.fromtimestamp(now, _cfg.tz()).date()
    monday = RR.week_start(today) - dt.timedelta(days=7)
    a, b = RR.week_bounds(monday); p, _ = RR.week_bounds(monday - dt.timedelta(days=7))
    WL.log_found([{"at": a + 3600, "fp": "aaaaaa", "items": ["board#" "1", "board#" "2"]}, {"at": a + 2 * 86400, "fp": "bbbbbb", "items": ["board#" "3"]}, {"at": p + 3600, "fp": "cccccc", "items": ["board#" "4"]}], b + 86400)
    check("7 log_count counts the loops found in a week, and only that week", WL.log_count(a, b) == 2 and WL.log_count(p, a) == 1 and WL.log_count(b, b + 7 * 86400) == 0, (WL.log_count(a, b), WL.log_count(p, a)))
    cur, prev = RR.collect(monday)
    check("7 the week's counts carry the loops, this week and the one before", cur["loops"] == 2 and prev["loops"] == 1, (cur.get("loops"), prev.get("loops")))
    cur["calls"] = {"stackshot_update": 3}; prev["calls"] = {"stackshot_update": 2}
    txt = RR.build(monday, cur, prev)
    check("7 the report has one line for them, in the report's own form: the count and the week before", sum(1 for l in txt.splitlines() if "wait loops found" in l) == 1 and "wait loops found (items that wait on each other, told to their movers): 2; the week before 1" in txt, txt)
    none = {**cur, "loops": 0}; nonep = {**prev, "loops": 0}
    check("7 …and no line when there were none in either week, nor when the counts are not there (an older caller)", "wait loops" not in RR.build(monday, none, nonep) and "wait loops" not in RR.build(monday, {k: v for k, v in cur.items() if k != "loops"}, {k: v for k, v in prev.items() if k != "loops"}), None)
    check("7 …only the week before: the line shows the count of this week as zero", "wait loops found (items that wait on each other, told to their movers): 0; the week before 1" in RR.build(monday, none, prev), RR.build(monday, none, prev))
    check("7 the log keeps 60 days: older rows are dropped as a new one is written", (WL.log_found([{"at": b + 90 * 86400, "fp": "dddddd", "items": ["board#" "5"]}], b + 90 * 86400), WL.log_count(0, b + 10 * 86400))[1] == 0)

    # ---- 8. what is a wait: the words reader, the list modes, the numbers two letters share, the shortest ring
    bd = lambda n: f"board#{n}"
    _gh = _cfg.CFG.setdefault("github", {}); _had_letter = _gh.get("issues_letter"); _gh["issues_letter"] = "a"      # the fixtures' items are a<n>: the issue letter, as the board's own board#N names it
    def walk_loops(*pairs, at=None):
        """Stage the store, walk once on a clean slate, and give the pass's result."""
        clear_state(); put(*pairs)
        return WL.loop_pass(now=at or now, env=env())
    def pair_words(phrase, n=2):
        """Item a1 whose step says `phrase` (it names item n) and item a2 that waits behind a1: a loop only if the step really waits for a2."""
        return (item(1, wrote=now - H, nxt=f"home-agent: {phrase.format(B=bd(n))}"), item(2, wrote=now - H, after=["a1"]))
    for i, phrase in enumerate(("after merging, post the result on {B}", "when done, tell {B}", "once shipped, close {B}", "once I finish, {B} can start"), 1):
        r = walk_loops(*pair_words(phrase))
        check(f"8 not a wait ({i}): a step that only names the item it acts on afterward ('{phrase.format(B='<item>')}') makes no link, no loop, no message", r["loops"] == 0 and sent == [] and L.waits_on(phrase.format(B=bd(2))) == [], (r, sent))
    r = walk_loops(item(61, letter="a", wrote=now - H, nxt=f"home-agent: once the spike is proven, start build 2 and the answer tools of {bd(62)}"), item(62, letter="a", wrote=now - H, after=["a61"]))
    check("8 not a wait (5): an open item that is told to start a later one, which waits behind it (a chain), is no loop and is told nothing", r["loops"] == 0 and sent == [] and r["links"] == 1, (r, sent))
    bad = []
    for phrase in ("wait for {B} to close", "waiting on {B}", "waits on {B} to close", "awaiting {B}", "blocked on {B}", "blocked by {B}", "pending {B}", "wait until {B} closes", "until {B} is closed",
                   "after {B} lands", "once {B} is merged", "when {B} is done", "after the item {B} is answered"):
        r = walk_loops(*pair_words(phrase + ", then ship it"))
        if not (r["loops"] == 1 and r["fresh"] == 2 and L.waits_on(phrase.format(B=bd(2))) == [bd(2)]): bad.append((phrase, r["loops"]))
    check("8 a wait: each phrase that waits for the item is a link, and the ring with an `after` back is found and told to both", not bad, bad)
    bad = [p_ for p_ in ("do not wait for {B}", "no need to wait until {B} closes", "wait for {B} or a day", "either {B} lands or the date comes", "wait for it unless {B} is closed", "tell {B}, once it is done", "close {B}") if L.waits_on(p_.format(B=bd(2)))]
    check("8 not a wait: a negation, an alternative and an id that is only the object of an action are skipped, an ambiguous clause is no link", not bad, bad)
    check("8 a wait stays one when the words stand on a line of a longer step, and a code span or a fenced block is not read",
          L.waits_on(f"home-agent: build it.\nThen wait for {bd(3)} to close.") == [bd(3)] and L.waits_on(f"home-agent: run `wait for {bd(3)}`") == [] and L.waits_on(f"home-agent: x\n```\nwait for {bd(3)}\n```") == [])

    stepdone = {"text": f"home-agent: wait for {bd(2)} to close", "status": "done", "by": "home-agent", "at": 1}
    r = walk_loops(item(1, wrote=now - H, steps=[stepdone]), item(2, wrote=now - H, after=["a1"]))
    check("8 a done step is no wait: its words make no link, and no loop", L.reads(item(1, steps=[stepdone])[1]) == ((), ()) and r["loops"] == 0 and sent == [], (r, sent))
    r = walk_loops(item(1, wrote=now - H, steps=[{**stepdone, "status": "dropped"}]), item(2, wrote=now - H, after=["a1"]))
    check("8 …nor a dropped step", r["loops"] == 0 and sent == [], (r, sent))

    lst = lambda mode, *waits: dict(wait_kind="list", wait_mode=mode, until="2099-01-05", waits=list(waits))
    ITEM2, TIME = {"kind": "item", "after": "a2"}, {"kind": "time", "until": "2099-01-03"}
    r = walk_loops(item(1, wrote=now - H, **lst("all", ITEM2, TIME)), item(2, wrote=now - H, after=["a1"]))
    check("8 a list of waits in mode all: its item line is a link, and the ring is found and told", r["loops"] == 1 and r["fresh"] == 2 and r["links"] == 2 and sorted(f["id"] for f in rec()["findings"]) == [bd(1), bd(2)], (r, sent))
    r = walk_loops(item(1, wrote=now - H, **lst("any", ITEM2, TIME)), item(2, wrote=now - H, after=["a1"]))
    check("8 the same list in mode any is no link (it ends when the time comes): no loop, nothing told", r["loops"] == 0 and r["links"] == 1 and sent == [], (r, sent))
    check("8 reads: mode any reads no item line, mode all reads it, an item waiting on a plain `after` beside an any list keeps the `after`",
          L.reads(item(1, **lst("any", ITEM2, TIME))[1]) == ((), ()) and L.reads(item(1, **lst("all", ITEM2, TIME))[1]) == (("a2",), ()) and L.reads(item(1, after=["a3"], **lst("any", ITEM2, TIME))[1]) == (("a3",), ()))

    # two letters of one number: the issue letter's item (a, set below) and a closed one of another letter (q)
    closed = lambda i: item(i, letter="q", status="completed", wrote=now - 9 * H, outcome="done")
    r = walk_loops(item(61, letter="a", wrote=now - H, nxt=f"home-agent: wait for {bd(62)} to close"), item(62, letter="a", wrote=now - H, after=["a61"]), closed(61), closed(62))
    check("8 a ring is found where closed items of another letter share the numbers (board#N is the issue letter's item, not the later letter's closed one)", r["loops"] == 1 and r["fresh"] == 2 and r["links"] == 2, (r, sent))
    r1_ = walk_loops(item(61, letter="a", wrote=now - H, after=["a62"]), item(62, letter="a", wrote=now - H, after=["a61"]), closed(61), closed(62))
    n1 = len(sent); r2_ = WL.loop_pass(now=now + 60, env=env()); r3_ = WL.loop_pass(now=now + 120, env=env())
    check("8 …and a ring told once is not told again the next minute, nor the one after, though the closed items share its numbers", r1_["fresh"] == 2 and n1 == 1 and r2_["fresh"] == 0 and r3_["fresh"] == 0 and len(sent) == 1 and r2_["repeats"] == 2, (r1_, r2_, r3_, len(sent)))
    check("8 the shown id of a shared number is the issue letter's whatever its status, else an open one, else the lowest letter",
          WL.by_shown_of({"a5": "completed", "q5": "open", "r5": "open"})[bd(5)] == "a5" and WL.by_shown_of({"q5": "completed", "r5": "open"})[bd(5)] == "r5" and WL.by_shown_of({"q5": "open", "r5": "open"})[bd(5)] == "q5")

    # the shortest ring through the newest link: a ring of four with a shorter way back inside it
    e, _ = find(raw_of(a1=(("a2",),), a2=(("a3", "a4"),), a3=(("a1",),), a4=(("a5",),), a5=(("a1",),)))
    lps = L.loops(e, lambda s, d: 5.0 if (s, d) == ("a1", "a2") else 1.0)
    check("8 a ring of four with a shorter ring inside it: the ring told is the shortest through the newest link, not the first one found", len(lps) == 1 and loop_ids(lps[0]) == ["a1", "a2", "a3"], lps)

    if _had_letter is None: _gh.pop("issues_letter", None)
    else: _gh["issues_letter"] = _had_letter
    if fails:
        print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
    print(f"ok: wait loop scenario, {len(ran)} checks")


def part_wait_tells():
    """Scenario test for the tells a wait gets and for how an item wait reads (stackshot/model/wait_tells.py, `_wait_tells` in stackshot/service/update.py, `model.words`) — a scratch store, fixture items, the tools
called in-process, no server socket, no network, no model call.

A wait is for what cannot be had now: an outside party, a vendor, a date, or a park the user asked for. Three changes keep it so:

  1  own read      a write that sets a wait on stackshot's own count, dry run or watch (the wait_basis, the wait_event or the wait reason says so: the dry-run count, the watch count, the sent-mail watch) gets one note on its
                   reply, saying to read or stage it now; the write is stored all the same; a reason that names an outside party (a vendor, an auditor, their site), the next or the status line alone, a soak window and a
                   bare "watch" or "count" get none; a write that sets no wait gets none
  2  front answer  a back session's write whose wait_basis or next waits on a front agent's answer ("waiting on <front>'s answer", "once <front> replies") gets one note saying the call is the writer's, or goes to the
                   user as options; a front agent only told something, an `after` on an item a front agent holds (a dependency on its work), a front agent's own write, a session no page lists as back, a retired front
                   agent and a wait that names no front agent get none; a failed roles read keeps the write stored
  3  after wait     the model line of an item that waits after another item names only that item: the backstop it also carries stays stored, and is not printed; a wait on a date alone still prints its date

    tests/run-suite wait_passes        -> exit 0 / 1"""
    import contextlib, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="waittells-"); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK)

    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml      # never the host's session store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1                 # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    toml, n = re.subn(r'(?m)^wait_alias_until = "[^"]*"', 'wait_alias_until = "2020-01-01"', toml); assert n == 1      # the window of the old wait parameters (wake, ask_by, hold) is shut for the whole suite: no write here may lean on one, so no date can end this suite
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)                                           # an isolated HOME
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "state", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "marsh-builder", "quill-agent", "home-other", "marsh-second"), 1)}
    (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("900")
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/quill": {"title": "Quill", "name": "Quill", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                   "board": [], "board_open": 0, "agents": {"quill-agent": "the front", "marsh-builder": "the back", "marsh-second": "the second back"},
                                                                                   "back_agents": {"marsh-builder": "the back", "marsh-second": "the second back"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/quill.md").write_text("---\ntitle: Quill\ndisplay-name: home-stew\nagents:\n  quill-agent: the front\n  background:\n    marsh-builder: the back\n    marsh-second: the second back\n---\n\n# Quill\n")
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()})); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""))

    from fastmcp.exceptions import ToolError
    from stackshot.model import model as _model
    from stackshot.model import wait_tells as _wtell
    from stackshot.anchors import anchors as _anc
    from stackshot.web import server
    from stackshot.service import audit_ticks as audit_ticks_svc, telling, update as _upd_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.web.ui import releasing as _rel
    _rel._run = lambda argv: ""      # no release unit runs here, never the host's


    @contextlib.contextmanager
    def patched(owner, **kv):
        """Names of a module replaced for a case, put back after."""
        old = {k: getattr(owner, k) for k in kv}
        for k, v in kv.items(): setattr(owner, k, v)
        try: yield
        finally:
            for k, v in old.items(): setattr(owner, k, v)
    def outcome(thunk):
        try: return ("ok", thunk())
        except ToolError as e: return ("refused", str(e))
        except Exception as e: return ("raised", f"{e.__class__.__name__}: {e}")

    import datetime as dt
    NOW = time.time()
    BACK = "marsh-builder"; BACK2 = "marsh-second"; FRONT = "quill-agent"; OTHER = "home-other"; PROJECT = "projects/quill"
    FUT = (dt.datetime.fromtimestamp(NOW, dt.timezone(dt.timedelta(hours=4))) + dt.timedelta(days=10)).strftime("%Y-%m-%d")      # past the 7-day cap of a wait: a wait_basis stands for it, and no hold (an old parameter) is needed
    NEAR = (dt.datetime.fromtimestamp(NOW, dt.timezone(dt.timedelta(hours=4))) + dt.timedelta(days=3)).strftime("%Y-%m-%d")      # inside the 7-day cap of a wait: a date alone, no reason needed
    def put(i, status="open", **meta):
        it = {"id": str(i), "gid": f"a{i}", "subject": f"[home] item {i}", "description": "- A thing", "status": status, "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600,
              "metadata": {"project": PROJECT, "next": f"{BACK}: do it", **meta}}
        (T / f"store/a/{i}.json").write_text(json.dumps(it), encoding="utf-8")
    def read(i): return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))
    def update(i, **kw):
        kw.setdefault("sender", BACK)
        with patched(_web_publish, _publish=lambda *a, **k: None), patched(telling, tell_woken=lambda *a, **k: None), patched(audit_ticks_svc, _mover_subagents=lambda *a, **k: []):
            return outcome(lambda: _wt_update.stackshot_update(f"a{i}", **kw))
    def update_raw(i, **kw):
        """The service entry itself (update_item), with the arguments the tool would not pass (a None where it passes a string)."""
        with patched(_web_publish, _publish=lambda *a, **k: None), patched(telling, tell_woken=lambda *a, **k: None), patched(audit_ticks_svc, _mover_subagents=lambda *a, **k: []):
            return outcome(lambda: _upd_svc.update_item(f"a{i}", **kw))
    def reset():
        put(1, mover=BACK)
        put(2, mover=FRONT, next=f"{FRONT}: answer the question")        # an item a front agent holds
        put(3, mover=BACK2)                                                # an item another back agent holds
        put(4, status="completed", mover=FRONT, outcome="done")
    reset()
    OWN, FRONT_NOTE = _wtell.OWN_READ_NOTE, "a front agent. A call that is not Oliver's is yours to decide"
    def has_own(got): return got[0] == "ok" and OWN in got[1]
    def has_front(got): return got[0] == "ok" and FRONT_NOTE in got[1]
    def waits(i): return bool(read(i)["metadata"].get("until") or read(i)["metadata"].get("hold"))

    # ---------------------------------------------------------------- the words
    OWN_YES = ("the dry-run count can be read 2099-01-01", "the watch count is read on 2099-01-01", "the sent-mail watch shows it", "the watch result is in", "a count the server keeps", "stackshot's own count is read on 2099-01-01")
    OWN_NO = ("the vendor visits on a date", "error-log soak ends", "a 7-day watch of the logs", "recount", "the count of rows", "until the count shows", "the auditor publishes the vote count on 2099-01-01",
              "the translator returns the word count and the final count of strings on 2099-01-01", "the vendor's dry run at their site on 2099-01-01", "the dry-run count at the partner's, their site", "a customer dry run",
              "the bank's dry run", "Oliver's own count of receipts", "the web server's count of requests at the CDN", "The dry run passed; wait for the soak window to end", "a dry run is read",
              "the dry-run count was read; wait for the soak window to end", "the watch count is read before the deadline", "the dry-run count is read after the release date")
    check("0 the matcher reads the dry-run or watch count, the sent-mail watch, the watch result, stackshot's own count and a count the server keeps", all(_wtell.own_read(t) for t in OWN_YES), [t for t in OWN_YES if not _wtell.own_read(t)])
    check("0 …and not an outside party's count or dry run, a bare dry run, own or server's count, another blocker (a soak, a window, a deadline), a bare watch or count", not any(_wtell.own_read(t) for t in OWN_NO), [t for t in OWN_NO if _wtell.own_read(t)])
    OUTSIDE_PROBES = {"vendor": "the vendor's dry-run count", "auditor": "the dry-run count the auditor reads", "partner": "the dry-run count at the partner's", "customer": "the customer's dry-run count",
                      "supplier": "the supplier's watch count", "translator": "the dry-run count the translator returns", "contractor": "the contractor's watch count", "their": "the dry-run count at their site",
                      "outside": "an outside dry-run count", "external": "the external dry-run count"}
    for _w, _t in OUTSIDE_PROBES.items():
        check(f"0 the outside word '{_w}' alone silences a reason that reads as an own count: {_t}", not _wtell.own_read(_t) and _wtell.own_read(_t.replace(_w, "x")), (_t, _wtell.own_read(_t), _wtell.own_read(_t.replace(_w, "x"))))
    check("0 …a reason is read on its own: an outside word in another reason does not silence it, one in the same reason does", _wtell.own_read("the vendor visits on a date", "the dry-run count can be read") and not _wtell.own_read("the dry-run count can be read, the vendor visits"), None)
    FRONT_YES = ("waiting on quill-agent's answer on 2099-01-01", "continue once quill-agent replies", "waiting for quill-agent", "quill-agent's answer is due 2099-01-01",
                 "asks quill-agent whether to ship", "wait until quill-agent decides", "Waiting on Quill-Agent's decision", "expecting quill-agent's answer", "waiting for the answer from quill-agent",
                 "need quill-agent's answer by 2099-01-01", "waiting on quill-agent to decide", "waiting on quill-agent for the go-ahead", "pending quill-agent's reply")
    FRONT_NO = ("once built, tell quill-agent what the vendor says", "build the parser", "waiting on old-quill-agent's answer", "wait for quill-agent-two's answer", "waiting on the vendor's answer", "quill-agent wrote the page",
                "quill-agent reviews the page on 2099-01-01", "waiting on quill-agent to be told", "waiting on quill-agent to be told the answer", "waiting on quill-agent to finish the build", "tell quill-agent the answer is due", "x-quill-agent's answer is due on a date",
                "waiting on quill-agent to merge the PR that adds the decision page", "waiting on quill-agent to ship the reply-handling feature", "waiting on quill-agent for the word count script",
                "waiting on quill-agent to finish the build and confirm the artifacts", "Ask quill-agent for the build artifacts", "Quill-agent's answer is already in; wait for the soak to end",
                "after quill-agent confirmed the schema last week, continue", "asked quill-agent for the go-ahead yesterday; got it", "no need for quill-agent's answer", "waited on quill-agent's answer yesterday")
    check("0 a front agent is named when it is waited on, asked or waited for to answer or decide", all(_wtell.front_named([t], [FRONT]) == FRONT for t in FRONT_YES), [t for t in FRONT_YES if _wtell.front_named([t], [FRONT]) != FRONT])
    check("0 …and not when it is only told, named with no wait, a longer name, an outside party's answer, its real work, an answer in another clause or a past tense", not any(_wtell.front_named([t], [FRONT]) for t in FRONT_NO), [t for t in FRONT_NO if _wtell.front_named([t], [FRONT])])
    check("0 …and a name that is no front agent (a back agent) is never returned", not _wtell.front_named(["waiting on marsh-builder's answer"], [FRONT]) and not _wtell.front_named(["waiting on quill-agent's answer"], []), None)

    LONG = "a" * 5000
    LONG_LINES = [f"waiting on {LONG}", f"waiting for {LONG}'s answer", f"{LONG}'s answer is waiting", f"ask {LONG} for", f"until {LONG} decides", f"{LONG}'s {LONG}'s answer waiting", f"waiting {LONG}-{LONG} the answer from {LONG}"] * 6
    _t0 = time.time(); _got = _wtell.front_named(LONG_LINES, [FRONT]); _took = time.time() - _t0
    check("0 a line of one 5,000-character token (forty-two of them) is read in linear time: it names nobody and returns fast", _got == "" and _took < 2.0, (_got, round(_took, 2)))
    check("0 …and so does a line of that token in a name that is a front agent's longer name", _wtell.front_named([f"waiting on {FRONT}-{LONG}'s answer"], [FRONT]) == "", None)

    _calls = []
    def _counting_roles():
        _calls.append(1); return _anc_real_roles()
    _anc_real_roles = _anc.session_roles
    with patched(_anc, session_roles=_counting_roles):
        quiet = _upd_svc._wait_tells(BACK, ["the vendor ships the part"], [f"{BACK}: build the parser"], True)
        n_quiet = len(_calls)
        loud = _upd_svc._wait_tells(BACK, [f"waiting on {FRONT}'s answer"], [""], True)
        n_loud = len(_calls)
        own_only = _upd_svc._wait_tells(BACK, ["the dry-run count can be read"], [""], True)
        n_own = len(_calls)
    check("7 the roles are not read when no text could name a front agent and none reads as an own count", quiet == "" and n_quiet == 0, (quiet, n_quiet))
    check("7 …they are read when a text waits on someone, and when a reason reads as an own count (the writer's role gates that note)", FRONT_NOTE in loud and n_loud == 1 and OWN in own_only and n_own == 2, (n_loud, n_own))

    # ---------------------------------------------------------------- 1. own read
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}")
    check("1 a park whose wait_basis says the dry-run count can be read gets the note, and is stored", has_own(got) and waits(1), (got, read(1)["metadata"]))
    check("1 …the note is one line that says to read or stage it now and to park only for an outside party, a vendor or a date", got[1].count(OWN) == 1 and "read or stage that now" in got[1] and "a vendor or a date" in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the watch count is read on {FUT}")
    check("1 a wait_basis that says the watch count is read gets the note", has_own(got) and waits(1), got)
    reset()
    got = update(1, sender=OTHER, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}")
    check("1 a session no page lists as back gets no own-read note (it is for back and builder sessions), and the write is stored", got[0] == "ok" and OWN not in got[1] and waits(1), got)
    reset()
    put(2, mover=FRONT, next=f"{FRONT}: answer the question")
    got = update(2, sender=FRONT, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}")
    check("1 a front agent's own write gets no own-read note either, and the write is stored", got[0] == "ok" and OWN not in got[1] and waits(2), got)
    reset()
    got = update(3, sender=BACK2, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}")
    check("1 another back session gets the own-read note (the role is back, whichever item it moves)", has_own(got), got)
    reset()
    _old_wake, _old_hold = update(1, wake=FUT), update(1, until=FUT, hold=True, wait_basis="x")
    check("1 the old wait parameters are refused in this suite (the alias window is shut), so no write here leans on one", _old_wake[0] == "refused" and "not a parameter any more" in _old_wake[1] and _old_hold[0] == "refused" and "not a parameter any more" in _old_hold[1], (_old_wake, _old_hold))
    reset()
    PROBES = ((f"the vendor visits on {FUT}", f"{BACK}: compare the count of rows"), (f"the auditor publishes the vote count on {FUT}", None),
              (f"the translator returns the word count and the final count of strings on {FUT}", None), (f"the vendor's dry run at their site on {FUT}", None),
              (f"the vendor ships the part on {FUT}", f"{BACK}: dry run passed on Tuesday; wait for the vendor"), (f"the vendor signs off on {FUT}", f"{BACK}: after the vendor signs off, re-run the dry run"),
              (f"the dry-run count can be read {FUT}, once the vendor is done", None))
    for basis, nxt in PROBES:
        got = update(1, until=FUT, wait_kind="time", wait_basis=basis, **({"next": nxt} if nxt else {}))
        check(f"1 an outside party's wait gets no note: {basis[:56]} / {nxt}", got[0] == "ok" and OWN not in got[1] and waits(1), got)
        reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the error-log soak ends {FUT}")
    check("1 a soak window the work itself needs gets no note", got[0] == "ok" and OWN not in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the soak window ends {FUT}", next=f"{BACK}: read the dry run output once the date comes")
    check("1 a next that says to read the dry run, with a soak reason, gets no note (the next is no reason)", got[0] == "ok" and OWN not in got[1] and waits(1), got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the soak window ends {FUT}", work={"text": "waiting for the dry-run count", "state": "in progress"})
    check("1 a status line that says the dry-run count gets no note (the status line is no reason)", got[0] == "ok" and OWN not in got[1], got)
    reset()
    got = update(1, next=f"{BACK}: read the dry run output")
    check("1 the same next with no wait set gets no note", got[0] == "ok" and OWN not in got[1] and not waits(1), got)
    reset()
    got = update(1, wait_kind="relay", wait_event="the dry-run count can be read", until=NEAR)
    check("1 a wait_event that says the dry-run count can be read gets the note", has_own(got), got)
    reset()
    put(1, mover=BACK, until=FUT, hold=True, wait_basis={"text": f"the dry-run count can be read {FUT}", "wake": FUT, "by": BACK, "at": 1})
    got = update(1, next=f"{BACK}: still on it")
    check("1 a write that sets no wait (the stored basis is not this write's) gets no note", got[0] == "ok" and OWN not in got[1], got)
    reset()

    # ---------------------------------------------------------------- 2. front answer
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
    check("2 a wait_basis that names a front agent's answer gets the note naming the agent, and is stored", has_front(got) and FRONT in got[1] and waits(1), (got, read(1)["metadata"]))
    check("2 …the note says to decide it or put it to Oliver as a decision with options, and that the answer is no wait", got[1].count(FRONT_NOTE) == 1 and "as a decision with options and your recommendation" in got[1] and "is no wait" in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", next=f"{BACK}: waiting on {FRONT}'s answer on {FUT}", wait_basis=f"the soak window ends {FUT}")
    check("2 a next that waits on a front agent's answer gets the note", has_front(got), got)
    reset()
    got = update(1, until=FUT, wait_kind="time", next=f"{BACK}: continue once {FRONT} replies", wait_basis=f"the soak window ends {FUT}")
    check("2 a next that waits until a front agent replies gets the note", has_front(got), got)
    reset()
    put(1, mover=BACK, until=FUT)
    got = update(1, after=["a3"], next=f"{BACK}: continue once {FRONT} replies")
    check("2 a write whose only wait is an after link still gets the note when its next waits on the front agent", has_front(got) and read(1)["metadata"].get("after"), (got, read(1)["metadata"]))
    reset()
    got = update(1, after=["a2"], until=NEAR)
    check("2 an after on an item a front agent holds is a dependency on its work: no note, stored", got[0] == "ok" and FRONT_NOTE not in got[1] and read(1)["metadata"].get("after"), got)
    reset()
    put(2, mover=FRONT, next=f"{FRONT}: build the parser")
    got = update(1, after=["a2"], until=NEAR, next=f"{BACK}: continue after the parser is built")
    check("2 …also when the front agent's own next is work", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", next=f"{BACK}: once built, tell {FRONT} what the vendor says", wait_basis=f"the vendor ships the part on {FUT}")
    check("2 a front agent only told what an outside party says gets no note", got[0] == "ok" and FRONT_NOTE not in got[1] and waits(1), got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"waiting on x-{FRONT}'s answer on {FUT}")
    check("2 a longer name that ends in a front agent's name gets no note", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"{FRONT} reviews the page on {FUT}")
    check("2 a front agent named with no waiting or answer word gets no note", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the vendor's answer is due {FUT}")
    check("2 a wait on an outside answer gets no note", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"waiting on {BACK2}'s answer on {FUT}")
    check("2 a wait on another back agent's answer gets no note", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    put(2, mover=FRONT, next=f"{FRONT}: answer the question")
    got = update(2, sender=FRONT, until=FUT, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
    check("2 a front agent's own write gets no note", FRONT_NOTE not in got[1], got)
    reset()
    put(1, mover=OTHER, next=f"{OTHER}: do it")
    got = update(1, sender=OTHER, until=FUT, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
    check("2 a session no page lists as back gets no note", FRONT_NOTE not in got[1], got)
    reset()
    put(5, mover=BACK, next=f"{BACK}: waiting on {FRONT}'s answer")
    got = update(5, next=f"{BACK}: carry on")
    check("2 a write that sets no wait gets no note", got[0] == "ok" and FRONT_NOTE not in got[1], got)
    reset()
    got = update(1, mover=BACK2, until=NEAR, next=f"{BACK2}: ask {FRONT} whether to ship the page")
    check("2 a hand-over that carries a date (its backstop, no wait) gets no front note, and the date is kept as the backstop, no wait", got[0] == "ok" and FRONT_NOTE not in got[1] and not read(1)["metadata"].get("until") and NEAR in json.dumps(read(1)["metadata"]), (got, read(1)["metadata"]))
    reset()
    got = update(1, next=f"{BACK}: ask {FRONT} whether to ship the page")
    check("2 a write whose next asks a front agent and that sets no wait gets no note", got[0] == "ok" and FRONT_NOTE not in got[1] and not waits(1), (got, read(1)["metadata"]))
    reset()
    got = update(1, hold=True, recycle=True, next=f"{BACK}: ask {FRONT} whether to ship the page")
    check("2 a hold alone (a park on a pane recycle: no date, no kind, no reason of its own) counts as setting a wait: the front agent asked in the next is told", has_front(got) and waits(1), (got, read(1)["metadata"]))
    reset()
    got = update(1, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}", next=f"{BACK}: ask {FRONT} whether to ship the page")
    check("2 a write that reads as both gets both notes: the front note does not replace the own-read note", has_own(got) and has_front(got) and got[1].count("(note:") == 2, got)
    reset()
    got = update(4, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
    check("2 a closed item is not told", FRONT_NOTE not in got[1] and read(4)["status"] != "open", (got, read(4)["status"]))
    reset()
    put(1, mover=BACK, until=NEAR, wait_kind="time", wait_basis={"text": f"waiting on {FRONT}'s answer", "wake": NEAR, "by": BACK, "at": 1})
    got = update(1, status="completed", outcome="done", reason="done", outcome_text="- done")
    check("2 …and the write that closes an item that waited on a front agent's answer is not told either", got[0] == "ok" and FRONT_NOTE not in got[1] and OWN not in got[1] and read(1)["status"] == "completed", (got, read(1)["status"]))
    reset()
    got = update_raw(1, sender=BACK, next=f"{BACK}: carry on", wait_basis=None)
    check("7 a wait_basis that is no string (None) on a write with no wait is read as empty: the write is stored, never raised", got[0] == "ok" and "carry on" in json.dumps(read(1)["metadata"]), got)
    reset()
    real = _anc.session_roles()
    check("2 (the fixture) the roles list the front agent as front and the back agent as back", real.get(FRONT, {}).get("role") == "front" and real.get(BACK, {}).get("role") == "back", {k: real.get(k) for k in (FRONT, BACK)})
    with patched(_anc, session_roles=lambda: {**real, FRONT: {**real[FRONT], "retired": True}}):
        got = update(1, until=FUT, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
    check("2 a retired front agent is not one to wait on: no note, stored", got[0] == "ok" and FRONT_NOTE not in got[1] and waits(1), got)
    reset()
    def _boom(): raise RuntimeError("roles unreadable")
    with patched(_anc, session_roles=_boom):
        got = update(1, until=FUT, wait_kind="time", wait_basis=f"waiting on {FRONT}'s answer, due {FUT}")
        got2 = update(1, until=FUT, wait_kind="time", wait_basis=f"the dry-run count can be read {FUT}")
    check("2 a failed roles read keeps the write stored, with no front note", got[0] == "ok" and FRONT_NOTE not in got[1] and waits(1), got)
    check("2 …and the own-read note, which needs no roles, still comes", has_own(got2), got2)
    reset()

    # ---------------------------------------------------------------- 3. an after wait shows only the item
    BACKSTOP = "2099-03-09"
    now = NOW
    def mod_of(**meta):
        it = {"status": "open", "gid": "a9", "subject": "x", "metadata": {"project": PROJECT, "mover": BACK, "needs": [BACK], **meta}}
        return _model.derive(it, now, after_open=lambda i: ["a8"])
    line = _model.words(mod_of(wait_kind="item", after=["a8"], until=BACKSTOP, mover=BACK), derived=False, shown=lambda g: "item-" + g[1:])
    check("3 words: an after wait with a backstop prints only the item it waits on", line == f"model: waiting on the close of item-8 · mover {BACK}", line)
    check("3 words: a wait on a date alone still prints its date", BACKSTOP in _model.words(mod_of(hold=True, until=BACKSTOP, wait_kind="time", mover=BACK), derived=False), _model.words(mod_of(hold=True, until=BACKSTOP, wait_kind="time", mover=BACK), derived=False))
    check("3 words: an anchor wait keeps its backstop", BACKSTOP in _model.words(mod_of(wait_kind="anchor", wait_anchor="https://example.org/pull/1", wait_event="PR merged", until=BACKSTOP, mover=BACK), derived=False),
          _model.words(mod_of(wait_kind="anchor", wait_anchor="https://example.org/pull/1", wait_event="PR merged", until=BACKSTOP, mover=BACK), derived=False))
    empty = _model.words(mod_of(wait_kind="item", after=[], until=BACKSTOP, mover=BACK), derived=False)
    check("3 words: an item wait with no item stored keeps the old date line, never a bare close of no item", BACKSTOP in empty, empty)
    got = update(1, after=["a3"], until=NEAR)
    shown = _wt_get.stackshot_get("a1")
    mline = next((ln for ln in shown.splitlines() if ln.startswith("model:")), "")
    check("3 through the tool: a stored after with a backstop is told by get as the close of the item alone", mline.startswith("model: waiting on the close of ") and NEAR not in mline and "until" not in mline, (got, mline))
    check("3 …and the backstop is still stored and in force", NEAR in json.dumps(read(1)["metadata"]) and bool(read(1)["metadata"].get("after")), read(1)["metadata"])

    print(f"wait_tells scenario: {len(ran) - len(fails)}/{len(ran)} checks")
    _scratch.cleanup()
    if fails:
        print("FAILED:", *fails, sep="\n  "); sys.exit(1)
    print(f"ok: wait_tells scenario, {len(ran)} checks")


_parts.main(__file__, "wait_passes", [("wait_end", part_wait_end, []), ("wait_loop", part_wait_loop, []), ("wait_tells", part_wait_tells, [])])
