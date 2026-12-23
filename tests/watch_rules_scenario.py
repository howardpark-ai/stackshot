"""Watchers: the front-agent watch rule, the waits' watchers and the delivery of a watcher's notice.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite watch_rules  -> exit 0 / 1"""
import os, sys
import _stored_roles
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_watch():
    """Scenario test for the front-agent watch rule — fixture data, no live store, no network, no server socket.

A front agent does not watch handed-off work itself: an update by a front agent that sets a reminder wake on an ALIVE item another session moves is refused, the mover
being judged as the call leaves the item (so a hand-off in the same call counts). Not gated (the review of that change): a park (hold with its wake, a waiting item's own
timer), a done `check` (the server-run push the rule names), an ask_by (and the retired expected_by, accepted and not stored), the mover's own wake, a wake the item already carries. Checked here:

  * a front agent's wake on an item a background agent moves: refused, the rule named, nothing written; its check and its park are allowed;
  * the mover's own wake and check pass; so does a wake on an item Oliver moves;
  * a hand-off and a wake in the same call by the old mover: refused, since it is no longer the mover; the same by a next line naming another session;
  * watch_reason lets a real exception through, is recorded on the item and in its History line; it is dropped by a later call that changes the wake without a reason,
    by the wake pass, by a done check's close or failure and by the close; a short one is refused; re-sending the same wake is no setting;
  * ask_by stays allowed from a front agent on handed-off work; a retired expected_by from it is accepted and not stored;
  * a background agent, and a sender no page lists, are never refused; a failure of the check itself lets the write through;
  * a front agent's hand-off by a next line needs neither a check nor a wake any more; a background agent's still does;
  * create takes a front agent's check as before, and has no watch_reason;
  * the tool text names the rule and the watch_reason parameter, and no longer teaches a front agent to check on handed-off work.

    tests/run-suite watch_rules        → exit 0 / 1"""
    import inspect as _inspect
    import asyncio, contextlib, datetime, importlib.util, io, json, os, re, sys, pathlib, tempfile, time, logging, hashlib
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="watchtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # the checklist has its own suite
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-nobody")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
    DAY = 86400.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))     # home-nobody is a live session no page lists
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, desc=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.service import gates; from stackshot.service import checks as checks_svc; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import create as _wt_create; from stackshot.web.tools import text as _wt_text; from stackshot.web.tools import update as _wt_update; from stackshot.github import ghsync; from stackshot.model import model
    from stackshot.service import update as _update_svc
    from stackshot.anchors import anchors as _anc
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import telling
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    hrs = lambda n: time.strftime("%Y-%m-%d %H:%M", time.gmtime(now0 + n * 3600 + ZONE_OFFSET))      # an expected_by n hours after the suite started (a time of day)
    FUT = day(5)
    mt = lambda i, letter="a": rd(i, letter)["metadata"]
    raw = lambda i, letter="a": (T / f"store/{letter}/{i}.json").read_text()
    FRONT, BACK, OTHER, NOBODY = "home-front", "team-back", "home-other", "home-nobody"
    RULE = "does not watch handed-off work itself"
    REASON = "no push reaches me: the builder runs on a box that never messages"
    def upd(i, sender, **kw): return _update_svc._update(f"a{i}", sender=sender, **kw)
    def refused_nw(name, i, f, *want):
        was = raw(i); refused(name, f, *want); check(name + " (nothing written)", raw(i) == was, (was, raw(i)))

    # ================================================================ the front agent's wake and check on an item a background agent moves
    item(1, needs=[BACK])
    refused_nw("1 wake: a front agent's wake on an item team-back moves is refused, the rule named", 1, lambda: upd(1, FRONT, wake=FUT), RULE, "stackshot", "watch_reason")
    refused_nw("1 wake: …whatever else the call carries", 1, lambda: upd(1, FRONT, wake=FUT, next="home-front: waiting on it"), RULE)
    upd(1, FRONT, check="unit_active watchtest.service")
    check("1 check: a front agent's done check on that item is the server-run push the rule names: allowed", mt(1).get("check") == "unit_active watchtest.service" and "watch_reason" not in mt(1), mt(1))
    upd(1, FRONT, clear_check=True)
    out = upd(1, FRONT, next="home-front: look again later")
    check("1 other writes: the same front agent's other writes on that item pass", "wake" not in mt(1) and "check" not in mt(1) and "watch_reason" not in mt(1), mt(1))
    # the park: a hold with its wake on an item team-back moves is the park's own timer, fired by the server
    item(17, needs=[BACK])
    BASIS = f"vendor visit booked for {day(7)}"
    upd(17, FRONT, hold=True, wake=day(4), wait_basis=BASIS)
    check("1 park: a front agent parks an item team-back moves (hold=true with its wake): allowed, no reason needed", hd_(mt(17)) is True and wk_(mt(17)) == day(4) and "watch_reason" not in mt(17), mt(17))
    upd(17, FRONT, wake=day(6), wait_basis=BASIS)
    check("1 park: …and moves the park's wake later, the item being waiting, not alive", wk_(mt(17)) == day(6) and "watch_reason" not in mt(17), mt(17))
    upd(17, FRONT, clear_hold=True)
    check("1 park: …released, the item is alive again and a front agent's own wake on it is refused as before", "hold" not in mt(17), mt(17))
    refused_nw("1 park: …(the wake went with the hold)", 17, lambda: upd(17, FRONT, wake=FUT), RULE)

    # ================================================================ the mover's own wake and check pass; Oliver as the mover
    item(2, needs=[])                                   # nobody else is named: the keeper of record home-front moves it
    upd(2, FRONT, wake=FUT)
    check("2 mover: the mover's own wake passes (the keeper of record moves an item with no session in needs)", wk_(mt(2)) == FUT and "watch_reason" not in mt(2), mt(2))
    upd(2, FRONT, check="unit_active watchtest.service")
    check("2 mover: …and its own check", mt(2).get("check") == "unit_active watchtest.service", mt(2))
    item(3, needs=[BACK])
    upd(3, BACK, wake=FUT)
    check("3 mover: the mover itself (a background agent) sets its wake", wk_(mt(3)) == FUT, mt(3))
    upd(3, BACK, check="unit_active watchtest.service")
    check("3 mover: …and its check", mt(3).get("check") == "unit_active watchtest.service", mt(3))
    ASK = "Decide: ship the thing now · Recommend: ship it · Stakes: a week of delay · By: no date"
    item(4, needs=["decision", BACK], ask=ASK, state="your-call")
    upd(4, FRONT, wake=FUT)
    check("4 Oliver moves it: a front agent's wake on an item he moves is not a watch on another session's work", wk_(mt(4)) == FUT, mt(4))

    # ================================================================ a hand-off and a wake in the same call: the old mover is no longer the mover
    item(5, needs=[])
    refused_nw("5 same call: mover=team-back with a wake, by the old mover, is refused", 5, lambda: upd(5, FRONT, mover=BACK, needs=[BACK], wake=FUT), RULE)
    refused_nw("5 same call: …a hand-off by needs alone, with a wake", 5, lambda: upd(5, FRONT, needs=[BACK], wake=FUT), RULE)
    refused_nw("5 same call: …a hand-off by a next line naming another session, with a wake", 5, lambda: upd(5, FRONT, next="team-back: do the thing", wake=FUT), RULE)
    upd(5, FRONT, mover=BACK, needs=[BACK])
    check("5 same call: the hand-off alone is made", mt(5).get("mover") == BACK, mt(5))
    refused_nw("5 after: the old mover's wake on the item it handed over is refused too", 5, lambda: upd(5, FRONT, wake=FUT), RULE)
    upd(5, BACK, wake=FUT)
    check("5 after: …and the new mover's own passes", wk_(mt(5)) == FUT, mt(5))
    item(18, needs=[])
    upd(18, FRONT, mover=BACK, needs=[BACK], check="unit_active watchtest.service")
    check("5 same call: a hand-off with a done check in one call by the old mover is allowed", mt(18).get("mover") == BACK and mt(18).get("check") == "unit_active watchtest.service", mt(18))
    item(6, needs=[BACK])
    upd(6, FRONT, mover=FRONT, needs=[], wake=FUT)
    check("6 hand back: a hand-off back to the sender with its wake in the same call passes (it is the mover then)", wk_(mt(6)) == FUT and mt(6).get("mover") == FRONT, mt(6))

    # ================================================================ the reason lets a real exception through, and is recorded
    item(7, needs=[BACK])
    refused_nw("7 reason: a reason too short to name anything is refused", 7, lambda: upd(7, FRONT, wake=FUT, watch_reason="because"), "watch_reason", "too short")
    before = rd(7)
    upd(7, FRONT, wake=FUT, watch_reason=REASON)
    m = mt(7)
    check("7 reason: with a watch_reason naming why no push exists the wake passes and the reason is stored", wk_(m) == FUT and m.get("watch_reason") == REASON, m)
    item(8, needs=[BACK])
    upd(8, FRONT, wake=FUT, watch_reason=REASON)
    upd(8, FRONT, wake=FUT)
    check("7 reason: re-sending the wake the item carries sets nothing: no refusal, and the reason stays", wk_(mt(8)) == FUT and mt(8).get("watch_reason") == REASON, mt(8))
    refused_nw("7 reason: …moving it later without a reason is a new wake and is refused", 8, lambda: upd(8, FRONT, wake=day(6)), RULE)
    upd(8, BACK, wake=day(6))
    check("7 reason: …the mover moving it drops the reason, which belonged to the old wake", wk_(mt(8)) == day(6) and "watch_reason" not in mt(8), mt(8))
    upd(7, BACK, clear_wake=True, next="team-back: done")
    check("7 reason: …the mover clearing the wake drops it too", "wake" not in mt(7) and "watch_reason" not in mt(7), mt(7))
    item(9, needs=[BACK])
    upd(9, FRONT, next="home-front: another note", watch_reason=REASON)
    check("7 reason: a reason on a call that sets no wake or check is not stored", "watch_reason" not in mt(9), mt(9))
    upd(9, FRONT, wake=FUT, watch_reason=REASON)
    upd(9, FRONT, check="unit_active watchtest.service")
    check("7 reason: a check set beside the reason leaves it alone", mt(9).get("watch_reason") == REASON, mt(9))
    upd(9, BACK, status="completed", outcome="done", reason="finished", description="- A thing\n- It lives here\n- Done")
    check("7 reason: a close drops it", "watch_reason" not in mt(9), mt(9))
    # the server's own acts drop it: the wake pass, a done check that closes the item, and one that fails
    item(19, needs=[BACK], wake=day(-1), watch_reason=REASON)
    wakes_svc.wake_pass()
    check("7 reason: the wake pass firing the wake drops the reason", "wake" not in mt(19) and "watch_reason" not in mt(19), mt(19))
    item(20, needs=[BACK], check="unit_active watchtest.service", watch_reason=REASON)
    checks_svc.check_close("a20", _service_store._load("a20"), "unit_active watchtest.service", time.time())
    check("7 reason: a done check closing the item drops it", rd(20)["status"] == "completed" and "watch_reason" not in mt(20), mt(20))
    item(21, needs=[BACK], check="unit_active watchtest.service", watch_reason=REASON)
    checks_svc.check_fail("a21", _service_store._load("a21"), "unit_active watchtest.service", "the unit was removed", time.time())
    check("7 reason: …and one that fails it", "watch_reason" not in mt(21) and "check" not in mt(21), mt(21))

    # ================================================================ ask_by stays allowed from anyone; the retired expected_by is accepted and not stored
    item(11, needs=["external"], state="outside", party="Acme legal", chase=day(2))
    upd(11, FRONT, ask_by=day(4))
    check("8 dates: a front agent's ask_by on handed-off work is allowed", ab_(mt(11)) == day(4), mt(11))
    item(10, needs=[BACK], state="doing")
    upd(10, FRONT, expected_by=day(1))
    check("8 dates: …and a retired expected_by is accepted and not stored", "expected_by" not in mt(10) and mt(10)["state"] == "doing", mt(10))

    # ================================================================ only a front agent is refused
    item(12, needs=[OTHER])
    upd(12, BACK, wake=FUT)
    check("9 background: a background agent's wake on an item another session moves is allowed", wk_(mt(12)) == FUT and "watch_reason" not in mt(12), mt(12))
    upd(12, BACK, check="unit_active watchtest.service")
    check("9 background: …and its check", mt(12).get("check") == "unit_active watchtest.service", mt(12))
    item(13, needs=[BACK])
    upd(13, NOBODY, wake=FUT)
    check("9 unknown: a sender no page lists is allowed (the rule fails open)", wk_(mt(13)) == FUT, mt(13))
    item(14, needs=[BACK])
    check("9 front test: home-front is front, team-back and home-nobody and the owner are not", telling.front_sender(FRONT) and not telling.front_sender(BACK) and not telling.front_sender(NOBODY)
          and not telling.front_sender(model.item_person().name) and not telling.front_sender(""), None)

    def _boom(*a, **k): raise RuntimeError("boom")
    _real_others = gates._watch_others
    gates._watch_others = _boom
    errbuf = io.StringIO()
    with contextlib.redirect_stderr(errbuf):
        upd(14, FRONT, wake=FUT)
    gates._watch_others = _real_others
    check("9 fail open: a failure of the check itself passes the write, with one stderr line", wk_(mt(14)) == FUT and errbuf.getvalue().count("watch rule: a14 not judged") == 1, (mt(14), errbuf.getvalue()))
    _real_roles = _anc.session_roles
    _anc.session_roles = _boom
    errbuf = io.StringIO()
    with contextlib.redirect_stderr(errbuf):
        verdict = telling.front_sender(FRONT)
    _anc.session_roles = _real_roles
    check("9 fail open: …and a failing front test reads as not front, with a stderr line", verdict is False and errbuf.getvalue().count("watch rule: front test of home-front failed") == 1, errbuf.getvalue())

    # ================================================================ the hand-off gate: a front agent's hand-off asks for neither a check nor a wake
    item(15, needs=[])
    upd(15, FRONT, next="team-back: build it")
    check("10 gate: a front agent's hand-off by a next line passes with no check and no wake", "check" not in mt(15) and "wake" not in mt(15) and "team-back: build it" in str(mt(15).get("next")), mt(15))
    item(16, owner=U["home-front"], needs=[])
    refused("10 gate: a background agent's hand-off is still asked for a check or a wake", lambda: upd(16, BACK, next="home-other: build it"), "nothing would close the item")
    upd(16, BACK, next="home-other: build it", wake=FUT)
    check("10 gate: …and passes with a wake", wk_(mt(16)) == FUT, mt(16))

    # ================================================================ create's check: unchanged, it sets no wake
    def mk(owner, **kw): return _wt_create._create(subject="[home] watch create", description=DESC, project="projects/alpha", owner=owner, next="home-front: look", **kw)
    out = mk(FRONT, needs=[BACK], check="unit_active watchtest.service")
    check("11 create: a front agent's check on an item it creates for team-back is allowed (a done check is the server-run push)", "created" in out, out)
    check("11 create: …and create has no watch_reason parameter", "watch_reason" not in _inspect.signature(_wt_create.stackshot_create).parameters, None)

    # ================================================================ the tool text says the rule, once, and no longer teaches a front agent to check
    upd_d = _wt_update._UPDATE_DESC; cre_d = _wt_text._CHECK_FORM      # create's description carries _CHECK_FORM whole
    check("12 text: update and create describe the rule and watch_reason", all("does not watch handed-off work itself" in d and "watch_reason" in d for d in (upd_d, cre_d)), (upd_d[-400:], cre_d[-300:]))
    check("12 text: …the old teaching is gone", all("when you check on the work" not in d and "check on work handed to another session" not in d for d in (upd_d, cre_d, _wt_text._CHECK_FORM)), None)
    check("12 text: …update takes the parameter", "watch_reason" in _inspect.signature(_wt_update.stackshot_update).parameters, None)
    check("12 text: …the wording says what is pushed (a close or a hand-back), not 'writes to it'", all("closes the item or hands it back to you" in d and "writes to it" not in d for d in (upd_d, cre_d)) and "hands it back to you" in gates._WATCH_RULE, None)

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": watch scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)



