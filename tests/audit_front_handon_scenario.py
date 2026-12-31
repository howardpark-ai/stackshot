"""Scenario tests for what the audit does with an idle front agent's own step, in two parts that each run in a process of their own (the second formerly the suite audit_front_pickup): the hand-on to a free background agent of its project (part `handon`), and the turn started for the front agent itself when that does not apply (part `pickup`). Fixture items in a temporary store, a fake clock, the fleet's agent-state snapshot passed in as the audit reads it, the owner's presence as the prompt stamps say it, no network, no model call, no message really sent. The two parts set up the same instance with their own fleet (the set-up is written once below) and change module state of the code under test, so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails.

Part `handon` - Scenario: the hand-on of an idle front agent's own step to a free background agent of its project (audit/front_handon.py, run by audit_ticks._front_handon_tick), and the pick-up (audit/front_pickup.py) as its fallback.

  1.  the probe: an idle front agent, an open step of its own, the owner not in that conversation, a free builder: the item is handed to it (mover, stored mover, needs with the front agent behind it, contact, the hand-off
      record, one History line, the guard stamp, one hand-off notice to the builder and nobody else)
  2.  which agent: the builder-mandate one first, then the others; one in a turn or moving another open item is not free; two items go to two agents; the third is the pick-up's
  3.  no one free (in a turn, unknown, unread, absent, no pane, a stale or missing snapshot) or no background agent at all: nothing is handed, the pick-up starts the front agent's turn
  4.  what is never handed on: the owner's step, another session's step, no step, every wait, a closed item, a front agent that is not idle, a mover that is no front agent of the item's project, under 45 minutes of quiet
  5.  the owner in that conversation (a fresh stamp, a future stamp, a partial or unreadable index, an unreadable stamp folder, a presence test that raises): nothing (a folder nothing has made yet is no stamps)
  6.  one action per item per tick: a failed hand-on does not start the turn either; the audit tick's order; the real tick end to end
  7.  no loop, once a day: a handed item is not handed again; a hand-back inside 24 hours is not handed on again
  8.  a write that fails leaves the item as it was, no mark, nobody told
  9.  the cap of three a tick
  10. reads that fail: the snapshot, the role map, the presence reader, the fleet index, one item, the background-agent lookup
  11. the switches: hourly line, idle hand-over, read-only, paused, agent mode
  12. the idle hand-over's and the busy tell's items are theirs
  13. the writer: the old mover stays named only with `keep_frm`
  14. the rules above fail once the code that holds them is reverted (free test, idle-and-fresh, own step, owner present, partial index)

Part `pickup` - Scenario test for the turn started for an idle front agent with an open step of its own (audit/front_pickup.py, service/audit_ticks._front_pickup_tick, run from the ten-minute audit tick after the idle hand-over and before the
busy-stretch tell; it rides `[audit] hourly_line`). Fixture items in a temporary store, a fake clock (the tick is given its `now`), the fleet's agent-state snapshot passed in as the audit reads it, the owner's presence as the
prompt stamps say it, no network, no model call, no message really sent: every notice goes to a stand-in for `tell_woken` that records it and answers as a delivery would.

  1  the probe: an item an idle front agent moves, whose first open step is its own, quiet for 45 minutes, gets ONE line to that agent (the item, its open step, no reply owed, the tag that makes a turn), the item is not written, the record
     `<state>/front-pickup.json` holds the mark and no temporary file is left; 44 minutes of quiet starts nothing, 45 does
  2  once an hour: a tick 10 minutes later and one 59 minutes later start nothing, the one an hour on starts it again
  3  the owner in the conversation: a fresh last-prompt time for that pane (found by its session id in the fleet's index) starts nothing, an old one does, another pane's last-prompt time does not matter; a stamp folder or an index that cannot be read starts nothing
  4  a waiting item starts nothing: a hold (dated or not), an until, an open after, an anchor wait, a relay, a parked item, an item that waits on a decision, the owner's move, a closed item
  5  whose step: the owner's step first, a step naming nobody, another session's step, the owner's step before the agent's own; the agent's own steps first and another's behind them start it and the line names the leading run only (three, then a count),
     a bare sub-step is no step, an item with no steps starts nothing
  6  the agent state: busy, unknown, unread, missing from the snapshot, a snapshot 16 minutes old, one dated ahead, none at all start nothing; a fresh idle one starts it
  7  who: a background agent's own step stays with the idle hand-over (nothing sent here, the hand-over still finds the item); a front agent of another project, a keeper that is no front agent of its own project, a name no page lists
  8  a failed delivery sets no mark: the record is taken back, the next tick tries again; a send that raises, a stand-in that returns no thread, a record that cannot be written
  9  the cap: `MAX_TURNS_PER_TICK` turns in a tick, one turn per agent, the rest on the next tick
  10 reads that fail start nothing and say so once: a torn or foreign record (set aside, the next tick starts a clean one), a snapshot, the roles, the presence reader, one item that cannot be read among others
  11 one action per item per tick: the busy-stretch tell wins (and the item is not nudged again within the hour), the idle hand-over wins, a different item is not held back by either
  12 the record: pruned of closed items and old marks, a mark dated ahead beyond the hour is torn, one within it blocks, written whole
  13 the tick: it stands still with the hourly line off, in a read-only copy, with the board paused, in agent mode; `_silence_tick` runs it after the idle hand-over and before the busy tell, and one that fails stops nothing; the probe end to end
  15 the re-read before the send (an item closed, reassigned, held or written to between the pick and the send is not told and gets no mark) and the state half of the idle test (pane word `idle`, state `busy`: nothing is started), each shown to fail once its rule is reverted

    tests/run-suite audit_front_handon        -> exit 0 / 1"""
import io, json, logging, os, pathlib, re, subprocess, sys, threading, time
import _env
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share
def _front_fixture(prefix, NAMES, pages):
    """The instance of the front agents' ticks: a temporary config and store with the audit on, an isolated HOME, the fleet of `NAMES`, the project pages of `pages` ({key: (session, {agent: role})}),
    and the check recorder. Returns (tmp, T, U, now0, DESC, MIN, H, ran, fails, check)."""
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    _env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False, home=True)   # never the host's transcripts
    (T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: never the host's pane registry
    for d in ("store/a", "fleet/a", "state/prompts", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = float(int(time.time()))
    if min((now0 + 4 * 3600) % 86400, 86400 - (now0 + 4 * 3600) % 86400) < 4000: now0 -= 7200      # not near a local midnight: the times in the lines stay on one day
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {k: {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": s, "status": "active", "board": [], "board_open": 0,
                                                                      "agents": ag, "back_agents": {n: m for n, m in ag.items() if not n.endswith("-main")}} for k, (s, ag) in pages.items()}}))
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
    return tmp, T, U, now0, DESC, MIN, H, ran, fails, check

def _front_kit(T, U, now0, DESC, MIN):
    """The stand-ins and helpers of the front agents' ticks, set after the code under test is imported: the notices the server is asked to send (`sent`) and what the stand-in answers (`outcome`),
    an open doing item on a mover (`put`), its reads, the folders of the pick-up's mark and the owner's prompt stamps, `wipe` and `at`.
    Returns (sent, outcome, fake_tell, put, rd, mt, marks_file, stamps_dir, wipe, at)."""
    import threading
    from stackshot.service import handoff as handoff_svc
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    _env.no_publish()
    _env.no_owing_note()
    _fleet_sessions_registry._sessions_index = lambda: {u: {"name": n} for n, u in U.items()}      # the fleet's index: a pane's session id -> its name (the prompt stamps are named by the id)
    _cfg.CFG["audit"]["pattern_review"] = "off"
    _cfg.CFG["audit"]["mode"] = "script"
    sent = []                                                          # every notice the server was asked to send: (items, recipient's id, text, tag)
    outcome = {"ok": True, "none": False, "raise": False}              # what the stand-in for tell_woken does: delivers, fails to deliver, returns no thread, raises
    def fake_tell(gid, owner, note, tag="wake", result=None):
        sent.append((gid, owner, note, tag))
        if outcome["raise"]: raise OSError("push is down")
        if outcome["none"]: return None
        if result is not None: result.update(ok=outcome["ok"], why="" if outcome["ok"] else "the pane is gone")
        th = threading.Thread(target=lambda: None); th.start()
        return th
    _env.notices(fake_tell)
    handoff_svc.handoff_pane = lambda who, idx=None: ""

    def put(i, mover="a-main", status="open", act=60, project="projects/alpha", log=None, nxt=None, **meta):
        """An open doing item on `mover`; its last real activity was `act` minutes before now0. `nxt` is its next text (the steps), by default one step of the mover's own. `log` = [(minutes after the activity, kind)] of audit lines, kind idle | pane."""
        base = {"owner": U["a-main"], "project": project, "next": f"{mover}: do the thing" if nxt is None else nxt, "state": "doing", "needs": [mover], "mover": mover}
        base.update(meta)
        at_ = now0 - act * MIN
        if log is not None:
            base["hourly_audit"] = {"log": [{"at": at_ + m * MIN, "text": "Audit 10:00: " + ("idle, nothing verified" if k == "idle" else "verified the mover's pane is in a turn (live state only, nothing recorded on the item)"),
                                             "kind": "audit_idle" if k == "idle" else "audit", **({"pane_only": True} if k == "pane" else {})} for m, k in log]}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 2 * MIN, "state_updated": at_, "confirmed": now0 - 2 * MIN,
                                                           "activity": at_, "written_at": at_, "written_by": mover, "metadata": base}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def marks_file(): return T / "state/front-pickup.json"
    def stamps_dir(): return T / "state/prompts"
    def wipe():
        for p_ in (T / "store/a").glob("*.json"): p_.unlink()
        for p_ in stamps_dir().glob("*"): p_.unlink()
        for p_ in (T / "state").glob("*front-pickup*"): p_.unlink()
        sent.clear(); (T / "store/anchors.json").write_text("{}"); outcome.update(ok=True, none=False, raise_=False, raise_x=False); outcome["raise"] = False
        for k in ("hourly_line", "hand_idle", "busy_tell"): _cfg.CFG["audit"].pop(k, None)
        _cfg.CFG["audit"]["mode"] = "script"
    def at(m): return now0 + m * MIN
    return sent, outcome, fake_tell, put, rd, mt, marks_file, stamps_dir, wipe, at



