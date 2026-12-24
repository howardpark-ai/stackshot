"""Waits on a date or a time: the write that sets one and the refusals.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite date_waits  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_until():
    """Scenario test for the read side of the `until` date (waiting.stored_until / until_of / kind_of, and every reader that takes a stored `until`) — fixture items, no live store, no network, no model call.

An open item that stores `until` is waiting; one that stores none is alive (or waits by the legacy fields, exactly as before). `wait_kind` is optional beside it: no kind = a wait on the date alone
(kind time); a kind keeps its behavior with `until` as its date (a relay's ask-by day, the backstop of an anchor, item or event wait). Nothing writes `until` yet: this suite plants it in fixtures and
holds that every reader takes it, and that an item without one reads as it always did.

  1  the accessor: stored until (with and without a kind), the legacy wake and ask_by per kind, garbage kinds, no date at all; date-only = the start of that day, THH:MM = that minute; past and future
  2  model.derive / view / stamp / words: waiting iff until; kind time when none; a kind keeps its own; the legacy readings are untouched (a wake on an alive item is still a backstop);
     check_fields judges a given `until`; the wait fields that must clear when a wait ends list `until`
  3  watchers: stored_kind, time_epoch, backstop_epoch, can_end, next_moment, due and watches for an until-only item and for the kinds anchor, item, relay and event with an `until` backstop;
     the backoff after a failed turn; end_wait / turn_alive clear `until` with the kind group; a relay's "not yet" puts the new date back where the old one stood
  4  states, stall, silence (the shared readings), audit (check_stale, dates_findings), dated_wait: each reads the stored `until` where it read a wake
  5  the board: home.end_of, itempage.wait_end_label, both renderers' wake_of, and get's `until:` line; the wait basis and the owner's words are read for the very `until` they were given for

    tests/run-suite date_waits        -> exit 0 / 1"""
    import copy, datetime as dt, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="untiltest-"); T = pathlib.Path(tmp)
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
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)                                           # an isolated HOME
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "state", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "marsh-builder", "quill-agent", "home-other"), 1)}
    (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("900")
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/quill": {"title": "Quill", "name": "Quill", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active",
                                                                                   "board": [], "board_open": 0, "agents": {"quill-agent": "the front", "marsh-builder": "the back"}, "back_agents": {"marsh-builder": "the back"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/quill.md").write_text("---\ntitle: Quill\ndisplay-name: home-stew\nagents:\n  quill-agent: the front\n  background:\n    marsh-builder: the back\n---\n\n# Quill\n")
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()})); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

    from stackshot.core import config as _cfg
    from stackshot.waits import waiting as W, watchers as WK, stall as ST, dated_wait as DW, event_waits as EW
    from stackshot.model import model as M, states as S
    from stackshot.audit import audit_checks as AC, silence as SI
    from stackshot.web import home as HOME, itempage as IP, render as RR, server
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import recycle as recycle_svc
    from stackshot.service import update as _update_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import wakes as wakes_svc, watching as watching_svc
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.service import gates, telling
    from stackshot.web.ui import render as UR

    H = 3600.0; DAY = 86400.0
    ZONE_HOURS = 4                                                                              # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    ZONE = dt.timezone(dt.timedelta(hours=ZONE_HOURS))
    now = time.time()
    if min((now + ZONE_HOURS * 3600) % 86400, 86400 - (now + ZONE_HOURS * 3600) % 86400) < 600: now -= 900     # not within ten minutes of a local midnight: a date word stays on one day
    day = lambda n: (dt.datetime.fromtimestamp(now, ZONE) + dt.timedelta(days=n)).strftime("%Y-%m-%d")
    at = lambda n, hm: f"{day(n)}T{hm}"
    ep = lambda s: W.wake_epoch(s)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    OWNER = "Oliver"; BACK = "marsh-builder"
    def item(i="1", status="open", **meta):
        return {"id": i, "gid": f"a{i}", "subject": f"[home] item {i}", "description": "- A thing", "status": status, "updated": now - H, "state_updated": now - H, "confirmed": now - H,
                "metadata": {"project": "projects/quill", "next": f"{BACK}: do it", **meta}}
    def derive(it, t=None, **kw): return M.derive(it, now if t is None else t, **kw)
    DOC = {"status": "open"}

    # ---- 1. the accessor
    check("stored_until: read from the item, trimmed", W.stored_until({"until": f" {day(3)} "}) == day(3) and W.stored_until({}) == "" and W.stored_until({"until": None}) == "")
    check("kind_of: a stored kind stands, with or without an until", W.kind_of({"wait_kind": "relay", "until": day(2)}) == "relay" and W.kind_of({"wait_kind": "Anchor"}) == "anchor" and W.kind_of({"wait_kind": "event", "until": day(2)}) == "event")
    check("kind_of: an until and no kind is a wait on the date alone: time", W.kind_of({"until": day(2)}) == "time" and W.kind_of({"until": day(2), "wait_kind": "nonsense"}) == "time")
    check("kind_of: no until and no kind is none (the legacy readers decide)", W.kind_of({}) == "" and W.kind_of({"wake": day(2)}) == "" and W.kind_of({"wait_kind": "nonsense"}) == "")
    check("until_of: the stored until first, whatever the kind and the legacy fields say",
          all(W.until_of({"until": day(5), "wake": day(1), "ask_by": day(2), **k}) == day(5) for k in ({}, {"wait_kind": "time"}, {"wait_kind": "relay"}, {"wait_kind": "anchor"}, {"wait_kind": "item"}, {"wait_kind": "event"})))
    check("until_of: legacy time reads the wake, legacy relay the ask_by", W.until_of({"wait_kind": "time", "wake": day(2), "ask_by": day(1)}) == day(2) and W.until_of({"wait_kind": "relay", "wake": day(1), "ask_by": day(3)}) == day(3))
    check("until_of: legacy anchor, item and event read the earlier of ask_by and wake",
          all(W.until_of({"wait_kind": k, "wake": day(4), "ask_by": day(2)}) == day(2) and W.until_of({"wait_kind": k, "wake": day(1), "ask_by": day(2)}) == day(1) for k in ("anchor", "item", "event")))
    check("until_of: a legacy backstop kind with one date reads it, with an unreadable one reads the other, with none reads none",
          W.until_of({"wait_kind": "item", "wake": day(4)}) == day(4) and W.until_of({"wait_kind": "anchor", "ask_by": day(2), "wake": "someday"}) == day(2) and W.until_of({"wait_kind": "event"}) == "" and W.until_of({"wait_kind": "event", "wake": "someday"}) == "")
    check("until_of: no kind reads the wake, else the ask_by, else none", W.until_of({"wake": day(2), "ask_by": day(3)}) == day(2) and W.until_of({"ask_by": day(3)}) == day(3) and W.until_of({}) == "" and W.until_of({"wait_kind": "time"}) == "")
    check("until_of: THH:MM is kept as written", W.until_of({"until": at(2, "14:30")}) == at(2, "14:30"))
    check("wake_epoch reads an until: date-only is the start of that day, THH:MM that minute",
          ep(day(2)) == dt.datetime.fromisoformat(day(2) + "T00:00").replace(tzinfo=ZONE).timestamp() and ep(at(2, "14:30")) == ep(day(2)) + 14.5 * H and ep("someday") is None and ep("") is None)
    check("past and future: a date-only until of today is already past, one of tomorrow is ahead", ep(day(0)) <= now < ep(day(1)) and ep(at(0, "00:01")) > ep(day(0)))
    check("wake_value: the stored until, else the wake as stored", W.wake_value({"until": day(2), "wake": day(1)}) == day(2) and W.wake_value({"wake": day(1)}) == day(1) and not W.wake_value({}))

    # ---- 2. model: derive, view, stamp, words, check_fields
    for name, meta in (("a date-only until", {"until": day(3)}), ("a THH:MM until", {"until": at(3, "09:30")}), ("an until beside a state doing", {"until": day(3), "state": "doing", "needs": [BACK]}),
                       ("an until beside a hold", {"until": day(3), "hold": True}), ("an until beside a stored mover", {"until": day(3), "mover": BACK})):
        mod = derive(item(**meta))
        check(f"derive: {name} is a wait on a time, by its until", mod.state == M.WAITING and mod.wait is not None and mod.wait.kind == "time" and not mod.wait.kind_explicit and mod.wait.until == meta["until"]
              and mod.wait.by_until and not mod.wait.backstop and not mod.wait.due, mod)
    check("derive: an until that has passed is a wait that is due", derive(item(until=day(-1))).wait.due and not derive(item(until=day(2))).wait.due and derive(item(until=at(0, "00:00"))).wait.due)
    check("derive: an until in the near future by the minute is not due yet", not derive(item(until=at(1, "00:00")), t=ep(at(1, "00:00")) - 60).wait.due and derive(item(until=at(1, "00:00")), t=ep(at(1, "00:00")) + 1).wait.due)
    alive = derive(item(wake=day(2), needs=[BACK]))
    check("derive: no until, no kind: still alive, and a wake on it is still the mover's backstop", alive.state == M.ALIVE and alive.checkback == day(2), alive)
    check("derive: no date and no kind: alive", derive(item(needs=[BACK])).state == M.ALIVE)
    check("derive: a legacy hold and wake is the wait it was (no until: by_until false, the wake as its end)",
          (lambda w: w.kind == "time" and w.until == day(4) and not w.by_until)(derive(item(state="parked", hold=True, wake=day(4), needs=[BACK], wait_basis={"text": "x", "wake": day(4)})).wait))
    rel = derive(item(wait_kind="relay", until=day(2), ask_by=day(9), wait_event="the vendor"))
    check("derive: a relay's until is its ask-by day, and it wins over a stored ask_by", rel.wait.kind == "relay" and rel.wait.until == day(2) and rel.wait.by_until and rel.wait.kind_explicit and not rel.wait.due)
    check("derive: a relay with an until that passed is due", derive(item(wait_kind="relay", until=day(-1), wait_event="the vendor")).wait.due)
    for k, extra in (("anchor", {"wait_anchor": "https://example.test/x"}), ("item", {"after": ["a9"]}), ("event", {"wait_event": "pr_merged quill/widgets#5"})):
        w = derive(item(wait_kind=k, until=day(3), wake=day(1), **extra)).wait
        check(f"derive: a {k} wait with an until takes it as its backstop (over a wake)", w.kind == k and w.backstop == day(3) and not w.until and w.by_until and w.kind_explicit, w)
    check("derive: an item wait is due when every item it waits after is closed, as before", derive(item(wait_kind="item", until=day(3), after=["a9"]), after_open=lambda i: []).wait.due and not derive(item(wait_kind="item", until=day(3), after=["a9"]), after_open=lambda i: ["a9"]).wait.due)
    check("derive: no stored kind and no until, a stored state outside is still a relay wait (the legacy reading)", derive(item(state="outside", needs=["external"], ask_by=day(2), party="the vendor")).wait.kind == "relay")
    check("derive: no kind but an until beats a stored state outside: the wait is on the date alone", (lambda w: w.kind == "time" and w.by_until)(derive(item(state="outside", needs=["external"], until=day(2))).wait))
    check("derive: an until does not raise the alive-state conflict a stored wait_kind does", not derive(item(until=day(3), state="doing", needs=[BACK])).conflicts and derive(item(wait_kind="time", wake=day(3), state="doing", needs=[BACK])).conflicts)
    check("derive: owner words and the wait basis stand for the very until", derive(item(until=day(3), cap_ok={"wake": day(3), "by": "x"})).wait.owner_words and not derive(item(until=day(3), cap_ok={"wake": day(4), "by": "x"})).wait.owner_words
          and derive(item(until=day(3), wait_basis={"text": f"vendor ships {day(3)}", "wake": day(3), "by": "x", "at": 1})).wait.basis == f"vendor ships {day(3)}")

    it = item(until=day(3))
    shown = M.view(it, derive(it), now, check=False)
    check("view (the writer's reading): waiting, and the stamp stores the pair waiting / time", shown.state == M.WAITING and M.stamp_values(it, shown) == ("waiting", "time"), shown)
    it2 = item(until=day(3), phase="waiting", waits_on="time")
    check("view (the stored pair): an until item stamped waiting / time reads as waiting on a time", (lambda s: s.state == M.WAITING and s.wait.kind == "time" and s.wait.until == day(3))(M.view(it2, derive(it2), now)))
    it3 = item(until=day(3), phase="waiting", waits_on="relay", wait_event="the vendor")
    check("view: the stored kind of the pair decides the kind, the date stays the until", (lambda s: s.wait.kind == "relay" and s.wait.until == day(3) and s.wait.by_until)(M.view(it3, derive(it3), now)))
    it4 = item(needs=[BACK], wake=day(2), phase="waiting", waits_on="time")
    check("view: a stored waiting pair on an alive reading (the wake) is the legacy wait, by the wake, unchanged", (lambda s: s.state == M.WAITING and s.wait.until == day(2) and not s.wait.by_until)(M.view(it4, derive(it4), now)))
    check("words: a stored until reads 'until', a legacy wake reads 'wake'", "a time (until " + day(3) + ")" in M.words(derive(item(until=day(3)))) and "a time (wake " + day(4) + ")" in M.words(derive(item(wait_kind="time", wake=day(4)))))
    check("words: a relay and the backstop kinds read 'until' beside a stored until, the legacy words beside the old fields",
          f"until {day(2)}" in M.words(rel) and "ask by" not in M.words(rel) and f"ask by {day(2)}" in M.words(derive(item(wait_kind="relay", ask_by=day(2), wait_event="the vendor")))
          and f"; until {day(3)})" in M.words(derive(item(wait_kind="anchor", until=day(3), wait_anchor="https://example.test/x"))) and f"backstop wake {day(3)}" in M.words(derive(item(wait_kind="anchor", wake=day(3), wait_anchor="https://example.test/x")))
          and "the close of" in M.words(derive(item(wait_kind="item", until=day(3), after=["a9"]))) and f"until {day(3)}" not in M.words(derive(item(wait_kind="item", until=day(3), after=["a9"])))      # an after wait names only the close, its backstop stays stored
          and f"; until {day(3)})" in M.words(derive(item(wait_kind="event", until=day(3), wait_event="recycle"))))
    check("check_fields: a given until must be a real date or minute; none given is fine",
          M.check_fields({"until": day(2)}) == [] and M.check_fields({"until": at(2, "09:30")}) == [] and M.check_fields({}) == [] and len(M.check_fields({"until": "2030-02-31"})) == 1
          and len(M.check_fields({"until": "tomorrow"})) == 1 and len(M.check_fields({"until": day(2) + "T25:00"})) == 1 and M.check_fields({"ask_by": day(2)}) == [])
    check("the wait fields that clear when a wait ends list until: WAIT_GROUP, DROP_ON_CLOSE, LIVE_DROP, MODEL_FIELDS",
          "until" in M.WAIT_GROUP and "until" in M.DROP_ON_CLOSE and "until" in WK.LIVE_DROP and "until" in M.MODEL_FIELDS and "until" in WK.WAS_FIELDS)

    # ---- 3. watchers
    UO = item(until=day(-1))["metadata"]; UF = item(until=day(2))["metadata"]; UT = item(until=at(2, "09:30"))["metadata"]
    check("stored_kind: an until-only item reads time; a stored kind stands; none is none", WK.stored_kind(UF) == "time" and WK.stored_kind({"wait_kind": "relay", "until": day(2)}) == "relay" and WK.stored_kind({}) == "" and WK.stored_kind({"wake": day(2)}) == "")
    check("time_epoch / backstop_epoch / next_moment: the until, by the minute when it has one", WK.time_epoch(UT) == ep(at(2, "09:30")) and WK.backstop_epoch(UT) == ep(at(2, "09:30")) and WK.next_moment(UT) == ep(at(2, "09:30")) and WK.time_epoch(UF) == ep(day(2)))
    check("time_epoch: the until wins over a wake, and a verifying item's end date is only the fallback", WK.time_epoch({"until": day(3), "wake": day(1)}) == ep(day(3)) and WK.time_epoch({"state": "verifying", "end": day(2)}) == W.due_epoch(day(2))
          and WK.time_epoch({"state": "verifying", "end": day(2), "until": day(5)}) == ep(day(5)))
    check("can_end / watches: an until-only wait can be ended and is watched", WK.can_end(UF) and WK.watches({"status": "open", "metadata": UF}) and not WK.watches({"status": "completed", "metadata": UF}) and not WK.watches({"status": "open", "metadata": {"needs": [BACK]}}))
    check("due: an until-only wait is due as time once its minute has passed, not before", WK.due({"metadata": UO}, now) == "time" and WK.due({"metadata": UF}, now) == "" and WK.due({"metadata": UT}, ep(at(2, "09:30")) - 1) == "" and WK.due({"metadata": UT}, ep(at(2, "09:30"))) == "time")
    check("due: a turn that failed is left alone for the backoff, and next_moment says when it is looked at again", WK.due({"metadata": {**UO, "watch": {"failed_at": now - 60}}}, now) == ""
          and WK.due({"metadata": {**UO, "watch": {"failed_at": now - WK.BACKOFF - 1}}}, now) == "time" and WK.next_moment({**UO, "watch": {"failed_at": now}}) == now + WK.BACKOFF)
    check("a legacy time wait is read as it was: the wake, no until", WK.time_epoch({"wait_kind": "time", "wake": day(2)}) == ep(day(2)) and WK.due({"metadata": {"wait_kind": "time", "wake": day(-1)}}, now) == "time" and WK.can_end({"wait_kind": "time"}) is False)
    rl, rl_old = {"wait_kind": "relay", "until": day(-1), "wait_event": "the vendor"}, {"wait_kind": "relay", "ask_by": day(-1), "wait_event": "the vendor"}
    check("relay: an until is the ask-by day (can_end, due, next_moment), as an ask_by was", WK.can_end(rl) and WK.due({"metadata": rl}, now) == "relay" and WK.due({"metadata": {**rl, "until": day(2)}}, now) == "" and WK.next_moment({**rl, "until": day(2)}) == ep(day(2))
          and WK.due({"metadata": rl_old}, now) == "relay" and WK.can_end(rl_old) and not WK.can_end({"wait_kind": "relay"}))
    check("relay: the until beats a later ask_by", WK.due({"metadata": {**rl, "ask_by": day(5)}}, now) == "relay" and WK.due({"metadata": {**rl, "until": day(3), "ask_by": day(-2)}}, now) == "")
    an = {"wait_kind": "anchor", "wait_anchor": "https://example.test/x", "until": day(-1)}
    check("anchor: the until is the backstop (can_end by the anchor, due backstop past it, next_moment its minute)", WK.can_end(an) and WK.due({"metadata": an}, now) == "backstop" and WK.due({"metadata": {**an, "until": day(2)}}, now) == "" and WK.next_moment({**an, "until": day(2)}) == ep(day(2))
          and WK.can_end({k: v for k, v in an.items() if k != "until"}) and WK.backstop_epoch({**an, "wake": day(-5), "ask_by": day(-4)}) == ep(day(-1)))
    it_w = {"wait_kind": "item", "after": ["a9"], "until": day(-1)}
    check("item: the last after item closing ends it (item); with one open, the until passed is the backstop; an until alone is enough to end it",
          WK.due({"metadata": it_w}, now, []) == "item" and WK.due({"metadata": it_w}, now, ["a9"]) == "backstop" and WK.due({"metadata": {**it_w, "until": day(2)}}, now, ["a9"]) == ""
          and WK.can_end({"wait_kind": "item", "until": day(2)}) and not WK.can_end({"wait_kind": "item"}) and WK.next_moment({**it_w, "until": day(2)}) == ep(day(2)))
    evw = {"wait_kind": "event", "wait_event": "pr_merged quill/widgets#5"}
    check("event: no end without a backstop; with an until it can end, is due as backstop past it, and next_moment is its minute", not WK.can_end(evw) and WK.can_end({**evw, "until": day(2)}) and WK.due({"metadata": {**evw, "until": day(-1)}}, now) == "backstop"
          and WK.due({"metadata": {**evw, "until": day(2)}}, now) == "" and WK.next_moment({**evw, "until": at(2, "09:30")}) == ep(at(2, "09:30")))
    check("event: the until counts as the backstop an event wait needs, so the gap 'no backstop day' no longer reads", WK.can_end({**evw, "until": day(2)}) and EW.problem(evw["wait_event"]) == "")

    full = {"until": day(2), "wait_kind": "anchor", "wait_anchor": "https://example.test/x", "wait_event": "a notice", "ask_by": day(3), "mover": BACK, "wake": day(1), "hold": True, "hold_set": {"at": 1, "by": "x"},
            "wait_basis": {"text": "t", "wake": day(2)}, "cap_ok": {"wake": day(2), "by": "x", "quote": "ok"}, "after": ["a9"], "needs": [BACK], "mover": BACK, "project": "projects/quill"}
    mm = copy.deepcopy(full); WK.end_wait(mm)
    check("end_wait: until goes with the kind group, the hold, the wake, the basis and the owner's words; the rest stays",
          not any(k in mm for k in ("until", "wait_kind", "wait_anchor", "wait_event", "ask_by", "wake", "hold", "hold_set", "wait_basis", "cap_ok", "after")) and mm["needs"] == [BACK] and mm["project"] == "projects/quill", mm)
    mm = copy.deepcopy(full); WK.turn_alive(mm, BACK, "its until came", now)
    check("turn_alive: the wait ends with its until, the post-wake mover moves the item and the arrival is recorded", "until" not in mm and "wait_kind" not in mm and mm["mover"] == BACK and mm["woke"]["what"] == "its until came")
    mm = copy.deepcopy(full); WK.turn_to_owner(mm, BACK, "Decide: x", [], "its until came", now)
    check("turn_to_owner: the wait's until goes too", "until" not in mm and mm["then"] == BACK and mm["needs"] == ["decision"])
    mm = {"wait_kind": "relay", "until": day(-1), "wait_event": "the vendor", "needs": [BACK]}
    WK.remember(mm, "relay", now); WK.turn_to_owner(mm, BACK, "Decide: x", [], "due", now); WK.restore_wait(mm, day(6), True, now)
    check("restore_wait (an until relay): 'not yet' puts the new date back as the until, not as an ask_by", mm.get("until") == day(6) and "ask_by" not in mm and mm["wait_kind"] == "relay" and WK.due({"metadata": mm}, now) == "", mm)
    mm = {"wait_kind": "relay", "ask_by": day(-1), "wait_event": "the vendor", "needs": [BACK]}
    WK.remember(mm, "relay", now); WK.turn_to_owner(mm, BACK, "Decide: x", [], "due", now); WK.restore_wait(mm, day(6), True, now)
    check("restore_wait (a legacy relay): the new date goes to ask_by as it always did", mm.get("ask_by") == day(6) and "until" not in mm, mm)
    check("what_until: the arrival words", WK.what_until(day(2)) == f"its until {day(2)} came" and WK.what_time(day(2)) == f"its wake {day(2)} came")
    check("world_line: a relay wait's ask-by day is its until", WK.world_line("a1", "s", {"wait_kind": "relay", "until": day(2), "wait_event": "the vendor"}).endswith(f"ask by {day(2)}")
          and WK.world_line("a1", "s", {"wait_kind": "relay", "ask_by": day(3), "wait_event": "the vendor"}).endswith(f"ask by {day(3)}"))

    # ---- 4. states, stall, silence, audit, dated_wait
    parked = item(hold=True, until=day(4), cap_ok={"wake": day(4), "by": "x", "quote": "park it"}, needs=[BACK])
    check("states.derive: a hold with an until and the owner's words for that until is parked, as a wake is", S.derive(parked) == "parked" and S.derive(item(hold=True, until=day(4), needs=[BACK])) == "parked"
          and S.derive(item(until=day(4), needs=[BACK])) == "doing")
    base = lambda **kw: item(state="doing", needs=[BACK], **kw)
    WAITING_TIME = "the board shows it waiting (time)"
    check("stall.not_due: an until-only wait is a wait the board shows, ahead or passed, so the stall pass leaves it alone", ST.not_due(base(until=day(2)), now) == WAITING_TIME and ST.not_due(base(until=day(-1)), now) == WAITING_TIME)
    check("stall.due_at: no date is 0", ST.due_at(base()) == 0.0)
    # silence.reading: an item that waits is not on an agent, whatever its last write; the same item with no date is
    sil = base(until=day(2)); sil["updated"] = sil["state_updated"] = now - 30 * H
    quiet = base(); quiet["updated"] = quiet["state_updated"] = now - 30 * H
    check("silence.reading: an until item is not on an agent; the same item with no date is", SI.reading(sil, BACK, [], now) == "" and SI.reading(quiet, BACK, [], now) == "agent",
          (SI.reading(sil, BACK, [], now), SI.reading(quiet, BACK, [], now)))
    # audit: past its until with no write since
    stale_until = base(until=at(0, "00:00")); stale_wake = base(wake=at(0, "00:00"))
    last = now - 40 * H
    check("check_stale: past its until with no write since is a finding that says until; past its wake says wake, as it did", "past its until (" in AC.check_stale(stale_until, stale_until["metadata"], BACK, lambda i: [], now, last)
          and "past its wake (" in AC.check_stale(stale_wake, stale_wake["metadata"], BACK, lambda i: [], now, last))
    check("check_stale: an until still ahead, or a write since it passed, is no finding", AC.check_stale(base(until=day(2)), base(until=day(2))["metadata"], BACK, lambda i: [], now, last) == ""
          and AC.check_stale(stale_until, stale_until["metadata"], BACK, lambda i: [], now, now - 60) == "")
    fnd, _passes = AC.dates_findings({"a1": {**stale_until, "written_at": last, "written_by": "quill-agent"}, "a2": {**stale_wake, "written_at": last, "written_by": "quill-agent"}, "a3": base(until=day(3))}, {}, now, None)
    check("dates_findings: both the until and the wake item past their date are found, the one ahead is not", len(fnd) == 2 and all("past its" in f["detail"] for f in fnd) and sorted(f["detail"].split()[2] for f in fnd) == ["until", "wake"], fnd)
    held_u = base(hold=True, until=day(3)); dw = DW.held_wait(held_u, now)
    check("dated_wait.held_wait: a hold with an until ahead is a dated wait on it (at = the until as stored)", dw is not None and dw.until == ep(day(3)) and dw.at == day(3) and DW.held_wait(base(hold=True, until=day(-1)), now) is None)
    check("dated_wait.basis_wait: a wait_basis for the very until makes the wait", (lambda d: d is not None and d.until == ep(day(3)))(DW.basis_wait(base(until=day(3), wait_basis={"text": f"vendor ships {day(3)}", "wake": day(3), "by": "x", "at": 1}), now, None))
          and DW.basis_wait(base(until=day(3), wait_basis={"text": f"vendor ships {day(3)}", "wake": day(4), "by": "x", "at": 1}), now, None) is None)

    # ---- 5. the board
    check("home.end_of: the stored until is the end of the wait whatever its kind", HOME.end_of(derive(item(until=at(2, "09:30")))) == at(2, "09:30") and HOME.end_of(rel) == day(2)
          and HOME.end_of(derive(item(wait_kind="anchor", until=day(3), wait_anchor="https://example.test/x"))) == day(3) and HOME.end_of(derive(item(wait_kind="item", until=day(3), after=["a9"]))) == day(3))
    check("home.end_of: the legacy fields end a wait as before", HOME.end_of(derive(item(state="parked", hold=True, wake=day(3), needs=[BACK]))) == day(3) and HOME.end_of(derive(item(wait_kind="relay", ask_by=day(2), wait_event="the vendor"))) == day(2)
          and HOME.end_of(derive(item(wait_kind="anchor", wake=day(3), wait_anchor="https://example.test/x"))) == day(3))
    check("itempage.wait_end_label: 'until' for a stored until of any kind; the legacy words for the old fields",
          IP.wait_end_label(rel.wait) == "until" and IP.wait_end_label(derive(item(until=day(2))).wait) == "until" and IP.wait_end_label(derive(item(wait_kind="anchor", until=day(3), wait_anchor="https://example.test/x")).wait) == "until"
          and IP.wait_end_label(derive(item(wait_kind="relay", ask_by=day(2), wait_event="the vendor")).wait) == "ask by" and IP.wait_end_label(derive(item(wait_kind="anchor", wake=day(3), wait_anchor="https://example.test/x")).wait) == "backstop"
          and IP.wait_end_label(derive(item(state="parked", hold=True, wake=day(3), needs=[BACK])).wait) == "until")
    for label, mod_ in (("web.render", RR), ("web.ui.render", UR)):
        w1 = mod_.wake_of({"metadata": {"until": at(2, "14:30")}}); w2 = mod_.wake_of({"metadata": {"until": day(2)}}); w3 = mod_.wake_of({"metadata": {"wake": at(3, "08:00")}})
        check(f"{label}.wake_of: a stored until first (a minute, or a day), else the wake, else none", isinstance(w1, dt.datetime) and w1.strftime("%H:%M") == "14:30" and w2 == dt.date.fromisoformat(day(2))
              and isinstance(w3, dt.datetime) and w3.strftime("%H:%M") == "08:00" and mod_.wake_of({"metadata": {"until": day(2), "wake": day(5)}}) == w2 and mod_.wake_of({"metadata": {}}) is None
              and mod_.wake_of({"metadata": {"until": "someday", "wake": day(5)}}) is None and mod_.wake_of({"metadata": {"until": "  ", "wake": day(5)}}) == dt.date.fromisoformat(day(5)))
        check(f"{label}.wake_key: sorts an until by its minute, no date last", mod_.wake_key({"metadata": {"until": day(2)}}) < mod_.wake_key({"metadata": {"until": day(3)}}) < mod_.wake_key({"metadata": {}}))
    fmt_it = {**item(until=at(2, "09:30"), needs=[BACK], state="doing"), "metadata": {"project": "projects/quill", "until": at(2, "09:30"), "next": f"{BACK}: do it", "state": "doing", "needs": [BACK]}}
    out = _get_tool._fmt(fmt_it)
    check("get: an `until:` line beside the model line when the item stores one", f"until: {at(2, '09:30')}" in out.splitlines() and "model: waiting on a time (until " in out, out)
    out2 = _get_tool._fmt({**fmt_it, "metadata": {k: v for k, v in fmt_it["metadata"].items() if k != "until"}})
    check("get: no `until:` line when the item stores none", not any(l.startswith("until:") for l in out2.splitlines()), out2)
    bw = item(until=day(3), wait_basis={"text": f"vendor ships {day(3)}", "wake": day(3), "by": "quill-agent", "at": 1.0}, cap_ok={"wake": day(3), "by": "x", "quote": "park it"})
    bw["status"] = "open"
    out3 = _get_tool._fmt(bw)
    check("get: the wait basis and the owner's words are read for the very until", f"for the wake {day(3)} only" in out3 and f"behind the wake {day(3)}" in out3, out3)
    check("the basis and the words are read for the date they were given for only", W.basis_of({"until": day(4), "wait_basis": {"text": f"x {day(3)}", "wake": day(3)}}) == "" and W.basis_of({"wake": day(3), "wait_basis": {"text": f"x {day(3)}", "wake": day(3)}}) == f"x {day(3)}"
          and W.cap_words({"until": day(3), "cap_ok": {"wake": day(3)}}, "wake") and not W.cap_words({"until": day(4), "cap_ok": {"wake": day(3)}}, "wake") and W.words_of({"until": day(3), "cap_ok": {"wake": day(3), "quote": "q"}})["quote"] == "q"
          and W.cap_words({"wake": day(3), "cap_ok": {"wake": day(3)}}, "wake") and W.cap_words({"due": day(3), "cap_ok": {"due": day(3)}}, "due"))

    # ---- 6. the server's own paths: the write refusal, clear_wait, a close, the wake sweep, the recycle release, the arrival text (a store of fixture items)
    import logging
    logging.disable(logging.INFO)
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    def sitem(i, status="open", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status, "updated": now - 10 * DAY,
                                                          "state_updated": now - 10 * DAY, "confirmed": now - 10 * DAY, "metadata": {"owner": U["home-owner"], "project": "projects/quill", "next": f"{BACK}: do it", **meta}}))
        return f"a{i}"
    def srd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def smt(i): return srd(i)["metadata"]

    try:
        gates.gate_model_args({"wait_kind": "time"}, {"wait": True}); msg = ""
    except Exception as e:  # noqa: BLE001
        msg = str(e)
    check("refusal text: clear_wait names the four a caller can pass, never `until` (it is no write field yet)", msg.startswith("Refused: clear_wait drops wait_kind") and "until" not in msg and "does not go with a new wait_kind" in msg, msg)
    _, dropped = gates.gate_model_args({}, {"wait": True})
    check("clear_wait still drops the whole wait group, `until` among it", "until" in dropped and "wait_kind" in dropped, dropped)

    g1 = sitem(901, wait_kind="time", until=day(3), needs=[BACK], mover=BACK)
    _update_svc._update(g1, sender=BACK, clear_wait=True)
    check("clear_wait: the stored until goes with the wait kind", "until" not in smt(901) and "wait_kind" not in smt(901), smt(901))
    g2 = sitem(902, until=day(3), needs=[BACK], mover=BACK)
    _update_svc._update(g2, sender=BACK, clear_wait=True)
    check("clear_wait: an until with no kind (a wait on the date alone) goes too, and the item reads alive", "until" not in smt(902) and M.derive(srd(902), now).state == M.ALIVE, smt(902))
    g3 = sitem(903, until=day(3), needs=[BACK], mover=BACK)
    _update_svc._update(g3, sender=BACK, status="completed", outcome="done", reason="ok", description="- Done")
    check("a close removes the stored until from the item", srd(903)["status"] == "completed" and "until" not in smt(903), smt(903))
    g4 = sitem(904, hold=True, until=day(3), needs=[BACK], mover=BACK)
    _update_svc._update(g4, sender=BACK, clear_hold=True)
    check("clear_hold: the hold and the until it stood on go together", "hold" not in smt(904) and "until" not in smt(904), smt(904))
    g5 = sitem(905, until=day(3), needs=[BACK], mover=BACK)
    _update_svc._update(g5, sender=BACK, clear_wake=True)
    check("clear_wake: the date of the wait goes with it, and the item reads alive", "until" not in smt(905) and M.derive(srd(905), now).state == M.ALIVE, smt(905))

    for kind, extra in (("anchor", {"wait_anchor": "https://example.test/x"}), ("event", {"wait_event": "pr_merged quill/widgets#5"})):
        mm = {"wait_kind": kind, "until": day(-1), "needs": [BACK], **extra}
        WK.remember(mm, "dropit", now); WK.turn_to_owner(mm, BACK, "Decide: x", [], "its until came", now); WK.restore_wait(mm, day(6), True, now)
        check(f"restore_wait ({kind} wait, until backstop): the new date goes back as the until, not as an ask_by", mm.get("until") == day(6) and "ask_by" not in mm and mm["wait_kind"] == kind and WK.due({"metadata": mm}, now) == "", mm)
        mm = {"wait_kind": kind, "ask_by": day(-1), "needs": [BACK], **extra}
        WK.remember(mm, "dropit", now); WK.turn_to_owner(mm, BACK, "Decide: x", [], "its backstop came", now); WK.restore_wait(mm, day(6), True, now)
        check(f"restore_wait ({kind} wait, legacy ask_by backstop): the new date goes to ask_by as before", mm.get("ask_by") == day(6) and "until" not in mm, mm)

    hu, hw, hn = ({"status": "open", "metadata": {"hold": True, **kw}} for kw in ({"until": day(3)}, {"wake": day(3)}, {}))
    check("held_only_for_recycle (both renderers): a hold that stands on an until is not released by a recycle, as one that stands on a wake is not",
          all(not mod_.held_only_for_recycle(hu, []) and not mod_.held_only_for_recycle(hw, []) and mod_.held_only_for_recycle(hn, []) and not mod_.held_only_for_recycle(hn, ["a9"]) for mod_ in (RR, UR)))
    check("recycle_svc._held_only_for_recycle: the same through the server, from the files", not recycle_svc._held_only_for_recycle(hu) and recycle_svc._held_only_for_recycle(hn))
    vf = lambda **kw: {"status": "open", "metadata": {"state": "verifying", "end": day(2), "needs": [BACK], "project": "projects/quill", **kw}}
    check("waits_on_end (both renderers): a verifying item waits on its end date only when it stores no until", all(mod_.waits_on_end(vf()) and not mod_.waits_on_end(vf(until=day(3))) for mod_ in (RR, UR)))

    # the wake park reads an until as the wake
    w4 = sitem(914, until=day(3), needs=[BACK], mover=BACK)
    pk = _wait_fixes_svc._wake_park(w4, now)
    check("_wake_park reads an until as the wake: it gets past 'no wake' to judge the wait", pk["why"] != "not an open item with a wake and no park", pk)
    check("_wake_park: an item with no date at all is still 'no wake'", _wait_fixes_svc._wake_park(sitem(915, needs=[BACK], mover=BACK), now)["why"] == "not an open item with a wake and no park")

    # the arrival text through the server's own turn
    w5 = sitem(921, until=day(-1), needs=[BACK], mover=BACK)
    out = {}
    fired = watching_svc.watch_fire(w5, "time", now, out)
    rows = [r for rs in out.values() for r in rs]
    check("_watch_fire (time): the arrival text says the until, not the wake", fired and rows and all(r[2] == f"its until {day(-1)} came" for r in rows) and "until" not in smt(921), (fired, out, smt(921)))
    w6 = sitem(922, wake=day(-1), wait_kind="time", needs=[BACK], mover=BACK)
    out = {}
    fired = watching_svc.watch_fire(w6, "time", now, out)
    rows = [r for rs in out.values() for r in rs]
    check("_watch_fire (time): a legacy wake still says its wake", fired and rows and all(r[2] == f"its wake {day(-1)} came" for r in rows), (fired, out))
    w7 = sitem(923, wait_kind="relay", until=day(-1), wait_event="the vendor", needs=[BACK], mover=BACK)
    out = {}
    fired = watching_svc.watch_fire(w7, "relay", now, out)
    rows = [r for rs in out.values() for r in rs]
    check("_watch_fire (relay): the item turns to the owner and the arrival text names the until day as the ask-by day", fired and f"its ask-by day {day(-1)} came" in json.dumps(srd(923)) and "until" not in smt(923), (fired, smt(923)))

    # an unparsable until: read as a date that never comes, never an error
    bad = item(until="someday")
    mb = derive(bad)
    check("an unparsable until: the item reads waiting, nothing is due, no reader raises", mb.state == M.WAITING and WK.time_epoch(bad["metadata"]) is None and WK.next_moment(bad["metadata"]) is None and WK.due({"metadata": bad["metadata"]}, now) == ""
          and ST.not_due(item(until="someday", state="doing", needs=[BACK]), now) is not None and AC.check_stale(bad, bad["metadata"], BACK, lambda i: [], now, now - 40 * H) == ""
          and len(M.check_fields({"until": "someday"})) == 1 and W.wake_epoch("someday") is None, (mb.state, WK.time_epoch(bad["metadata"])))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_time_park_conflict():
    """Scenario test for the model-conflict line on an item parked by a wait on a time (stackshot/model/model.py derive, stackshot/service/update.py hold) -- a scratch store and config, no port, no
network, no model call.

The report: an item with a valid time park (wait_kind=time, an until, a wait_basis) beside a stored work state (doing, your-step) listed "model conflict: wait_kind=time on an item whose state is doing,
which is alive: the wait wins ...", and the advice it gave (a bare hold=true with wait_basis) left the line standing.

  1  valid park     a stored state doing, or your-step with a datetime until, beside a time wait with its basis
  2  bare hold      the same after a bare hold=true with wait_basis
  3  real conflict  a time wait with no valid park (no wait_basis, an until past the cap) on a stored alive state keeps its line

    tests/run-suite date_waits    -> exit 0 / 1"""
    import datetime as dt, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
    tmp = _scratch.mkdtemp(prefix="untilwrite-"); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY, HOUR = 86400.0, 3600.0
    ZONE_OFFSET = 4 * HOUR                       # the instance timezone (Asia/Dubai, "timezone" above): UTC+4, no DST
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, status="open", su=None, desc=DESC, **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": desc, "status": status,
                                                           "updated": su, "state_updated": su, "confirmed": su,
                                                           "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
    def mof(g): return _service_store._load(g)["metadata"]
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    mt = lambda i: rd(i)["metadata"]
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.waits import waiting as W, until_write as UW, watchers as WK; from stackshot.model import model as MODEL; from stackshot.service import create as create_svc
    from stackshot.anchors import anchors as _anc
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import update as _wt_update
    _web_publish._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    BACK = "team-back"
    def bupd(i, **kw):
        if kw.get("wake") or kw.get("until") or kw.get("ask_by") or kw.get("wait_kind"): kw.setdefault("wait_reason", "the vendor replies only after that date")
        return _wt_update.stackshot_update(f"a{i}", sender=BACK, **kw)
    local_day = lambda ts: dt.datetime.fromtimestamp(ts + ZONE_OFFSET, dt.timezone.utc).strftime("%Y-%m-%d")
    w = lambda n: local_day(now0 + n * DAY)
    OLD = ("wake", "ask_by", "hold", "hold_set")
    no_old = lambda m: not any(k in m for k in OLD)
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(x in str(e) for x in want), str(e)[:600])



    conflicts = lambda g: list(MODEL.derive(_service_store._load(g)).conflicts)
    LINE = "which is alive: the wait wins"
    has_line = lambda g: any(LINE in c for c in conflicts(g))
    BASIS = lambda day: {"text": "the vendor answers", "wake": day}
    BTXT = lambda day: "the vendor answers after " + day

    # ================================================================ 1. a valid time park beside a stored state: the line stands until the stored state ends
    item(1, state="doing", needs=[BACK], mover=BACK, until=w(5), wait_kind="time", wait_basis=BASIS(w(5)))
    check("1 a stored doing state beside a time park lists the line (the wait wins; the stored state is what the line asks to end)", has_line("a1"), conflicts("a1"))
    item(3, state="your-step", needs=["home-front"], until=w(5) + "T09:00", wait_kind="time", wait_basis=BASIS(w(5)))
    check("1 a stored your-step state beside a time park with a datetime until lists it too", has_line("a3"), conflicts("a3"))

    # ================================================================ 2. the advice works: a bare hold with wait_basis ends the stored state and the line goes
    out = bupd(1, hold=True, wait_basis=BTXT(w(5)))
    check("2 hold=true + wait_basis on a doing item with a time park: the stored state is gone", not mt(1).get("state") and "stored state doing dropped" in out, (mt(1), out[-400:]))
    check("2 …the park stands (time kind, the day, its basis) and the model lists no conflict", mt(1).get("wait_kind") == "time" and W.stored_until(mt(1)) == w(5) and W.basis_of(mt(1)) and not conflicts("a1"), (mt(1), conflicts("a1")))
    item(2, state="your-step", needs=["home-front"], until=w(5) + "T09:00", wait_kind="time")
    try:
        out = bupd(2, hold=True, wait_basis=BTXT(w(5)))
    except Exception as e:
        out = "ERR " + str(e)
    check("2 the same on a your-step item with a datetime until: the stored state is gone and no conflict", not mt(2).get("state") and not conflicts("a2") and mt(2).get("wait_kind") == "time", (mt(2), conflicts("a2"), out[-400:]))
    out = bupd(3, hold=True, wait_basis=BTXT(w(5)))
    check("2 …and with the basis already stored: no conflict", not mt(3).get("state") and not conflicts("a3"), (mt(3), conflicts("a3"), out[-400:]))

    # ================================================================ 3. a park with no stored state lists nothing, and a still-real conflict keeps its line
    item(4, needs=[BACK], mover=BACK, until=w(5), wait_kind="time", wait_basis=BASIS(w(5)))
    check("3 a time park on an item that stores no state (needs name an agent) lists no conflict", not conflicts("a4"), conflicts("a4"))
    item(5, state="doing", needs=[BACK], mover=BACK, until=w(20), wait_kind="time")
    check("3 a time wait with no basis, past the cap, on a stored doing state keeps its line", has_line("a5"), conflicts("a5"))
    item(6, state="doing", needs=[BACK], mover=BACK, wait_kind="time", until=w(5), wait_basis=BASIS(w(5)))
    check("3 a stored doing state with the time park still lists the line when no hold was sent", has_line("a6"), conflicts("a6"))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_park_recipe():
    """Scenario test for the text of a refused time park: a time wait of cap_days or less that carries no words of his is refused, and the refusal (and the update tool's text) must
name every form that works, on one line: a bare until with wait_reason (no wait_kind, no wait_basis), a plain-text said (his sentence verbatim, found in the sender's own transcript),
his answer on the item, and said with the uuid of his typed message. Each form is run against the server here: accepted or refused. Fixture data, no live store, no network.

    tests/run-suite date_waits        → exit 0 / 1"""

    import asyncio, json, os, re, sys, pathlib, tempfile, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles, _midnight
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="waitingtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the wake and the waiting rule, its writes replace next wholesale; the checklist has its own suite: checklist
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone"), 1)}
    _midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
    now0 = time.time()
    DAY = 86400.0
    ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-gone" else {})} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-sparrow", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-stew": "builds it"}, "back_agents": {"team-back": "the back", "home-stew": "builds it"}}}}))   # the keeper is the page's builder home-stew; the page's name line (home-sparrow) is no session to tell: the router rules what is addressed to it
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-stew: builds it\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        # the creator is no one's mover. An item the scenario means to be moved by its first session (what the creator used to be) stores that mover, as the server's start pass does for a live item with none.
        if status == "open" and not any(meta.get(k) for k in ("needs", "state", "wait_kind")):
            meta = {"mover": owner or U["home-owner"], **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                           "updated": su, "state_updated": su, "confirmed": su,
                                                           "metadata": {"owner": owner or U["home-owner"], "project": "projects/alpha", "next": "do the thing", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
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
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import agents as _agents
    from stackshot.service import item_read as _item_read
    from stackshot.service import pane_recovery as _pane_recovery
    from stackshot.service import update as _update_svc
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.core import config as _cfg
    from stackshot.anchors import anchors as _anc
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import runner as runner_svc
    from stackshot.web.tools import brief as _wt_brief
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.audit import audit as _audit_mod
    from stackshot.service import telling
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    real_tell = telling.tell_woken
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((tag, gid, owner, note))
    def wk(offset):                                     # a wake as a session writes it, minute resolution, in the instance timezone
        return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + offset + ZONE_OFFSET))

    from stackshot.core import config as _cfg
    from stackshot.web.tools import update as _wt_update
    STEP = "call the clinic after 08:00 Thu"       # his sentence, as a step of his and as his typed words
    UUID = "11111111-1111-4111-8111-000000000001"
    TR = T / "transcripts" / "-home-x"
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    def entry(uuid, text, kind="human"):
        return json.dumps({"type": "user", "uuid": uuid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now0 - 3600)), "origin": {"kind": kind}, "promptSource": "typed", "message": {"role": "user", "content": text}})
    (TR / f"{U['home-owner']}.jsonl").write_text(entry(UUID, STEP) + "\n" + entry("11111111-1111-4111-8111-000000000002", "relayed " + STEP, kind="peer") + "\n")
    UNTIL = day(2) + "T07:50"                      # the day he named, ahead of the step's 08:00, inside the cap
    assert _cfg.CFG["waiting"]["cap_days"] == 7
    n = [100]
    def fresh(**meta):
        n[0] += 1; item(n[0], su=now0 - DAY, **meta); return f"a{n[0]}"
    def upd(gid, **kw): return _wt_update.stackshot_update(gid, sender="home-owner", **kw)

    # ---- each recipe against the server
    g = fresh(); upd(g, until=UNTIL, wait_reason="check back before the clinic opens")
    check("recipe 1 (accepted): until + wait_reason, no wait_kind, no wait_basis", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
    g = fresh(); upd(g, until=UNTIL, wait_kind="time", said=STEP)
    m = rd(int(g[1:]))["metadata"]
    check("recipe 2 (accepted): wait_kind=time + until + said as plain text, found in the sender's own transcript", wk_(m) == UNTIL and m["said"][-1]["checked"] is True, m)
    g = fresh(answers=[{"ts": now0 - 600, "kind": "comment", "text": STEP, "via": "board"}]); upd(g, until=UNTIL, wait_kind="time")
    check("recipe 3 (accepted): wait_kind=time + until after his answer on the item, no said", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
    g = fresh(); upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": STEP, "msg": UUID, "session": U["home-owner"]}])
    check("recipe 4 (accepted): wait_kind=time + until + said with the uuid of his typed message", wk_(rd(int(g[1:]))["metadata"]) == UNTIL, rd(int(g[1:]))["metadata"])
    g = fresh()
    refused("refused: wait_kind=time + until alone", lambda: upd(g, until=UNTIL, wait_kind="time"), "Refused")
    refused("refused: wait_basis with a date this near (dropped, so no reason)", lambda: upd(g, until=UNTIL, wait_kind="time", wait_basis=f"the clinic opens {day(2)}"), "Refused")
    refused("refused: said with a description in msg, not the uuid", lambda: upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": STEP, "msg": "his message about the clinic"}]), "Refused")
    refused("refused: said naming a relayed message", lambda: upd(g, until=UNTIL, wait_kind="time", said=[{"tag": "Acked-by", "quote": "relayed " + STEP, "msg": "11111111-1111-4111-8111-000000000002"}]), "Refused")
    check("…none of the refused calls stored a date", not wk_(rd(int(g[1:]))["metadata"]), rd(int(g[1:]))["metadata"])

    # ---- the refusal of wait_kind=time + until alone names the whole recipe, on one uncut line
    try:
        upd(g, until=UNTIL, wait_kind="time"); text = ""
    except Exception as e:
        text = str(e)
    mt = re.search(r"Four forms work, in this order: ([^\n]*?)\. (?=[A-Z]|$)", text)
    line = mt.group(1) if mt else ""
    want = ["bare until", "wait_reason", "plain text", "answer on the item", "uuid"]
    check("the refusal has one sentence that lists the forms that work", bool(line), text[:900])
    check("…that one line names all four forms, the bare until form first, then plain-text said, then a board answer, then said with the uuid",
          bool(line) and "\n" not in line and all(w in line for w in want) and [line.index(w) for w in want] == sorted(line.index(w) for w in want), line)
    check("…the line is not cut (it ends with the said=[...] form's closing bracket and holds no ellipsis)", bool(line) and line.rstrip().endswith("}]") and "…" not in line, line[-120:])

    # ---- the tool text says the same
    UPD = (pathlib.Path(STACK) / "stackshot/web/tools/text/update.md").read_text(encoding="utf-8")
    PARK = next((l for l in UPD.split("\n") if "Four forms work, in this order" in l), "")
    want_md = ["bare until with wait_reason", "plain text said", "answer on the item", "uuid"]
    check("update.md: one line names the four forms, bare until first, then plain-text said, then his answer on the item, then said with the uuid",
          bool(PARK) and all(w in PARK for w in want_md) and [PARK.index(w) for w in want_md] == sorted(PARK.index(w) for w in want_md), PARK[:400])
    check("update.md: the plain-text said works from a front agent's own transcript", "a front agent's own included" in PARK)

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": park recipe scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_wait_reason():
    """Scenario test for the reason a wait on a date alone keeps: an update with a bare until (a day inside the wait cap) and a wait_reason stores that reason on the item, `get` shows it as a `wait reason:` line, the board health check reads it as what the wait is for (the item is not listed as parked with nothing behind it), and clearing or replacing the wait clears it. A park with no reason, or made before the reason was stored, stays listed. Fixture data, no live store, no network.

    tests/run-suite date_waits        -> exit 0 / 1"""
    import asyncio, json, os, re, sys, pathlib, tempfile, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles, _midnight
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="waitingtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the wake and the waiting rule, its writes replace next wholesale; the checklist has its own suite: checklist
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone"), 1)}
    _midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
    now0 = time.time()
    DAY = 86400.0
    ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-gone" else {})} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-sparrow", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-stew": "builds it"}, "back_agents": {"team-back": "the back", "home-stew": "builds it"}}}}))   # the keeper is the page's builder home-stew; the page's name line (home-sparrow) is no session to tell: the router rules what is addressed to it
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-stew: builds it\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, **meta):
        su = now0 - 10 * DAY if su is None else su
        # the creator is no one's mover. An item the scenario means to be moved by its first session (what the creator used to be) stores that mover, as the server's start pass does for a live item with none.
        if status == "open" and not any(meta.get(k) for k in ("needs", "state", "wait_kind")):
            meta = {"mover": owner or U["home-owner"], **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                           "updated": su, "state_updated": su, "confirmed": su,
                                                           "metadata": {"owner": owner or U["home-owner"], "project": "projects/alpha", "next": "do the thing", **meta}}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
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
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import agents as _agents
    from stackshot.service import item_read as _item_read
    from stackshot.service import pane_recovery as _pane_recovery
    from stackshot.service import update as _update_svc
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.core import config as _cfg
    from stackshot.anchors import anchors as _anc
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import runner as runner_svc
    from stackshot.web.tools import brief as _wt_brief
    from stackshot.web.tools import complete as _wt_complete
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import get as _wt_get
    from stackshot.web.tools import update as _wt_update
    from stackshot.audit import audit as _audit_mod
    from stackshot.service import telling
    from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
    hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
    wk_ = lambda m: _WT.wake_value(m)
    ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    told = []
    real_tell = telling.tell_woken
    telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((tag, gid, owner, note))
    def wk(offset):                                     # a wake as a session writes it, minute resolution, in the instance timezone
        return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + offset + ZONE_OFFSET))

    from stackshot.core import config as _cfg
    from stackshot.web.tools import update as _wt_update
    STEP = "call the clinic after 08:00 Thu"       # his sentence, as a step of his and as his typed words
    UUID = "11111111-1111-4111-8111-000000000001"
    TR = T / "transcripts" / "-home-x"
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    def entry(uuid, text, kind="human"):
        return json.dumps({"type": "user", "uuid": uuid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now0 - 3600)), "origin": {"kind": kind}, "promptSource": "typed", "message": {"role": "user", "content": text}})
    (TR / f"{U['home-owner']}.jsonl").write_text(entry(UUID, STEP) + "\n" + entry("11111111-1111-4111-8111-000000000002", "relayed " + STEP, kind="peer") + "\n")
    UNTIL = day(2) + "T07:50"                      # the day he named, ahead of the step's 08:00, inside the cap
    assert _cfg.CFG["waiting"]["cap_days"] == 7
    n = [100]
    def fresh(**meta):
        n[0] += 1; item(n[0], su=now0 - DAY, **meta); return f"a{n[0]}"
    def upd(gid, **kw): return _wt_update.stackshot_update(gid, sender="home-owner", **kw)
    from stackshot.health import parked as _parked
    REASON = "check back before the clinic opens"
    STEPLINE = "home-stew: check the clinic's answer"
    def ids(*gs): return {g: {**rd(int(g[1:])), "gid": g} for g in gs}
    def listed(*gs): return dict(_parked.flagged(ids(*gs), time.time(), None, False))
    def got(g): return _wt_get.stackshot_get(g)
    def reason_line(g): return next((l for l in str(got(g)).split("\n") if l.startswith("wait reason:")), "")

    g1 = fresh(next=STEPLINE); upd(g1, until=UNTIL, wait_reason=REASON)
    m1 = rd(int(g1[1:]))["metadata"]
    check("1 the accepted wait_reason is stored on the item, bound to its date", (m1.get("wait_reason") or {}).get("text") == REASON and m1["wait_reason"].get("wake") == UNTIL, m1)
    check("1 get shows it on one `wait reason:` line", reason_line(g1).startswith("wait reason: " + REASON), reason_line(g1))
    check("1 the board health check does not list the park as one with nothing behind it", g1 not in listed(g1), listed(g1))

    g2 = fresh(next=STEPLINE, until=UNTIL, wait_kind="time", hold=True)       # parked earlier: a date and no stored reason
    check("2 a park with no stored reason is still listed", g2 in listed(g2) and "nothing on it says what it waits for" in listed(g2)[g2], listed(g2))
    check("2 get has no reason line for it", not reason_line(g2), reason_line(g2))

    upd(g1, clear_wait=True)
    m1 = rd(int(g1[1:]))["metadata"]
    check("3 clearing the wait clears the reason", "wait_reason" not in m1 and not reason_line(g1), m1)

    g3 = fresh(next=STEPLINE); upd(g3, until=UNTIL, wait_reason=REASON); upd(g3, until=day(1) + "T07:50", wait_reason="check the second window")
    check("4 a new date with a new reason replaces it", (rd(int(g3[1:]))["metadata"].get("wait_reason") or {}).get("text") == "check the second window" and reason_line(g3).startswith("wait reason: check the second window"), rd(int(g3[1:]))["metadata"])
    upd(g3, until=day(3) + "T09:50", wait_reason="", next="home-stew: look at the second window")
    check("4 a later date written with no reason leaves no reason of the old date", not reason_line(g3) and g3 in listed(g3), (reason_line(g3), listed(g3)))

    g4 = fresh(next=STEPLINE); upd(g4, until=UNTIL, wait_reason=REASON); upd(g4, clear_hold=True)
    check("5 clear_hold clears the reason", "wait_reason" not in rd(int(g4[1:]))["metadata"], rd(int(g4[1:]))["metadata"])
    g5 = fresh(next=STEPLINE); upd(g5, until=UNTIL, wait_reason=REASON)
    upd(g5, contact="home-front")
    check("6 a write that leaves the wait alone keeps the reason", reason_line(g5).startswith("wait reason: " + REASON), reason_line(g5))

    check("7 no reason is stored when no wait_reason came", "wait_reason" not in rd(int(fresh(until=UNTIL, wait_kind="time", said=STEP)[1:]))["metadata"])

    from stackshot.model.ids import _norm_id
    def made(g): return json.loads(next(T.glob(f"store/*/{_norm_id(g)[1:]}.json")).read_text())["metadata"]
    def mk(**kw):      # the create tool, a new item with a bare until
        out = _wt_create.stackshot_create(f"[home] new item {len(ran)}", "- Goal: a thing\n- It lives here\n- Done when done", "projects/alpha", sender="home-owner", **kw)
        return re.search(r"created (\S+) ", out).group(1)
    for label, kw in (("parked for the builder", {}), ("kept by its mover, a check-in", {"mover": "home-owner"})):
        c = mk(next=STEPLINE if not kw else "home-owner: check the clinic's answer", until=UNTIL, wait_reason=REASON, **kw)
        mc = made(c)
        check(f"10 create ({label}) stores the reason, bound to its date", mc.get("wait_reason") == {"text": REASON, "wake": UNTIL}, mc)
        check(f"10 create ({label}): get shows the `wait reason:` line", reason_line(c).startswith("wait reason: " + REASON), reason_line(c))
    c = mk(next=STEPLINE, until=day(2), after=[g1], wait_reason=REASON)
    check("10 create of a wait that is not on a date alone stores no reason, as update stores none", "wait_reason" not in made(c), made(c))

    # ---- every place a wait ends or an item closes drops the reason, through the real entry points
    from stackshot.service import wakes as _wakes, checks as _checks, wait_gates as _wait_gates
    from stackshot.waits import watchers as _watchers
    PAST = day(-2) + "T07:50"
    def stored(i): return {"text": REASON, "wake": PAST}
    def has(i): return "wait_reason" in rd(i)["metadata"]
    item(201, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(201))                       # a wait on its date alone, its date past: the watchers end it
    item(202, su=now0 - 5 * DAY, wake=PAST, wait_reason=stored(202))                         # a wake that is only a backstop, its day past: the wake pass ends it
    check("8 setup: both items carry the reason before the pass", has(201) and has(202), (rd(201)["metadata"], rd(202)["metadata"]))
    _wakes.wake_pass()
    check("8 the wake pass ends a wait on a date alone (watchers' end_date) and leaves no reason", not has(201), rd(201)["metadata"])
    check("8 the wake pass drops a backstop wake and leaves no reason", not has(202), rd(202)["metadata"])
    m_live = {"wake": PAST, "hold": True, "wait_reason": stored(0)}; _watchers.end_wait(m_live)
    check("8 a watcher's end of wait (end_wait, LIVE_DROP) leaves no reason", "wait_reason" not in m_live, m_live)
    m_date = {"until": PAST, "wait_reason": stored(0)}; _watchers.end_date(m_date, "its day came", "home-owner", time.time())
    check("8 a date's end (end_date, DATE_DROP) leaves no reason", "wait_reason" not in m_date, m_date)
    item(203, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(203), after=["a204"]); item(204, status="completed", su=now0 - 5 * DAY)
    _wakes.release_after("a204", "done", "", "home-owner")
    check("8 the close of an item it waited after ends that wait and leaves no reason", not has(203), rd(203)["metadata"])
    item(205, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(205)); item(206, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(206))
    _checks.check_close("a205", rd(205), "a done check", time.time())
    check("9 the server's close on a done check leaves no reason", rd(205)["status"] == "completed" and not has(205), rd(205)["metadata"])
    it206 = rd(206); _wait_gates._watch_close(it206, "dropped on his answer", time.time())
    check("9 the close on his drop answer to a watcher ask leaves no reason", it206["status"] == "completed" and "wait_reason" not in it206["metadata"], it206["metadata"])

    print(f"wait_reason: {len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "date_waits", [("until", part_until, []), ("time_park_conflict", part_time_park_conflict, []), ("park_recipe", part_park_recipe, []), ("wait_reason", part_wait_reason, [])])