def part_watchers():
    """Scenario test for the waits' watchers (watchers.py, step 2, PR 4) — fixture data, no live store, no network, no server socket.

An item that stores a wait_kind (time | item | anchor | relay | event) is watched by the new watchers and by nothing else; every other item keeps today's machinery. Covered:

  * time: the wake passes → alive, the post-wake mover (the hold, the wake and the wait's fields go, the mover is stored and told in one line); not before.
  * item: the last `after` item closes → alive, the post-wake mover; an `after` item still open keeps the wait; the backstop (ask_by) passing first → alive, with the note that the item is still open.
  * anchor: a notice for the anchor (the keeper passed it, or nobody rules the project) → alive, the post-wake mover, the notice's gist on the item; an older notice, another anchor, another project
    and a routine CI line do not count; the backstop → "the anchor stayed silent"; at wait-set the reply says what anchor-hub already recorded on the anchor, and when it does not watch it.
  * relay: the ask-by day → alive with the owner as mover and the fixed ask with its six buttons (it happened, a week, two weeks, a month, not yet, stop waiting; none recommended); each answer's effect: arrived → the post-wake mover, not yet → the wait again on the date he gave
    (no readable date: the note is kept as his comment, no date is set and the item asks him back with the same buttons), drop → closed as not planned.
  * chases (stored on the item: no tool logs one any more, so a fixture holds them): get shows them; a moved ask_by resets them; two on a wait bring it to the owner at its next end as "stop waiting?" (stop / keep waiting
    until a date), and a wait with fewer comes back as before.
  * pause: [model] pause holds the watchers and the wake pass alike; when it is false again the due ones fire in one pass, one message per recipient; in normal running several items for one
    recipient in one pass are one message too.
  * the gate: the wake pass and the `after` release skip an item with a stored wait_kind and still run for the others.
  * get shows `chases: n` and `woke: <what> → <mover>` (until a session writes), the brief lists the relay waits as "waiting on the world".
  * matches: an open anchor wait's count of the notices logged for its anchor since its stamp (none, some, another anchor, an older line, a log-only line, the fleet's routine line, a holder's page) and get's `matches:` line; none for a time wait, an item wait or a closed item.

    tests/run-suite watch_rules        → exit 0 / 1"""
    import contextlib, datetime, html, importlib.util, io, json, os, re, sys, pathlib, tempfile, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="watcherstest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the waits' watchers, its writes replace next wholesale; the checklist has its own suite: checklist
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}},
                                                              "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                                "session": "", "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, project="projects/alpha", **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="a"): return rd(i, letter)["metadata"]
    def raw(i, letter="a"): return (T / f"store/{letter}/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.service import writes; from stackshot.waits import waiting as W; from stackshot.web import render; from stackshot.model import model; from stackshot.waits import watchers as wk
    from stackshot.service import answer as answer_svc
    from stackshot.service import asks as asks_svc, wait_gates as wait_gates_svc, released as released_svc
    from stackshot.service import item_read as _item_read
    from stackshot.service import update as _update_svc
    from stackshot.web import answers as _web_answers
    from stackshot.router import routing as _routing
    from stackshot.anchors import anchors as _anc
    from stackshot.core import config as _cfg
    from stackshot.projects import pages as _pages
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import wakes as wakes_svc, watching as watching_svc
    from stackshot.service import runner as runner_svc
    from stackshot.web.tools import brief as _wt_brief
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import text as _wt_text
    from stackshot.service import telling
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    SENT: list[tuple[str, str, str, str]] = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag))
    ST = T / "state/waiting.json"
    ST.parent.mkdir(parents=True, exist_ok=True); ST.write_text(json.dumps({"baseline": now0 - 56 * DAY, "seen": {}, "reported": []}))
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, OTHER, FRONT = "team-back", "home-other", "home-front"
    UB, UO, UF = U["team-back"], U["home-other"], U["home-front"]
    OWN = model.item_person().name
    CFG = _cfg.CFG.setdefault("model", {})
    def sent(tag=None): return [x for x in SENT if tag is None or x[3] == tag]
    def reset(): SENT.clear()
    def cfg(**kw):
        for k, v in kw.items(): CFG[k] = v
    cfg(guards=False, pause=False)       # the write guards have their own suite; here they are off except where a test turns them on
    AURL = "https://github.com/o/r/pull/5"
    def notice(text, ts=None, anchor="github:o/r#5", ruling="passed", to=None, **kw):
        n = {"id": "n" + str(len(SENT)) + str(int(time.time() * 1000) % 100000), "ts": now0 if ts is None else ts, "kind": "anchor", "anchor": anchor, "to": to or U["home-stew"], "text": text,
             "ruling": ruling, "ruled_at": now0 if ts is None else ts}
        n.update(kw); return n

    # ================================================================ the pure half
    check("kinds: a stored kind is read, anything else is none", wk.stored_kind({"wait_kind": " Relay "}) == "relay" and wk.stored_kind({"wait_kind": "soon"}) == "" and wk.stored_kind({}) == "", None)
    TW = {"wait_kind": "time", "wake": "2026-12-01"}
    check("watches: open, a stored kind and an end a watcher can see", wk.watches({"status": "open", "metadata": TW}) and not wk.watches({"status": "completed", "metadata": TW})
          and not wk.watches({"status": "open", "metadata": {}}), None)
    check("watches: a wait no watcher can end is not watched (review finding 6): a time wait with no wake or end, an end date on an item that is not verifying, an anchor wait with no anchor, a relay with no ask-by, an item wait with no after and no date",
          not wk.watches({"status": "open", "metadata": {"wait_kind": "time"}}) and not wk.watches({"status": "open", "metadata": {"wait_kind": "time", "end": "2026-12-01"}})
          and not wk.watches({"status": "open", "metadata": {"wait_kind": "anchor", "ask_by": "2026-12-01"}}) and not wk.watches({"status": "open", "metadata": {"wait_kind": "relay"}})
          and not wk.watches({"status": "open", "metadata": {"wait_kind": "item"}}), None)
    check("watches: …and one it can end is: a verifying time wait with an end date, an anchor wait with its anchor, an item wait with after or a backstop date",
          wk.watches({"status": "open", "metadata": {"wait_kind": "time", "state": "verifying", "end": "2026-12-01"}}) and wk.watches({"status": "open", "metadata": {"wait_kind": "anchor", "wait_anchor": "https://x/y"}})
          and wk.watches({"status": "open", "metadata": {"wait_kind": "item", "after": ["a1"]}}) and wk.watches({"status": "open", "metadata": {"wait_kind": "item", "ask_by": "2026-12-01"}}), None)
    I = lambda **m: {"status": "open", "metadata": m}
    NOW = now0
    check("due: time at its wake, not before", wk.due(I(wait_kind="time", wake=day(-1)), NOW) == "time" and wk.due(I(wait_kind="time", wake=day(2)), NOW) == "" and wk.due(I(wait_kind="time"), NOW) == "", None)
    check("due: relay on its ask-by day (the start of that day), not before", wk.due(I(wait_kind="relay", ask_by=day(-1)), NOW) == "relay" and wk.due(I(wait_kind="relay", ask_by=day(3)), NOW) == "", None)
    check("due: item when no `after` item is open; backstop (ask_by or wake) first when one is",
          wk.due(I(wait_kind="item", after=["a1"]), NOW, []) == "item" and wk.due(I(wait_kind="item", after=["a1"]), NOW, ["a1"]) == ""
          and wk.due(I(wait_kind="item", after=["a1"], ask_by=day(-1)), NOW, ["a1"]) == "backstop" and wk.due(I(wait_kind="item", after=["a1"], wake=day(-1)), NOW, ["a1"]) == "backstop", None)
    check("due: anchor only at its backstop (an arrival is an event)", wk.due(I(wait_kind="anchor", wait_anchor=AURL, ask_by=day(-1)), NOW) == "backstop" and wk.due(I(wait_kind="anchor", wait_anchor=AURL, ask_by=day(4)), NOW) == "", None)
    check("next_moment: the wake, the ask-by day, the earlier backstop",
          wk.next_moment({"wait_kind": "time", "wake": day(2)}) == wk.day_epoch(day(2)) and wk.next_moment({"wait_kind": "relay", "ask_by": day(3)}) == wk.day_epoch(day(3))
          and wk.next_moment({"wait_kind": "anchor", "ask_by": day(5), "wake": day(2)}) == wk.day_epoch(day(2)) and wk.next_moment({}) is None, None)
    ARR, WEEK, STOP = "It happened: continue the work", "Wait 1 more week: next check in a week", "Stop waiting: close the item"      # the three buttons of every question, as stored
    RQ = lambda ev: f"Decide: Has what this item is waiting for happened? Waiting for: {ev} · Options: {ARR} / {WEEK} / {STOP}"
    DQ = lambda ev, n=2: f"Decide: No news after {n} follow-ups. Stop waiting? Waiting for: {ev} · Options: {ARR} / {WEEK} / {STOP}"
    check("ask: the question is a whole sentence whatever shape the event has (a noun, a sentence, a question), the event on its own after it, the party named when the event does not name it",
          all(wk.relay_ask({"wait_event": ev}) == RQ(ev) for ev in ("countersigned NDA", "the vendor replies with the signed copy.", "Has Kim answered?"))
          and wk.relay_ask({"wait_event": "signature", "party": "Acme legal"}) == RQ("Acme legal: signature") and wk.relay_ask({"wait_event": "Acme legal signs", "party": "Acme legal"}) == RQ("Acme legal signs")
          and wk.relay_ask({}) == RQ("x").replace(" Waiting for: x", "") and wk.drop_ask({"wait_event": "the form", "chases": [{}, {}]}) == DQ("the form")
          and wk.is_watcher_ask(wk.relay_ask({"wait_event": "x"})) and wk.is_watcher_ask(wk.drop_ask({"wait_event": "x"})) and not wk.is_watcher_ask("Decide: a · Recommend: b · Stakes: c · By: d"), wk.relay_ask({"wait_event": "x"}))
    D0 = datetime.date(2026, 11, 16)
    LABELS = [ARR, WEEK, STOP]
    wrelay, wdrop = {"metadata": {"ask": wk.relay_ask({"wait_event": "x"}), "watch": {"asked": "relay"}, "options": wk.options()}}, {"metadata": {"ask": wk.drop_ask({"wait_event": "x"}), "watch": {"asked": "dropit"}, "options": wk.options()}}
    LONG_EV = "the supplier " + "writes back about the delivery " * 12
    check("ask: an event with a middle dot or longer than the question carries stays one clean part: no middle dot of its own, cut at a word",
          wk.event_of({"wait_event": "part one \u00b7 part two"}) == "part one - part two" and len(wk.event_of({"wait_event": LONG_EV})) <= wk.EVENT_CLIP and wk.event_of({"wait_event": LONG_EV}).endswith("\u2026")
          and wk.relay_ask({"wait_event": "a \u00b7 b"}).count(" \u00b7 ") == 1, wk.event_of({"wait_event": LONG_EV}))
    check("ask: a page reads the server's question back into its parts, and no other text",
          wk.read_question(RQ("the form")) == {"kind": "relay", "event": "the form", "n": ""} and wk.read_question(DQ("the form", 3))["n"] == "3"
          and wk.read_question("Decide: ship it? \u00b7 Recommend: yes") is None, None)
    OLD_WAS = {"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the lease"}}
    def head_of(head): return (wk.refreshed({"ask": head + " \u00b7 Options: arrived / drop", "watch": OLD_WAS, "options": [{"label": "drop", "line": "x"}]}, D0W) or ("",))[0].split(" \u00b7 Options: ")[0]
    D0W = datetime.date(2026, 11, 16)
    OLD_BACK = ("Decide: when should the lease come back? I kept your note (\u201clater please\u201d) but could not read a date from it. Pick a day, or write a date in the box",
                "Decide: when should the news come back? I kept your answer but it holds no date. Pick a day, or write a date in the box")
    check("reword: the question an earlier version put back (after a date no one could read) is asked again as the plain question, or as the stop-waiting one on an item chased out",
          all(head_of(h) == "Decide: " + wk.Q_RELAY + " Waiting for: the lease" for h in OLD_BACK)
          and (wk.refreshed({"ask": OLD_BACK[0] + " \u00b7 Options: x", "watch": {**OLD_WAS, "asked": "dropit"}, "chases": [{}, {}], "options": [{"label": "x", "line": "x"}]}, D0W) or ("",))[0].startswith("Decide: " + wk.Q_DROP.format(n=2) + " Waiting for: the lease"), None)
    check("options: every question offers exactly the three: it happened, wait 1 more week, stop waiting; none is recommended and none carries a date",
          [o["label"] for o in wk.options()] == LABELS == list(wk.CHOICES) and not any(o["recommended"] or "date" in o for o in wk.options()), None)
    check("options: the page reads both questions' three buttons although none is recommended, and only for a watcher's own ask",
          [o["label"] for o in render.options_of(wrelay)] == LABELS and [o["label"] for o in render.options_of(wdrop)] == LABELS
          and render.options_of({"metadata": {"options": wk.options()}}) == [] and render.options_of({"metadata": {"ask": "Decide: a \u00b7 Recommend: b \u00b7 Stakes: c \u00b7 By: d", "options": wk.options()}}) == []
          and all(len(o["label"]) <= render.OPTION_LABEL_MAX and len(o["line"]) <= render.OPTION_LINE_MAX for o in wk.options()), None)
    check("options: the ask names the buttons it carries, in their order", wk.relay_ask({}).endswith(wk.TAIL) and wk.drop_ask({}).endswith(wk.TAIL) and wk.TAIL == f"{ARR} / {WEEK} / {STOP}", None)
    today = datetime.date(2026, 10, 26)
    pd = lambda t: wk.parse_date(t, today)
    check("date: ISO, month and day (weekday, suffix, either order), tomorrow, next week, in N days or weeks",
          pd("2026-11-09") == "2026-11-09" and pd("Mon Nov 9th") == "2026-11-09" and pd("ask me on Nov 9") == "2026-11-09" and pd("9 Nov") == "2026-11-09" and pd("the 9th of November please") == "2026-11-09"
          and pd("tomorrow") == "2026-10-27" and pd("next week") == "2026-11-02" and pd("in 3 days") == "2026-10-29" and pd("in 2 weeks") == "2026-11-09", [pd(x) for x in ("Mon Nov 9th", "9 Nov", "the 9th of November please")])
    check("date: Japanese and weekday forms (review finding 12): 明日, 明後日, 11月9日, 9日, 3日後, a weekday name, next Monday", pd("明日") == "2026-10-27" and pd("明後日 お知らせ") == "2026-10-28" and pd("11月9日に") == "2026-11-09"
          and pd("9日") == "2026-11-09" and pd("3日後") == "2026-10-29" and pd("Friday") == "2026-10-30" and pd("next Monday") == "2026-11-02" and pd("monday") == "2026-11-02" and pd("the month after") == "", [pd(x) for x in ("明日", "9日", "Friday", "monday")])
    check("date: none, a past date and a day that is not one read as no date; a month and day already gone means next year", pd("") == "" and pd("soon") == "" and pd("2026-10-01") == "" and pd("Oct 1st") == "2027-10-01" and pd("Feb 30th") == "", [pd("Oct 1st"), pd("Feb 30th")])
    chased = {"wait_kind": "relay", "chases": [{"at": 1, "by": "x", "note": "a"}, {"at": 2, "by": "x", "note": "b"}]}
    check("chases: two on a relay or anchor wait is chased out; one is not; a time wait never is", wk.chased_out(chased) and wk.chased_out({**chased, "wait_kind": "anchor"}) and not wk.chased_out({**chased, "chases": chased["chases"][:1]})
          and not wk.chased_out({**chased, "wait_kind": "time"}), None)
    check("anchor_hit: any notice counts; a routine line counts for a merge or close wait only when it says so", wk.anchor_hit("a reply", "x", False) and wk.anchor_hit("PR merged", "x", False)
          and not wk.anchor_hit("PR merged", "CI passed on the PR", True) and wk.anchor_hit("PR merged", "PR merged: x", True) and wk.anchor_hit("a reply", "CI passed", True), None)

    # ================================================================ time
    item(10, wait_kind="time", hold=True, wake=day(-1), mover=BACK, needs=[], subject="[home] time wait")
    item(11, wait_kind="time", hold=True, wake=day(3), mover=BACK, needs=[], subject="[home] time wait not yet")
    reset()
    woke = wakes_svc.wake_pass()
    m = mt(10)
    check("time: the wake that passed turns the item alive with the post-wake mover", "a10" in woke and m.get("mover") == BACK and "wake" not in m and "hold" not in m and "wait_kind" not in m and m.get("needs") == [BACK], m)
    mod = _item_read._model_of({**rd(10), "gid": "a10"})
    check("time: …the model reads it as alive, the mover the post-wake mover", mod.state == "alive" and mod.mover == BACK and mod.mover_explicit and not mod.conflicts, mod)
    check("time: …and records what arrived, once", m.get("woke", {}).get("what") == f"its wake {day(-1)} came" and m["woke"]["to"] == BACK, m.get("woke"))
    check("time: the mover is told in one line: the item, what it waited on, that it is theirs", len(sent("watch")) == 1 and sent("watch")[0][1] == UB and "is yours now" in sent("watch")[0][2] and "its wake" in sent("watch")[0][2]
          and "time wait" in sent("watch")[0][2] and "\n" not in sent("watch")[0][2], sent())
    check("time: an item whose wake has not come is left as it was", mt(11).get("wait_kind") == "time" and hd_(mt(11)) is True and wk_(mt(11)) == day(3), mt(11))
    reset(); wakes_svc.wake_pass()
    check("time: the next pass tells nobody again and moves nothing", not sent() and mt(10).get("mover") == BACK, sent())
    check("time: the next moment of an item still waiting is its wake", wakes_svc.next_wake() is not None and wakes_svc.next_wake().strftime("%Y-%m-%d") == day(3), wakes_svc.next_wake())

    # ================================================================ item
    item(20, wait_kind="item", after=["a21", "a22"], mover=BACK, ask_by=day(9), needs=[], subject="[home] item wait")
    item(21, subject="[home] first blocker"); item(22, subject="[home] second blocker")
    def close(g, outcome="done"):
        it = rd(g); it["status"] = "completed"; it["metadata"].update(outcome=outcome, reason="r"); (T / f"store/a/{g}.json").write_text(json.dumps(it))
        return wakes_svc.release_after(f"a{g}", outcome, "", "home-front")
    reset(); close(21)
    check("item: one `after` item closing, another still open: the wait goes on", mt(20).get("wait_kind") == "item" and not sent("watch"), mt(20))
    close(22)
    m = mt(20)
    check("item: the last `after` item closing turns the item alive with the post-wake mover", m.get("mover") == BACK and "wait_kind" not in m and "after" not in m and "ask_by" not in m and m.get("needs") == [BACK], m)
    check("item: …told in one line, with what closed", len(sent("watch")) == 1 and sent("watch")[0][1] == UB and "a22" in sent("watch")[0][2] and "closed" in sent("watch")[0][2], sent())
    item(30, wait_kind="item", after=["a31"], mover=BACK, ask_by=day(-1), needs=[], subject="[home] backstop")
    item(31, subject="[home] never closes")
    reset(); woke = wakes_svc.wake_pass()
    m = mt(30)
    check("item: the backstop passing first turns it alive with the post-wake mover and the note that the item is still open", "a30" in woke and m.get("mover") == BACK and "a31" in m["woke"]["what"] and "still open" in m["woke"]["what"], m)
    item(32, wait_kind="item", after=["a33", "a34"], mover=BACK, ask_by=day(9), needs=[], subject="[home] superseded blocker")
    item(33, subject="[home] old"); item(34, subject="[home] replacement")
    it = rd(33); it["status"] = "completed"; it["metadata"].update(outcome="superseded", reason="r", superseded_by="a34"); (T / "store/a/33.json").write_text(json.dumps(it))
    wakes_svc.release_after("a33", "superseded", "a34", "home-front")
    check("item: a superseded blocker is followed to its open replacement and the wait goes on", mt(32).get("wait_kind") == "item" and "a34" in mt(32).get("after"), mt(32))
    item(35, wait_kind="item", after=["a36"], mover=BACK, ask_by=day(9), needs=[], subject="[home] catch-up")
    item(36, status="completed", outcome="done", reason="r")
    reset(); woke = wakes_svc.wake_pass()
    check("item: a close nobody saw (every `after` item already closed) is found by the next pass", "a35" in woke and mt(35).get("mover") == BACK, mt(35))

    # the runner's ten-minute catch-up finds the same close even with the ask-by days away (the minute tick's due-wake gate does not see such a wait)
    from stackshot.core import runner as RUN
    item(94, wait_kind="item", after=["a95"], mover=BACK, ask_by=day(9), needs=[], subject="[home] catch-up through the runner")
    item(95, status="completed", outcome="done", reason="r")
    reset(); wakes_svc.minute_wake_pass()
    check("item: the minute tick's gate (no wake due) leaves a wait whose blockers all closed unseen, with a far ask-by", mt(94).get("wait_kind") == "item", mt(94))
    ten_ticks = [t for t in runner_svc.ticks() if t.pace == "tenmin" and t.name == "wake_catchup"]
    check("item: the runner's table has the ten-minute wake catch-up", len(ten_ticks) == 1 and ten_ticks[0].group == "tenmin", [t.name for t in runner_svc.ticks()])
    reset(); RUN.Runner(ten_ticks).run_round()
    check("item: …and its tick, run by the runner, releases that wait to the post-wake mover", mt(94).get("mover") == BACK and "wait_kind" not in mt(94), mt(94))

    # ================================================================ anchor
    item(40, wait_kind="anchor", wait_anchor=AURL, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], subject="[home] anchor wait")
    item(41, wait_kind="anchor", wait_anchor=AURL, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], project="projects/beta", subject="[home] same anchor, another project")
    item(42, wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/6", wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], subject="[home] another anchor")
    reset()
    wakes_svc.anchor_release("projects/alpha", notice("old comment", ts=now0 - 20 * DAY))
    check("anchor: a notice older than the item's last move does not count", mt(40).get("wait_kind") == "anchor", mt(40))
    wakes_svc.anchor_release("projects/alpha", notice("CI passed on the PR", log_only=True, ruled_by=released_svc.AUTO_RULER, ruling="merged", to=""))
    check("anchor: a routine line of the fleet's own PR (CI passing) does not end a wait for a merge", mt(40).get("wait_kind") == "anchor", mt(40))
    wakes_svc.anchor_release("projects/alpha", notice("dropped by the keeper", ruling="dropped"))
    check("anchor: a notice the keeper dropped does not count (as for today's anchor wait)", mt(40).get("wait_kind") == "anchor", mt(40))
    rel = wakes_svc.anchor_release("projects/alpha", notice("PR #5 merged: the work landed"), by="home-stew")
    m = mt(40)
    check("anchor: a notice the keeper passed turns the item alive with the post-wake mover, the gist on it", rel == ["a40"] and m.get("mover") == BACK and "PR #5 merged" in m["woke"]["what"] and AURL in m["woke"]["what"] and "wait_kind" not in m, (rel, m))
    check("anchor: …told in one line", len(sent("watch")) == 1 and sent("watch")[0][1] == UB and "PR #5 merged" in sent("watch")[0][2], sent())
    check("anchor: another project's item and another anchor's item are not touched", mt(41).get("wait_kind") == "anchor" and mt(42).get("wait_kind") == "anchor", (mt(41), mt(42)))
    check("anchor: a notice again does nothing (the item is alive now)", wakes_svc.anchor_release("projects/alpha", notice("PR #5 merged again")) == [], None)
    item(43, wait_kind="anchor", wait_anchor=AURL, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], subject="[home] anchor wait, merged routine line")
    reset()
    rel = wakes_svc.anchor_release("projects/alpha", notice("PR #5 merged by home-front", log_only=True, ruled_by=released_svc.AUTO_RULER, ruling="merged", to=""))
    check("anchor: …but a routine line that says merged does", "a43" in rel and mt(43).get("mover") == BACK, (rel, mt(43)))
    item(44, wait_kind="anchor", wait_anchor=AURL, wait_event="a reply", ask_by=day(5), mover=BACK, needs=[], project="projects/beta", subject="[home] no keeper")
    rel = wakes_svc.anchor_release("projects/beta", notice("someone replied", ruling=None, to="", live=True), by="")
    check("anchor: in a project nobody rules, a notice that arrived turns the items waiting on it there (a line the live router holds counts)", set(rel) == {"a41", "a44"}, (rel, mt(44)))
    item(45, wait_kind="anchor", wait_anchor=AURL, wait_event="a reply", ask_by=day(-1), mover=BACK, needs=[], subject="[home] silent")
    reset(); woke = wakes_svc.wake_pass()
    m = mt(45)
    check("anchor: the backstop passing with no notice turns it alive with the note that the anchor stayed silent", "a45" in woke and m.get("mover") == BACK and "the anchor stayed silent" in m["woke"]["what"], m)
    item(46, wait_kind="anchor", wait_anchor=AURL, wait_event="a reply", ask_by=day(5), mover=BACK, needs=[], subject="[home] found by the minute pass", watch={"set_at": now0 - 3600})
    _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="a reply on the PR", anchor="github:o/r#5", pilot=True)
    nid = _routing.read("projects/alpha", since=now0 - 60)[-1]["id"]
    _routing.rule(nid, "passed", to=BACK, reason="for the builder", by="home-stew")
    time.sleep(0.01)
    out = wakes_svc.anchor_pass()
    check("anchor: the minute pass finds a keeper-passed notice in the routing log for an item that waits on it", "a46" in out and mt(46).get("mover") == BACK, (out, mt(46)))

    # the wait-set report
    _anc.save({"projects/alpha": [{"url": AURL, "items": None, "added": now0, "by": "x"}]})
    item(47, subject="[home] about to wait on the anchor", su=now0 - 3600, needs=[BACK])
    _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="PR #5 got a review comment", anchor="github:o/r#5", pilot=True, ts=now0 - 600)
    out = _update_svc._update("a47", sender=FRONT, wait_kind="anchor", wait_anchor=AURL, wait_event="PR merged", ask_by=day(6), mover=BACK, then="")
    check("anchor: at wait-set the reply says what anchor-hub already recorded on the anchor since the item's last move", "anchor-hub already recorded" in out and "PR #5 got a review comment" in out, out)
    check("anchor: …and the wait is stamped (a notice older than it is not its arrival)", mt(47).get("watch", {}).get("set_at", 0) >= now0 and mt(47).get("wait_kind") == "anchor", mt(47))
    item(48, subject="[home] quiet anchor", su=now0 - 3600, needs=[BACK])
    refused("anchor: an anchor that is not on the project's list cannot be set as the wait (anchor_wait_refusal has the rest)", lambda: _update_svc._update("a48", sender=FRONT, wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/9", wait_event="PR merged", ask_by=day(6), mover=BACK), "anchors list", "anchors(project=\"projects/alpha\"")
    out = wait_gates_svc._watch_anchor_seen("projects/alpha", "https://github.com/o/r/pull/9", now0 - 3600)
    check("anchor: …the report for a stored wait, nothing recorded, says so, and an anchor anchor-hub does not watch for the project is named", "recorded nothing" in out and "does not watch" in out and "anchors(project=\"projects/alpha\"" in out, out)
    out = _update_svc._update("a47", sender=FRONT, ask_by=day(8))
    check("anchor: moving the awaited date (ask_by) resets the backstop's stamp, and says nothing more of the anchor", mt(47)["watch"]["set_at"] >= now0 and "anchor-hub already" not in out, out)
    rel = wakes_svc.anchor_release("projects/alpha", notice("older than the wait", ts=now0 - 56))
    check("anchor: a notice from before the wait was set is not its arrival", mt(47).get("wait_kind") == "anchor", mt(47))

    # ================================================================ relay
    RASK = RQ("countersigned NDA")
    item(50, wait_kind="relay", wait_event="countersigned NDA", ask_by=day(-1), mover=BACK, needs=[], subject="[home] relay wait")
    item(51, wait_kind="relay", wait_event="the lease", ask_by=day(4), mover=BACK, needs=[], subject="[home] relay wait not yet due")
    reset(); woke = wakes_svc.wake_pass()
    m = mt(50)
    check("relay: the ask-by day turns the item to the owner with the fixed ask", "a50" in woke and m.get("ask") == RASK and m.get("needs") == ["decision"] and m.get("then") == BACK and "wait_kind" not in m, m)
    check("relay: …its options map to the board's buttons: exactly three (it happened, wait 1 more week, stop waiting); none recommended", [o["label"] for o in render.options_of(rd(50))] == LABELS and not any(o["recommended"] for o in render.options_of(rd(50))), m.get("options"))
    check("relay: …the item reads alive with the owner as mover, then the post-wake mover", _item_read._model_of({**rd(50), "gid": "a50"}).owner_moves and _item_read._model_of({**rd(50), "gid": "a50"}).then == BACK, _item_read._model_of({**rd(50), "gid": "a50"}))
    check("relay: …nobody is messaged (his queue is the board)", not sent("watch"), sent())
    g = _wt_get.stackshot_get("a50")
    check("relay: get shows the question and what turned it", "countersigned NDA" in g and re.search(r"woke: .*ask-by day .* came → the owner", g), g)
    check("relay: …a write by a session is not nagged for the ask's shape", "[ask]" not in _update_svc._update("a50", sender=FRONT, next="team-back: look at it"), None)
    check("relay: the item that is not due is untouched", mt(51).get("wait_kind") == "relay", mt(51))
    br = _wt_brief.stackshot_brief()
    check("relay: the brief lists the relay waits as waiting on the world: what, ask-by date", "Waiting on the world (1;" in br and f"the lease, ask by {day(4)}" in br, br[:1500])

    reset()
    TODAY = _pages.zone_now().date()
    def ymd(n): return (TODAY + datetime.timedelta(days=n)).isoformat()
    def reask(i, event="countersigned NDA", **was):      # the item as a due wait left it, his move and the question up (the stored fields, so a pick is read from them)
        it = rd(i); m = it["metadata"]
        m.pop("wait_kind", None); m.pop("ask_by", None); m.pop("woke", None); m["needs"] = ["decision"]
        m["watch"] = {"asked": "relay", "was": {"wait_kind": "relay", "wait_event": event, "mover": BACK, **was}}; m["ask"] = RQ(event); m["options"] = wk.options()
        (T / f"store/a/{i}.json").write_text(json.dumps(it))
    out = answer_svc._answer("a50", "Not yet: wait until a typed date", "later please", "answer")      # a button an earlier version offered, from a page drawn before
    m = mt(50)
    check("relay answer: a pick of a button that is gone (a typed date) is late: his note is kept as a comment, no date is set and the question stands",
          out == "stalenote" and "ask_by" not in m and "wait_kind" not in m and m.get("needs") == ["decision"] and m.get("ask") == RASK and [o["label"] for o in render.options_of(rd(50))] == LABELS
          and [a["text"] for a in m.get("answers") or []] == ["(late, the item no longer asks this: Not yet: wait until a typed date) later please"], (out, m.get("answers")))
    check("relay answer: …the page has lines for a late pick", "stalenote" in render.Board._SENT and "closednote" in render.Board._SENT, None)
    out = answer_svc._answer("a50", WEEK, "", "answer")
    m = mt(50)
    check("relay answer: wait 1 more week puts the wait back a week from today, the same wait with its mover", out == "decision" and m.get("wait_kind") == "relay" and ab_(m) == ymd(7) and m.get("wait_event") == "countersigned NDA" and m.get("mover") == BACK
          and "ask" not in m and "options" not in m and "decision" not in (m.get("needs") or []) and "then" not in m, (out, m))
    check("relay answer: …and the loop's next moment is that date", wakes_svc.next_wake().strftime("%Y-%m-%d") <= ymd(7), wakes_svc.next_wake())
    reask(50, ask_by=ymd(-3))
    out = answer_svc._answer("a50", WEEK, "", "answer")
    check("relay answer: …a week from the day he picks it, whatever date the wait had ended on", out == "decision" and ab_(mt(50)) == ymd(7), (out, mt(50)))
    reask(50)
    out = answer_svc._answer("a50", "", "wait two more weeks please", "answer")
    m = mt(50)
    check("relay answer: any other wait (two weeks, a date) is a note in the box: it goes to the post-wake mover with his words, who judges it; no date is read, none is set",
          out == "decision" and m.get("mover") == BACK and "wait_kind" not in m and "ask_by" not in m and "ask" not in m and "options" not in m and "wait two more weeks please" in m["woke"]["what"]
          and [(a["kind"], a.get("text")) for a in m["answers"]][-1] == ("decision", "wait two more weeks please"), (out, m))
    item(52, wait_kind="relay", wait_event="the parcel", ask_by=day(-1), mover=BACK, needs=[], subject="[home] relay to arrive")
    wakes_svc.wake_pass(); reset()
    answer_svc._answer("a52", ARR, "", "answer")
    m = mt(52)
    check("relay answer: arrived puts it with the post-wake mover, alive", m.get("mover") == BACK and m.get("needs") == [BACK] and "ask" not in m and "options" not in m and "wait_kind" not in m and m["woke"]["what"] == f"{_own_members.first_name()} says it happened (waiting for: the parcel)", m)
    check("relay answer: …the mover is told through the answer's own notice", any(x[1] == UB and x[3] == "answer" for x in SENT), sent())
    item(53, wait_kind="relay", wait_event="the quote", ask_by=day(-1), mover=BACK, needs=[], subject="[home] relay to drop")
    item(54, wait_kind="item", after=["a53"], mover=OTHER, ask_by=day(9), needs=[], subject="[home] waits on the one dropped")
    wakes_svc.wake_pass(); reset()
    answer_svc._answer("a53", STOP, "", "answer")
    check("relay answer: drop closes it as not planned (dropped), the items that waited on it turn", rd(53)["status"] == "completed" and mt(53).get("outcome") == "dropped" and "dropped on" in mt(53).get("reason", "") and "no longer waited for (waiting for: the quote)" in mt(53).get("reason", "")
          and "ask" not in mt(53) and "chases" not in mt(53) and "watch" not in mt(53) and mt(54).get("mover") == OTHER, (mt(53), mt(54)))
    item(55, wait_kind="relay", wait_event="the review", ask_by=day(-1), mover=OWN, needs=[], subject="[home] relay, the owner relays and the owner takes it")
    wakes_svc.wake_pass()
    answer_svc._answer("a55", ARR, "", "answer")
    check("relay answer: a post-wake mover that is the owner falls back to the project's default holder on 'arrived' (not the creator)", mt(55).get("mover") in (UF, "home-front") and "wait_kind" not in mt(55), mt(55))

    # a relay wait whose needs names a session is that session's move: the ask-by day goes to the item's mover to ask it, never to the owner's queue; one on an outsider (external) or with no session named asks him as before
    item(400, wait_kind="relay", wait_event="the scan result", ask_by=day(-1), mover=BACK, needs=[OTHER], subject="[home] waits on a session's scan")
    item(401, wait_kind="relay", wait_event="the signed lease", ask_by=day(-1), mover=BACK, needs=["external"], subject="[home] waits on an outsider")
    item(402, wait_kind="relay", wait_event="the owner's call on the lease", ask_by=day(-1), mover=BACK, needs=[], subject="[home] waits on the owner")
    item(403, wait_kind="relay", wait_event="the scan result", ask_by=day(4), mover=BACK, needs=[OTHER], subject="[home] waits on a session, not due")
    reset(); woke = wakes_svc.wake_pass()
    m = mt(400)
    check("session wait: the ask-by day gives the item to its mover, alive, with no question and nothing for the owner", m.get("mover") == BACK and m.get("needs") == [BACK] and "ask" not in m and "options" not in m and "wait_kind" not in m
          and not _item_read._model_of({**rd(400), "gid": "a400"}).owner_moves, m)
    check("session wait: ...the mover is told to ask the awaited session and carry on", any(x[1] == UB and x[3] == "watch" and "ask home-other whether the scan result has arrived" in x[2] for x in SENT), sent())
    check("session wait: ...the owner's queue (an item that needs his decision) holds neither it nor the one not yet due", all("decision" not in (mt(i).get("needs") or []) for i in (400, 403)) and mt(403).get("wait_kind") == "relay", (mt(400), mt(403)))
    check("session wait: an outsider's wait (external) and a wait on the owner still turn to the owner with the fixed ask", all(mt(i).get("needs") == ["decision"] and mt(i).get("ask", "").startswith("Decide: " + wk.Q_RELAY) for i in (401, 402)), (mt(401), mt(402)))
    check("session wait: the signal is the stored needs: a session beside decision or external is no session wait, nor is a time wait", wk.awaited_session({"wait_kind": "relay", "needs": [OTHER]}) == OTHER
          and not wk.awaited_session({"wait_kind": "relay", "needs": [OTHER, "external"]}) and not wk.awaited_session({"wait_kind": "relay", "needs": ["decision"]}) and not wk.awaited_session({"wait_kind": "time", "needs": [OTHER]}) and not wk.awaited_session({"wait_kind": "relay"}), None)

    # an ask-by wake is never the system's own check handed to the owner: an item whose work is done goes to its mover to close, and a wait on a session the wait names goes to the mover to ask it
    from stackshot.fleet import sessions_registry as _sr_w
    _real_resolve = _sr_w.resolve
    _sr_w.resolve = lambda x: "perm-engineer" if str(x) == "infra-eng-session" else None
    try:
        item(410, wait_kind="relay", wait_event="nothing, closing now", ask_by=day(-1), mover=BACK, needs=[], next="", subject="[home] work done, relay left on",
             steps=[{"text": f"{BACK}: do the thing", "status": "done", "by": BACK, "at": now0 - 7200}, {"text": f"{BACK}: close with the result", "status": "dropped", "by": BACK, "at": now0 - 7100}])
        item(411, wait_kind="relay", wait_event="infra-eng-session says the server side is live", ask_by=day(-1), mover=BACK, needs=[], subject="[home] waits on a named session")
        item(412, wait_kind="relay", wait_event="infra-eng-session says the server side is live", ask_by=day(-1), mover=BACK, needs=["external"], subject="[home] a named session, but the wait is on an outsider")
        item(413, wait_kind="relay", wait_event="the lease", ask_by=day(-1), mover=BACK, needs=[], next="", subject="[home] no step at all, the owner relays",
             steps=[])
        reset(); wakes_svc.wake_pass()
        m = mt(410)
        check("date wake, work done: the item goes to its mover to close, no question to the owner", m.get("mover") == BACK and m.get("needs") == [BACK] and "ask" not in m and "options" not in m and "wait_kind" not in m and "every step is done" in m["woke"]["what"], m)
        check("date wake, work done: ...the mover is told", any(x[1] == UB and x[3] == "watch" and "every step is done" in x[2] for x in SENT), sent())
        m = mt(411)
        check("date wake, the wait names a session: the item goes to its mover to ask it, no question to the owner", m.get("mover") == BACK and m.get("needs") == [BACK] and "ask" not in m and "options" not in m and "wait_kind" not in m, m)
        check("date wake, the wait names a session: ...the mover is told to ask that session", any(x[1] == UB and x[3] == "watch" and "ask infra-eng-session whether" in x[2] for x in SENT), sent())
        check("date wake: a named session beside an outsider's wait, and a wait with no step and no session, still ask the owner", all(mt(i).get("needs") == ["decision"] and mt(i).get("ask", "").startswith("Decide: " + wk.Q_RELAY) for i in (412, 413)), (mt(412), mt(413)))
    finally:
        _sr_w.resolve = _real_resolve
    reset()

    # ================================================================ the relative-date table (no model, a small table)
    D0 = datetime.date(2026, 11, 10)      # a Tuesday
    def pd(text, base=None): return wk.parse_date(text, D0, base)
    def ds(n): return (D0 + datetime.timedelta(days=n)).isoformat()
    check("dates: a week and its siblings", [pd(x) for x in ("a week", "in a week", "one week", "a week from now", "another week", "one more week", "park for 1 week")] == [ds(7)] * 7, [pd(x) for x in ("a week", "in a week", "one more week")])
    check("dates: two weeks, a fortnight, in N days, N weeks", [pd(x) for x in ("two weeks", "in 2 weeks", "a fortnight", "in 3 days", "3 days", "tomorrow", "the day after tomorrow", "next week")] == [ds(14), ds(14), ds(14), ds(3), ds(3), ds(1), ds(2), ds(7)], [pd(x) for x in ("two weeks", "a fortnight", "the day after tomorrow")])
    check("dates: a month, next month, in a month, N months (a month is calendar months, cut to a shorter month's last day)", [pd(x) for x in ("a month", "next month", "in a month", "a month from now", "3 months")] == ["2026-12-10"] * 4 + ["2027-02-10"]
          and wk.parse_date("a month", datetime.date(2026, 1, 31)) == "2026-02-28", [pd(x) for x in ("a month", "next month", "3 months")])
    check("dates: end of the week is the Friday (the next Friday on a Friday), end of the month, after the weekend", [pd(x) for x in ("end of the week", "end of the month", "after the weekend")] == [ds(3), "2026-11-30", ds(6)]
          and wk.parse_date("end of the week", datetime.date(2026, 11, 13)) == "2026-11-20" and wk.parse_date("end of the month", datetime.date(2026, 11, 30)) == "2026-12-31", None)
    check("dates: more and another count from the date the wait ended on when it is after today, a plain span from today", pd("one more week", datetime.date(2026, 11, 20)) == "2026-11-27" and pd("another month", datetime.date(2026, 11, 20)) == "2026-12-20"
          and pd("a week", datetime.date(2026, 11, 20)) == ds(7) and pd("one more week", datetime.date(2026, 11, 1)) == ds(7), None)
    check("dates: a past phrase, a phrase with no number and an explicit date are not caught by the table", [pd(x) for x in ("a week ago", "two days ago", "later please", "soon", "")] == [""] * 5 and pd("a week, or Mar 9th") == "2027-03-09" and pd("2099-03-09 or a week") == "2099-03-09", [pd(x) for x in ("a week ago", "soon")])

    # the table is read last, and only for a note that is mostly a date phrase
    check("dates: the older readers keep their results when a stray span stands in the note (tomorrow, next week, a weekday)",
          pd("I'll look at it next week, it is a month-end task") == ds(7) and pd("I'll do it on Friday, it takes a day") == ds(3) and pd("I will do it tomorrow, took two weeks to get here") == ds(1)
          and pd("Friday, a day after the review") == ds(3), [pd(x) for x in ("I'll look at it next week, it is a month-end task", "I'll do it on Friday, it takes a day", "Friday, a day after the review")])
    FALSE_POS = ("a month-end report", "the end of the month report is late", "I waited a week for this", "it has been two weeks already", "once a day", "one day", "a day", "this is a two-week thing", "it took a month ago")
    check("dates: a span inside a sentence, hyphenated, an idiom or in the past reads as no date", [pd(x) for x in FALSE_POS] == [""] * len(FALSE_POS), [(x, pd(x)) for x in FALSE_POS if pd(x)])
    IN_FALSE = ("I finished it in a week", "it arrived in a week, thanks", "they replied in two days last time", "it will take a month, so please check in a month", "I will do it in a week, it took a week last time")
    check("dates: \"in N units\" inside a sentence is not a cue of its own: no date", [pd(x) for x in IN_FALSE] == [""] * len(IN_FALSE), [(x, pd(x)) for x in IN_FALSE if pd(x)])
    check("dates: …while it as the whole note, at the start or after a cue word still reads", [pd(x) for x in ("in a week", "in two days", "please ask me in two days", "remind me in a month", "snooze it for a week")] == [ds(7), ds(2), ds(2), "2026-12-10", ds(7)],
          [pd(x) for x in ("in a week", "please ask me in two days", "remind me in a month")])
    check("dates: …while the phrase as the whole note, at its start, or right after a cue word reads", [pd(x) for x in ("a week", "please, a week", "park for one more week", "I'll look again in two weeks", "wait a month", "give it a week", "ask again in 3 days", "check back end of the month", "for a day")]
          == [ds(7), ds(7), ds(7), ds(14), "2026-12-10", ds(7), ds(3), "2026-11-30", ds(1)], [pd(x) for x in ("a week", "please, a week", "I'll look again in two weeks", "for a day")])
    check("dates: of two phrases the first in the text counts (not the first in the code)", [pd(x) for x in ("a week or end of the month", "end of the month or a week", "tomorrow or a month")] == [ds(7), "2026-11-30", ds(1)], [pd(x) for x in ("a week or end of the month", "end of the month or a week")])
    check("dates: the day after tomorrow is not tomorrow", pd("the day after tomorrow") == ds(2) and pd("tomorrow") == ds(1), pd("the day after tomorrow"))
    # the answer box: a note that is mostly a date phrase is no longer read as a date on a due wait's question (any other wait is a note for the post-wake mover)
    def fresh_relay(i, ask_by=None):
        item(i, wait_kind="relay", wait_event="the contract", ask_by=day(-1), mover=BACK, needs=[], subject="[home] relay for the box")
        wakes_svc.wake_pass()
    for i_, txt_ in ((70, "Friday, a day after the review"), (71, "I'll look at it next week, it is a month-end task")):
        fresh_relay(i_)
        out_ = answer_svc._answer(f"a{i_}", "", txt_, "answer")
        check(f"answer box: {txt_!r} with no pick is a note for the post-wake mover, never a date", out_ == "decision" and mt(i_).get("mover") == BACK and "wait_kind" not in mt(i_) and "ask_by" not in mt(i_) and txt_ in mt(i_)["woke"]["what"], (out_, mt(i_)))
    fresh_relay(72)
    out_ = answer_svc._answer("a72", WEEK, "park it until the 9th of March", "answer")
    check("answer box: wait 1 more week with a date typed beside it is still one more week (the note is kept)", out_ == "decision" and ab_(mt(72)) == ymd(7) and [a.get("text") for a in mt(72)["answers"]] == ["park it until the 9th of March"], (out_, mt(72)))

    # ================================================================ chases
    item(60, wait_kind="relay", wait_event="the signed copy", ask_by=day(4), mover=BACK, needs=[], subject="[home] chased relay", chases=[{"at": now0, "by": BACK, "note": "mailed Robin a reminder"}])      # a stored chase: fixture data (no tool logs one any more)
    reset()
    g = _wt_get.stackshot_get("a60")
    check("chase: get shows chases: n with the last note of a stored chase", "chases: 1 (last by team-back: mailed Robin a reminder)" in g, g)
    out = _update_svc._update("a60", sender=BACK, ask_by=day(5))
    check("chase: a moved ask_by resets the backstop and the chases (they were about the old date)", "chases" not in mt(60) and ab_(mt(60)) == day(5), mt(60))
    it = rd(60); it["metadata"].pop("until", None); it["metadata"]["ask_by"] = day(-1); it["metadata"]["chases"] = [{"at": 1.0, "by": BACK, "note": "one"}, {"at": 2.0, "by": BACK, "note": "two"}]; (T / "store/a/60.json").write_text(json.dumps(it))
    reset(); woke = wakes_svc.wake_pass()
    m = mt(60)
    check("chase: two chases and no arrival: at the wait's end the item comes to the owner as stop waiting?", "a60" in woke and m["ask"] == DQ("the signed copy") and m.get("needs") == ["decision"]
          and [o["label"] for o in render.options_of(rd(60))] == LABELS and len(m.get("chases") or []) == 2 and m.get("then") == BACK, m)
    check("chase: …nobody is messaged", not sent("watch"), sent())
    answer_svc._answer("a60", WEEK, "", "answer")
    m = mt(60)
    check("chase: wait 1 more week puts the wait back a week from today and starts the chases over", m.get("wait_kind") == "relay" and ab_(m) == ymd(7) and "chases" not in m and "ask" not in m, m)
    item(61, wait_kind="relay", wait_event="the schedule", ask_by=day(-1), mover=BACK, needs=[], subject="[home] chased then dropped", chases=[{"at": 1.0, "by": BACK, "note": "a"}, {"at": 2.0, "by": BACK, "note": "b"}])
    wakes_svc.wake_pass()
    answer_svc._answer("a61", STOP, "", "answer")
    check("chase: stop waiting? answered stop closes the item", rd(61)["status"] == "completed" and mt(61).get("outcome") == "dropped", mt(61))
    item(62, wait_kind="relay", wait_event="the form", ask_by=day(-1), mover=BACK, needs=[], subject="[home] one chase only", chases=[{"at": 1.0, "by": BACK, "note": "a"}])
    wakes_svc.wake_pass()
    check("chase: one chase is not enough: the usual relay question comes", mt(62).get("ask") == RQ("the form"), mt(62))
    item(63, wait_kind="anchor", wait_anchor=AURL, wait_event="a reply", ask_by=day(-1), mover=BACK, needs=[], subject="[home] anchor chased twice", chases=[{"at": 1.0, "by": BACK, "note": "a"}, {"at": 2.0, "by": BACK, "note": "b"}])
    reset(); wakes_svc.wake_pass()
    check("chase: an anchor that stayed silent after two chases comes to the owner as stop waiting?, not to the post-wake mover", mt(63).get("ask", "").startswith("Decide: No news after 2 follow-ups. Stop waiting?") and not sent("watch") and "mover" not in mt(63), mt(63))
    answer_svc._answer("a63", WEEK, "", "answer")
    check("chase: …wait 1 more week restores the anchor wait with its anchor and event", mt(63).get("wait_kind") == "anchor" and mt(63).get("wait_anchor") == AURL and mt(63).get("wait_event") == "a reply" and ab_(mt(63)) == ymd(7), mt(63))
    item(64, subject="[home] closes with chases", chases=[{"at": 1.0, "by": BACK, "note": "a"}], woke={"what": "x", "to": BACK, "at": 1.0}, watch={"set_at": 1.0}, needs=[BACK])
    _update_svc._update("a64", sender=BACK, status="completed", outcome="dropped", reason="not wanted any more", description="- Dropped: it was not wanted any more")
    check("chase: a close drops the chases, the arrival and the wait's record", not any(k in mt(64) for k in ("chases", "woke", "watch")), mt(64))

    # ================================================================ one message per recipient, and the pause
    for i in (70, 71, 72):
        item(i, wait_kind="time", hold=True, wake=day(-1), mover=BACK, needs=[], subject=f"[home] batch {i}")
    item(73, wait_kind="time", hold=True, wake=day(-1), mover=OTHER, needs=[], subject="[home] batch other")
    item(74, wait_kind="time", hold=True, wake=day(-1), mover=FRONT, needs=[], subject="[home] batch front")
    item(75, hold=True, wake=day(-1), needs=[BACK], subject="[home] plain hold, today's wake pass")
    cfg(pause=True); reset()
    check("pause: the wake pass does nothing and the watchers do nothing", wakes_svc.wake_pass() == [] and watching_svc.watch_pass() == [] and not SENT and mt(70).get("wait_kind") == "time" and hd_(mt(75)) is True, (SENT, mt(70)))
    check("pause: …the item whose wake passed is left exactly as it was, the plain hold too", wk_(mt(75)) == day(-1), mt(75))
    check("pause: the wake loop does not spin on a due wake", wakes_svc.next_wake() is not None and wakes_svc.next_wake() < _pages.zone_now(), None)
    rel = wakes_svc.anchor_release("projects/alpha", notice("PR #5 merged", ts=now0 + 1))
    check("pause: a notice for an anchor wait does not turn it either", mt(47).get("wait_kind") == "anchor" and rel == [], mt(47))
    cfg(pause=False); reset()
    woke = wakes_svc.wake_pass()
    check("pause off: the due ones fire in one pass", {"a70", "a71", "a72", "a73", "a74"} <= set(woke), woke)
    w = sent()
    tos = sorted(x[1] for x in w)
    check("pause off: one message per recipient listing its items", tos == sorted([UB, UO, UF]) and len([x for x in w if x[1] == UB]) == 1, [(x[1], x[2][:60]) for x in w])
    mb = next(x for x in w if x[1] == UB)
    check("pause off: …the recipient with three watched items and a plain wake gets one message: the wake line, then the watchers' count and one line each (review finding 7)",
          "3 items are yours now" in mb[2] and all(f"a{n}:" in mb[2] for n in (70, 71, 72)) and "a75" in mb[2] and mb[2].count("\n") >= 4, mb[2])
    mo = next(x for x in w if x[1] == UO)
    check("pause off: …one item alone is one line", "\n" not in mo[2] and "a73" in mo[2], mo[2])
    mf = next(x for x in w if x[1] == UF)
    check("pause off: …a front agent of a project with no builder (its other background agents have no builder's mandate) keeps the item and is told without the mark: the wake asks him nothing", not mf[2].startswith(_wt_text._FOR_OWNER) and "a74" in mf[2] and mt(74).get("mover") == "home-front"
          and not [x for x in w if x[1] == U["home-gone"]], (mf[2], mt(74)))
    check("pause off: …the messages that carry only watched items are tagged watch, the merged one is the wake pass's", [x[3] for x in w if x[1] == UO] == ["watch"] and [x[3] for x in w if x[1] == UB] == ["wake"], [(x[1], x[3]) for x in w])
    check("pause off: today's wake pass released the plain hold in the same pass", "hold" not in mt(75) and "a75" in woke, mt(75))
    SENT_COUNT = len(SENT); wakes_svc.wake_pass()
    check("pause off: nothing is told twice", len(SENT) == SENT_COUNT, sent())

    # ================================================================ the gate
    now = time.time()
    item(80, hold=True, wake=day(-20), su=now0 - 40 * DAY, needs=[BACK], subject="[home] overdue hold, today's wake pass")
    item(81, wait_kind="time", hold=True, wake=day(-20), su=now0 - 40 * DAY, needs=[BACK], mover=BACK, subject="[home] overdue, watched")
    item(85, wait_kind="item", after=["a86"], mover=BACK, ask_by=day(9), needs=[], subject="[home] item wait, switch on")
    item(86, subject="[home] its blocker")
    item(87, hold=True, after=["a86"], needs=[BACK], subject="[home] a plain after item")
    reset(); close(86)
    check("gate: with the switch on, one close turns the watched item (its mover) and releases today's plain after item (its sessions in needs), each its own way", mt(85).get("mover") == BACK and "woke" in mt(85) and "after" not in mt(87) and "hold" not in mt(87)
          and "woke" not in mt(87) and "mover" not in mt(87), (mt(85), mt(87)))
    item(88, wait_kind="anchor", wait_anchor=AURL, wait_event="x", ask_by=day(9), after=["a89"], mover=BACK, needs=[], subject="[home] anchor wait that also names an after")
    item(89, subject="[home] its blocker")
    close(89)
    check("gate: an `after` close does not turn a watched wait of another kind", mt(88).get("wait_kind") == "anchor", mt(88))

    # ================================================================ display: the arrival is shown until a session writes
    g = _wt_get.stackshot_get("a10")
    check("display: get shows woke: what arrived → the mover", re.search(r"woke: its wake \S+ came → team-back", g) is not None, g)
    _update_svc._update("a10", sender=BACK, next="team-back: take it")
    check("display: …until a session writes to the item", "woke" not in mt(10) and "woke:" not in _wt_get.stackshot_get("a10"), mt(10))
    check("display: a closed item shows none of it", "chases:" not in _wt_get.stackshot_get("a64") and "woke:" not in _wt_get.stackshot_get("a64"), None)

    # ================================================================ the write guards still read a watched wait (a real write, guards on)
    cfg(guards=True)
    item(90, subject="[home] guarded relay", needs=[BACK], su=now0 - 3600)
    out = _update_svc._update("a90", sender=FRONT, wait_kind="relay", wait_event="the courier's parcel", ask_by=day(6), mover=BACK, next="team-back: nothing until it comes")
    check("guards: a relay wait with its event, ask-by day and post-wake mover is accepted", mt(90).get("wait_kind") == "relay" and "model: waiting on news" in out, out)
    out = _update_svc._update("a71", sender=BACK, next="team-back: take it from here")
    check("guards: the post-wake mover's first write on the item that turned alive passes the write guards", "updated a71" in out and "model: alive · mover team-back" in out and "model conflict" not in out, out)
    out = _update_svc._update("a52", sender=BACK, next="team-back: got it, working")
    check("guards: …so does the one on an item the owner answered 'arrived' on", "updated a52" in out and "model conflict" not in out, out)
    cfg(guards=False)

    # ================================================================ the review round
    import threading
    A3, A2, A4, A5 = (f"https://github.com/o/r/pull/{n}" for n in (65, 77, 78, 79))
    WATCHED = lambda: {"set_at": now0 - 3600}

    # --- 1. a held item that stores an anchor wait is the watchers', not today's hold release; the replay gives unwatched held items nothing new
    _anc.save({"projects/alpha": [{"url": A3, "items": ["a56", "a13", "a14"], "added": now0, "by": "x"}]})
    item(56, hold=True, wake=day(9), wait_kind="anchor", wait_anchor=A3, wait_event="PR merged", ask_by=day(9), mover=BACK, needs=[], subject="[home] held and watched", watch=WATCHED())
    item(13, hold=True, wake=day(9), needs=[BACK], subject="[home] held, no stored wait")
    reset()
    rel = wakes_svc.anchor_release("projects/alpha", notice("PR #65 merged: it landed", anchor="github:o/r#65"), by="home-stew")
    m = mt(56)
    check("review 1: a held, anchor-scoped item with a stored anchor wait is turned by the watchers (alive, post-wake mover, the notice's gist), not unparked by today's branch first",
          m.get("mover") == BACK and "wait_kind" not in m and "hold" not in m and "PR #65 merged" in m["woke"]["what"] and "stayed silent" not in m["woke"]["what"], m)
    check("review 1: …told once, in the watchers' line", len([x for x in sent() if x[1] == UB and "a56" in x[0]]) == 1 and any("is yours now" in x[2] for x in sent() if "a56" in x[0]), sent())
    check("review 1: …and the held item with no stored wait is unparked as before, in the same call", "a13" in rel and "hold" not in mt(13) and "wait_kind" not in mt(13) and "mover" not in mt(13), (rel, mt(13)))

    _anc.save({"projects/alpha": [{"url": A2, "items": ["a57", "a15"], "added": now0, "by": "x"}]})
    item(57, wait_kind="anchor", wait_anchor=A2, wait_event="a reply", ask_by=day(9), mover=BACK, needs=[], subject="[home] replay, watched", watch=WATCHED())
    item(15, hold=True, wake=day(9), needs=[BACK], subject="[home] replay, held and unwatched, same anchor")
    nid = _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="a reply on PR 77", anchor="github:o/r#77", pilot=True)
    _routing.rule(nid, "passed", to=BACK, reason="for the builder", by="home-stew")
    reset(); out = wakes_svc.anchor_pass()
    check("review 1: the minute pass replays the keeper's ruling for the watched wait", "a57" in out and mt(57).get("mover") == BACK, (out, mt(57)))
    check("review 1: …and gives the held item on the same anchor no release it did not get before (a keeper's ruling released it in no pass, only in _route)", "a15" not in out and hd_(mt(15)) is True and not mt(15).get("woke"), (out, mt(15)))

    # --- 2 and 3. the lock order, and no pending-answer registration for a wait put back
    class _Spy:
        def __init__(self, inner): self.inner, self.n, self.bad = inner, 0, []
        def __enter__(self):
            self.n += 1
            if not writes.ITEM_LOCK._is_owned(): self.bad.append("took the answer lock without the item lock")
            return self.inner.__enter__()
        def __exit__(self, *a): return self.inner.__exit__(*a)
    item(58, wait_kind="relay", wait_event="the badge", ask_by=day(-1), mover=BACK, needs=[], subject="[home] lock order, arrived")
    item(59, wait_kind="relay", wait_event="the key", ask_by=day(-1), mover=BACK, needs=[], subject="[home] lock order, drop")
    item(66, wait_kind="relay", wait_event="the card", ask_by=day(-1), mover=BACK, needs=[], subject="[home] lock order, not yet")
    wakes_svc.wake_pass()
    spy = _Spy(_web_answers._ANSWER_LOCK); _web_answers._ANSWER_LOCK = spy
    try:
        answer_svc._answer("a58", ARR, "", "answer"); answer_svc._answer("a59", STOP, "", "answer"); answer_svc._answer("a66", WEEK, "", "answer")
    finally:
        _web_answers._ANSWER_LOCK = spy.inner
    check("review 2: _answer takes the item lock before the answer lock, on arrived, on drop (its after releases run inside) and on not yet", spy.n == 3 and not spy.bad, (spy.n, spy.bad))
    pending = _web_answers._answers_load()
    check("review 3: a wait put back (not yet, keep waiting) registers no pending answer, so no 'owner has not written' nag follows; arrived and drop still do", "a66" not in pending and "a58" in pending, list(pending))
    item(67, subject="[home] lock stress", needs=[BACK]); errs = []
    def _ans():
        try:
            for _ in range(40): answer_svc._answer("a67", "", "a note", "comment")
        except Exception as e: errs.append(repr(e))
    def _upd():
        try:
            for i in range(40): _update_svc._update("a67", sender=BACK, next=f"team-back: step {i}")
        except Exception as e: errs.append(repr(e))
    ths = [threading.Thread(target=f, daemon=True) for f in (_ans, _upd)]
    for t in ths: t.start()
    for t in ths: t.join(60)
    check("review 2: an answer and an update on one item at once do not deadlock", not any(t.is_alive() for t in ths) and not errs, errs)

    # --- 4. an answer in the box with no button: he took it up
    item(16, wait_kind="relay", wait_event="the lease", ask_by=day(-1), mover=BACK, needs=[], subject="[home] box-only answer, relay ask")
    item(17, wait_kind="relay", wait_event="the lease", ask_by=day(-1), mover=BACK, needs=[], subject="[home] box-only answer, stop-waiting ask", chases=[{"at": 1.0, "by": BACK, "note": "a"}, {"at": 2.0, "by": BACK, "note": "b"}])
    item(18, wait_kind="relay", wait_event="the lease", ask_by=day(-1), mover=BACK, needs=[], subject="[home] a comment on a watcher ask")
    wakes_svc.wake_pass(); reset()
    check("review 4: the fixtures are up: the relay ask, and the stop-waiting ask after two chases", mt(16).get("ask", "") == RQ("the lease") and mt(17).get("ask", "") == DQ("the lease"), (mt(16), mt(17)))
    answer_svc._answer("a16", "", "not yet, try next Friday", "answer")
    m = mt(16)
    check("review 4: a box-only answer on the relay ask hands the item to the post-wake mover, alive", m.get("mover") == BACK and m.get("needs") == [BACK] and "then" not in m, m)
    check("review 4: …the ask, the options and watch.asked are gone, the wait's own fields too, and no conflict is left", not any(k in m for k in ("ask", "options", "wait_kind")) and "asked" not in (m.get("watch") or {})
          and not _item_read._model_of({**rd(16), "gid": "a16"}).conflicts and _item_read._model_of({**rd(16), "gid": "a16"}).mover == BACK, m)
    check("review 4: …the wait's record stays in watch.was, so the mover can put the wait back", (m.get("watch") or {}).get("was", {}).get("wait_kind") == "relay" and m["watch"]["was"].get("wait_event") == "the lease", m.get("watch"))
    check("review 4: …the arrival line is neutral: his words, and nothing claims an arrival", m["woke"]["what"] == f'{_own_members.first_name()} answered in words: "not yet, try next Friday"' and "arrived" not in m["woke"]["what"].replace("answered", "") and m["woke"]["to"] == BACK, m.get("woke"))
    check("review 4: …and the mover is told with his words", any(x[1] == UB and x[3] == "answer" and "not yet, try next Friday" in x[2] for x in SENT), sent("answer"))
    answer_svc._answer("a17", "", "drop it, not needed", "answer")
    check("review 4: the same on the stop-waiting ask: the item is not closed, it goes to the mover with his words", rd(17)["status"] == "open" and mt(17).get("mover") == BACK and "ask" not in mt(17) and "options" not in mt(17) and "then" not in mt(17)
          and mt(17)["woke"]["what"] == f'{_own_members.first_name()} answered in words: "drop it, not needed"' and (mt(17).get("watch") or {}).get("was", {}).get("wait_kind") == "relay" and "asked" not in (mt(17).get("watch") or {}), mt(17))
    answer_svc._answer("a18", "", "which lease is this?", "comment")
    check("review 4: a comment (not an answer) on a watcher ask leaves the ask up", mt(18).get("ask", "") == RQ("the lease") and mt(18).get("needs") == ["decision"], mt(18))

    # --- 5. a wait stored before the stamp existed: no week-old notice wakes it
    item(19, wait_kind="anchor", wait_anchor=A4, wait_event="PR merged", ask_by=day(9), mover=BACK, needs=[], subject="[home] stored before the stamp existed")
    it = rd(19); it["updated"] = now0 - 2 * DAY; (T / "store/a/19.json").write_text(json.dumps(it))
    check("review 5: with no stamp the floor is the item's last write, not only its state clock", watching_svc.watch_floor(rd(19)) == now0 - 2 * DAY, watching_svc.watch_floor(rd(19)))
    _anc.save({"projects/alpha": [{"url": A4, "items": None, "added": now0, "by": "x"}]})
    wakes_svc.anchor_release("projects/alpha", notice("PR #78 merged long ago", anchor="github:o/r#78", ts=now0 - 5 * DAY), by="home-stew")
    check("review 5: a notice from before the item's last write does not wake it", mt(19).get("wait_kind") == "anchor", mt(19))
    nid = _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="PR #78 merged three days ago", anchor="github:o/r#78", pilot=True, ts=now0 - 3 * DAY)
    _routing.rule(nid, "passed", to=BACK, reason="for the builder", by="home-stew")
    before = rd(19)["state_updated"]
    wakes_svc.anchor_pass()
    check("review 5: the minute pass stamps the wait on first sight (a filing save: the state clock stays) and does not wake it for the old line in the log", mt(19).get("watch", {}).get("set_at", 0) >= now0 and rd(19)["state_updated"] == before and mt(19).get("wait_kind") == "anchor", mt(19))
    time.sleep(0.02)
    nid = _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="PR #78 merged now", anchor="github:o/r#78", pilot=True)
    _routing.rule(nid, "passed", to=BACK, reason="for the builder", by="home-stew")
    out = wakes_svc.anchor_pass()
    check("review 5: …a notice after the stamp wakes it", "a19" in out and mt(19).get("mover") == BACK, (out, mt(19)))

    # --- 6. a wait no watcher can end keeps today's mechanisms, and the brief lists it
    item(68, wait_kind="anchor", hold=True, wake=day(-1), needs=[BACK], subject="[home] anchor kind, no anchor stored")
    item(69, wait_kind="time", needs=[BACK], subject="[home] time kind, no date")
    reset(); woke = wakes_svc.wake_pass()
    check("review 6: an anchor wait with no stored anchor is released by today's wake pass (the hold goes, no watcher mover)", "a68" in woke and "hold" not in mt(68) and "mover" not in mt(68) and not any("a68" in x[0] for x in sent("watch")), mt(68))
    br = _wt_brief.stackshot_brief()
    check("review 6: the brief lists the waits no watcher can end", "Waits no watcher can end" in br and "a68" in br and "a69" in br, br[:1800])
    # a waiting item with no wait_kind that nothing wakes is listed with them: needs external with a bare ask_by (relay-like and anchor-like), as the connector once wrote it
    item(201, needs=["external"], ask_by=day(-26), subject="[home] relay-like, a bare ask_by")
    item(202, needs=["external"], ask_by=day(-22), wait_anchor="https://github.com/o/r/issues/61", subject="[home] anchor-like, a bare ask_by")
    item(203, needs=["external"], ask_by=day(9), subject="[home] a bare ask_by still ahead")
    item(204, hold=True, wake=day(3), needs=[BACK], subject="[home] a hold the wake pass takes")
    item(205, hold=True, after=["a204"], needs=[BACK], subject="[home] held behind an open item")
    item(206, needs=[BACK], ask_by=day(-5), state="doing", subject="[home] alive, a leftover ask_by")
    item(207, hold=True, needs=[BACK], subject="[home] held, an anchor scoped to it")
    item(208, wait_kind="relay", wait_event="the badge", ask_by=day(3), mover=BACK, needs=[], subject="[home] a watched relay wait")
    item(209, status="completed", needs=["external"], ask_by=day(-5), subject="[home] closed")
    _anchors_before = _anc.load()
    _anc.save({**_anchors_before, "projects/alpha": [*_anchors_before.get("projects/alpha", []), {"url": "https://github.com/o/r/issues/62", "items": ["a207"], "added": now0, "by": "x"}]})
    def waits_line():
        br = _wt_brief.stackshot_brief()
        line = next((l for l in br.splitlines() if l.startswith("Waits no watcher can end")), "")
        ids = lambda s: set(re.findall(r"a\d+\b", s))
        return line, ids(line.split("):")[0]), ids(line.split("Nothing at all wakes:")[1].split(". The others")[0]) if "Nothing at all wakes:" in line else set()
    line, listed, dead = waits_line()
    check("brief: needs external with a bare ask_by and no wait_kind is listed, relay-like, anchor-like and with the date still ahead, as one nothing wakes", {"a201", "a202", "a203"} <= listed and {"a201", "a202", "a203"} <= dead, line)
    check("brief: …the neighbors something wakes, an alive item and a closed one are not listed", not listed & {"a204", "a205", "a206", "a207", "a208", "a209"}, line)
    check("brief: …a stored kind with nothing to watch is still listed", {"a68", "a69"} <= listed, line)
    check("brief: …the line says what gives each a wait, and speaks of others only when there are others", "give it one (until, after or wait_anchor)" in line and ("The others keep today's mechanisms." in line) == bool(listed - dead), (line, listed - dead))
    _real_off = _item_read._old_wait_off
    _item_read._old_wait_off = lambda: True
    try:
        line, listed, dead = waits_line()
    finally:
        _item_read._old_wait_off = _real_off
    check("brief: with the old wake pass stood down, a held wake and an `after` behind a hold wake nothing", {"a204", "a205"} <= dead and "a208" not in listed, line)
    _anc.save(_anchors_before)
    for i in range(201, 210): (T / f"store/a/{i}.json").unlink()

    # --- 8. the item turned to the owner passes the second-mover guard
    cfg(guards=True)
    item(23, wait_kind="relay", wait_event="the badge", ask_by=day(-1), mover=BACK, needs=[], subject="[home] second-mover guard")
    wakes_svc.wake_pass()
    mod = _item_read._model_of({**rd(23), "gid": "a23"})
    check("review 8: the turned item's needs is decision alone, the post-wake mover is `then`, and the model reads no conflict", mt(23).get("needs") == ["decision"] and mt(23).get("then") == BACK and mod.owner_moves and not mod.conflicts, (mt(23), mod))
    out = _update_svc._update("a23", sender=FRONT, next="home-front: read his answer on the board")
    check("review 8: a session's write on it passes the write guards", "updated a23" in out and "model conflict" not in out, out)
    cfg(guards=False)

    # --- 9. a due wait is read again under the lock
    item(76, wait_kind="time", hold=True, wake=day(5), mover=BACK, needs=[], subject="[home] no longer due")
    _real_due, _once = wk.due, []
    def _fake_due(it, now, ao=None):
        if it.get("subject") == "[home] no longer due" and not _once:
            _once.append(1); return "time"
        return _real_due(it, now, ao)
    wk.due = _fake_due
    try:
        reset(); moved = watching_svc.watch_pass()
    finally:
        wk.due = _real_due
    check("review 9: an item that reads as due outside the lock but is not due under it is left alone", "a76" not in moved and mt(76).get("wait_kind") == "time" and hd_(mt(76)) is True and not any("a76" in x[0] for x in sent()), (moved, mt(76)))

    # --- 12. a due item that keeps failing is backed off, not retried in a loop
    item(92, wait_kind="time", hold=True, wake=day(-1), mover=BACK, needs=[], subject="[home] fails to turn")
    _save0, _fails = writes.save, []
    def _flaky(gid, it, *a, **k):
        if gid == "a92" and not ((it.get("metadata") or {}).get("watch") or {}).get("failed_at"):
            _fails.append(1); raise RuntimeError("disk")
        return _save0(gid, it, *a, **k)
    writes.save = _flaky
    try:
        reset(); moved = watching_svc.watch_pass(); n1 = len(_fails); moved2 = watching_svc.watch_pass()
    finally:
        writes.save = _save0
    check("review 12: a turn that fails is noted on the item (watch.failed_at) and is not retried in the same minute; nobody is told of it", "a92" not in moved and n1 >= 1 and len(_fails) == n1 and "a92" not in moved2
          and mt(92).get("watch", {}).get("failed_at", 0) >= now0 and mt(92).get("wait_kind") == "time" and not any("a92" in x[0] for x in sent("watch")), (mt(92), len(_fails), sent()))
    check("review 12: …and its next moment is after the back-off, so the wake loop does not spin on it", wk.next_moment(mt(92)) > time.time() + wk.BACKOFF - 60, wk.next_moment(mt(92)))
    reset(); moved = watching_svc.watch_pass(time.time() + wk.BACKOFF + 5)
    check("review 12: …after the back-off it turns, and the failure note goes", "a92" in moved and mt(92).get("mover") == BACK and "failed_at" not in (mt(92).get("watch") or {}), mt(92))

    item(24, wait_kind="time", hold=True, wake=day(-1), mover=BACK, needs=[], subject="[home] fails to turn, and to note it")
    _save1 = writes.save
    _tries = []
    def _dead(gid, it, *a, **k):
        if gid == "a24": _tries.append(1); raise RuntimeError("disk")
        return _save1(gid, it, *a, **k)
    writes.save = _dead
    try:
        reset(); watching_svc.watch_pass(); n1 = len(_tries); watching_svc.watch_pass(); n2 = len(_tries)
        at_a = [at for g, _p, _i, at in wakes_svc.wake_rows() if g == "a24"]
    finally:
        writes.save = _save1
    check("review 2nd: a turn that fails and cannot even be noted on the item is not retried in the next pass (the back-off is kept in memory)", n1 >= 1 and n2 == n1 and "failed_at" not in (mt(24).get("watch") or {}), (n1, n2, mt(24)))
    check("review 2nd: …and the wake loop's next moment for it is after the back-off", bool(at_a) and at_a[0] > _pages.zone_now(), at_a)
    watching_svc.WATCH_BACKOFF.pop("a24", None)
    item(25, wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/91", wait_event="a reply", ask_by=day(9), mover=BACK, needs=[], subject="[home] bad stamp")
    item(183, wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/96", wait_event="a reply", ask_by=day(9), mover=BACK, needs=[], subject="[home] good stamp")
    _stamp0 = watching_svc.watch_stamp
    def _bad_stamp(gid):
        if gid == "a25": raise RuntimeError("unreadable")
        return _stamp0(gid)
    watching_svc.watch_stamp = _bad_stamp
    try:
        wakes_svc.anchor_pass()
    finally:
        watching_svc.watch_stamp = _stamp0
    check("review 2nd: one bad stamp does not abort the minute pass: the other waits are stamped", mt(183).get("watch", {}).get("set_at", 0) >= now0 and "set_at" not in (mt(25).get("watch") or {}), (mt(25), mt(183)))

    # --- 11. the exemption for a watcher's ask holds only while the item's watch says it is up
    RA = RQ("the parcel")
    check("review 11: a needs=decision item whose ask only looks like a watcher's is nagged for the ask's shape", asks_svc._ask_owed({"needs": ["decision"], "ask": RA}) != "", asks_svc._ask_owed({"needs": ["decision"], "ask": RA}))
    check("review 11: …one the watchers put up is not", asks_svc._ask_owed({"needs": ["decision"], "ask": RA, "watch": {"asked": "relay"}}) == "", None)
    LINE = "Decide: ship it · Recommend: yes · Stakes: low · By: Mon Nov 2nd"
    mm = {"needs": ["decision"], "ask": RA, "next": LINE + "\nteam-back: details"}
    note = asks_svc._lift_ask(mm)
    check("review 11: _lift_ask on a look-alike ask takes the ask-shaped first line of next as the ask", mm.get("ask") == LINE and note != "", (mm, note))
    mm = {"needs": ["decision"], "ask": RA, "watch": {"asked": "relay"}, "next": LINE + "\nteam-back: details"}
    check("review 11: …and leaves a watcher's own ask up", asks_svc._lift_ask(mm) == "" and mm.get("ask") == RA, mm)

    # --- 12. smaller
    item(190, wait_kind="item", after=["a37"], mover=BACK, ask_by=day(9), needs=[], subject="[home] waits on a superseded blocker")
    item(37, subject="[home] old blocker"); item(38, status="completed", outcome="done", reason="r", subject="[home] its replacement, already closed")
    it = rd(37); it["status"] = "completed"; it["metadata"].update(outcome="superseded", reason="r", superseded_by="a38"); (T / "store/a/37.json").write_text(json.dumps(it))
    reset(); wakes_svc.release_after("a37", "superseded", "a38", "home-front")
    check("review 12: a superseded blocker whose replacement is closed too: the arrival names the replacement", mt(190).get("mover") == BACK and "a38" in mt(190)["woke"]["what"] and "superseded" in mt(190)["woke"]["what"], mt(190).get("woke"))
    item(93, wait_kind="relay", wait_event="the draft", ask_by=day(-1), mover=BACK, needs=[], subject="[home] one chase, then not yet", chases=[{"at": 1.0, "by": BACK, "note": "a"}])
    wakes_svc.wake_pass()
    answer_svc._answer("a93", WEEK, "", "answer")
    check("review 12: one more week resets the chases as well", ab_(mt(93)) == ymd(7) and "chases" not in mt(93) and mt(93).get("wait_kind") == "relay", mt(93))
    _anc.save({"projects/alpha": [{"url": A5, "items": ["a39", "a49"], "added": now0, "by": "x"}]})
    item(39, wait_kind="anchor", wait_anchor=A5, wait_event="a reply", ask_by=day(9), mover=BACK, needs=[], subject="[home] route: watched", watch=WATCHED())
    item(49, hold=True, wake=day(9), needs=[BACK], subject="[home] route: held")
    nid = _routing.record("projects/alpha", kind="anchor", to=U["home-stew"], label="github anchor", who="someone", text="a reply on PR 79", anchor="github:o/r#79", pilot=True)
    reply = _wt_route._route(nid, "passed", to=BACK, reason="for the builder", sender="home-stew")
    check("review 12: _route's reply says a watched item turned to its mover, and a parked one was unparked", "a39 turned to team-back" in reply and "a49 waited on this anchor and is unparked" in reply and "a39 waited" not in reply, reply)
    item(196, wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/97", wait_event="a reply", ask_by=day(9), mover=BACK, needs=[], project="projects/beta", subject="[home] pre-filter", watch={"set_at": now0 - 56})
    _read0, _since = _routing.read, []
    def _read_spy(project, since=0.0, *a, **k):
        _since.append((project, since)); return _read0(project, since, *a, **k)
    _routing.read = _read_spy
    try:
        wakes_svc.anchor_pass()
    finally:
        _routing.read = _read0
    check("review 12: the minute pass reads the routing log from the oldest floor of the watched waits, not a week back", any(p == "projects/beta" and s >= now0 - 56 - 1 for p, s in _since) and not any(p == "projects/beta" and s < now0 - 56 - 1 for p, s in _since), _since)
    _anc.save({"projects/alpha": [{"url": AURL, "items": None, "added": now0, "by": "x"}]})

    # ================================================================ a question put with other buttons is rebuilt with the three (watch_refresh_asks)
    OLD_RELAY_OPTS = [{"label": "arrived", "line": "It came.", "recommended": False}, {"label": "not yet, ask again on <date>", "line": "Give the date in the box.", "recommended": True}, {"label": "drop", "line": "No longer wanted.", "recommended": False}]
    OLD_DROP_OPTS = [{"label": "drop", "line": "No longer wanted.", "recommended": True}, {"label": "keep waiting until <date>", "line": "Give the date in the box.", "recommended": False}]
    OLD_R = "Decide: has the old quote arrived? · Options: arrived / not yet, ask again on <date> / drop"
    OLD_D = "Decide: drop it? the old quote did not arrive after 2 chases · Options: drop / keep waiting until <date>"
    item(310, needs=["decision"], mover=None, ask=OLD_R, options=OLD_RELAY_OPTS, watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the old quote", "ask_by": day(-1)}}, subject="[home] open relay, old buttons")
    item(311, needs=["decision"], mover=None, ask=OLD_D, options=OLD_DROP_OPTS, watch={"asked": "dropit", "was": {"wait_kind": "relay", "wait_event": "the old quote", "ask_by": day(-1)}}, subject="[home] open drop-it, old buttons")
    item(312, status="completed", needs=["decision"], ask=OLD_R, options=OLD_RELAY_OPTS, watch={"asked": "relay", "was": {}}, subject="[home] closed relay stays as it is")
    item(313, needs=["decision"], ask="Decide: which way? · Recommend: A · Stakes: s · By: tomorrow", options=OLD_RELAY_OPTS, subject="[home] an agent's own ask stays as it is")
    before_closed, before_agent = raw(312), raw(313)
    moved_ = watching_svc.watch_refresh_asks(now0)
    r310, r311 = rd(310)["metadata"], rd(311)["metadata"]
    check("refresh: an open relay question put with other buttons is rebuilt: worded as today's, with its options part and exactly the three buttons; none recommended",
          sorted(moved_) == ["a310", "a311"] and r310["ask"] == RQ("the old quote") and [o["label"] for o in render.options_of(rd(310))] == LABELS
          and not any(o["recommended"] for o in r310["options"]) and wk.asked_of(r310) == "relay" and wk.is_watcher_ask(r310["ask"]), r310)
    check("refresh: …and the open drop-it question the same", r311["ask"] == DQ("the old quote") and [o["label"] for o in render.options_of(rd(311))] == LABELS and wk.asked_of(r311) == "dropit", r311)
    check("refresh: a closed item and an agent's own ask are left alone", raw(312) == before_closed and raw(313) == before_agent, None)
    r_before = (raw(310), raw(311)); again = watching_svc.watch_refresh_asks(now0 + 3 * DAY)
    check("refresh: a second run writes nothing (idempotent: the three buttons are the mark)", again == [] and (raw(310), raw(311)) == r_before, again)
    SENT.clear(); r_ = rd(310); r_["metadata"]["answers"] = []; (T / "store/a/310.json").write_text(json.dumps(r_))
    out_ = answer_svc._answer("a310", WEEK, "", "answer")
    check("refresh: the week button of the rebuilt question puts the wait back a week from today", out_ == "decision" and mt(310).get("wait_kind") == "relay" and ab_(mt(310)) == ymd(7) and "ask" not in mt(310), mt(310))
    out_ = answer_svc._answer("a311", "keep waiting until <date>", "until March", "answer")
    check("refresh: a pick of a button the rebuilt question no longer has is late: kept as a note, the question stands", out_ == "stalenote" and mt(311).get("ask") == DQ("the old quote"), (out_, mt(311)))

    # ================================================================ an open question in an earlier version's words is worded again where it stands, and what was posted from the old page still counts
    from stackshot.model import ask_leaves as _askl, owner_steps as _osteps
    from stackshot.web.ui import render as ui_render
    from stackshot.web import i18n as _i18n, wait_words as _ww
    from stackshot.projects import project_registry as _pr
    def old_worded(i, event):
        """The stored question of a relay item the watchers turned to the owner, put back into an earlier version's words and buttons. → the item as it read before the rewording."""
        answer_svc._answer(f"a{i}", "", "which one is this?", "comment")
        it = rd(i); m = it["metadata"]
        old = f"Decide: has {event} arrived? · Options: arrived / not yet, ask again on <date> / drop"
        new_head, old_head = _osteps.decide_of(m["ask"]), _osteps.decide_of(old)
        m = json.loads(json.dumps(m, ensure_ascii=False).replace(new_head, old_head))      # the server's step, next and the ask record say what was asked
        m["ask"] = old
        m["options"] = json.loads(json.dumps(OLD_RELAY_OPTS))
        if _askl.REC in m: m[_askl.REC] = {**m[_askl.REC], "text": old}
        it["metadata"] = m; (T / f"store/a/{i}.json").write_text(json.dumps(it))
        return rd(i)
    OLDS = ((330, "the north lease"), (331, "the south lease"), (332, "the east lease"))
    cfg(guards=True)             # the default: the server keeps the owner's step, which is worded again too
    for i_, ev_ in OLDS: item(i_, wait_kind="relay", wait_event=ev_, ask_by=day(-1), mover=BACK, needs=[], subject=f"[home] {i_}: asked in the old words")
    wakes_svc.wake_pass()      # once for all of them, before any is put back: the pass words old questions again
    was330, was331, was332 = [old_worded(i_, ev_) for i_, ev_ in OLDS]
    b = was330["metadata"]
    check("reword fixture: the open question stands in the old words, with its comment, its record and the server's step",
          b["ask"].startswith("Decide: has the north lease arrived?") and b["answers"] and _askl.REC in b and "has the north lease arrived?" in str(b.get(_osteps.KEY)), b)
    SENT.clear(); moved = watching_svc.watch_refresh_asks(now0); now330 = rd(330); a = now330["metadata"]
    check("reword: the question is today's, its buttons are the three, none of the old lines is left",
          {"a330", "a331", "a332"} <= set(moved) and a["ask"] == RQ("the north lease") and [o["label"] for o in a["options"]] == LABELS and "It came." not in json.dumps(a["options"]), (moved, a))
    check("reword: …answers, notes, the wait's record, who takes it next and the item's clock are kept, and nobody is told",
          a["answers"] == b["answers"] and a["watch"]["was"] == b["watch"]["was"] and a.get("then") == b.get("then") and a.get("needs") == b.get("needs") and now330.get("state_updated") == was330.get("state_updated")
          and not SENT, (a, SENT))
    check("reword: …the ask record and the server's step are the same ones with the new words, nothing added or dropped",
          a[_askl.REC] == {**b[_askl.REC], "text": " ".join(a["ask"].split())} and "Has what this item is waiting for happened?" in str(a.get(_osteps.KEY))
          and "has the north lease arrived?" not in json.dumps({k: v for k, v in a.items() if k != "watch"}) and str(a.get("next")).count("\n") == str(b.get("next")).count("\n"), a)
    raw330 = raw(330); check("reword: …a second run writes nothing", "a330" not in watching_svc.watch_refresh_asks(now0) and raw(330) == raw330, None)
    ref330 = _web_answers._question_ref(was330)
    out = answer_svc._answer("a330", "arrived", "", "answer", ref=ref330)
    check("reword: a pick sent from the page drawn before the rewording, with its old label, counts as the button that replaced it", out == "decision" and mt(330).get("mover") == BACK and "ask" not in mt(330) and mt(330)["answers"][-1]["choice"] == ARR, (out, mt(330)))
    ref331 = _web_answers._question_ref(was331)
    out = answer_svc._answer("a331", "not yet, ask again on <date>", f"on {day(9)}", "answer", ref=ref331)
    check("reword: the old page's date button has no successor: a late pick, his note kept, no date read, the question stands", out == "stalenote" and "ask_by" not in mt(331) and mt(331).get("ask") == RQ("the south lease"), (out, mt(331)))
    out = answer_svc._answer("a332", "drop", "", "answer")
    check("reword: an old label sent bare is accepted as the button that replaced it", out == "decision" and mt(332).get("wait_kind") != "relay" and "ask" not in mt(332), (out, mt(332)))

    # ================================================================ a page in another language: the question, its buttons, lines, step and history are the string table's; what is stored and posted is not
    item(340, wait_kind="relay", wait_event="the north permit", ask_by=day(-1), mover=BACK, needs=[], subject="[home] drawn in another language")
    item(341, wait_kind="relay", wait_event="the south permit", ask_by=day(-1), mover=BACK, needs=[], subject="[home] answered, then drawn")
    wakes_svc.wake_pass(); answer_svc._answer("a341", WEEK, "", "answer")
    LOC = T / "locales"; LOC.mkdir(exist_ok=True)
    MARK = lambda k, **f: "[x:" + _i18n.EN[k].format(**f) + "]"
    (LOC / "ko.json").write_text(json.dumps({k: f"[x:{v}]" for k, v in _i18n.EN.items() if k.startswith("wait_ask.")}), encoding="utf-8")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(LOC); _i18n._LOADED.clear(); _i18n._WARNED.clear()
    check("language: the wait_ask keys' English is the stored wording", [_i18n.EN[f"wait_ask.q.{k}"] for k in ("relay", "drop")] == [wk.Q_RELAY, wk.Q_DROP]
          and [_i18n.EN[f"wait_ask.opt.{k}"] for k in ("arrived", "week", "drop")] == LABELS and not [k for k in _i18n.EN if k.startswith("wait_ask.line.")], None)
    bd = ui_render.Board(f"{tmp}/store"); box = {"action": "/items/a340/answer", "token": "TOKEN", "sent": ""}
    plain = lambda h: html.unescape(h)
    en_page = plain(bd.item_html("a340", answer=box))
    with _i18n.use("ko"):
        ko_page = plain(bd.item_html("a340", answer=box)); ko_done = plain(bd.item_html("a341")); ko_row = plain(" ".join(bd.home_ask(bd.item("a340"))))
    def unmarked(h): return re.sub(r"\[x:(?:[^\[\]]|\[[^\[\]]*\])*\]", "", re.sub(r'value="[^"]*"', "", h))
    ENGLISH = ("Has what this item", ARR, WEEK, STOP, wk.LINE_ARRIVED, wk.LINE_WEEK, wk.LINE_DROP)
    for where, h in (("the item page", ko_page), ("the home row", ko_row)):
        want = [MARK("wait_ask.q.relay"), MARK("wait_ask.event", event="the north permit"), MARK("wait_ask.opt.arrived"), MARK("wait_ask.opt.week"), MARK("wait_ask.opt.drop"),
                f'value="A · {ARR}"', f'value="B · {WEEK}"', f'value="C · {STOP}"']      # three cards, no line under any: the value is the card's letter and the stored label
        check(f"language: {where} draws the question, what is waited for and the three buttons from the table, with no English line left, and posts the stored labels",
              not [w for w in want if w not in h] and not [w for w in ENGLISH if w in unmarked(h)], ([w for w in want if w not in h], [unmarked(h)[max(0, unmarked(h).find(w) - 300):unmarked(h).find(w) + 80] for w in ENGLISH if w in unmarked(h)][:3]))
    check("language: after the answer, the History's question and pick and the ticked step are the table's",
          "[x:picked [x:" + WEEK + "]]" in ko_done and MARK("wait_ask.q.relay") in ko_done and not [w for w in ENGLISH if w in unmarked(ko_done)],
          [unmarked(ko_done)[max(0, unmarked(ko_done).find(w) - 300):unmarked(ko_done).find(w) + 80] for w in ENGLISH if w in unmarked(ko_done)][:3])
    with _i18n.use("ko"):
        m340 = mt(340)
        said = [_ww.one_line(m340["ask"]), _ww.steps(m340["next"]), json.dumps(_ww.worded(m340["ask"], m340["options"])), _ww.step(f"{OWN}: a step of a session's own"), _ww.one_line("Decide: ship it?")]
    check("language: the History's texts of a change (the question, the next lines, the options) are the table's; a session's own words stay",
          MARK("wait_ask.q.relay") in said[0] and MARK("wait_ask.q.relay") in said[1] and MARK("wait_ask.opt.drop") in said[2] and not any(w in unmarked(said[1]) or w in unmarked(said[2]) for w in ENGLISH)
          and said[3] == f"{OWN}: a step of a session's own" and said[4] == "Decide: ship it?", said)
    check("language: an English page reads the stored words, the event after the question", "Has what this item is waiting for happened?" in en_page and "Waiting for: the north permit" in en_page and ARR in en_page and "[x:" not in en_page, None)
    # a project marked Korean draws the server's wait question in the Korean table, even for a reader on English; its sub-pages follow the mark, an unmarked project does not
    PID = "prj_" + "c0de" * 2      # a valid id shape, put together here so no id-like literal stands in the file
    (T / "store/project-record.json").write_text(json.dumps({"schema": 1, "ids": {}, "marks": {}, "pending_agents": {}, "projects_schema": 1,
                                                           "projects": {PID: {"name": "kor", "title": "Kor", "type": "project", "scope": "home", "page": "projects/kor", "language": "ko"}}}))
    item(342, wait_kind="relay", wait_event="the north permit", ask_by=day(-1), mover=BACK, needs=[], project="projects/kor/sub/deeper", subject="[home] a Korean project's item")
    wakes_svc.wake_pass()
    bd = ui_render.Board(f"{tmp}/store")      # a board reads the store when it is made: this one holds the new item
    with _i18n.use("en"):
        kp_page = plain(bd.item_html("a342", answer=dict(box, action="/items/a342/answer"))); kp_row = plain(" ".join(bd.home_ask(bd.item("a342")))); other = plain(bd.item_html("a340", answer=box))
    for where, h in (("the item page", kp_page), ("the home row", kp_row)):
        check(f"language: an English reader sees a Korean project's wait question and buttons in the table's Korean ({where})",
              MARK("wait_ask.q.relay") in h and MARK("wait_ask.opt.arrived") in h and not [w for w in ENGLISH if w in unmarked(h)], unmarked(h)[:600])
    check("language: …an item of a project with no mark stays in the reader's language", "Has what this item is waiting for happened?" in other and "[x:" not in other, None)
    check("language: the stored words stay English", wk.Q_RELAY in mt(342)["ask"] and "[x:" not in raw(342), None)
    check("language: a project's mark reads from its own page and the pages below it, and an id", [_pr.language_of(k) for k in ("projects/kor", "projects/kor/sub/deeper", "projects/kor/x", "projects/other", PID, "")]
          == ["ko", "ko", "ko", "", "ko", ""], None)
    _cfg.CFG["ui"].pop("locale_dir", None); _i18n._LOADED.clear(); _i18n._WARNED.clear()
    cfg(guards=False)

    # ================================================================ the "wait ended" question of a wait he picks up himself is drawn in the reader's language too, its date in the board's form
    from stackshot.web.ui import brief as _ui_brief
    cfg(guards=True)
    WHEN = f"{day(-1)}T09:00"
    item(345, wait_kind="time", until=WHEN, mover=OWN, needs=[], subject="[home] his own wait ended")
    wakes_svc.wake_pass()
    m345 = mt(345); stored345 = raw(345)
    LINES = [o["line"] for o in m345["options"]]
    check("ended: the stored question and labels stay English, the stored date as written", [o["label"] for o in m345["options"]] == ["Take it up", "Drop it"] and "whose wait ended" in m345["ask"] and WHEN in m345["ask"], m345)
    LOC.mkdir(exist_ok=True)
    (LOC / "ko.json").write_text(json.dumps({k: f"[x:{v}]" for k, v in _i18n.EN.items() if k.startswith("wait_ask.")}), encoding="utf-8")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(LOC); _i18n._LOADED.clear(); _i18n._WARNED.clear()
    bd = ui_render.Board(f"{tmp}/store"); box345 = {"action": "/items/a345/answer", "token": "TOKEN", "sent": ""}
    at345 = W.wake_epoch(WHEN)
    def drawn(lang):
        with _i18n.use(lang):
            parts: dict = {}
            bd.item_html("a345", answer=box345, parts=parts)
            when = _i18n.fmt_date(at345, clock=True, tz=_cfg.tz())
            return when, {"the panel": plain(_ui_brief.article(bd, "a345", box345)[0]), "the item page's ask and cards": plain(bd.item_html("a345", answer=box345).split('<div class="iask">', 1)[1].split("</form>", 1)[0]),
                          "the home row": plain(" ".join(bd.home_ask(bd.item("a345"))))}, parts
    ko_when, ko, ko_parts = drawn("ko")
    SHOWN = ref345 = watching_svc._gh.shown("a345")
    for where, h in ko.items():
        want = ["[x:what to do with ", "[x:Take it up]", "[x:Drop it]", *[f"[x:{x}]" for x in LINES], 'value="Take it up"', 'value="Drop it"']
        if where != "the home row": want += [f"[x:its date {ko_when} came]"]
        left = [w for w in ("what to do with", "Take it up", "Drop it", "its until", *LINES) if w in unmarked(h)]
        check(f"ended: {where} draws the question, the cards and the reason from the table, and posts the stored labels", not [w for w in want if w not in h] and not left, ([w for w in want if w not in h], left, unmarked(h)[:600]))
    check("ended: the panel shows no raw timestamp", WHEN not in unmarked(ko["the panel"]) and WHEN not in unmarked(ko["the item page's ask and cards"]), unmarked(ko["the panel"])[:900])
    check("ended: the recommendation is the table's, and a date that says there is none is not drawn in the panel", ko_parts["pa"]["recommend"] == "[x:Take it up]" and "no date" not in ko["the panel"], ko_parts.get("pa"))
    with _i18n.use("ko"):
        hist = [_ww.one_line(m345["ask"]), _ww.steps(m345["next"]), json.dumps(_ww.worded(m345["ask"], m345["options"]))]
    check("ended: the History's texts and the server's step are the table's", all("[x:" in x for x in hist) and not [w for x in hist for w in ("whose wait ended", "Take it up") if w in unmarked(x)], hist)
    en_when, en, _p = drawn("en")
    check("ended: an English reader sees the stored words with the date in the board's form", "what to do with" in en["the panel"] and "Take it up" in en["the panel"] and f"its date {en_when} came" in en["the panel"] and WHEN not in en["the panel"] and "[x:" not in en["the panel"], en["the panel"][:900])
    check("ended: drawing writes nothing", raw(345) == stored345, None)
    with _i18n.use("ko"):
        WHY = {w: _ww.why(w) for w in (
            wk.what_until(day(-1)), wk.what_time(WHEN), wk.what_item("#5", "closed (done) by team-back"), wk.what_item("#5", "was dropped"), wk.what_item("#5", "was superseded by #6, which is closed too"),
            "every item it waited on has closed (#5, #6)", wk.what_item_backstop(day(-1), ["#5", "#6"]), wk.what_anchor(AURL, "merged", "arrived"), wk.what_anchor_silent(AURL, day(-1)),
            wk.what_event_silent("countersigned NDA", day(-1)), "all 2 arrived: a; b", "any of 2 arrived: a; not needed: b", f"backstop day {day(-1)}: nothing had arrived; still open: the date {day(-1)}", "it was waiting")}
    check("ended: every fixed reason a wait ends for is the table's, with no stored date left in it", all(v.startswith("[x:") and day(-1) not in v for v in WHY.values()), {k: v for k, v in WHY.items() if not (v.startswith("[x:") and day(-1) not in v)})
    check("ended: words that are not the server's fixed ones stay as written", _ww.why("PR #7 is live") == "PR #7 is live" and _ww.one_line("Decide: what to do with the lease") == "Decide: what to do with the lease", None)
    LONG_URL = "https://github.com/an-owner/a-repository-with-a-long-name/pull/12345"
    long_what = wk.what_anchor_silent(LONG_URL, day(-1))
    long_ask, _o = watching_svc.watch_ask("a345", {}, long_what)
    with _i18n.use("ko"):
        got = _ww.parts(long_ask, render.parse_ask(long_ask), long_what)
    check("ended: a reason the stored ask had to cut is worded from the whole one the item keeps", got["stakes"].startswith("[x:the anchor stayed silent") and LONG_URL in got["stakes"] and "…" not in got["stakes"], got)
    _cfg.CFG["ui"].pop("locale_dir", None); _i18n._LOADED.clear(); _i18n._WARNED.clear()
    cfg(guards=False)

    # ================================================================ a time park that ends never puts a generic question on him: his own open steps are the question, with none the session that moves the item takes it, a real ask stays
    cfg(guards=True)
    GEN = "whose wait ended"
    item(960, wait_kind="time", until=f"{day(-1)}T09:00", mover=OWN, needs=[], next=f"{OWN}: call the landlord\n{OWN}: sign the lease", subject="[home] park ended with his steps open")
    item(961, wait_kind="time", until=f"{day(-1)}T09:00", mover=BACK, needs=[], subject="[home] park ended with no step of his")
    item(962, wait_kind="time", until=f"{day(-1)}T09:00", mover=OWN, needs=[], next=f"{OWN}: sign the lease", ask="Decide: sign the lease? \u00b7 Recommend: Sign \u00b7 Stakes: the offer lapses Friday \u00b7 By: 2026-12-30",
         options=[{"label": "Sign", "line": "sign it", "recommended": True}, {"label": "Pass", "line": "pass on it", "recommended": False}], subject="[home] park ended with a real ask")
    reset(); wakes_svc.wake_pass()
    m960, m961, m962 = mt(960), mt(961), mt(962)
    check("park end: his open steps stay and no generic question is put on top of them", GEN not in str(m960.get("ask") or "") and not m960.get("options") and "decision" not in (m960.get("needs") or [])
          and "call the landlord" in str(m960.get("next")) and "wait_kind" not in m960 and "until" not in m960 and m960.get("woke", {}).get("to") == OWN, m960)
    check("park end: the item reads as his move, alive", model.derive(rd(960)).state == "alive" and model.derive(rd(960)).mover == OWN, (model.derive(rd(960)).state, model.derive(rd(960)).mover))
    check("park end: with no step of his the item's mover (the session) is woken and he is not asked", m961.get("mover") == BACK and GEN not in str(m961.get("ask") or "") and not m961.get("options")
          and "decision" not in (m961.get("needs") or []) and m961.get("woke", {}).get("to") == BACK and any(x[0] == "a961" or "a961" in str(x[0]) for x in sent("watch")), (m961, sent()))
    check("park end: a real ask of its own stays as written, no generic one is added", m962.get("ask", "").startswith("Decide: sign the lease?") and [o["label"] for o in m962.get("options") or []] == ["Sign", "Pass"] and GEN not in m962.get("ask", "") and m962.get("woke", {}).get("to") == OWN and m962.get("needs") == ["decision"], m962)
    cfg(guards=False)

    # ================================================================ every question a due wait puts to the owner offers exactly the three choices, unfolded, and each does what it says
    OLD_BACK = "Decide: when should the lab report come back? I kept your answer but it holds no date it could read. Pick a day, or write a date in the box · Options: arrived / not yet, ask again on <date> / drop"
    def three_kinds(base):
        """The three questions a due wait can put, one item each: the plain relay question, the question after chases with no answer, and the ask-back an earlier version put after a date no one could read."""
        for i, kind in ((base, "relay"), (base + 1, "dropit"), (base + 2, "back")):
            chased = [{"at": 1.0, "by": BACK, "note": "a"}, {"at": 2.0, "by": BACK, "note": "b"}] if kind == "dropit" else None
            item(i, wait_kind="relay", wait_event="the lab report", ask_by=day(-1), mover=BACK, needs=[], subject=f"[home] three choices: {kind}", **({"chases": chased} if chased else {}))
        wakes_svc.wake_pass()
        it = rd(base + 2); m = it["metadata"]      # the third is put back into an earlier version's ask-back and its buttons, then refreshed
        m["ask"], m["options"] = OLD_BACK, json.loads(json.dumps(OLD_RELAY_OPTS)); it["metadata"] = m; (T / f"store/a/{base + 2}.json").write_text(json.dumps(it))
        watching_svc.watch_refresh_asks(now0)
    three_kinds(350)
    for i_, kind_ in ((350, "relay"), (351, "dropit"), (352, "back")):
        m_ = mt(i_); opts_ = render.options_of(rd(i_))
        check(f"three choices: the {kind_} question offers exactly three choices, in this order, none folded and none recommended, each with its own stored label",
              [o["label"] for o in opts_] == LABELS and len(opts_) == 3 and not any(o["recommended"] for o in opts_) and m_["ask"].endswith(" · Options: " + wk.TAIL) and "<date>" not in json.dumps([m_["ask"], m_["options"]]) and "date" not in " ".join(LABELS).lower(), (m_["ask"], opts_))
        check(f"three choices: …the {kind_} question names the wait, in a whole sentence", "Waiting for: the lab report" in m_["ask"] and "Decide: " + (wk.Q_RELAY if kind_ != "dropit" else wk.Q_DROP.format(n=2)) in m_["ask"], m_["ask"])
    for i_, pick_ in ((350, ARR), (351, ARR), (352, ARR)):
        answer_svc._answer(f"a{i_}", pick_, "", "answer")
    check("three choices: arrived, on each of the three questions, ends the wait and hands the item to the mover", all(mt(i).get("mover") == BACK and "wait_kind" not in mt(i) and "ask" not in mt(i) and "options" not in mt(i) and rd(i)["status"] != "completed" for i in (350, 351, 352)), [mt(i) for i in (350, 351, 352)])
    three_kinds(355)
    for i_ in (355, 356, 357): answer_svc._answer(f"a{i_}", WEEK, "", "answer")
    check("three choices: wait 1 more week, on each of the three, puts the same wait back a week from today and drops the question and the chases", all(mt(i).get("wait_kind") == "relay" and ab_(mt(i)) == ymd(7) and mt(i).get("wait_event") == "the lab report" and "ask" not in mt(i) and "chases" not in mt(i) for i in (355, 356, 357)), [mt(i) for i in (355, 356, 357)])
    three_kinds(360)
    for i_ in (360, 361, 362): answer_svc._answer(f"a{i_}", STOP, "", "answer")
    check("three choices: drop, on each of the three, closes the item as dropped", all(rd(i)["status"] == "completed" and mt(i).get("outcome") == "dropped" and "ask" not in mt(i) for i in (360, 361, 362)), [mt(i) for i in (360, 361, 362)])
    three_kinds(365)
    for i_ in (365, 366, 367): answer_svc._answer(f"a{i_}", "", "wait until the lab reopens in March", "answer")
    check("three choices: a free-text note, on each of the three, still goes to the mover with his words, reads no date and sets none", all(mt(i).get("mover") == BACK and "ask_by" not in mt(i) and "wait_kind" not in mt(i) and "wait until the lab reopens in March" in mt(i)["woke"]["what"] for i in (365, 366, 367)), [mt(i) for i in (365, 366, 367)])

    # ================================================================ the match count of an anchor wait (anchor_matches, get's `matches:` line)
    MURL = "https://github.com/o/r/pull/88"; MKEY = "github:o/r#88"
    FL = now0 - 2 * DAY
    def mline(g): return next((l for l in _wt_get.stackshot_get(g).splitlines() if l.startswith("matches:")), "")
    def mrec(text, ts, anchor=MKEY, to=None, **kw):
        return _routing.record("projects/alpha", kind="anchor", to=U["home-stew"] if to is None else to, label="github anchor", who="someone", text=text, anchor=anchor, pilot=True, ts=ts, **kw)
    item(880, wait_kind="anchor", wait_anchor=MURL, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], su=now0 - 3 * DAY, watch={"set_at": FL}, subject="[home] counted anchor wait")
    got = watching_svc.anchor_matches({**rd(880), "gid": "a880"})
    check("matches: none logged yet is 0, no last time, the wait's own stamp as floor", got is not None and got[0] == 0 and got[1] == 0.0 and abs(got[2] - FL) < 1, got)
    check("matches: get says watcher alive, nothing seen, since the floor", mline("a880").startswith("matches: 0 since ") and "(watcher alive, nothing seen)" in mline("a880"), mline("a880"))
    mrec("an event on another PR", now0 - 3600, anchor="github:o/r#89")
    mrec("older than the wait's stamp", FL - 3600)
    mrec("only logged, nobody told", now0 - 3000, to="", reason="logged only", log_only=True)
    got = watching_svc.anchor_matches({**rd(880), "gid": "a880"})
    check("matches: another anchor's line, a line older than the floor and a log-only line are not counted", got[0] == 0, got)
    mrec("a review comment", now0 - 7200); mrec("PR merged", now0 - 1800)
    got = watching_svc.anchor_matches({**rd(880), "gid": "a880"})
    check("matches: two notices for the anchor since the floor are two, the last one's time is the newest", got[0] == 2 and abs(got[1] - (now0 - 1800)) < 1, got)
    check("matches: get says the count, the floor and the last time", mline("a880").startswith("matches: 2 since ") and ", last " in mline("a880") and "nothing seen" not in mline("a880"), mline("a880"))
    _routing.record_auto("projects/alpha", "passed", "the fleet's own routine line", kind="anchor", label="github anchor", who="bot", text="CI passed", anchor=MKEY, pilot=True, ts=now0 - 900)
    got = watching_svc.anchor_matches({**rd(880), "gid": "a880"})
    check("matches: the fleet's own routine line (no recipient, ruled passed by the auto ruler) counts", got[0] == 3, got)
    item(881, wait_kind="anchor", wait_anchor=MURL, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[], project="projects/beta", su=now0 - 3 * DAY, watch={"set_at": FL}, subject="[home] holder's log")
    _anc.save({**_anc.load(), "projects/alpha": [*_anc.load().get("projects/alpha", []), {"url": MURL, "items": None, "added": now0, "by": "x"}]})
    got = watching_svc.anchor_matches({**rd(881), "gid": "a881"})
    check("matches: an item of another project counts the lines of the page that holds the anchor", got is not None and got[0] == 3, got)
    item(882, wait_kind="time", wake=day(3), needs=[BACK], su=now0 - 3 * DAY, subject="[home] a time wait")
    item(883, wait_kind="item", after=["a880"], needs=[BACK], su=now0 - 3 * DAY, subject="[home] an item wait")
    item(884, wait_kind="anchor", wait_anchor=MURL, wait_event="PR merged", ask_by=day(5), status="completed", su=now0 - 3 * DAY, subject="[home] closed")
    check("matches: a time wait, an item wait and a closed item have no count and no line", all(watching_svc.anchor_matches({**rd(i), "gid": f"a{i}"}) is None for i in (882, 883, 884)) and not mline("a882") and not mline("a883") and not mline("a884"), None)

    # an anchor the hub drops on a shared board (a person's own account) is said not watched; a personal board's and a Slack channel's keep the count line
    NOTW = "matches: not watched: this board is shared and does not read a person's own account; a member's personal board would have to tell the item"
    for i_, a_ in ((890, "gmail:0123456789abcdef"), (891, "gmail:q:from:someone-invented"), (892, "slack:C0INVENT01")):
        item(i_, wait_kind="anchor", wait_anchor=a_, wait_event="a reply", ask_by=day(5), mover=BACK, needs=[], su=now0 - 3 * DAY, watch={"set_at": FL}, subject=f"[home] account anchor {i_}")
    was_kind = watching_svc._cfg.board_kind
    try:
        watching_svc._cfg.board_kind = lambda cfg=None: "shared"
        check("matches: a gmail thread anchor on a shared board is said not watched", mline("a890") == NOTW, mline("a890"))
        check("matches: a gmail query anchor on a shared board is said not watched", mline("a891") == NOTW, mline("a891"))
        check("matches: a Slack channel anchor on a shared board keeps the watcher line", mline("a892").startswith("matches: 0 since ") and "(watcher alive, nothing seen)" in mline("a892"), mline("a892"))
        watching_svc._cfg.board_kind = lambda cfg=None: "personal"
        check("matches: a gmail anchor on a personal board keeps the watcher line", mline("a890").startswith("matches: 0 since ") and "(watcher alive, nothing seen)" in mline("a890"), mline("a890"))
    finally:
        watching_svc._cfg.board_kind = was_kind

    # ================================================================ the example config documents the switches
    ex = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    check("config: the example documents pause and no longer carries the retired watchers switch", re.search(r"(?m)^pause = false", ex) and not re.search(r"(?m)^watchers *=", ex), None)

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_watch_notice_delivery():
    """Scenario test for: the mark on a watcher's "is yours now" notice does not decide whether the notice is delivered — fixture data, no live store, no network, no server socket, no tmux.

A watched wait that ends on a session turns the item and tells that session in one line ("... is yours now ..."). A front agent used to get the mark ("[for <owner>]" on the first line) for an item whose open
step is its own, although the person has nothing to do there: the move is the agent's. Now the mark goes only on an item that waits on his decision (watching.watch_text). This suite drives the real wake pass
and the real delivery path (watching.watch_tell -> telling.tell_woken -> telling.front_gate -> the push command; only the push command's last hop, the program that writes into the pane, is replaced by a
recorder) and proves that dropping the mark changes nothing about who is told:

  1  a front agent that is the item's mover with a named step of its own (the wait ending on it in a project with no builder) is told the notice once and it starts its turn: pushed although nobody is there for its pane,
     unmarked (the item waits on no decision of his): the step is the agent's work (telling.tell_own_move named=True; before, the notice was progress and sat for hours)
  1b the same wake for an item whose step has no name, or is another session's, is a progress notice (the item waits on no decision of his): no turn, nothing pushed while the person is not there for its pane, the news on
     the item's board line; unmarked; the same text with the old mark on it is held exactly the same (the gate decides by the notice's kind, not by its first line); sent with its tag alone (no kind from its sender)
     it would be pushed, so what makes it progress is its sender (telling.tell_own_move)
  2  an item that waits on his decision (the mark stays) is pushed to the front agent too, marked
  3  a background agent is told as before: pushed once, unmarked, nothing held
  4  the contrast: a notice of the kind that is held (a progress notice) to the same front agent in the same state is held whether it carries the mark or not, so the gate does read
     the kind; the watch and stall tags are still of the kind that asks
  5  the delivery program does not read the mark (push.py and inbox.py name no `[for ...]` test)
  6  the other notices a front agent hears for its own move carry no mark either and are delivered as they were: a close by another session (pushed under his ask, held without it, marked or not),
     the ladder's notice about a silent background mover (a progress notice: held with nobody there; with his decision in it, pushed), the page-debt fallback to a front agent (the agent's own page update to write: pushed, unmarked); a notice that
     carries his own words (his comment) keeps the mark

    tests/run-suite watch_rules        -> exit 0 / 1"""
    import json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="watchdeliv-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/demo", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    F_B, B_B, SOLO = "home-echo-main", "home-echo-build", "home-loner"
    NAMES = (F_B, B_B, SOLO)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/echo": page(title="Echo", name="Echo", agents={F_B: "the front"}),                                                                  # a front agent alone: no builder
        "projects/delta": page(title="Delta", name="Delta", agents={F_B: "the front", B_B: "builds it"}, back_agents={B_B: "builds it"})}}))          # a front agent and a builder
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/echo.md").write_text(f"---\ntitle: Echo\nagents:\n  {F_B}: the front\n---\n\n# Echo\n")
    (T / "brain/projects/delta.md").write_text(f"---\ntitle: Delta\nagents:\n  {F_B}: the front\n  background:\n    {B_B}: builds it\n---\n\n# Delta\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, status="open", su=None, project="projects/echo", **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su,
                                                          "metadata": {"owner": SOLO, "project": project, "next": f"{B_B}: do the thing", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.service import writes
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import text as _wt_text
    from stackshot.service import wakes as wakes_svc, watching as watching_svc
    from stackshot.service import telling
    from stackshot.waits import held
    from stackshot.core import config as _cfg
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    CFG = _cfg.CFG.setdefault("model", {})
    CFG.update(guards=False, pause=False)
    MARK = _wt_text._FOR_OWNER

    # the real delivery path, but for the program that writes into the pane: every push the server makes is a line in this log
    PUSHLOG = T / "push.log"
    (T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(PUSHLOG)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered \u2192 ' + a[0])\n")
    telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    THREADS = []
    _real_tell = telling.tell_woken
    TOLD = []      # every notice the server tells, as [session id, text], pushed or not: a front agent's own move is told as a progress notice (telling.tell_own_move), held while nobody is there
    def _tell(gid, owner, note, tag="wake", result=None):
        TOLD.append([owner, note])
        th = _real_tell(gid, owner, note, tag)
        if th: THREADS.append(th)
        return th
    telling.tell_woken = _tell
    def drain():
        while THREADS: THREADS.pop(0).join(30)
    def pushes(): return [json.loads(l) for l in PUSHLOG.read_text().splitlines()] if PUSHLOG.exists() else []
    def reset():
        drain(); PUSHLOG.unlink(missing_ok=True); TOLD.clear()
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    def board_lines(i): return (mt(i).get("front_quiet") or {}).get("log") or []

    # nobody is present for any pane here (see the setup check). A notice of a held kind to a front agent is held in this state (4); a watch notice is not.
    check("setup: the front agent is one for both projects, the builder is not", telling.front_keeper(F_B, "projects/echo")[0] and telling.front_keeper(F_B, "projects/delta")[0] and not telling.front_keeper(B_B, "projects/delta")[0], None)
    check("setup: nobody is there for the front agent's pane", not telling.presence_here(U[F_B]), None)

    # ================================================================ 1. the front agent's own named step is the item's work: a wake that hands it over starts its turn
    item(1, wait_kind="time", hold=True, wake=day(-1), mover=F_B, needs=[], next=f"{F_B}: ask him which one to keep", subject="[home] its own step")
    reset(); woke = wakes_svc.wake_pass(); drain()
    p, tl = pushes(), [t for t in TOLD if t[0] == U[F_B]]
    check("1 the wake turns the item and the front agent keeps it (no builder in the project)", "a1" in woke and mt(1).get("mover") == F_B, (woke, mt(1)))
    check("1 the real wake pass tells the front agent once, and the notice is pushed (a turn) although nobody is there for its pane: its own named step is the work (telling.tell_own_move named=True)", len(tl) == 1 and len(p) == 1 and p[0][0] == U[F_B] and "is yours now" in p[0][1], (tl, p))
    check("1 …the notice is unmarked: no mark on the first line or anywhere in it (the item is not his), and it says whose move it is", tl and not tl[0][1].startswith(MARK) and MARK not in tl[0][1] and "is yours now" in tl[0][1] and tl[0][1].startswith("[stackshot] "), tl)
    check("1 …it names the item and where to find it", tl and " a1 " in tl[0][1] and "/items/a1" in tl[0][1], tl)
    check("1 …nothing held, no archived line and no board line for it: the gate let it through", held.count(U[F_B]) == 0 and board_lines(1) == [] and telling.FRONT_HINT.result == ("", ""), (held.count(U[F_B]), board_lines(1)))
    check("1 …the same item whose step is the agent's by its ask alone (no named step) is a turn too", telling.own_move_kind(U[F_B], "a1", {"a1": {"status": "open", "metadata": {"next": "re-raise", "ask": f"{F_B}: which one"}}}, named=True) == "", None)

    # ================================================================ 1b. no step of its own: the wake is progress, no turn (what the commit that made own-move notices turn-less meant)
    item(21, wait_kind="time", hold=True, wake=day(-1), mover=F_B, needs=[], next="ask him which one to keep", subject="[home] an unnamed step")
    item(22, wait_kind="time", hold=True, wake=day(-1), mover=F_B, needs=[], next=f"{SOLO}: ask him which one to keep", subject="[home] a step of another session")
    reset(); woke = wakes_svc.wake_pass(); drain()
    p, tl = pushes(), [t for t in TOLD if t[0] == U[F_B]]
    check("1b the wake turns both items and the front agent keeps them", {"a21", "a22"} <= set(woke) and mt(21).get("mover") == F_B and mt(22).get("mover") == F_B, (woke, mt(21), mt(22)))
    check("1b the front agent is told, and starts no turn of its own: nothing is pushed while nobody is there for its pane (a step with no name, a step of another session, the item waits on no decision of his)", len(tl) >= 1 and p == [], (tl, p))
    check("1b …the notices are unmarked and say whose move it is", tl and all(not t[1].startswith(MARK) and MARK not in t[1] and "yours now" in t[1] for t in tl), tl)
    check("1b …no held line for its next turn (nobody is there), and each item's board line carries the news", held.count(U[F_B]) == 0 and all(len(board_lines(i)) == 1 and "was not told" in board_lines(i)[0]["text"] for i in (21, 22)), (held.count(U[F_B]), board_lines(21), board_lines(22)))
    text = next((t[1] for t in tl if " a21 " in t[1]), tl[0][1] if tl else "")
    reset()
    telling.tell_kind("progress", "a21", U[F_B], MARK + " " + text, tag="watch"); drain()
    check("1b the same notice carrying the old mark is held exactly the same: nothing pushed (the gate reads the kind, not the first line)", pushes() == [], pushes())
    reset()
    telling.tell_woken("a21", U[F_B], text, tag="watch"); drain()
    check("1b the same line through the gate with the tag alone (tell_woken, tag watch, no kind from its sender) is pushed: the tag's kind is exempt, and what makes an unnamed step's notice progress is its sender", len(pushes()) == 1 and pushes()[0][0] == U[F_B], pushes())
    check("1b …the gate's verdict for it is none: no hold and no log line", telling.FRONT_TAG_KIND.get("watch") == "exempt" and telling.FRONT_HINT.result == ("", ""), (telling.FRONT_TAG_KIND.get("watch"), telling.FRONT_HINT.result))
    reset(); watching_svc.watch_tell(U[F_B], [("a21", rd(21), "its wake came")]); drain()
    check("1b watch_tell for an item whose step has no name is progress and held; with its step named for the agent it is pushed", pushes() == [], pushes())
    reset(); watching_svc.watch_tell(U[F_B], [("a1", rd(1), "its wake came")]); drain()
    check("1b …(named)", len(pushes()) == 1 and pushes()[0][0] == U[F_B], pushes())

    # ================================================================ 2. an item that waits on his decision: marked, pushed
    item(2, needs=["decision"], ask="Decide: a or b \u00b7 Recommend: a \u00b7 Stakes: none \u00b7 By: no date", subject="[home] waits on his decision")
    rows = [("a2", {"id": "2", "subject": "[home] item 2", "metadata": {"project": "projects/echo", "needs": ["decision"]}}, "its wake came")]
    x = watching_svc.watch_text(U[F_B], rows)
    check("2 an item that waits on his decision reads marked for the front agent", x and x[1] == MARK, x)
    reset(); watching_svc.watch_tell(U[F_B], rows); drain()
    p = pushes()
    check("2 …and the real delivery pushes it to the front agent, marked, once", len(p) == 1 and p[0][0] == U[F_B] and p[0][1].startswith(MARK + " [stackshot] ") and "is yours now" in p[0][1], p)
    own = [("a1", {"id": "1", "subject": "[home] item 1", "metadata": {"project": "projects/echo", "next": f"{F_B}: ask him which one to keep"}}, "its wake came")]
    reset(); watching_svc.watch_tell(U[F_B], own + rows); drain()
    p = pushes()
    check("2 a message listing his item and the agent's own is one push, marked (one of its items is his)", len(p) == 1 and p[0][1].startswith(MARK + " ") and "2 items are yours now" in p[0][1], p)

    # ================================================================ 3. a background agent: told as before
    item(3, wait_kind="time", hold=True, wake=day(-1), mover=B_B, needs=[], project="projects/delta", subject="[home] the builder's")
    reset(); woke = wakes_svc.wake_pass(); drain()
    p = pushes()
    check("3 a wait that ends on the project's builder is pushed to it, once, unmarked", "a3" in woke and len(p) == 1 and p[0][0] == U[B_B] and not p[0][1].startswith(MARK) and "is yours now" in p[0][1], p)
    check("3 …nothing held for it, and the front agent is told nothing", held.count(U[B_B]) == 0 and held.count(U[F_B]) == 0 and not [x for x in p if x[0] == U[F_B]], p)
    check("3 a background agent's message is never marked, even for an item that waits on a decision", watching_svc.watch_text(U[B_B], [("a2", {"id": "2", "subject": "s", "metadata": {"project": "projects/delta", "needs": ["decision"]}}, "w")])[1] == "", None)
    item(4, wait_kind="time", hold=True, wake=day(-1), mover=F_B, needs=[], project="projects/delta", subject="[home] the front agent's, with a builder")
    reset(); woke = wakes_svc.wake_pass(); drain()
    p = pushes()
    check("3 a wait that ends on a front agent in a project with a builder passes to the builder: the builder is pushed, the front agent is not told",
          "a4" in woke and mt(4).get("mover") == B_B and len(p) == 1 and p[0][0] == U[B_B] and not p[0][1].startswith(MARK), (mt(4), p))

    # ================================================================ 4. the contrast: a notice of a held kind to the same front agent in the same state is held, marked or not
    NOTE = "[stackshot] a1 \"[home] item 1\" (projects/echo): a session wrote the item \u2192 https://stackshot.example.com/items/a1"
    item(5, wait_kind="time", hold=True, wake=day(-1), mover=F_B, needs=[], subject="[home] a progress notice's item")
    for label, note in (("unmarked", NOTE), ("marked", MARK + " " + NOTE)):
        reset(); h0 = held.count(U[F_B])
        telling.tell_woken("a5", U[F_B], note, tag="owner"); drain()
        check(f"4 a progress notice, {label}, to the front agent while nobody is there: not pushed (the gate reads the kind, not the mark)", pushes() == [], pushes())
    check("4 …so the watch notice in 1 was held because its sender told it as progress: the same gate, the same agent, the same state; the tags themselves are as they were", telling.FRONT_TAG_KIND.get("owner") == "progress" and telling.FRONT_TAG_KIND.get("watch") == "exempt", None)

    # ================================================================ 5. the delivery program does not read the mark
    for f in ("push.py", "inbox.py"):
        src = (pathlib.Path(STACK) / "stackshot" / "fleet" / f).read_text(encoding="utf-8")
        check(f"5 stackshot/fleet/{f} has no test of the owner mark (nothing there reads `[for ...]`)", not re.search(r"\[for\b|for_owner|_owner_mark|FOR_OWNER", src), f)

    # ================================================================ 6. the other notices a front agent hears for its own move: no mark, delivered the same, and his own words keep it
    from stackshot.service import ladder as ladder_svc
    FR = "projects/echo"
    # 6a. a close by another session of an item the front agent moves and was asked to tell him about: one line, no mark, pushed (a close is delivered by its kind, here under his ask)
    item(6, status="completed", mover=F_B, tell_him=[F_B], needs=[], subject="[home] closed by another session")
    reset(); r6 = telling.tell_owner_close("a6", rd(6), SOLO, True, []); drain()
    p = pushes()
    check("6a a close by another session is pushed to the front agent that moves the item, once", len(p) == 1 and p[0][0] == U[F_B] and "closed by" in p[0][1], (r6, p))
    check("6a …with no owner mark anywhere in it, a notice that opens with the server's own tag", p and MARK not in p[0][1] and p[0][1].startswith("[stackshot] "), p)
    item(7, status="completed", mover=F_B, needs=[], subject="[home] closed, nobody asked")
    reset(); telling.tell_owner_close("a7", rd(7), SOLO, True, []); drain()
    check("6a the same close with no ask of his and nobody there is held, as it was with the mark: the gate reads the kind and the state, never the first line", pushes() == [] and telling.gate_result()[0] == "held", (pushes(), telling.gate_result()))
    reset(); telling.tell_woken("a7", U[F_B], MARK + " [stackshot] a7 closed", tag="owner"); drain()
    check("6a …and a close that carries the old mark is held exactly the same", pushes() == [], pushes())
    # 6b. the ladder's notice to a -main agent about a silent background mover: no mark; with nothing in it for the owner it is a progress notice (no turn while nobody is there), with his decision in it it is pushed
    item(8, mover=B_B, project="projects/delta", subject="[home] a silent mover's item")
    INFO = lambda g: {g: {"subject": "[home] item 8", "mover": B_B, "since": "Mon Nov 9th 02:00", "span": "4 hours", "told": ""}}
    reset(); ladder_svc.ladder_main_tell(F_B, [("a8", "a8 line")], INFO("a8")); drain()
    p, tl = pushes(), [t for t in TOLD if t[0] == U[F_B]]
    check("6b the ladder's notice about a silent background mover is told to the -main agent, once, and starts no turn of its own: nothing pushed with nobody there for its pane", len(tl) == 1 and p == [] and "has had no write from its background mover" in tl[0][1], (tl, p))
    check("6b …unmarked, and it asks the agent to decide (the agent's move, nothing for the owner)", tl and MARK not in tl[0][1] and tl[0][1].startswith("[stackshot] ") and "Decide whether it needs a nudge" in tl[0][1], tl)
    item(11, mover=B_B, project="projects/delta", needs=["decision"], ask="Decide: a or b \u00b7 Recommend: a \u00b7 Stakes: none \u00b7 By: no date", subject="[home] a silent mover's item that waits on his decision")
    reset(); ladder_svc.ladder_main_tell(F_B, [("a11", "a11 line")], INFO("a11")); drain()
    p = pushes()
    check("6b …with an item that waits on his decision in it the notice is pushed to the -main agent, once, with nobody there (the kind of its tag, stall, asks the agent to act)", len(p) == 1 and p[0][0] == U[F_B] and "has had no write from its background mover" in p[0][1], p)
    check("6b …delivered because of its tag: stall is of the kind that asks the agent to act", telling.FRONT_TAG_KIND.get("stall") == "exempt" and telling.FRONT_TAG_KIND.get("ask") == "exempt", None)
    # 6c. his own words keep the mark: his comment on GitHub and an item that waits on his decision are for him, the mover is told marked
    item(9, mover=F_B, subject="[home] he commented")
    reset(); told9 = telling.tell_comment("a9", rd(9), "please ship it on Friday"); drain()
    p = pushes()
    check("6c his comment on GitHub reaches the front agent that moves the item, marked: they are his own words", len(p) == 1 and p[0][0] == U[F_B] and p[0][1].startswith(MARK + " "), (told9, p))

    # 6d. the page-debt fallback to a front agent: the page update is the agent's own to write and holds nothing for the owner, so it carries no mark, and it is pushed to the front agent all the same (its delivery reads no mark)
    from stackshot.service import page_debt as pdebt_svc
    item(10, mover=F_B, subject="[home] a page update owed")
    def waited_pushes(n, secs=15):
        t = time.time() + secs
        while len(pushes()) < n and time.time() < t: time.sleep(0.1)
        return pushes()
    reset(); to_d = pdebt_svc.page_debt_fallback("projects/echo", {SOLO: {"ts": time.time(), "item": "a10", "moved": True}}, [("a10", "changed (description)", SOLO)], "the call failed", time.time())
    p = waited_pushes(1)
    check("6d the page-debt fallback goes to the project's front -main agent and is pushed to it once", to_d == F_B and len(p) == 1 and p[0][0] in (F_B, U[F_B]) and "yours to write" in p[0][1], (to_d, p))
    check("6d …with no owner mark anywhere in it, a notice that opens with the board's own tag", p and MARK not in p[0][1] and p[0][1].startswith("[board] 1 page update on projects/echo is yours to write"), p)
    reset(); to_e = pdebt_svc.page_debt_fallback("projects/delta", {SOLO: {"ts": time.time(), "item": "a10", "moved": True}}, [("a10", "changed (description)", SOLO)], "the call failed", time.time())
    p = waited_pushes(1)
    check("6d …and to a builder, as before: unmarked, pushed once", to_e == B_B and len(p) == 1 and p[0][0] in (B_B, U[B_B]) and MARK not in p[0][1] and p[0][1].startswith("[board] 1 page update"), (to_e, p))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "watch_rules", [("watch", part_watch, []), ("watchers", part_watchers, []), ("watch_notice_delivery", part_watch_notice_delivery, [])])