# ================================================================ part handon
def part_handon():
    import io, json, os, re, sys, pathlib, time, logging, threading
    FRONTS = ("a-main", "b-main", "c-main", "d-main", "e-main")
    NAMES = (*FRONTS, "a-keep", "b-keep", "c-keep", "d-keep", "e-keep", "a-back", "b-back", "c-back", "d-back", "a-aide", "b-aide", "c-aide", "d-aide", "ghost")
    pages = {f"projects/{p}": (f"{p}-keep", {f"{p}-main": "the front", f"{p}-back": "builds, merges and releases the code", f"{p}-aide": "reviews designs"}) for p in "abcd"}
    pages = {k.replace("projects/a", "projects/alpha").replace("projects/b", "projects/beta").replace("projects/c", "projects/gamma").replace("projects/d", "projects/delta"): v for k, v in pages.items()}
    PROJ = {"a": "projects/alpha", "b": "projects/beta", "c": "projects/gamma", "d": "projects/delta", "e": "projects/epsilon"}
    pages["projects/epsilon"] = ("e-keep", {"e-main": "the front"})      # a project with no background agent of its own
    tmp, T, U, now0, DESC, MIN, H, ran, fails, check = _front_fixture("fronthandon-", NAMES, pages)
    from stackshot.web import server, wiring
    from stackshot.service import audit_ticks as audit_ticks_svc
    from stackshot.service import agent_state as agent_state_svc
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import telling
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import readonly as _ro
    from stackshot.core import config as _cfg
    from stackshot.web.tools import text as _web_tools_text
    from stackshot.web import publish as _web_publish
    from stackshot.audit import front_pickup as FP, front_handon as FH, hourly as HR, hand_idle as HI, busy_tell as BT, agent_state as AS
    from stackshot.waits import handoff as HO, stall as ST
    from stackshot.service import writes as _writes_svc, front_turn as _front_turn_svc
    from stackshot.tools import next_report as NR
    sent, outcome, fake_tell, put, rd, mt, marks_file, stamps_dir, wipe, at = _front_kit(T, U, now0, DESC, MIN)
    PANES = {"idle": ("idle", "idle"), "busy": ("busy", "turn"), "unknown": ("unknown", ""), "unread": ("unknown", ""), "shell": ("idle", "shell"), "sleeping": ("idle", "sleeping"), "busy_pane_idle": ("busy", "idle")}
    def snap(t, states=None, age=0.0):
        """The fleet's agent-state snapshot as the route stores it: every agent idle unless `states` says otherwise ({name: idle | busy | unread | unknown | shell | sleeping | None for absent})."""
        st = {n: "idle" for n in NAMES if n != "ghost"}; st.update(states or {})
        ag = {n: {"state": PANES[s][0], "since": t - H, "why": "", "pane": PANES[s][1], "read": s != "unread", "subagents": []} for n, s in st.items() if s is not None}
        return {"schema": 1, "written": t - age, "agents": ag}
    NOT_THERE = lambda who: False
    def both_busy(**kw): return {"a-back": "busy", "a-aide": "busy", **kw}
    def th(m=0, states=None, age=0.0, snap_=None, present=NOT_THERE, **kw):
        """One tick of the front hand-on `m` minutes after now0, the snapshot as `snap` builds it; `present` None reads the owner's prompt stamps as the server does. → the ids handed on."""
        t = at(m)
        return audit_ticks_svc._front_handon_tick(now=t, snap=snap(t, states, age) if snap_ is None else snap_, present=present, **kw)
    def tick2(m=0, states=None, age=0.0, snap_=None, present=NOT_THERE, dead=None, **kw):
        """The two passes as the audit tick runs them, one after the other with the hand-on's `acted` given to the pick-up as its `skip`. → (the ids handed on, the ids a turn was started for)."""
        t = at(m); s = snap(t, states, age) if snap_ is None else snap_; acted = set()
        h = audit_ticks_svc._front_handon_tick(now=t, snap=s, present=present, acted=acted, **({"dead": dead} if dead else {}), **kw)
        p = audit_ticks_svc._front_pickup_tick(now=t, snap=s, present=present, skip=acted, **kw)
        return h, p
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()
        @property
        def pickup_lines(self): return [l for l in self.buf.getvalue().splitlines() if "front pick-up" in l and "told of its own step" not in l]
        @property
        def handon_lines(self): return [l for l in self.buf.getvalue().splitlines() if "front hand-on" in l]
    def marks(): return FP.read_marks() if marks_file().exists() else {}
    def stamp(name, minutes_ago, m=0): (stamps_dir() / U[name]).write_text(f"{at(m) - minutes_ago * MIN}\n")
    def to(name): return [x for x in sent if x[1] == U[name]]
    def hist(i): return [e["text"] for e in ST.log_of(mt(i))]
    def mover_of(i): return (mt(i).get("needs") or [""])[0]
    def untouched(i, before): return rd(i) == before
    def mutated(patches, probe):
        """Run `probe` with each (object, name, value) of `patches` replaced, restoring them after. → the probe's answer."""
        old = [(o, n, getattr(o, n)) for o, n, _v in patches]
        for o, n, v in patches: setattr(o, n, v)
        try: return probe()
        finally:
            for o, n, v in old: setattr(o, n, v)
    def rule(name, probe, patches):
        """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
        for o_, n_, _v in patches: getattr(o_, n_)       # a patch of a name that is gone must fail here, not read as a reverted rule
        try: held = probe()
        except Exception as e_: held = f"raised {e_!r}"
        check(name, held is True, held)
        try: broke = mutated(patches, probe)
        except Exception as e_: broke = f"raised {e_!r}"
        check(name + " [mutated: the check fails]", broke is not True, broke)
    real_index = _fleet_sessions_registry._sessions_index
    real_exec = handoff_svc.handoff_exec
    real_pickup, real_handon = audit_ticks_svc._front_pickup_tick, audit_ticks_svc._front_handon_tick

    # ================================================================ 1. the probe
    check("1 the constants: the hand-on rides the pick-up's own test, the hand-over's own 24-hour guard and its cap of three a tick", FH._fp.eligible is FP.eligible and HI.DAY == 24 * 3600.0 and HI.MAX_PER_TICK == 3 and FP.QUIET == 45 * MIN)
    wipe(); put(1, act=60, contact="a-main"); before = rd(1)
    h1, p1 = tick2(0)
    m = mt(1); r = HO.record_of(rd(1))
    check("1 the probe: an idle front agent's item with a step of its own, a free builder: it is handed on, and the pick-up starts nothing for it", h1 == ["a1"] and p1 == [], (h1, p1))
    check("1 the builder is the mover: it heads needs, the stored mover follows, and the front agent stays named in needs behind it (it hears of the item)", m.get("needs") == ["a-back", "a-main"] and m.get("mover") == "a-back", (m.get("needs"), m.get("mover")))
    check("1 the item's contact is the front agent, as it was", m.get("contact") == "a-main" and before["metadata"].get("contact") == "a-main")
    check("1 the hand-off record names the builder, made by the server, with the reason and the mover it left", bool(r) and r.get("to") == "a-back" and FH.WHY in str(r.get("reason")) and "a-main" in str(r.get("redirected_from") or r.get("tried") or ""), r)
    check("1 ONE History line says why and names the mover it left", hist(1) == [f"handed to a-back: {FH.WHY} (it was with a-main)"], hist(1))
    check("1 the hand-over's own guard is stamped (metadata.hand_idle: when, from, to)", m.get("hand_idle") == {"handed_at": at(0), "from": "a-main", "to": "a-back"}, m.get("hand_idle"))
    check("1 the steps are not rewritten (the front-step rule rewords them to the new mover later) and nothing else of the item changed", m.get("next") == before["metadata"]["next"] and rd(1)["status"] == "open" and rd(1)["description"] == before["description"] and m.get("state") == "doing", m.get("next"))
    check("1 the builder is told once, by the hand-off notice, with the reason; the front agent, the owner and everyone else are told nothing", len(sent) == 1 and len(to("a-back")) == 1 and to("a-back")[0][3] == "handoff" and FH.WHY in to("a-back")[0][2], sent)
    check("1 no pick-up mark is made for it", marks() == {})
    check("1 the idle hand-over leaves it alone from then on (its 24-hour guard is the hand-on's)", HI.handed_recently(mt(1), at(1)) and HI.due(NR.load_all(None), "a1", at(1), lambda w, p: telling.front_keeper(w, p)[0]) is None)

    # ================================================================ 2. which background agent
    wipe(); put(1, act=60)
    check("2 two free (the builder a-back, and a-aide, a reviewer whose name sorts first): the one whose mandate builds", th(0) == ["a1"] and mover_of(1) == "a-back" and mt(1)["hand_idle"]["to"] == "a-back")
    wipe(); put(1, act=60)
    check("2 the builder in a turn: the next free one", th(0, {"a-back": "busy"}) == ["a1"] and mover_of(1) == "a-aide" and len(to("a-aide")) == 1)
    wipe(); put(1, act=60); put(2, mover="a-back", act=5, nxt="a-back: build it")
    check("2 the builder moves another open item (idle pane or not): it is not free, the next one is", th(0) == ["a1"] and mover_of(1) == "a-aide")
    wipe(); put(1, act=60)
    check("2 a name known to have no pane is not free", th(0, dead=lambda who: "a retired session, its pane gone" if who == "a-back" else "") == ["a1"] and mover_of(1) == "a-aide")
    wipe(); put(1, act=60); put(2, act=60, nxt="a-main: another thing")
    check("2 two items of the front agent: each goes to its own free agent (a builder that took one is no longer free), the first to the builder", th(0) == ["a1", "a2"] and mover_of(1) == "a-back" and mover_of(2) == "a-aide", (mover_of(1), mover_of(2)))
    wipe(); put(1, act=60); put(2, act=60, nxt="a-main: another thing"); put(3, act=60, nxt="a-main: and a third")
    got = tick2(0)
    check("2 a third item with none left free is the pick-up's, and the two handed are not picked up", got == (["a1", "a2"], ["a3"]) and [x[3] for x in to("a-main")] == ["stall"] and mover_of(3) == "a-main", (got, sent))
    wipe(); put(1, act=60)
    check("2 another project's idle builder is never a candidate: with the project's own both in a turn nothing is handed and the pick-up has it", tick2(0, both_busy()) == ([], ["a1"]) and mover_of(1) == "a-main")

    # ================================================================ 3. no one free: the pick-up
    none_free = [("both in a turn", both_busy()), ("both state unknown and unread", {"a-back": "unknown", "a-aide": "unread"}), ("both absent from the snapshot", {"a-back": None, "a-aide": None})]
    for label, st_ in none_free:
        wipe(); put(1, act=60); before = rd(1)
        got = tick2(0, st_)
        check(f"3 {label}: nothing is handed, the item is not written, and the pick-up starts the front agent's turn", got == ([], ["a1"]) and untouched(1, before) and len(sent) == 1 and sent[0][1] == U["a-main"] and sent[0][3] == "stall" and marks() == {"a1": at(0)}, (got, sent))
    wipe(); put(1, act=60)
    check("3 a background agent whose snapshot state is idle is free whatever its pane word (shell, sleeping), as the idle hand-over reads it", th(0, {"a-back": "shell", "a-aide": "sleeping"}) == ["a1"] and mover_of(1) == "a-back")
    wipe(); put(1, act=60); before = rd(1)
    got = tick2(0, dead=lambda who: "no pane of it is in the heartbeat")
    check("3 both names known to have no pane: nothing is handed, the pick-up has it", got == ([], ["a1"]) and untouched(1, before))
    wipe(); put(1, mover="e-main", project="projects/epsilon", act=60, nxt="e-main: ship it"); before = rd(1)
    got = tick2(0)
    check("3 a project with no background agent of its own: nothing is handed, the pick-up has it", got == ([], ["a1"]) and untouched(1, before) and sent[0][1] == U["e-main"], (got, sent))
    wipe(); put(1, act=60)
    check("3 a snapshot more than 15 minutes old reads every agent unknown: nothing is handed and nothing is started", tick2(0, age=16 * MIN) == ([], []) and sent == [])
    wipe(); put(1, act=60)
    check("3 no snapshot at all: nothing", tick2(0, snap_={}) == ([], []) and sent == [])
    wipe(); put(1, act=60); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a1": at(-5)}}))
    check("3 a pick-up mark of the last hour does not hold the hand-on back (an hour of nudging that did nothing, the item goes on)", th(0) == ["a1"] and mover_of(1) == "a-back")

    # ================================================================ 4. what is never handed on
    def stays(label, extra=None, states=None, **put_kw):
        wipe(); put(1, **{"act": 120, **put_kw}); before = rd(1)
        got = th(0, states)
        ok = got == [] and untouched(1, before) and not to("a-back") and not to("a-aide")
        check(f"4 {label}: nothing is handed", ok, (got, sent))
    stays("the owner's step first", nxt="Oliver: approve it")
    stays("a step that names nobody (his, as the model reads it)", nxt="approve it")
    stays("another session's step first", nxt="a-aide: look at it")
    stays("the owner's step before the agent's own", nxt="Oliver: approve it\na-main: then ship it")
    stays("another session's step before the agent's own", nxt="a-aide: look\na-main: then ship it")
    stays("no step at all", nxt="")
    future_day = time.strftime("%Y-%m-%d", time.gmtime(now0 + 40 * 86400))
    future_at = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 40 * 86400))
    for label, extra in [("a hold with no date", dict(hold=True)), ("a hold until a dated wake", dict(hold=True, wake=future_at)), ("an until", dict(until=future_day)), ("an anchor wait", dict(wait_kind="anchor", wait_anchor="https://example.invalid/pr/1", until=future_day)),
                         ("a relay wait", dict(wait_kind="relay")), ("a parked item", dict(state="parked", hold=True, wake=future_at)), ("a wait on a decision", dict(state="your-call", needs=["decision"], ask="pick one")),
                         ("the owner as the mover", dict(mover="Oliver", state="your-step"))]:
        stays(label, **extra)
    wipe(); put(2, act=1); put(1, act=120, state="blocked", supplies="its output", after=["a2"]); before = rd(1)
    check("4 an item behind an open one (after): nothing is handed", th(0) == [] and untouched(1, before))
    stays("a closed item", status="completed", outcome="done")
    stays("the front agent in a turn", states={"a-main": "busy"})
    stays("the front agent's state unknown", states={"a-main": "unknown"})
    stays("the front agent's state not read", states={"a-main": "unread"})
    stays("the front agent missing from the snapshot", states={"a-main": None})
    stays("the front agent's pane reading shell (a line to it is queued, not a turn)", states={"a-main": "shell"})
    stays("the front agent's pane reading sleeping", states={"a-main": "sleeping"})
    stays("a background agent's own step (not this rule's: a front agent's only)", mover="a-back", nxt="a-back: build it")
    stays("the project's keeper, which is no front agent of it", mover="a-keep", nxt="a-keep: ship it", states={"a-keep": "idle"})
    stays("a name no page lists", mover="ghost", nxt="ghost: ship it", states={"ghost": "idle"})
    stays("a front agent of another project than the item's", mover="b-main", nxt="b-main: ship it")
    stays("44 minutes of quiet (the first hourly line's own threshold is 45)", act=44)
    wipe(); put(1, act=45)
    check("4 …45 minutes are enough (the control)", th(0) == ["a1"] and mover_of(1) == "a-back")
    wipe(); put(1, act=120)
    check("4 the same item with none of those is handed on (the control)", th(0) == ["a1"] and mover_of(1) == "a-back")
    wipe(); put(1, act=120, nxt="a-main: first thing\nOliver: approve\na-main: last thing")
    check("4 the agent's own steps first and the owner's behind them: handed on (the steps stay as they were)", th(0) == ["a1"] and mt(1)["next"] == "a-main: first thing\nOliver: approve\na-main: last thing")

    # ================================================================ 5. the owner in that conversation
    wipe(); put(1, act=120); stamp("a-main", 5); before = rd(1)
    check("5 his last prompt in that pane 5 minutes ago (found by the pane's session id in the fleet's index): nothing is handed, nothing is started", tick2(0, present=None) == ([], []) and untouched(1, before) and sent == [])
    stamp("a-main", telling.presence_minutes() + 1)
    check("5 …older than the presence window: handed", th(1, present=None) == ["a1"])
    wipe(); put(1, act=120); stamp("b-main", 2)
    check("5 a fresh stamp of another pane does not matter", th(0, present=None) == ["a1"])
    wipe(); put(1, act=120); stamp("a-main", -1)
    check("5 a stamp dated a minute ahead of the clock is the owner just now: present", th(0, present=None) == [] and sent == [])
    wipe(); put(1, act=120); stamp("a-main", 5)
    check("5 the present test it is given decides (present: nothing; absent: handed, whatever the stamp says)", th(0, present=lambda w: True) == [] and th(1, present=lambda w: False) == ["a1"])
    class PartialIdx(dict):
        unreadable = ["b"]
    wipe(); put(1, act=120); before = rd(1)
    _fleet_sessions_registry._sessions_index = lambda: PartialIdx({u: {"name": n} for n, u in U.items()})
    with _Err() as e5:
        try: got5 = th(0, present=None)
        finally: _fleet_sessions_registry._sessions_index = real_index
    check("5 a partial fleet index (a machine's sessions.json not read) hands nothing on, one line says so: the owner may be typing on that machine", got5 == [] and untouched(1, before) and len(e5.handon_lines) == 1 and "partial" in e5.text, (got5, e5.text))
    import shutil
    wipe(); put(1, act=120); shutil.rmtree(stamps_dir()); stamps_dir().write_text("")      # a file where the folder belongs: NotADirectoryError
    with _Err() as e5b:
        try: got5b = th(0, present=None)
        finally: stamps_dir().unlink(); stamps_dir().mkdir()
    check("5 a stamp folder that cannot be read hands nothing on, one line says so", got5b == [] and len(e5b.handon_lines) == 1, (got5b, e5b.text))
    wipe(); put(1, act=120); shutil.rmtree(stamps_dir())
    with _Err() as e5e:
        try: got5e = th(0, present=None)
        finally: stamps_dir().mkdir(exist_ok=True)
    check("5 a stamp folder nothing has made yet is no stamps: the item is handed on", got5e == ["a1"] and "stands still" not in e5e.text, (got5e, e5e.text))
    real_host, real_dir = audit_ticks_svc._ab.host, audit_ticks_svc._ab.prompts_dir
    audit_ticks_svc._ab.host, audit_ticks_svc._ab.prompts_dir = lambda: "box", lambda: T / "no-such-copy"
    try:
        audit_ticks_svc._owner_present_reader(at(0)); got5f = None
    except FileNotFoundError as e:
        got5f = e
    finally: audit_ticks_svc._ab.host, audit_ticks_svc._ab.prompts_dir = real_host, real_dir
    check("5 with the agents' box set, a missing copy of its stamps still raises", got5f is not None)
    def boom_index(): raise OSError("the fleet index is unreadable")
    wipe(); put(1, act=120); _fleet_sessions_registry._sessions_index = boom_index
    with _Err() as e5c:
        try: got5c = th(0, present=None)
        finally: _fleet_sessions_registry._sessions_index = real_index
    check("5 …and so does a fleet index that cannot be read", got5c == [] and len(e5c.handon_lines) == 1, (got5c, e5c.text))
    def boom_present(who): raise OSError("stamp unreadable")
    wipe(); put(1, act=120)
    check("5 a presence test that raises for the agent reads as no hand-on", th(0, present=boom_present) == [] and sent == [])
    wipe(); put(1, act=120)
    real_present = audit_ticks_svc._front_turn.present
    audit_ticks_svc._front_turn.present = lambda who: True
    try: got5d = th(0, present=None)
    finally: audit_ticks_svc._front_turn.present = real_present
    check("5 the notices' own presence test (front_turn.present) saying present hands nothing on either", got5d == [])

    # ================================================================ 6. one action per item per tick, and the order
    wipe(); put(1, act=60); put(2, mover="b-main", project="projects/beta", act=60, nxt="b-main: ship it")
    got = tick2(0, {"b-back": "busy", "b-aide": "busy"})
    check("6 an item with a free builder is handed on and an item with none is the pick-up's, in one tick: each gets one action", got == (["a1"], ["a2"]) and len(to("a-back")) == 1 and to("a-back")[0][3] == "handoff" and len(to("b-main")) == 1 and to("b-main")[0][3] == "stall" and to("a-main") == [], (got, sent))
    check("6 …the handed item has no pick-up mark, the other has", marks() == {"a2": at(0)} and mover_of(1) == "a-back" and mover_of(2) == "b-main")
    def failed_write_probe():
        wipe(); put(1, act=60); before = rd(1)
        handoff_svc.handoff_exec = lambda *a, **k: []
        try: got_ = tick2(0)
        finally: handoff_svc.handoff_exec = real_exec
        return got_ == ([], []) and untouched(1, before) and sent == [] and marks() == {}
    rule("6 a hand-on whose write did not go through leaves the item as it was and the pick-up does NOT start the front agent's turn for it in the same tick (never both on one item)", failed_write_probe,
         [(audit_ticks_svc, "_front_pickup_tick", lambda *a, skip=(), **k: real_pickup(*a, **k))])
    wipe(); put(1, act=60); before = rd(1)
    def raising_exec(*a, **k): raise RuntimeError("the hand-off pass failed")
    handoff_svc.handoff_exec = raising_exec
    with _Err() as e6:
        try: got6 = tick2(0)
        finally: handoff_svc.handoff_exec = real_exec
    check("6 a hand-on that raises: one line, the item untouched, and the pick-up still leaves it alone at that tick", got6 == ([], []) and untouched(1, before) and len(e6.handon_lines) == 1 and sent == [], (got6, e6.text))
    check("6 …the next tick hands it on", th(10) == ["a1"])
    wipe(); put(1, act=60); before = rd(1)
    real_due = FH.due; calls6 = []
    def due_once(*a, **k):
        calls6.append(1)
        return real_due(*a, **k) if len(calls6) == 1 else None      # the pass found it due; under the lock the item is no longer due
    FH.due = due_once
    try: got6b = tick2(0)
    finally: FH.due = real_due
    check("6 an item that is no longer due when the lock is held (the recheck says no) is not handed on, and the pick-up leaves it for the next tick", got6b == ([], []) and untouched(1, before) and sent == [], got6b)
    # the audit tick: the order and what it passes on
    order = []; seen = {}
    real_hi, real_bt, real_hl = audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick, audit_ticks_svc._hourly_tick
    audit_ticks_svc._hourly_tick = lambda *a, **k: order.append("hourly") or []
    audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand_idle") or []
    def fake_handon(*a, acted=None, **k): order.append("handon"); acted.add("a77"); return []
    def fake_pickup(*a, skip=(), **k): order.append("pickup"); seen["skip"] = set(skip); return []
    audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick = fake_handon, fake_pickup
    audit_ticks_svc._busy_tell_tick = lambda *a, **k: order.append("busy_tell") or []
    try: audit_ticks_svc._silence_tick()
    finally:
        audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick = real_hl, real_hi, real_bt
        audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick = real_handon, real_pickup
    check("6 the audit tick runs the hand-on after the idle hand-over and before the pick-up, then the busy tell; the items the hand-on acted on are the pick-up's `skip`", order == ["hourly", "hand_idle", "handon", "pickup", "busy_tell"] and seen.get("skip") == {"a77"}, (order, seen))
    def raising_handon(*a, **k): raise RuntimeError("the hand-on failed")
    order.clear()
    audit_ticks_svc._hourly_tick = lambda *a, **k: order.append("hourly") or []
    audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand_idle") or []
    audit_ticks_svc._front_handon_tick = raising_handon
    audit_ticks_svc._front_pickup_tick = fake_pickup
    audit_ticks_svc._busy_tell_tick = lambda *a, **k: order.append("busy_tell") or []
    with _Err() as e6c:
        try: audit_ticks_svc._silence_tick()
        finally:
            audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._busy_tell_tick = real_hl, real_hi, real_bt
            audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick = real_handon, real_pickup
    check("6 a hand-on that raises stops nothing after it (one line), and the pick-up runs with an empty skip", order == ["hourly", "hand_idle", "pickup", "busy_tell"] and seen.get("skip") == set() and "not handed on" in e6c.text, (order, seen, e6c.text))
    # end to end through the real audit tick: the snapshot as the route stores it
    def e2e(free, write_fails=False):
        wipe(); put(1, act=60)
        body = snap(time.time(), {} if free else both_busy()); code, _resp = agent_state_svc.post("machine-a", body)
        assert code == 200
        stubs = [(audit_ticks_svc, "_hourly_tick", lambda *a, **k: []), (audit_ticks_svc, "_hand_idle_tick", lambda *a, **k: []), (audit_ticks_svc, "_busy_tell_tick", lambda *a, **k: [])]
        if write_fails: stubs.append((handoff_svc, "handoff_exec", lambda *a, **k: []))
        return mutated(stubs, audit_ticks_svc._silence_tick)
    e2e(True)
    check("6 the real audit tick, a free builder in the snapshot: the item is handed on, the front agent is not nudged", mover_of(1) == "a-back" and to("a-main") == [] and len(to("a-back")) == 1, sent)
    e2e(False)
    check("6 …no builder free: the front agent's turn is started instead", mover_of(1) == "a-main" and len(to("a-main")) == 1 and to("a-main")[0][3] == "stall" and to("a-back") == [], sent)
    def e2e_probe_no_both():
        e2e(True, write_fails=True)
        return mover_of(1) == "a-main" and sent == []
    rule("6 the real audit tick, a free builder whose hand-on write fails: the front agent's turn is NOT started either (never both)", e2e_probe_no_both, [(audit_ticks_svc, "_front_handon_tick", lambda now=None, items=None, env=None, snap=None, front=None, present=None, dead=None, acted=None: real_handon(now=now, items=items, env=env, snap=snap, front=front, present=present, dead=dead))])
    def e2e_probe_order():
        e2e(True)
        return to("a-main") == [] and mover_of(1) == "a-back"
    def pickup_first(**k):
        real_pickup(); return real_handon(**k)
    rule("6 the real audit tick hands on before it picks up: the front agent is not nudged for an item that went to a builder", e2e_probe_order, [(audit_ticks_svc, "_front_handon_tick", pickup_first)])

    # ================================================================ 7. no loop, once a day
    wipe(); put(1, act=60); th(0)
    check("7 a handed item is not handed again: its mover is a background agent, outside this rule (10 minutes, an hour, a day later)", th(10) == [] and th(70) == [] and th(24 * 60 + 10) == [] and mover_of(1) == "a-back" and len(to("a-back")) == 1, sent)
    wipe(); put(1, act=60); th(0)
    put(1, mover="a-back", act=60, nxt="a-back: do the thing", needs=["a-back", "a-main"], hand_idle={"handed_at": at(0), "from": "a-main", "to": "a-back"})
    check("7 …even when its step is reworded to the new mover and the item goes quiet again: no front agent moves it, nothing is handed or started", tick2(100) == ([], []))
    wipe(); put(1, act=120, hand_idle={"handed_at": at(-30), "from": "a-main", "to": "a-back"}); before = rd(1)
    check("7 an item that came back to a front agent within a day of being handed on (a hand-back) is not handed on again at once, and the pick-up has it", tick2(0) == ([], ["a1"]) and untouched(1, before))
    check("7 …23 hours 59 minutes after the hand-on it is still not handed, and 24 hours after it is", th(1409) == [] and th(1410) == ["a1"] and mt(1)["hand_idle"]["handed_at"] == at(1410))
    for label, rec in (("a handed_at that is no number", {"handed_at": "yesterday"}), ("a boolean", {"handed_at": True}), ("one dated ahead of the clock", {"handed_at": now0 + 5 * H}), ("a record that is no record", "x")):
        wipe(); put(1, act=120, hand_idle=rec)
        check(f"7 a hand_idle stamp that is {label} is no signal: handed on", th(0) == ["a1"], rec)
    def loop_probe():
        wipe(); put(1, act=120, hand_idle={"handed_at": at(-30), "from": "a-main", "to": "a-back"}); before = rd(1)
        return th(0) == [] and untouched(1, before)
    rule("7 the loop guard: the hand-over's own 24-hour guard holds an item that came back", loop_probe, [(HI, "handed_recently", lambda meta, now: False)])
    def back_agent_probe():
        wipe(); put(1, mover="a-back", act=120, nxt="a-back: build it"); before = rd(1)
        return th(0) == [] and untouched(1, before) and sent == []
    rule("7 the loop guard: a background agent's own step is never handed on by this rule (so a back agent hands nothing to a front agent and back)", back_agent_probe, [(audit_ticks_svc, "_front_of_project", lambda who, project: True)])

    # ================================================================ 8. a write that fails
    wipe(); put(1, act=60); raw = (T / "store/a/1.json").read_bytes()
    real_save = _writes_svc.save
    def save_fails(*a, **k): raise OSError("disk full")
    _writes_svc.save = save_fails
    with _Err() as e8:
        try: got8 = th(0)
        finally: _writes_svc.save = real_save
    check("8 a write that fails hands nothing on: the file is byte for byte what it was, no hand-over mark, nobody told", got8 == [] and (T / "store/a/1.json").read_bytes() == raw and "hand_idle" not in mt(1) and sent == [], (got8, sent))
    check("8 …the failure is one line, and the next tick (the write working) hands it on and sets the mark", "failed" in e8.text and th(10) == ["a1"] and mt(1)["hand_idle"]["handed_at"] == at(10))

    # ================================================================ 9. the cap
    wipe()
    for i, p in enumerate("abcd", 1): put(i, mover=f"{p}-main", project=PROJ[p], act=120, nxt=f"{p}-main: ship it")
    put(5, act=120, nxt="a-main: and another"); put(6, mover="b-main", project="projects/beta", act=120, nxt="b-main: and another")
    t1 = th(0)
    check("9 six items due, each with a free background agent: three are handed in a tick, in id order", t1 == ["a1", "a2", "a3"] and HI.MAX_PER_TICK == 3, t1)
    t2 = th(10)
    check("9 the next tick takes the rest (a builder that took an item is no longer free: the item of the same project goes to its other agent)", t2 == ["a4", "a5", "a6"] and mover_of(5) == "a-aide" and mover_of(6) == "b-aide", (t2, mover_of(5), mover_of(6)))

    def six():
        wipe()
        for i, p in enumerate("abcd", 1): put(i, mover=f"{p}-main", project=PROJ[p], act=120, nxt=f"{p}-main: ship it")
        put(5, act=120, nxt="a-main: and another"); put(6, mover="b-main", project="projects/beta", act=120, nxt="b-main: and another")
    def cap_probe():
        """The real two-step tick on the six-item fixture: the three over the cap are not the pick-up's at this tick (no turn for a4..a6), and the next tick hands them on."""
        six(); h, p = tick2(0)
        ok = h == ["a1", "a2", "a3"] and p == [] and not [x for x in sent if x[3] == "stall"]
        h2, p2 = tick2(10)
        return ok and h2 == ["a4", "a5", "a6"] and p2 == [] and not [x for x in sent if x[3] == "stall"]
    check("9 six items due, each with a free background agent: the three over the cap are left for the next tick, never started by the pick-up in the same one, and the next tick hands them on", cap_probe() is True, (sent,))
    def cap_none_free_probe():
        """An item over the cap whose project has no agent left free (both taken by items before it) is still the pick-up's."""
        six(); put(7, act=120, nxt="a-main: a seventh")
        h, p = tick2(0)
        return h == ["a1", "a2", "a3"] and p == ["a7"] and [x[1] for x in sent if x[3] == "stall"] == [U["a-main"]]
    check("9 …an item over the cap that no background agent is left free for still reaches the pick-up", cap_none_free_probe() is True, (sent,))

    # ================================================================ 10. reads that fail
    wipe(); put(1, act=120); before = rd(1)
    real_snap = AS.snapshot
    def boom_snap(): raise OSError("agent-state.json is unreadable")
    AS.snapshot = boom_snap
    with _Err() as e10:
        try: got10 = audit_ticks_svc._front_handon_tick(now=at(0), present=NOT_THERE)
        finally: AS.snapshot = real_snap
    check("10 a snapshot that cannot be read hands nothing on, one line", got10 == [] and untouched(1, before) and len(e10.handon_lines) == 1, e10.text)
    def boom_front(who, project): raise RuntimeError("roles unreadable")
    check("10 a role map that cannot be read hands nothing on", th(0, front=boom_front) == [] and untouched(1, before))
    real_reader = audit_ticks_svc._owner_present_reader
    def boom_reader(now): raise OSError("stamps unreadable")
    audit_ticks_svc._owner_present_reader = boom_reader
    with _Err() as e10b:
        try: got10b = audit_ticks_svc._front_handon_tick(now=at(0), snap=snap(at(0)))
        finally: audit_ticks_svc._owner_present_reader = real_reader
    check("10 a presence reader that cannot read hands nothing on, one line", got10b == [] and untouched(1, before) and len(e10b.handon_lines) == 1, e10b.text)
    _fleet_sessions_registry._sessions_index = boom_index
    with _Err() as e10c:
        try: got10c = th(0, front=lambda who, project: who == "a-main")
        finally: _fleet_sessions_registry._sessions_index = real_index
    check("10 a fleet index that cannot be read (whether a name may have a pane is not known): nothing is handed on, one line", got10c == [] and untouched(1, before) and len(e10c.handon_lines) == 1, e10c.text)
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    real_run = FP.own_run
    def own_run_bad(meta, mover, same):
        if mover == "a-main": raise ValueError("a step list that cannot be read")
        return real_run(meta, mover, same)
    FP.own_run = own_run_bad
    with _Err() as e10d:
        try: got10d = th(0)
        finally: FP.own_run = real_run
    check("10 one item that cannot be read is left alone and stops no other: one line names it", got10d == ["a2"] and len(e10d.handon_lines) == 1 and "a1 not read" in e10d.handon_lines[0], (got10d, e10d.text))
    wipe(); put(1, act=120)
    real_builders = audit_ticks_svc._hand_idle_builders
    def boom_builders(project): raise RuntimeError("the role map is unreadable")
    audit_ticks_svc._hand_idle_builders = boom_builders
    with _Err() as e10e:
        try: got10e = tick2(0)
        finally: audit_ticks_svc._hand_idle_builders = real_builders
    check("10 a background-agent lookup that fails hands nothing on and leaves the item alone for that tick (one line)", got10e == ([], []) and len(e10e.handon_lines) == 1 and mover_of(1) == "a-main", (got10e, e10e.text))

    # ---- 10b. a board with no front agent has no prompts folder to read, and says nothing; a front agent with a folder that cannot be read is a fault that stays visible
    import shutil
    wipe(); put(1, act=120); before = rd(1); shutil.rmtree(stamps_dir())
    real_roles = audit_ticks_svc._anc.session_roles
    def both_ticks_quiet(roles):
        audit_ticks_svc._anc.session_roles = lambda *a, **k: roles
        try:
            with _Err() as e:
                s = snap(at(0))
                got = (audit_ticks_svc._front_handon_tick(now=at(0), snap=s), audit_ticks_svc._front_pickup_tick(now=at(0), snap=s))
        finally: audit_ticks_svc._anc.session_roles = real_roles
        return got, e
    try:
        got10f, e10f = both_ticks_quiet({"a-back": {"role": "back", "project": "projects/alpha"}, "a-main": {"role": "front", "project": "projects/alpha", "retired": True}})
        check("10 a board with no front agent and no prompts folder: both front ticks skip with no line and no tell", got10f == ([], []) and e10f.text == "" and sent == [] and untouched(1, before) and not stamps_dir().exists(), (got10f, e10f.text))
        stamps_dir().write_text("")
        got10g, e10g = both_ticks_quiet(real_roles())
        check("10 a front agent and a file where the prompts folder belongs: each tick still logs its read failure (one line each), nothing is started",
              got10g == ([], []) and len(e10g.handon_lines) == 1 and "stands still, a read failed" in e10g.handon_lines[0] and len(e10g.pickup_lines) == 1 and "stands still, a read failed" in e10g.pickup_lines[0]
              and sent == [], (got10g, e10g.text))
    finally:
        stamps_dir().unlink(missing_ok=True); stamps_dir().mkdir()

    # ================================================================ 11. the switches
    wipe(); put(1, act=120); _cfg.CFG["audit"]["hourly_line"] = False
    check("11 with the hourly line off the hand-on stands still", th(0) == [] and mover_of(1) == "a-main")
    wipe(); put(1, act=120); _cfg.CFG["audit"]["hand_idle"] = False
    got11 = tick2(0)
    check("11 with the idle hand-over off the hand-on stands still (it is that pass's own move) and the pick-up has the item", got11 == ([], ["a1"]) and mover_of(1) == "a-main", got11)
    wipe(); put(1, act=120)
    _ro._reload_for_test(True)
    try: got11 = th(0)
    finally: _ro._reload_for_test(False)
    check("11 a read-only standby copy hands nothing on", got11 == [] and mover_of(1) == "a-main")
    real_paused = handoff_svc.handoff_paused; handoff_svc.handoff_paused = lambda: True
    try: got11 = th(0)
    finally: handoff_svc.handoff_paused = real_paused
    check("11 a paused board hands nothing on", got11 == [] and mover_of(1) == "a-main")
    wipe(); put(1, act=120); _cfg.CFG["audit"]["mode"] = "agent"
    audit_ticks_svc._silence_tick()
    _cfg.CFG["audit"]["mode"] = "script"
    check("11 the audit tick in agent mode does nothing at all", sent == [] and mover_of(1) == "a-main")

    # ================================================================ 12. the other passes win
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    real_hi_due, real_bt_due = HI.due_all, BT.due_all
    HI.due_all = lambda items, now, front=None, *a: [("a1", {"mover": "a-main", "project": "projects/alpha", "line_at": now, "told_none": False})]
    try: got12 = th(0)
    finally: HI.due_all = real_hi_due
    check("12 an item the idle hand-over acts on at this tick is not handed on by this pass (another item is)", got12 == ["a2"] and mover_of(1) == "a-main", got12)
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    BT.due_all = lambda items, now, front, queued, hours: [("a1", {"kind": "front"})]
    try: got12 = th(0)
    finally: BT.due_all = real_bt_due
    check("12 …and so for the busy-stretch tell", got12 == ["a2"] and mover_of(1) == "a-main", got12)

    # ================================================================ 13. the writer: the old mover stays named only when asked
    def move(needs, frm, to_, keep, why="x"):
        it = {"gid": "a900", "status": "open", "subject": "s", "metadata": {"needs": list(needs), "mover": frm, "project": "projects/alpha"}}
        handoff_svc.handoff_write_move(it, HO.Step("move", "a900", why, frm, to_, via="orphan", keep_frm=keep), now0)
        return it["metadata"]
    check("13 without keep_frm the old mover leaves needs (the idle hand-over as it was)", move(["a-main"], "a-main", "a-back", False)["needs"] == ["a-back"] and HO.Step("move", "a1", "w").keep_frm is False)
    check("13 with keep_frm it stays named behind the new mover", move(["a-main"], "a-main", "a-back", True)["needs"] == ["a-back", "a-main"])
    check("13 a kind in needs (decision) is kept, the old mover still named", set(move(["a-main", "decision"], "a-main", "a-back", True)["needs"]) == {"a-back", "a-main", "decision"})
    check("13 the old mover is not named twice, nor the new one", move(["a-main", "a-back"], "a-main", "a-back", True)["needs"] == ["a-back", "a-main"])
    check("13 the stored mover follows to the new mover", move(["a-main"], "a-main", "a-back", True).get("mover") == "a-back")

    # ================================================================ 14. the checks above fail once the rule is reverted
    def free_probe():
        wipe(); put(1, act=60); before = rd(1)
        got_ = tick2(0, both_busy())
        return got_ == ([], ["a1"]) and untouched(1, before)
    rule("14 free test: a background agent in a turn is not handed an item", free_probe, [(HI, "pick_free", lambda cands, busy, status, dead, same, frm="": next((c for c in cands if c and not same(c, frm)), ""))])
    def fresh_probe():
        wipe(); put(1, act=60); before = rd(1)
        got_ = tick2(0, {"a-main": "unknown", "a-back": "unknown", "a-aide": "unknown"})
        return got_ == ([], []) and untouched(1, before)
    rule("14 idle-and-fresh test: an agent whose state the snapshot cannot give is neither idle nor free", fresh_probe, [(audit_ticks_svc, "_pane_idle", lambda who, now, snap: True)])
    def bg_state_probe():
        wipe(); put(1, act=60); before = rd(1)
        got_ = tick2(0, {"a-back": "unknown", "a-aide": "unread"})
        return got_ == ([], ["a1"]) and untouched(1, before)
    rule("14 background free test: the snapshot's own word (the idle hand-over's): an agent whose state it cannot give is not free", bg_state_probe, [(audit_ticks_svc, "_state_word", lambda who, now, snap=None: "idle")])
    def own_step_probe():
        wipe(); put(1, act=120, nxt="Oliver: approve it"); before = rd(1)
        return th(0) == [] and untouched(1, before)
    rule("14 own-step test: an item whose first open step is the owner's is not handed on", own_step_probe, [(FP, "own_run", lambda meta, mover, same: ["x"])])
    def present_probe():
        wipe(); put(1, act=120); stamp("a-main", 5); before = rd(1)
        return th(0, present=None) == [] and untouched(1, before)
    rule("14 owner-present test: an item whose front agent the owner is typing to is not handed on", present_probe, [(audit_ticks_svc, "_owner_present_reader", lambda now: (lambda who: False))])
    def partial_probe():
        wipe(); put(1, act=120); before = rd(1)
        _fleet_sessions_registry._sessions_index = lambda: PartialIdx({u: {"name": n} for n, u in U.items()})
        try: return th(0, present=None) == [] and untouched(1, before)
        finally: _fleet_sessions_registry._sessions_index = real_index
    class _Never:
        def __get__(self, obj, typ=None): return []
    rule("14 partial-index test: an index with an unreadable machine hands nothing on", partial_probe, [(PartialIdx, "unreadable", [])])

    # ================================================================ 15. the state half of the idle test: a pane word `idle` with a busy state (a subagent runs)
    def with_subagent(s, name):
        s["agents"][name]["subagents"] = [{"description": "a long build", "at": at(-20)}]; return s
    pane_only = [(audit_ticks_svc, "_pane_idle", lambda who, now, snap_: audit_ticks_svc._agent_state(who, now, snap_).pane == "idle")]      # the state half removed: the pane word alone
    def front_state_probe():
        wipe(); put(1, act=60); before = rd(1)
        got_ = tick2(0, snap_=with_subagent(snap(at(0), {"a-main": "busy_pane_idle"}), "a-main"))
        return got_ == ([], []) and sent == [] and untouched(1, before) and marks() == {}
    rule("15 a front agent whose pane word is `idle` but whose state is `busy` (a subagent runs): the item is not handed on and the pick-up starts nothing", front_state_probe, pane_only)
    wipe(); put(1, act=60)
    check("15 …and the same agent, state and pane both idle, has it handed on (the control)", tick2(0) == (["a1"], []) and mover_of(1) == "a-back")
    wipe(); put(1, act=60); before = rd(1)
    got15 = tick2(0, snap_=with_subagent(with_subagent(snap(at(0), {"a-back": "busy_pane_idle", "a-aide": "busy_pane_idle"}), "a-back"), "a-aide"))
    check("15 background agents whose pane word is `idle` but whose state is `busy` are not free: the item stays with the front agent, which the pick-up starts", got15 == ([], ["a1"]) and untouched(1, before) and len(to("a-main")) == 1 and not to("a-back") and not to("a-aide"), (got15, sent))
    return ran, fails



