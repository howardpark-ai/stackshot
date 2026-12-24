"""The close notices between items and the count of verifying items.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite worded_waits  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_close_names_lines():
    """Scenario test for what the close notice to a named open item leaves out: a completed item, and an item the closed item's text only points at (a line that is nothing but a pointer: "duplicate of #N", a list of items, a link); an id in a sentence that states a changed fact still tells — fixture items made by the test, no live store, no network, no server socket, no model call.

  1  completed      a named item that is completed → nobody told
  2  pointer lines  an id only in lines that are nothing but a pointer ("duplicate of", "same as", "reworded my open items", an item list, a link) → nobody told
  3  fact           an id in any line with a word besides the pointer (a fact, or a fact that ends in a pointer phrase) → its mover hears one notice; an id in a pointer line and also in such a sentence tells too

    tests/run-suite worded_waits        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="itemwaits-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
    def proj(session, agents, back):
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"})}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    NEW = "- The thing works now\n- It lives here\n- Finished when it ships"
    def item(i, owner=None, status="open", letter="g", subject=None, desc=None, **meta):
        base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
        base.update(meta)
        su = now0 - 10 * DAY
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
    def rd(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def raw(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
    def refused(name, f, *want, none=()):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in none), str(e))
    def passes(name, f, *want):
        try:
            out = f(); check(name, all(w in out for w in want), out)
        except Exception as e:
            check(name, False, str(e))
    def refused_nw(name, i, f, *want, none=()):
        was = raw(i); refused(name, f, *want, none=none); check(name + " (nothing written)", raw(i) == was, None)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model_guards as mg
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import update as _update_svc
    from stackshot.router import router_live as _router_live
    from stackshot.router import routing as _routing
    from stackshot.model import model as _model
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import text as _wt_text
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told: list[tuple[str, str, str, str]] = []           # every notice the server sends: (gid(s), recipient, note, tag)
    telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((gid, owner, note, tag))
    def close_told(since=0): return [t for t in told[since:] if t[3] == "close"]
    OWN = _model.item_person().name
    ZONE_HOURS = 4                                  # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * DAY + ZONE_HOURS * 3600))
    FRONT, PEER, OTHER, BACK = U["home-front"], U["home-peer"], U["home-other"], U["team-back"]


    from stackshot.github import ghsync as _gh
    import contextlib, io
    def SH(n): return _gh.shown(f"g{n}")            # an item id as a note shows it, from the item's number
    TEXT = "- The thing works now\n- Finished when it ships"
    def closes(i, by="home-front", **kw):
        return _wt_complete.stackshot_complete(SH(i), outcome="done", reason=kw.pop("reason", "all shipped"), outcome_text=kw.pop("outcome_text", TEXT), sender=by)
    def named_told(since): return [t for t in close_told(since) if "is named by it" in t[2] or "are named in it" in t[2] or "is named in it" in t[2]]
    def sink():
        buf = io.StringIO(); return buf, contextlib.redirect_stderr(buf)

    def one(i, j, text, **kw):
        """Close item i with `text` as its outcome text, naming open item j (mover home-peer): → the named-item notices."""
        item(i, subject=f"[home] closed {i}"); item(j, needs=[PEER], mover="home-peer", subject=f"[home] open {j}", next="home-peer: do it")
        n0 = len(told); closes(i, outcome_text=text, **kw); return named_told(n0)

    # ---- 1. completed
    item(5001, subject="[home] closed names a completed one"); item(5002, status="completed", outcome="done", reason="x", needs=[PEER], mover="home-peer", next="", subject="[home] completed")
    n0 = len(told); closes(5001, outcome_text=f"- Now {SH(5002)} behaves differently\n- Finished when it ships")
    check("1 a completed named item is not told, though its id stands in a sentence that states a fact", named_told(n0) == [], named_told(n0))

    # ---- 2. pointer lines
    SKIPS = ("Duplicate of {}", "same as {}", "Superseded by {}.", "also reworded {}", "reworded my open items ({}, {})", "PRs: {}", "PRs: {}, {}",
             "{}, {} and {}", "[{}](https://x.invalid/a)", "https://x.invalid/a ({})", "Fixes {}", "Follow-up of {}", "Part of {}", "Closes {}", "Depends on {}", "Blocked by {}", "Related to {}", "Parent: {}", "Continues {}",
             "{}", "Tracking: {}", "See {}", "Refs {}", "Relates to {}", "\uc911\ubcf5: {}", "\uad00\ub828 \uc774\uc288 {}", "\uad00\ub828: {}", "\ucc38\uace0 {}", "\ucc38\uc870: {}", "\ub3d9\uc77c: {}", "\ub300\uccb4: {}",
             "{}\uc640 {}")
    for k, line in enumerate(SKIPS, 1):
        ids = [SH(5100 + 4 * k)] + [SH(5101 + 4 * k + m) for m in range(line.count("{}") - 1)]
        got = one(5200 + k, 5100 + 4 * k, "- Shipped\n- " + line.format(*ids) + "\n- Finished when it ships")
        check(f"2 only in a pointer line, nobody told: {line}", got == [], got)
    item(5190, subject="[home] closed names a fact line before a pointer line"); item(5191, needs=[PEER], mover="home-peer", subject="[home] open 5191", next="home-peer: do it")
    n0 = len(told); closes(5190, outcome_text=f"- The cap was removed.\n- See {SH(5191)}\n- Finished when it ships")
    check("2 a fact line, then a line that only points: the id stands only in the pointer line, nobody told", named_told(n0) == [], named_told(n0))

    # ---- 3. a changed fact
    TELLS = ("{} now behaves the same as before except the retry limit", "The retry in {} now stops after 3 tries, see https://x.invalid/a", "[{} now needs the new key](https://x.invalid/a)",
             "This supersedes the old plan, so {} must change", "We reworded the check; {} needs a new step", "Items: {} must now be redone", "PRs: the step of {} is now obsolete",
             "Fixes {} by removing the wait it rests on", "{} is obsolete, see https://x.invalid/a", "[{}](https://x.invalid/a) is obsolete", "Related: {} was dropped", "PRs: {} reverted", "blocked by {}, now cancelled",
             "depends on {} which was cancelled", "rides on {}, which was reverted", "Closes {} (limit now 10)", "Fixes {}: removes the cache", "Related: {} \ud55c\ub3c4\uac00 10\uc73c\ub85c \ubcc0\uacbd\ub428",
             "same as {}, but the limit is 10 now", "{} is obsolete", "made {} unnecessary", "The key door now passes /tty (groundwork for {})",
             # a pointer phrase at the end of a line that states a fact: stage 2 (the model check) judges these, the heuristic never skips them
             "the retired-mover case rides on {}", "the E3 fix waits at {}", "The release is now blocked by {}", "Will not do the export. Blocked by {}", "Dropped step 3; depends on {}",
             "Scope narrowed to mobile only, see {}", "Feature removed; closes {}", "Switched the default to 30s, fixes {}", "Limit raised to 10; related {}", "The step is now automatic, continues {}",
             "Premise false: the table is gone (closes {})", "\uc7ac\uc2dc\ub3c4\ub97c \uc81c\uac70\ud588\ub2e4 \ucc38\uace0 {}", "Migration cancelled \uc911\ubcf5 {}")
    for k, line in enumerate(TELLS, 1):
        got = one(5400 + 2 * k, 5401 + 2 * k, "- " + line.format(SH(5401 + 2 * k)) + "\n- Finished when it ships")
        check(f"3 a line that states a changed fact tells: {line}", len(got) == 1 and got[0][0] == f"g{5401 + 2 * k}", got)
    got = one(5300, 5301, f"- The key door and the relay now pass /tty and websocket live (groundwork for {SH(5301)})\n- Finished when it ships")
    check("3 an id in a sentence that states a changed fact tells its mover", len(got) == 1 and got[0][0] == "g5301" and got[0][1] == PEER, got)
    got = one(5310, 5311, f"- Duplicate of {SH(5311)}\n- The step of {SH(5311)} now runs first\n- Finished when it ships")
    check("3 an id in a pointer line and in a fact sentence tells", len(got) == 1 and got[0][0] == "g5311", got)
    item(5320, subject="[home] closed two texts"); item(5321, needs=[PEER], mover="home-peer", subject="[home] open 5321", next="home-peer: do it")
    rw = rd(5320); rw["description"] = f"- Same as {SH(5321)}\n- Done when done"; (T / "store/g/5320.json").write_text(json.dumps(rw))
    n0 = len(told); closes(5320, outcome_text=f"- {SH(5321)} must now be redone\n- Finished when it ships")
    check("3 a pointer line in the description and a fact in the outcome text tells", len(named_told(n0)) == 1, named_told(n0))

    print(("ok" if not fails else "FAILED") + f": close names lines scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_close_names_open():
    """Scenario test for the other direction of the close notice: a closed item names an open item (its description, outcome text or reason), and the mover of that open item is told to
recheck its steps — fixture items made by the test, no live store, no network, no server socket, no model call.

  1  named          an open item named in the closed item's description / outcome text / reason (and in the other form of the board's name) → its mover hears one notice
  2  batched        two named items of one mover → one notice; seven named → five told and a log line for the rest
  3  left out       a completed item, the closed item itself, an item that waits on it (its wake is the notice), an id that only starts like a named one
  4  once           the same close again (a reopen and a close) tells nobody a second time
  5  recipients     a member's item goes to its session, never the member; no session found → nothing sent, one log line, no error

    tests/run-suite worded_waits        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="itemwaits-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
    def proj(session, agents, back):
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"})}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    NEW = "- The thing works now\n- It lives here\n- Finished when it ships"
    def item(i, owner=None, status="open", letter="g", subject=None, desc=None, **meta):
        base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
        base.update(meta)
        su = now0 - 10 * DAY
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
    def rd(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def raw(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
    def refused(name, f, *want, none=()):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in none), str(e))
    def passes(name, f, *want):
        try:
            out = f(); check(name, all(w in out for w in want), out)
        except Exception as e:
            check(name, False, str(e))
    def refused_nw(name, i, f, *want, none=()):
        was = raw(i); refused(name, f, *want, none=none); check(name + " (nothing written)", raw(i) == was, None)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model_guards as mg
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import update as _update_svc
    from stackshot.router import router_live as _router_live
    from stackshot.router import routing as _routing
    from stackshot.model import model as _model
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import text as _wt_text
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told: list[tuple[str, str, str, str]] = []           # every notice the server sends: (gid(s), recipient, note, tag)
    telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((gid, owner, note, tag))
    def close_told(since=0): return [t for t in told[since:] if t[3] == "close"]
    OWN = _model.item_person().name
    ZONE_HOURS = 4                                  # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * DAY + ZONE_HOURS * 3600))
    FRONT, PEER, OTHER, BACK = U["home-front"], U["home-peer"], U["home-other"], U["team-back"]


    from stackshot.github import ghsync as _gh
    import contextlib, io
    def SH(n): return _gh.shown(f"g{n}")            # an item id as a note shows it, from the item's number
    TEXT = "- The thing works now\n- Finished when it ships"
    def closes(i, by="home-front", **kw):
        return _wt_complete.stackshot_complete(SH(i), outcome="done", reason=kw.pop("reason", "all shipped"), outcome_text=kw.pop("outcome_text", TEXT), sender=by)
    def named_told(since): return [t for t in close_told(since) if "is named by it" in t[2] or "are named in it" in t[2] or "is named in it" in t[2]]
    def sink():
        buf = io.StringIO(); return buf, contextlib.redirect_stderr(buf)

    # ---- 1. named in the description, the outcome text, the reason, and by another form of the board's name
    item(4001, subject="[home] closed names in description", desc=None)
    item(4002, needs=[PEER], mover="home-peer", subject="[home] open item one", next="home-peer: do the first part")
    rw = rd(4001); rw["description"] = f"- Background\n- It touches {SH(4002)} in the middle\n- Done when done"; (T / "store/g/4001.json").write_text(json.dumps(rw))
    n0 = len(told); closes(4001); c = named_told(n0)
    check("1 named in the description: one notice, to the mover of the named item", len(c) == 1 and c[0][1] == PEER and c[0][0] == "g4002", c)
    check("1 …it names the closed item, its outcome and reason, and asks for a recheck", bool(c) and SH(4001) in c[0][2] and "closed (done: all shipped)" in c[0][2] and "step or premise" in c[0][2] and "no action" in c[0][2], c[0][2][:400] if c else c)
    check("1 …and changes nothing on the named item", rd(4002)["status"] == "open" and not (rd(4002)["metadata"].get("after") or rd(4002)["metadata"].get("hold")), rd(4002))

    item(4003, subject="[home] closed names in outcome"); item(4004, needs=[PEER], mover="home-peer", subject="[home] open item two", next="home-peer: do it")
    n0 = len(told); closes(4003, outcome_text=f"- Switched on by the output of {SH(4004)}\n- Finished when it ships"); c = named_told(n0)
    check("1 named in the outcome text only", len(c) == 1 and c[0][0] == "g4004" and c[0][1] == PEER, c)

    item(4005, subject="[home] closed names in reason"); item(4006, needs=[PEER], mover="home-peer", subject="[home] open item three", next="home-peer: do it")
    n0 = len(told); closes(4005, reason=f"made {SH(4006)} unnecessary"); c = named_told(n0)
    check("1 named in the reason only", len(c) == 1 and c[0][0] == "g4006", c)

    real_names = _gh.text_names      # the words a matcher of stored text reads
    _gh.text_names = lambda: ("board", "orchard")
    try:
        item(4007, subject="[home] closed names by the other form"); item(4008, needs=[OTHER], mover="home-other", subject="[home] open item four", next="home-other: do it")
        n0 = len(told); closes(4007, outcome_text=f"- Replaces the step in orchard#4008\n- Finished when it ships"); c = named_told(n0)
    finally:
        _gh.text_names = real_names
    check("1 named as <board name>#N", len(c) == 1 and c[0][0] == "g4008" and c[0][1] == OTHER, c)

    # ---- 2. batching and the limit
    item(4010, subject="[home] closed names two"); item(4011, needs=[PEER], mover="home-peer", subject="[home] open item five", next="home-peer: do it"); item(4012, needs=[PEER], mover="home-peer", subject="[home] open item six", next="home-peer: do it")
    n0 = len(told); closes(4010, outcome_text=f"- Touches {SH(4011)} and {SH(4012)}\n- Finished when it ships"); c = named_told(n0)
    check("2 two named items with one mover → one batched notice naming both", len(c) == 1 and sorted(c[0][0].split(",")) == ["g4011", "g4012"] and "2 open items you move are named in it" in c[0][2], c)
    item(4020, subject="[home] closed names seven")
    for i in range(4021, 4028): item(i, needs=[PEER], mover="home-peer", subject=f"[home] open item {i}", next="home-peer: do it")
    buf, ctx = sink()
    n0 = len(told)
    with ctx: closes(4020, outcome_text="- Touches " + ", ".join(SH(i) for i in range(4021, 4028)) + "\n- Finished when it ships")
    c = named_told(n0)
    check("2 seven named → five told (the first five, as the text names them)", len(c) == 1 and c[0][0].split(",") == [f"g{i}" for i in range(4021, 4026)], c)
    check("2 …and one log line says how many were left", "2 not told" in buf.getvalue(), buf.getvalue())

    # ---- 3. left out
    item(4030, subject="[home] closed names left-out ones"); item(4031, status="completed", outcome="done", reason="x", needs=[], next="", subject="[home] already completed")
    item(4032, needs=[BACK], mover="team-back", subject="[home] waits after it", after=["g4030"], hold=True, next="team-back: waits")
    item(4033, needs=[PEER], mover="home-peer", subject="[home] a longer id is not it"); item(4034, needs=[PEER], mover="home-peer", subject="[home] id with a longer number", next="home-peer: do it")
    item(40340, status="completed", outcome="done", reason="x", needs=[], next="", subject="[home] the longer number")
    n0 = len(told)
    closes(4030, outcome_text=f"- Touches {SH(4031)}, itself {SH(4030)}, {SH(4032)} and {SH(40340)}\n- Finished when it ships")
    check("3 a completed item, the closed item itself and an id that only starts like a named one → no notice", named_told(n0) == [], named_told(n0))
    check("3 a named item that waits on the closed one is woken, and told nothing more", [t[0] for t in told[n0:] if t[3] == "wake"] == ["g4032"] and not any("g4032" in t[0] for t in close_told(n0)), [(t[0], t[3]) for t in told[n0:]])
    check("3 …and 4034, whose number only starts like 40340, was not told", not any("g4034" in t[0] for t in told[n0:]), [t[0] for t in told[n0:]])

    # ---- 4. once
    item(4040, subject="[home] closed names one", ); item(4041, needs=[PEER], mover="home-peer", subject="[home] open item seven", next="home-peer: do it")
    n0 = len(told); closes(4040, outcome_text=f"- Touches {SH(4041)}\n- Finished when it ships"); first = named_told(n0)
    n1 = len(told); telling.tell_close_names("g4040", "done", "all shipped", "home-front"); again = named_told(n1)
    _update_svc._update(SH(4040), status="open", sender="home-front", next="home-front: look again")
    n2 = len(told); closes(4040, outcome_text=f"- Touches {SH(4041)}\n- Finished when it ships"); third = named_told(n2)
    check("4 the same close told once: a retry and a reopen-and-close tell nobody again", len(first) == 1 and again == [] and third == [], (first, again, third))

    # ---- 5. recipients
    item(4050, subject="[home] closed names a member's item", needs=[PEER], next=""); item(4051, needs=["decision"], mover=OWN, ask="Decide: x · Recommend: y · Stakes: z · By: no date", subject="[home] a member's item", next=f"{OWN}: decide", owner=U["home-other"])
    real_holds = _router_live.holds
    _router_live.holds = lambda project, sid, stand_in_too=False: False
    try:
        n0 = len(told); closes(4050, by="home-peer", outcome_text=f"- Touches {SH(4051)}\n- Finished when it ships"); c = named_told(n0)
    finally:
        _router_live.holds = real_holds
    check("5 a member's item: the notice goes to a session, never to the member", len(c) == 1 and c[0][1] and c[0][1] != OWN and c[0][1] in U.values(), c)
    real_nt = telling.notice_to; telling.notice_to = lambda m: []
    item(4052, subject="[home] closed names an item with no session", needs=[PEER], next=""); item(4053, needs=["decision"], mover=OWN, ask="Decide: x · Recommend: y · Stakes: z · By: no date", subject="[home] a member's item two", next=f"{OWN}: decide", owner=U["home-other"])
    buf, ctx = sink()
    try:
        n0 = len(told)
        with ctx: out = closes(4052, by="home-peer", outcome_text=f"- Touches {SH(4053)}\n- Finished when it ships")
    finally:
        telling.notice_to = real_nt
    check("5 no session found → nothing sent, one log line, and the close went through", named_told(n0) == [] and "has no session to tell" in buf.getvalue() and rd(4052)["status"] == "completed", (buf.getvalue(), out[-200:]))

    # ---- a failure never fails the close
    real_cn = telling.tell_close_names; telling.tell_close_names = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    item(4060, subject="[home] closes though the notice fails")
    buf, ctx = sink()
    with ctx: out = closes(4060)
    telling.tell_close_names = real_cn
    check("5 a notice that fails is a log line, never a failed close", rd(4060)["status"] == "completed" and "not told" in buf.getvalue(), buf.getvalue())

    print(("ok" if not fails else "FAILED") + f": close names open scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_verifying_apart():
    """Scenario test for the verifying items in the board's totals — fixture data, the renderer only, no live store, no
network, no server socket.

An open item in the verifying state (stored: states.py never derives it) is work that is done and being checked, not work still to do: the item model reads it as waiting
on its end date. So board.md's head and the brief count it with the waiting ("7 open · 1 your move · 1 on agents · 5 waiting") and say nothing of verifying, and the project
table's open count holds every open item. The web board's home lists and the project page's Items count keep their verifying words.

Covers the brief line, the board.md header and its project table, the web board's home lists, and the project page's Items count.

    tests/run-suite worded_waits        → exit 0 / 1"""
    import json, os, re, sys, pathlib, tempfile, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="verifytest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for d in ("fleet/a", "state/site", "state/anchor-hub", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    A = "22222222-2222-4222-8222-222222222222"
    (T / "fleet/a/sessions.json").write_text(json.dumps({A: {"name": "home-agent", "machine": "a", "url": "", "seen": "x"}}))
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    page = {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-agent", "status": "active", "board": [], "board_row": False, "updated": 1,
            "mirror": "https://example.invalid/alpha"}
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import render
    from stackshot.web.ui import render as ui_render
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    def store(name, items):
        """A store dir holding the items {id: metadata + (status)}; returns its path."""
        S = T / name; (S / "a").mkdir(parents=True)
        (S / "projects.json").write_text(json.dumps({"pages": {"projects/alpha": page}})); (S / "anchors.json").write_text("{}"); (S / "next-id").write_text("100")
        for i, (md, status) in items.items():
            (S / f"a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "A thing. It lives here. Done when done.", "status": status,
                                                        "metadata": {"owner": A, "project": "projects/alpha", **md}, "updated": 1.0e9 + i}))
        return str(S)
    VER = {"state": "verifying", "proof": "uptime 200 for 3 days", "end": "2026-10-30"}
    D = "open"
    # the fixture: 7 open items, 3 of them verifying (one of each: on agent, on hold, and one whose needs says decision; the model reads all three as waiting)
    ITEMS = {
        1: ({"needs": "decision"}, D),                       # your call
        2: ({"needs": "external"}, D),                       # on others
        3: ({}, D),                                          # on agent
        4: ({**VER}, D),                                     # verifying, on agent
        5: ({**VER, "hold": True, "wake": "2026-11-20"}, D), # verifying, on hold
        6: ({**VER, "needs": "decision"}, D),                # verifying, but its needs said decision: out of your call
        7: ({"hold": True, "wake": "2026-11-20"}, D),        # on hold, not verifying
        8: ({}, "completed"),                                # a closed item: in neither count
    }
    wp = store("with", ITEMS)
    b = render.Board(wp)
    ub = ui_render.Board(wp)      # the page drawing is the ui renderer's; the totals, brief and board.md are the root Board's
    # nothing about columns or grouping changed: the verifying items sit where they sat
    cols = {"call": {r["gid"] for r in b.n_call}, "relay": {r["gid"] for r in b.n_relay}, "agent": {r["gid"] for r in b.agent}, "held": {r["gid"] for r in b.held}}
    check("columns unchanged: the verifying items still sit where their fields put them", cols == {"call": {"a1", "a6"}, "relay": {"a2"}, "agent": {"a3", "a4"}, "held": {"a5", "a7"}}, cols)
    check("is_verifying: exactly the three stored verifying items", sorted(r["gid"] for r in b.rows if render.is_verifying(r)) == ["a4", "a5", "a6"])
    t = b.phase_counts()
    check("counts: every open item is counted, the three verifying ones among the waiting", t == {"open": 7, "your_move": 1, "agents": 1, "alive": 2, "waiting": 5}, t)
    check("counts: the parts add up to open", t["your_move"] + t["agents"] + t["waiting"] == t["open"] and t["alive"] == t["your_move"] + t["agents"], t)

    # the brief line
    first = b.brief().splitlines()[0]
    check("brief: 7 open (1 your move, 1 on agents, 5 waiting)", first.startswith("Board: 7 open (1 your move, 1 on agents, 5 waiting), "), first)
    check("brief: no verifying text on the line, and the states line is the alive / waiting one",
          "verifying" not in first and "  alive 2 (your move 1, agents 1) · waiting 5" in b.brief().splitlines() and not [l for l in b.brief().splitlines() if l.startswith("  states:")], first)

    # board.md
    md = b.markdown(); mh = next(l for l in md.splitlines() if " open" in l and "rendered by stackshot" in l)
    check("board.md header: open, then your move, on agents, waiting", mh.startswith("_7 open · 1 your move · 1 on agents · 5 waiting ·") and "verifying" not in mh, mh)
    mrow = next(l for l in md.splitlines() if l.startswith("| Alpha") or "Alpha" in l.split("|")[1:2].__str__() and l.startswith("|"))
    check("board.md project table: every open item in the open count, no verifying text", re.search(r"\| 7 \|", mrow) is not None and "verifying" not in mrow, mrow)

    # the web board
    h = ub.html()
    _sec = lambda html, sid: html[html.find(f'<section id="{sid}">'):html.find("</section>", html.find(f'<section id="{sid}">'))]
    _hw, _hm = _sec(h, "waiting-list"), _sec(h, "your-move")
    check("web home: no state tiles; the three verifying items are rows of Waiting, each naming its proof, and none is a row of Your move (a6's needs said decision)",
          'class="stat' not in h and all(f'id="task-a-{i}"' in _hw for i in (4, 5, 6)) and _hw.count("proof: uptime 200 for 3 days") == 3 and 'id="task-a-6"' not in _hm and 'id="task-a-1"' in _hm, _hw[:900])
    check("web board: the sections still list the verifying items where they sit (grouping unchanged)",
          all(f'id="task-a-{i}"' in h for i in (1, 2, 3, 4, 5, 6, 7)))
    ph = ub.routing_html("projects/alpha")
    check("project page: the Items count is 4, with 3 verifying beside it", re.search(r'<h2>Items <span class="count">4</span> <span class="count dim">· 3 verifying</span>', ph) is not None,
          ph[ph.find("<h2>Items"):][:300])
    check("project page: the groups still hold every open item (7 rows)", len(re.findall(r'id="task-a-\d+"', ph[ph.find("<h2>Items"):])) >= 7)

    # none verifying: the same words, with no verifying text at all
    zp = store("without", {i: ITEMS[i] for i in (1, 2, 3, 7, 8)})
    z = render.Board(zp)
    uz = ui_render.Board(zp)
    tz = z.phase_counts(); fz = z.brief().splitlines()[0]
    check("zero verifying: counts", (tz["open"], tz["your_move"], tz["agents"], tz["waiting"]) == (4, 1, 1, 2), tz)
    check("zero verifying: the brief line has no verifying text", fz.startswith("Board: 4 open (1 your move, 1 on agents, 2 waiting), ") and "verifying" not in fz, fz)
    mz = z.markdown(); mzh = next(l for l in mz.splitlines() if " open" in l and "rendered by stackshot" in l)
    check("zero verifying: board.md header has no verifying text", mzh.startswith("_4 open · 1 your move · 1 on agents · 2 waiting") and "verifying" not in mzh, mzh)
    check("zero verifying: board.md project table has no verifying text", not [l for l in mz.splitlines() if l.startswith("|") and "verifying" in l])
    hz = uz.html()
    check("zero verifying: no verifying text on the home page, and no proof in the Waiting list", ">verifying</span>" not in hz and "proof:" not in _sec(hz, "waiting-list") and 'id="task-a-1"' in _sec(hz, "your-move"), _sec(hz, "waiting-list")[:500])
    pz = uz.routing_html("projects/alpha")
    check("zero verifying: the project page's Items count has no verifying text", re.search(r'<h2>Items <span class="count">4</span>', pz) is not None and "verifying</span>" not in pz[pz.find("<h2>Items"):][:300], pz[pz.find("<h2>Items"):][:300])

    # only verifying items open: open is 0 and the verifying count still shows
    o = render.Board(store("only", {4: ITEMS[4], 5: ITEMS[5]}))
    fo = o.brief().splitlines()[0]
    check("only verifying open: 2 open, both waiting", fo.startswith("Board: 2 open (0 your move, 0 on agents, 2 waiting), "), fo)

    print(f"ok: verifying-apart scenario, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed"); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "worded_waits", [("close_names_lines", part_close_names_lines, []), ("close_names_open", part_close_names_open, []), ("verifying_apart", part_verifying_apart, [])])