# ================================================================ part pickup
def part_pickup():
    import io, json, os, re, sys, pathlib, time, logging, threading
    FRONTS = ("a-main", "b-main", "c-main", "d-main")
    NAMES = (*FRONTS, "a-keep", "b-keep", "c-keep", "d-keep", "a-back", "b-back", "c-back", "d-back", "ghost")
    pages = {f"projects/{p}": (f"{p}-keep", {f"{p}-main": "the front", f"{p}-back": "builds, merges and releases the code"}) for p in "abcd"}
    pages = {k.replace("projects/a", "projects/alpha").replace("projects/b", "projects/beta").replace("projects/c", "projects/gamma").replace("projects/d", "projects/delta"): v for k, v in pages.items()}
    PROJ = {"a": "projects/alpha", "b": "projects/beta", "c": "projects/gamma", "d": "projects/delta"}
    tmp, T, U, now0, DESC, MIN, H, ran, fails, check = _front_fixture("frontpickup-", NAMES, pages)
    from stackshot.web import server, wiring
    from stackshot.service import audit_ticks as audit_ticks_svc
    from stackshot.service import agent_state as agent_state_svc
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import telling
    from stackshot.fleet import sessions_registry as _fleet_sessions_registry
    from stackshot.core import readonly as _ro
    from stackshot.core import config as _cfg
    from stackshot.web.tools import text as _web_tools_text
    from stackshot.web import publish as _web_publish
    from stackshot.audit import front_pickup as FP, hourly as HR, hand_idle as HI, busy_tell as BT, agent_state as AS
    from stackshot.tools import next_report as NR
    sent, outcome, fake_tell, put, rd, mt, marks_file, stamps_dir, wipe, at = _front_kit(T, U, now0, DESC, MIN)
    def snap(t, states=None, age=0.0):
        """The fleet's agent-state snapshot as the route stores it: every front agent idle unless `states` says otherwise ({name: idle | busy | unread | unknown | None for absent})."""
        st = {n: "idle" for n in (*FRONTS, "a-back")}; st.update(states or {})
        ag = {n: {"state": "unknown" if s == "unread" else s, "since": t - H, "why": "", "pane": {"idle": "idle", "busy": "turn"}.get(s, ""), "read": s != "unread", "subagents": []} for n, s in st.items() if s is not None}
        return {"schema": 1, "written": t - age, "agents": ag}
    NOT_THERE = lambda who: False
    def tp(m=0, states=None, age=0.0, snap_=None, present=NOT_THERE, **kw):
        """One tick of the pick-up `m` minutes after now0, the snapshot as `snap` builds it; `present` None reads the owner's prompt stamps as the server does. → the ids a turn was started for."""
        t = at(m)
        return audit_ticks_svc._front_pickup_tick(now=t, snap=snap(t, states, age) if snap_ is None else snap_, present=present, **kw)
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()
        @property
        def pickup_lines(self): return [l for l in self.buf.getvalue().splitlines() if "front pick-up" in l and "told of its own step" not in l]
    def marks(): return FP.read_marks() if marks_file().exists() else {}
    def stamp(name, minutes_ago, m=0): (stamps_dir() / U[name]).write_text(f"{at(m) - minutes_ago * MIN}\n")
    def to(name): return [x for x in sent if x[1] == U[name]]

    # ================================================================ 1. the probe
    check("1 the constants: an hour between turns for one item, the first hourly line's own 45 minutes of quiet, three turns a tick", FP.GAP == 3600.0 and FP.QUIET == HR.EVERY == 45 * MIN and FP.MAX_TURNS_PER_TICK == 3)
    wipe(); put(1, act=60); before = rd(1)
    got = tp(0, present=None)      # the real presence reader: an empty stamp folder, the fleet's index
    check("1 an idle front agent with its own first open step, the item quiet for an hour: its turn is started, once", got == ["a1"] and len(sent) == 1 and sent[0][1] == U["a-main"] and sent[0][0] == "a1", (got, sent))
    m = sent[0][2] if sent else ""
    check("1 the line: the item and its project, the agent's own step by its first line, that it is idle and what is asked, no owner mark, no reply owed, the tag that makes a turn of a front agent",
          m.startswith("[stackshot] ") and "home · item 1" in m and "projects/alpha" in m and '"do the thing"' in m and "you are idle" in m and "Take it, or write what blocks it" in m and "No reply is owed to the audit" in m
          and _web_tools_text._FOR_OWNER not in m and m.count("\n") == 1 and sent[0][3] == "stall", m)
    check("1 the item is not written (the pick-up sends a line and records its own mark elsewhere)", rd(1) == before)
    check("1 the mark is in <state>/front-pickup.json, whole, with no temporary file beside it", marks() == {"a1": at(0)} and json.loads(marks_file().read_text())["schema"] == 1 and not list((T / "state").glob(".front-pickup*")), (marks(), list((T / "state").iterdir())))
    wipe(); put(1, act=44)
    check("1 44 minutes of quiet start nothing, 45 do (the first hourly line's own threshold)", tp(0) == [] and sent == [] and tp(1) == ["a1"] and len(sent) == 1, sent)

    # ================================================================ 2. once an hour
    wipe(); put(1, act=60)
    first = tp(0); between = [tp(k) for k in (10, 20, 30, 40, 50, 59)]
    check("2 the turn is started, and not again 10, 20 … 59 minutes later", first == ["a1"] and between == [[]] * 6 and len(sent) == 1, (first, between, len(sent)))
    again = tp(60)
    check("2 an hour after it, still idle and still its own step: started again, the mark moves on", again == ["a1"] and len(sent) == 2 and marks() == {"a1": at(60)}, (again, sent, marks()))
    check("2 …and not at 119 minutes", tp(119) == [] and len(sent) == 2 and tp(120) == ["a1"] and len(sent) == 3)

    # ================================================================ 3. the owner in that conversation
    wipe(); put(1, act=60); stamp("a-main", 5)
    check("3 his last prompt in that pane 5 minutes ago (the stamp is named by the pane's session id, found in the fleet's index): nothing is started", tp(0, present=None) == [] and sent == [] and marks() == {})
    stamp("a-main", telling.presence_minutes() + 1)
    check("3 …older than the presence window: started", tp(1, present=None) == ["a1"] and len(sent) == 1, sent)
    wipe(); put(1, act=60); stamp("b-main", 2)
    check("3 a fresh stamp of another pane does not matter", tp(0, present=None) == ["a1"], sent)
    wipe(); put(1, act=60); stamp("a-main", 5)
    check("3 the present test it is given decides (a stand-in that says present starts nothing; one that says absent does, whatever the stamp says)", tp(0, present=lambda w: True) == [] and tp(1, present=lambda w: False) == ["a1"])
    wipe(); put(1, act=60); stamp("a-main", 5)
    real_index = _fleet_sessions_registry._sessions_index
    _fleet_sessions_registry._sessions_index = lambda: {}      # the index does not name the pane: the stamp is still found by the agent's own session id
    check("3 a pane the index does not list is found by the agent's session id all the same", tp(0, present=None) == [])
    _fleet_sessions_registry._sessions_index = real_index
    wipe(); put(1, act=60)
    import shutil
    shutil.rmtree(stamps_dir()); stamps_dir().write_text("")      # a file where the folder belongs: NotADirectoryError
    with _Err() as e3:
        try: got3 = tp(0, present=None)
        finally: stamps_dir().unlink(); stamps_dir().mkdir()
    check("3 a stamp folder that cannot be read starts nothing, with one line saying so", got3 == [] and sent == [] and len(e3.pickup_lines) == 1, (got3, e3.text))
    wipe(); put(1, act=60); shutil.rmtree(stamps_dir())
    with _Err() as e3a:
        try: got3a = tp(0, present=None)
        finally: stamps_dir().mkdir(exist_ok=True)
    check("3 a stamp folder nothing has made yet is no stamps: the turn is started", got3a == ["a1"] and "stands still" not in e3a.text, (got3a, e3a.text))
    wipe(); put(1, act=60)
    def boom_index(): raise OSError("the fleet index is unreadable")
    _fleet_sessions_registry._sessions_index = boom_index
    with _Err() as e3b:
        got3b = tp(1, present=None)
    _fleet_sessions_registry._sessions_index = real_index
    check("3 …and so does a fleet index that cannot be read", got3b == [] and sent == [] and len(e3b.pickup_lines) == 1, (got3b, e3b.text))

    # ================================================================ 4. a waiting item
    future_day = time.strftime("%Y-%m-%d", time.gmtime(now0 + 40 * 86400))
    future_at = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 40 * 86400))
    waits = [("a hold with no date", dict(hold=True)), ("a hold until a dated wake", dict(hold=True, wake=future_at)), ("an until", dict(until=future_day)), ("a wake on a doing item", dict(wake=future_at, until=future_at)),
             ("an anchor wait", dict(wait_kind="anchor", wait_anchor="https://example.invalid/pr/1", until=future_day)), ("a relay wait", dict(wait_kind="relay")),
             ("a parked item", dict(state="parked", hold=True, wake=future_at)), ("a wait on a decision", dict(state="your-call", needs=["decision"], ask="pick one")),
             ("the owner as the mover", dict(mover="Oliver", state="your-step"))]
    for label, extra in waits:
        wipe(); put(1, act=120, **extra)
        check(f"4 {label}: nothing is started", tp(0) == [] and sent == [] and marks() == {}, (extra, sent))
    wipe(); put(2, act=1); put(1, act=120, state="blocked", supplies="its output", after=["a2"])
    check("4 an item behind an open one (after): nothing is started", tp(0) == [] and sent == [])
    wipe(); put(1, act=120, status="completed", outcome="done")
    check("4 a closed item: nothing is started", tp(0) == [] and sent == [])
    wipe(); put(1, act=120)
    check("4 the same item with none of those is started (the control)", tp(0) == ["a1"], sent)

    # ================================================================ 5. whose step
    cases = [("the owner's step first", "Oliver: approve it", False), ("a step that names nobody (his, as the model reads it)", "approve it", False), ("another session's step", "a-back: build it", False),
             ("the owner's step before the agent's own", "Oliver: approve it\na-main: then ship it", False), ("another session's step before the agent's own", "a-back: build it\na-main: then ship it", False),
             ("no step at all", "", False), ("the agent's own step", "a-main: ship it", True)]
    for label, nxt, want in cases:
        wipe(); put(1, act=120, nxt=nxt)
        got = tp(0)
        check(f"5 {label}: {'started' if want else 'nothing is started'}", (got == ["a1"]) is want and (len(sent) == 1) is want, (nxt, got, sent))
    wipe(); put(1, act=120, nxt="a-main: first thing\nOliver: approve\na-main: last thing")
    tp(0); m5 = sent[0][2] if sent else ""
    check("5 the agent's own steps first and the owner's behind them: started, and the line names the leading run only", '"first thing"' in m5 and "last thing" not in m5 and "an open step is yours" in m5, m5)
    wipe(); put(1, act=120, nxt="a-main: first thing\n- a sub step of it\na-main: second thing")
    tp(0); m5 = sent[0][2] if sent else ""
    check("5 a bare sub-step is part of the line above: it is no step, it does not end the run and it is not named", '"first thing"' in m5 and '"second thing"' in m5 and "sub step" not in m5 and "2 open steps are yours" in m5, m5)
    wipe(); put(1, act=120, nxt="\n".join(f"a-main: step {k}" for k in range(1, 6)))
    tp(0); m5 = sent[0][2] if sent else ""
    check("5 five open steps of its own: one line naming three and counting the rest, never one line a step", '"step 1"' in m5 and '"step 3"' in m5 and '"step 4"' not in m5 and "(and 2 more)" in m5 and "5 open steps are yours" in m5 and len(sent) == 1, m5)
    wipe(); put(1, act=120, nxt="a-main: " + "long " * 60)
    tp(0); m5 = sent[0][2] if sent else ""
    check("5 a long step is quoted by its first line, clipped", "…" in m5 and len(m5) < 400, len(m5))

    # ================================================================ 6. the agent state
    def started_with(**kw):
        wipe(); put(1, act=120); got = tp(0, **kw); return got
    check("6 a fresh idle snapshot starts it (the control)", started_with() == ["a1"])
    for label, kw in (("busy", dict(states={"a-main": "busy"})), ("unknown", dict(states={"a-main": "unknown"})), ("not read", dict(states={"a-main": "unread"})), ("absent from the snapshot", dict(states={"a-main": None})),
                      ("a snapshot 16 minutes old", dict(age=16 * MIN)), ("a snapshot dated ahead of the clock", dict(age=-10 * MIN)), ("no snapshot", dict(snap_={}))):
        got = started_with(**kw)
        check(f"6 {label}: nothing is started", got == [] and sent == [] and marks() == {}, (got, sent))
    check("6 a snapshot 14 minutes old still reads", started_with(age=14 * MIN) == ["a1"])
    check("6 only the agent's own entry counts: another agent idle in a snapshot that has the mover busy starts nothing", started_with(states={"a-main": "busy", "b-main": "idle"}) == [])

    # ================================================================ 7. who
    wipe(); put(1, mover="a-back", act=120, nxt="a-back: build it", log=[(50, "idle")])
    got7 = tp(0)
    rows = HI.due_all(NR.load_all(None), now0, lambda w, p: telling.front_keeper(w, p)[0])
    check("7 a background agent's own open step, idle: nothing is sent here, and the idle hand-over still finds the item as it did", got7 == [] and sent == [] and [g for g, _r in rows] == ["a1"], (got7, rows))
    wipe(); put(1, mover="b-main", project="projects/alpha", act=120, nxt="b-main: ship it")
    check("7 a front agent of another project than the item's: nothing is started", tp(0) == [] and sent == [])
    wipe(); put(1, mover="a-keep", act=120, nxt="a-keep: ship it")
    check("7 the project's own keeper is no front agent of it (the server's answer, as the other passes use): nothing is started", tp(0, states={"a-keep": "idle"}) == [] and sent == [])
    wipe(); put(1, mover="ghost", act=120, nxt="ghost: ship it")
    check("7 a name no page lists: nothing is started", tp(0, states={"ghost": "idle"}) == [] and sent == [])
    wipe(); put(1, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    check("7 a front agent of its own project is started (the control)", tp(0) == ["a1"] and sent[0][1] == U["b-main"])

    # ================================================================ 8. a delivery that fails: a half-hour backoff, not a retry every ten minutes
    BACKOFF_MARK = lambda m: at(m) - FP.GAP + FP.FAIL_BACKOFF      # the mark a failed delivery leaves: it blocks for FAIL_BACKOFF from the send
    check("8 the backoff is half an hour, under the hour", FP.FAIL_BACKOFF == 1800.0 and FP.FAIL_BACKOFF < FP.GAP)
    wipe(); put(1, act=120); outcome["ok"] = False
    with _Err() as e8:
        got8 = tp(0)
    check("8 a delivery that fails starts nothing, is not counted or logged as told, and leaves the half-hour backoff mark; one line says it was not delivered", got8 == [] and len(sent) == 1 and marks() == {"a1": BACKOFF_MARK(0)}
          and "not delivered" in e8.text and "told of its own step" not in e8.text, (got8, marks(), e8.text))
    outcome["ok"] = True
    check("8 10 and 29 minutes later it is not tried (a push that keeps failing is not retried every ten minutes), 30 minutes later it is, and the delivery sets the full mark", tp(10) == [] and tp(29) == [] and len(sent) == 1
          and tp(30) == ["a1"] and marks() == {"a1": at(30)} and len(sent) == 2, (sent, marks()))
    wipe(); put(1, act=120); outcome["ok"] = False
    tp(0); tp(30); tp(60)
    check("8 a push that fails every time is sent at 0, 30 and 60 minutes, three sends in an hour and a half, not nine", len(sent) == 3, len(sent))
    wipe(); put(1, act=120); outcome["none"] = True
    check("8 a stand-in that returns no sending thread (a notice that was held or had no owner) starts nothing and backs off the same way", tp(0) == [] and marks() == {"a1": BACKOFF_MARK(0)} and tp(10) == [])
    outcome["none"] = False
    wipe(); put(1, act=120); outcome["raise"] = True
    with _Err() as e8b:
        got8b = tp(0)
    outcome["raise"] = False
    check("8 a send that raises starts nothing, one line says so, backs off, and the next try is at 30 minutes", got8b == [] and marks() == {"a1": BACKOFF_MARK(0)} and len(e8b.pickup_lines) == 1 and tp(10) == [] and tp(30) == ["a1"], (got8b, e8b.text))
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it"); outcome["ok"] = False
    tp(0); outcome["ok"] = True
    check("8 a failed delivery's backoff is the item's own: another item is not held back by it", tp(10) == [] and tp(30) == ["a1", "a2"] and set(marks()) == {"a1", "a2"})
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it"); outcome["ok"] = True
    def tell_one_fails(gid, owner, note, tag="wake", result=None):
        th = fake_tell(gid, owner, note, tag=tag, result=result)
        if result is not None and owner == U["a-main"]: result.update(ok=False, why="the pane is gone")
        return th
    restore_tell = _env.notices(tell_one_fails)
    with _Err() as e8d:
        try: got8d = tp(0)
        finally: restore_tell()
    check("8 the ids returned and the 'told' line are for the lines that were delivered only: one of two failed, one id and one line", got8d == ["a2"] and e8d.text.count("told of its own step") == 1 and "a2 idle front agent b-main told" in e8d.text and "a1 front pick-up not delivered" in e8d.text, (got8d, e8d.text))

    wipe(); put(1, act=120)
    real_write = FP.write_marks
    def no_write(m): raise OSError("disk full")
    FP.write_marks = no_write
    with _Err() as e8c:
        got8c = tp(0)
    FP.write_marks = real_write
    check("8 a record that cannot be written starts nothing (no mark, no line), one line says so", got8c == [] and sent == [] and marks() == {} and len(e8c.pickup_lines) == 1, (got8c, e8c.text))

    # ================================================================ 9. the cap
    wipe()
    for i, p in enumerate("abcd", 1): put(i, mover=f"{p}-main", project=PROJ[p], act=120, nxt=f"{p}-main: ship it")
    put(5, act=120, nxt="a-main: and another")
    t1 = tp(0)
    check("9 four agents and a second item of the first, all due: three turns in the tick (a1, a2 and a3), one per agent (a5 waits for a1's agent to be free again)", t1 == ["a1", "a2", "a3"] and len(sent) == 3 and [x[1] for x in sent] == [U["a-main"], U["b-main"], U["c-main"]], (t1, sent))
    t2 = tp(10)
    check("9 the next tick takes the rest: the fourth agent's item and the first agent's second item", t2 == ["a4", "a5"] and len(sent) == 5, (t2, sent))
    check("9 …and then nothing is left", tp(20) == [] and len(sent) == 5)
    check("9 the cap is a constant of the module (3)", FP.MAX_TURNS_PER_TICK == 3 and FP.pick([(f"a{k}", {"mover": f"x{k}"}) for k in range(10)], lambda a, b: a == b) == [(f"a{k}", {"mover": f"x{k}"}) for k in range(3)])

    # ================================================================ 10. reads that fail
    wipe(); put(1, act=120); marks_file().write_text("{ torn")
    with _Err() as e10:
        got10 = tp(0)
    check("10 a torn record starts nothing, one line says so, and it is set aside so the next tick starts clean", got10 == [] and sent == [] and len(e10.pickup_lines) == 1 and not marks_file().exists() and (T / "state/front-pickup.json.torn").exists(), (got10, e10.text))
    check("10 …the next tick starts it", tp(10) == ["a1"] and marks() == {"a1": at(10)})
    wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 9, "marks": {}}))
    with _Err() as e10:
        got10 = tp(0)
    check("10 a record of another schema is no record: nothing is started, one line", got10 == [] and len(e10.pickup_lines) == 1, e10.text)
    wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a1": "yesterday", "a2": True, "a3": float("nan")}}))
    check("10 a mark that is no number (text, a boolean, nan) is no mark: the item is started", tp(0) == ["a1"])
    wipe(); put(1, act=120)
    real_snap = AS.snapshot
    def boom_snap(): raise OSError("agent-state.json is unreadable")
    AS.snapshot = boom_snap
    with _Err() as e10:
        try: got10 = audit_ticks_svc._front_pickup_tick(now=at(0), present=NOT_THERE)
        finally: AS.snapshot = real_snap
    check("10 a snapshot that cannot be read starts nothing, one line", got10 == [] and sent == [] and len(e10.pickup_lines) == 1, e10.text)
    wipe(); put(1, act=120)
    def boom_front(who, project): raise RuntimeError("roles unreadable")
    got10 = tp(0, front=boom_front)
    check("10 a role map that cannot be read starts nothing", got10 == [] and sent == [])
    wipe(); put(1, act=120)
    real_reader = audit_ticks_svc._owner_present_reader
    def boom_reader(now): raise OSError("stamps unreadable")
    audit_ticks_svc._owner_present_reader = boom_reader
    with _Err() as e10:
        try: got10 = audit_ticks_svc._front_pickup_tick(now=at(0), snap=snap(at(0)))
        finally: audit_ticks_svc._owner_present_reader = real_reader
    check("10 a presence reader that cannot read starts nothing, one line", got10 == [] and sent == [] and len(e10.pickup_lines) == 1, e10.text)
    def boom_present(who): raise OSError("stamp unreadable")
    wipe(); put(1, act=120)
    check("10 a presence test that raises for the agent reads as no start", tp(0, present=boom_present) == [] and sent == [])
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    real_run = FP.own_run
    def own_run_bad(meta, mover, same):
        if mover == "a-main": raise ValueError("a step list that cannot be read")
        return real_run(meta, mover, same)
    FP.own_run = own_run_bad
    with _Err() as e10:
        try: got10 = tp(0)
        finally: FP.own_run = real_run
    check("10 one item that cannot be read starts nothing for it and stops no other: one line names it", got10 == ["a2"] and len(e10.pickup_lines) == 1 and "a1 not read" in e10.pickup_lines[0], (got10, e10.text))

    # ================================================================ 11. one action per item per tick
    # the busy-stretch tell: a front agent's item with only hourly lines for 4 hours
    def busy_item(i=1, mover="b-main", project="projects/beta"):
        put(i, mover=mover, project=project, act=300, nxt=f"{mover}: ship it", log=[(60, "pane"), (110, "pane"), (160, "pane"), (210, "pane"), (260, "pane"), (298, "pane")])
    wipe(); busy_item()
    bt_rows = BT.due_all(NR.load_all(None), now0, lambda w, p: telling.front_keeper(w, p)[0], {}, 4.0)
    check("11 the fixture: the busy-stretch tell is due for the front agent's item", [g for g, _r in bt_rows] == ["a1"] and bt_rows[0][1]["kind"] == "front", bt_rows)
    got11 = tp(0)
    check("11 the busy-stretch tell wins: the pick-up starts nothing for an item it acts on in this tick", got11 == [] and sent == [] and marks() == {})
    told = audit_ticks_svc._busy_tell_tick(now=now0)
    check("11 …and the tell sends its one line to that agent", told == ["a1"] and len(sent) == 1 and sent[0][1] == U["b-main"] and sent[0][3] == "stall", (told, sent))
    check("11 the pick-up does not nudge the item again within the hour of the tell (10 and 59 minutes later)", tp(10) == [] and tp(59) == [] and len(sent) == 1, sent)
    check("11 …and does an hour after it, if the agent is still idle on its own step", tp(61) == ["a1"] and len(sent) == 2, sent)
    wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
    real_due_all = HI.due_all
    HI.due_all = lambda items, now, front=None, *a: [("a1", {"mover": "a-main", "project": "projects/alpha", "line_at": now, "told_none": False})]
    try: got11 = tp(0)
    finally: HI.due_all = real_due_all
    check("11 the idle hand-over wins: an item it acts on in this tick is not picked up, another item is", got11 == ["a2"] and [x[1] for x in sent] == [U["b-main"]], (got11, sent))
    wipe(); put(1, act=120, nxt="a-main: ship it", log=[(50, "idle")])
    row = HI.due(NR.load_all(None), "a1", now0, lambda w, p: telling.front_keeper(w, p)[0])
    check("11 by construction the two do not meet: the idle hand-over leaves a front agent's item with an open step of its own where it is", row is None and tp(0) == ["a1"], (row, sent))
    wipe(); put(1, act=120); _cfg.CFG["audit"]["busy_tell"] = False; _cfg.CFG["audit"]["hand_idle"] = False
    check("11 with the other two passes off the pick-up still runs", tp(0) == ["a1"])

    # ================================================================ 12. the record
    wipe(); put(1, act=120); put(2, status="completed", outcome="done", act=10)
    marks_file().write_text(json.dumps({"schema": 1, "marks": {"a2": at(-5), "a9": at(-5), "a7": at(-90)}}))      # a closed item's mark, a missing item's, an old one
    tp(0)
    check("12 the record is pruned when it is written: a closed item's and an expired mark go, the new one is in, and the mark of an item this tick's list does not hold stays until it expires (an item that could not be read this tick is not started for twice in an hour)", marks() == {"a1": at(0), "a9": at(-5)}, marks())
    wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a1": at(0) + 5 * H}}))
    check("12 a mark dated more than an hour ahead of the clock is torn: the item is started", tp(0) == ["a1"])
    wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a1": at(0) + 20 * MIN}}))
    check("12 a mark dated 20 minutes ahead (a clock a little off) still blocks", tp(0) == [] and sent == [])
    wipe(); put(1, act=120)
    check("12 marked_recently, pure: an hour is the edge, ahead beyond an hour is torn, a non-number is none", FP.marked_recently({"a": 100.0}, "a", 100.0 + 3599) and not FP.marked_recently({"a": 100.0}, "a", 100.0 + 3600)
          and not FP.marked_recently({"a": 100.0 + 3601}, "a", 100.0) and FP.marked_recently({"a": 100.0 + 3600}, "a", 100.0) and not FP.marked_recently({"a": "x"}, "a", 5.0) and not FP.marked_recently({}, "a", 5.0))
    check("12 unmark changes only the mark it wrote (a later one stays), and into a half-hour backoff, not none", (FP.mark("a1", 500.0), FP.unmark("a1", 499.0), FP.read_marks().get("a1"))[2] == 500.0 and FP.unmark("a1", 500.0) is True and FP.read_marks().get("a1") == 500.0 - FP.GAP + FP.FAIL_BACKOFF and FP.marked_recently(FP.read_marks(), "a1", 500.0 + FP.FAIL_BACKOFF - 1) and not FP.marked_recently(FP.read_marks(), "a1", 500.0 + FP.FAIL_BACKOFF))

    # ================================================================ 13. the tick
    wipe(); put(1, act=120); _cfg.CFG["audit"]["hourly_line"] = False
    check("13 with the hourly line off the pick-up stands still", tp(0) == [] and sent == [])
    wipe(); put(1, act=120)
    _ro._reload_for_test(True)
    try: got13 = tp(0)
    finally: _ro._reload_for_test(False)
    check("13 a read-only standby copy starts nothing", got13 == [] and sent == [])
    real_paused = handoff_svc.handoff_paused; handoff_svc.handoff_paused = lambda: True
    try: got13 = tp(0)
    finally: handoff_svc.handoff_paused = real_paused
    check("13 a paused board starts nothing", got13 == [] and sent == [])
    _cfg.CFG["audit"]["mode"] = "agent"
    audit_ticks_svc._silence_tick()
    check("13 the audit tick in agent mode does nothing at all", sent == [])
    _cfg.CFG["audit"]["mode"] = "script"
    order = []
    real_hi, real_fo, real_fp, real_bt = audit_ticks_svc._hand_idle_tick, audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick, audit_ticks_svc._busy_tell_tick
    audit_ticks_svc._front_handon_tick = lambda *a, **k: order.append("handon") or []
    audit_ticks_svc._hand_idle_tick = lambda *a, **k: order.append("hand_idle") or []
    audit_ticks_svc._front_pickup_tick = lambda *a, **k: (order.append("pickup"), (_ for _ in ()).throw(RuntimeError("the pick-up failed")))[0]
    audit_ticks_svc._busy_tell_tick = lambda *a, **k: order.append("busy_tell") or []
    with _Err() as e13:
        try: audit_ticks_svc._silence_tick()
        finally: audit_ticks_svc._hand_idle_tick, audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick, audit_ticks_svc._busy_tell_tick = real_hi, real_fo, real_fp, real_bt
    check("13 the audit tick runs it after the idle hand-over and the front hand-on and before the busy tell, and a pick-up that raises stops nothing (one line)", order == ["hand_idle", "handon", "pickup", "busy_tell"] and "idle front agents not picked up" in e13.text, (order, e13.text))
    # the probe end to end: the real tick, the snapshot as the route stores it, an idle front agent, an item of its own
    wipe(); put(1, act=50)
    body = snap(time.time(), {"a-back": "busy"});      # the project's background agent is in a turn: no one is free, so the item is the pick-up's (a free one would take it, audit_front_handon)
    code, resp = agent_state_svc.post("machine-a", body)
    check("13 the fixture: the route stores the snapshot", code == 200, (code, resp))
    audit_ticks_svc._silence_tick()
    check("13 the probe: an item on an idle front agent gets its turn started by the audit tick, once, naming the item and its step", len(to("a-main")) == 1 and "home · item 1" in to("a-main")[0][2] and '"do the thing"' in to("a-main")[0][2], sent)
    audit_ticks_svc._silence_tick()
    check("13 …and the tick after it starts nothing more (the mark)", len(to("a-main")) == 1 and set(marks()) == {"a1"}, (sent, marks()))
    check("13 the owner is never told: every recipient is a session", all(x[1] in U.values() for x in sent) and not any(x[1] in ("Oliver", "") for x in sent))

    # ================================================================ 14. the review's findings: a partial index, a read that failed for now, the pane word, a stamp from the future, one turn per agent, the re-read, the roles
    class PartialIdx(dict):
        unreadable = ["b"]      # a machine whose sessions.json could not be read when the index was built (sessions_registry._sessions_index sets it)
    wipe(); put(1, act=120); stamp("a-main", 5)
    _fleet_sessions_registry._sessions_index = lambda: PartialIdx({u: {"name": n} for n, u in U.items()})
    with _Err() as e14:
        try: got14 = tp(0, present=None)
        finally: _fleet_sessions_registry._sessions_index = real_index
    check("14 a partial fleet index (a machine's sessions.json not read) starts nothing, one line says so: a pane on that machine has no row, so no stamp would be found", got14 == [] and sent == [] and len(e14.pickup_lines) == 1 and "partial" in e14.text and "b" in e14.text, (got14, e14.text))
    wipe(); put(1, act=120)
    class WholeIdx(dict):
        unreadable = []
    _fleet_sessions_registry._sessions_index = lambda: WholeIdx({u: {"name": n} for n, u in U.items()})
    try: got14 = tp(0, present=None)
    finally: _fleet_sessions_registry._sessions_index = real_index
    check("14 an index with no unreadable machine is whole (the control)", got14 == ["a1"], got14)
    # a transient OSError on the record is not a torn record
    wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a9": at(-5)}})); keep_text = marks_file().read_text()
    real_read_text = pathlib.Path.read_text
    def read_text_fails(self, *a, **k):
        if self.name == "front-pickup.json": raise PermissionError("busy for now")
        return real_read_text(self, *a, **k)
    pathlib.Path.read_text = read_text_fails
    with _Err() as e14b:
        try: got14b = tp(0)
        finally: pathlib.Path.read_text = real_read_text
    check("14 a record that cannot be read for now (an OSError) starts nothing, one line says so, and is NOT set aside: the file is where it was, unchanged", got14b == [] and sent == [] and len(e14b.pickup_lines) == 1 and marks_file().read_text() == keep_text and not (T / "state/front-pickup.json.torn").exists(), (got14b, e14b.text))
    check("14 …and the next tick, the read working again, starts the item and keeps the other mark", tp(10) == ["a1"] and marks() == {"a1": at(10), "a9": at(-5)}, marks())
    wipe(); put(1, act=120); marks_file().write_bytes(b"\xff\xfe not text")
    with _Err() as e14c:
        got14c = tp(0)
    check("14 a record that is no text at all is torn: set aside, nothing is started", got14c == [] and (T / "state/front-pickup.json.torn").exists() and not marks_file().exists() and len(e14c.pickup_lines) == 1, (got14c, e14c.text))
    # the pane word
    def snap_pane(word):
        s = snap(at(0)); s["agents"]["a-main"]["pane"] = word; return s
    for word in ("shell", "sleeping", "turn", ""):
        wipe(); put(1, act=120)
        check(f"14 a front agent the snapshot calls idle but whose pane word is '{word}' starts nothing (a line to such a pane is queued, not a turn)", tp(0, snap_=snap_pane(word)) == [] and sent == [], (word, sent))
    wipe(); put(1, act=120)
    check("14 the pane word `idle` starts it (the control)", tp(0, snap_=snap_pane("idle")) == ["a1"])
    # a stamp from the future
    wipe(); put(1, act=120); stamp("a-main", -1)      # dated one minute ahead of the clock: clocks a little apart
    check("14 a last-prompt time dated ahead of the clock (clock skew) is the owner just now: present, nothing is started", tp(0, present=None) == [] and sent == [])
    wipe(); put(1, act=120); stamp("a-main", -5 * 3600)
    check("14 …a stamp hours ahead too (fail closed)", tp(0, present=None) == [] and sent == [])
    wipe(); put(1, act=120); stamp("a-main", telling.presence_minutes() + 1)
    check("14 …and a stamp older than the window is absent (the control)", tp(0, present=None) == ["a1"])
    # the notices' own presence test is asked too
    wipe(); put(1, act=120)
    real_present = audit_ticks_svc._front_turn.present
    audit_ticks_svc._front_turn.present = lambda who: True
    try: got14 = tp(0, present=None)
    finally: audit_ticks_svc._front_turn.present = real_present
    check("14 `front_turn.present` (the notices' own test, which needs the pane on this box) saying present starts nothing even with no stamp", got14 == [] and sent == [], got14)
    # one turn per agent per tick, with room under the cap
    wipe(); put(1, act=120, nxt="a-main: first"); put(2, act=120, nxt="a-main: second"); put(3, mover="b-main", project="projects/beta", act=120, nxt="b-main: other")
    check("14 two due items of one agent and one of another, under the cap of three: the first item of each agent only (the second waits for the next tick)", tp(0) == ["a1", "a3"] and [x[1] for x in sent] == [U["a-main"], U["b-main"]], sent)
    # the item is read again before the send
    wipe(); put(1, act=120); stale = NR.load_all(None)
    put(1, act=120, status="completed", outcome="done")
    check("14 an item closed since the pass read it is not told (the item is read again before the send)", tp(0, items=stale) == [] and sent == [] and marks() == {})
    wipe(); put(1, act=120); stale = NR.load_all(None)
    put(1, act=120, nxt="Oliver: approve it")
    check("14 …nor one whose first step has become the owner's", tp(0, items=stale) == [] and sent == [])
    wipe(); put(1, act=120, status="completed", outcome="done"); closed_items = NR.load_all(None)
    check("14 `due` on a closed item is None", FP.due(closed_items, "a1", now0, lambda w, p: True, lambda w: True, lambda w: False, lambda a, b: a == b, {}) is None)
    # a retired role, a role of another project, a name with no row
    real_roles = audit_ticks_svc._anc.session_roles
    real_fk = audit_ticks_svc._telling.front_keeper
    audit_ticks_svc._telling.front_keeper = lambda who, project="", **k: (True, "")      # the server's own answer says front: only the role row decides here
    try:
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "front", "project": "projects/alpha"}}
        check("14 a front agent listed on the item's project is front (the control)", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is True)
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "front", "project": "projects/alpha", "retired": True}}
        check("14 a retired front agent is no front agent", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is False)
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "back", "project": "projects/alpha"}}
        check("14 a background agent is no front agent", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is False)
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "front", "project": "projects/beta"}}
        check("14 a front agent of another project is not the item's", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is False)
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "front", "project": "projects/alpha"}}
        check("14 an item with no project has no front agent", audit_ticks_svc._front_of_project("a-main", "") is False)
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {}
        check("14 a name the role map does not hold is no front agent", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is False)
        audit_ticks_svc._telling.front_keeper = lambda who, project="", **k: (False, "")
        audit_ticks_svc._anc.session_roles = lambda *a, **k: {"a-main": {"role": "front", "project": "projects/alpha"}}
        check("14 the server's own answer (front_keeper) saying no wins over a role row", audit_ticks_svc._front_of_project("a-main", "projects/alpha") is False)
    finally:
        audit_ticks_svc._anc.session_roles = real_roles; audit_ticks_svc._telling.front_keeper = real_fk
    # a torn busy-stretch record
    for label, rec, started in (("not a record", "x", True), ("an `at` that is no number", {"at": "yesterday"}, True), ("an `at` dated hours ahead", {"at": now0 + 5 * H}, True), ("an `at` that is a boolean", {"at": True}, True),
                                ("an `at` ten minutes ago", {"at": now0 - 10 * MIN}, False), ("an `at` two hours ago", {"at": now0 - 2 * H}, True)):
        wipe(); put(1, act=120, busy_tell=rec)
        check(f"14 a busy-stretch record that is {label}: {'started' if started else 'nothing is started'}", (tp(0) == ["a1"]) is started, (rec, sent))

    # ================================================================ 15. the re-read before the send, and the state half of the idle test
    def mutated(patches, probe):
        """Run `probe` with each (object, name, value) of `patches` replaced, restoring them after. -> the probe's answer."""
        old = [(o, n, getattr(o, n)) for o, n, _v in patches]
        for o, n, v in patches: setattr(o, n, v)
        try: return probe()
        finally:
            for o, n, v in old: setattr(o, n, v)
    def rule(name, probe, patches):
        """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
        for o_, n_, _v in patches: getattr(o_, n_)       # a patch of a name that is gone must fail here, not read as a reverted rule
        try: held = probe()
        except Exception as e_: held = f"raised {e_!r}"
        check(name, held is True, held)
        try: broke = mutated(patches, probe)
        except Exception as e_: broke = f"raised {e_!r}"
        check(name + " [mutated: the check fails]", broke is not True, broke)
    seen_items = {}                                    # the list the tick was given: the reverted re-read judges the item by it, as the pass found it
    real_due, real_pick = FP.due, FP.pick
    def between(change, **kw):
        """One tick whose item changes after the pass picked it and before it sends (a write that lands in between): `change` runs once `FP.pick` has returned. -> the ids a turn was started for."""
        seen_items["items"] = stale_ = NR.load_all(None)
        def pick_then_change(*a, **k):
            out = real_pick(*a, **k); change(); return out
        FP.pick = pick_then_change
        try: return tp(0, items=stale_, **kw)
        finally: FP.pick = real_pick
    no_reread = [(FP, "due", lambda items, gid, *a, **k: real_due(seen_items["items"], gid, *a, **k))]      # the re-read removed: the send is decided on the list the pass began with
    CHANGED = (("it was closed", dict(status="completed", outcome="done")), ("its first step went to another session", dict(nxt="a-back: build it")),
               ("its mover became a session that is no front agent", dict(mover="a-back")), ("the owner's step came first", dict(nxt="Oliver: approve it")),
               ("a hold was set", dict(hold=True)), ("an until was set", dict(until=future_day)), ("it was written to just now", dict(act=1)))
    for label, extra in CHANGED:
        def reread_probe(extra=extra):
            wipe(); put(1, act=120); got = between(lambda: put(1, **{"act": 120, **extra}))
            return got == [] and sent == [] and marks() == {}
        rule(f"15 an item that changed between the pick and the send ({label}) is not told and gets no mark", reread_probe, no_reread)
    def reread_keeps_mark():
        wipe(); put(1, act=120); marks_file().write_text(json.dumps({"schema": 1, "marks": {"a1": at(-70)}}))
        got = between(lambda: put(1, act=120, hold=True))
        return got == [] and sent == [] and marks() == {"a1": at(-70)}
    rule("15 …and an older mark of it is kept as it was (the re-read neither marks nor takes one back)", reread_keeps_mark, no_reread)
    def reread_other_item():
        wipe(); put(1, act=120); put(2, mover="b-main", project="projects/beta", act=120, nxt="b-main: ship it")
        got = between(lambda: put(1, act=120, status="completed", outcome="done"))
        return got == ["a2"] and [x[1] for x in sent] == [U["b-main"]] and marks() == {"a2": at(0)}
    rule("15 …and it does not hold back another item of the same tick, which is told and marked", reread_other_item, no_reread)
    wipe(); put(1, act=120)
    check("15 a change that leaves the item due (its text rewritten, still the agent's own step) is told (the control)", between(lambda: put(1, act=120, nxt="a-main: do the thing, differently")) == ["a1"] and len(sent) == 1 and marks() == {"a1": at(0)}, (sent, marks()))
    def busy_idle_pane(name="a-main"):
        s = snap(at(0)); s["agents"][name].update(state="busy", pane="idle", subagents=[{"description": "a long build", "at": at(-20)}]); return s      # a subagent runs: the state is busy although the pane word reads idle
    pane_only = [(audit_ticks_svc, "_pane_idle", lambda who, now, snap_: audit_ticks_svc._agent_state(who, now, snap_).pane == "idle")]      # the state half removed: the pane word alone
    def state_half_probe():
        wipe(); put(1, act=120); before = rd(1)
        got = tp(0, snap_=busy_idle_pane())
        return got == [] and sent == [] and marks() == {} and rd(1) == before
    rule("15 a front agent whose pane word is `idle` but whose state is `busy` (a subagent runs) starts nothing and is told nothing", state_half_probe, pane_only)
    wipe(); put(1, act=120)
    check("15 …and the same agent, state and pane both idle, is started (the control)", tp(0, snap_=snap(at(0))) == ["a1"] and len(sent) == 1)
    return ran, fails



PARTS = {"handon": part_handon, "pickup": part_pickup}
MARK = "@@audit_front_handon part"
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
    print(f"ok: audit front hand-on and pick-up scenario, {total} checks")
