"""The passes that look for stale feeds, waits and wakes.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite stale_passes  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_stale_feed():
    """Scenario test for the one notice a quiet agent-state push sends (service/audit_ticks.py `_stale_feed_tick`, audit/agent_state.py `feed_why` and `feed_fault`) and for the hourly audit holding back its per-item
faults while the push is quiet (`_hourly_tick`: a line whose reader reason is a feed fault is no `unread` entry and no row for `_unread_alarm` or `_unread_mover_tell`). Fixture items in a temporary store, an
injected clock, snapshot and sender; no network, no message really sent.

  1  `feed_why` is "" for a fresh snapshot and the one reason `state_of` gives every agent otherwise (absent, torn, no time, over 15 minutes, dated ahead); `feed_fault` is true for exactly those four, not for a per-agent reason
  2  a stale snapshot with six due items on two projects and three movers: ONE message to the builder of the configured project, none from the lead's alarm or the mover's tell (two passes, so "twice in a row" would have fired)
  3  a second tick in the same outage sends nothing more; a fresh snapshot removes the marker, and the next outage tells again
  4  a delivery that fails (a refusal or a raise) leaves no marker and is tried again at the next tick
  5  a missing snapshot is one notice that says none could be read; no builder found is a stderr line and no marker; a read-only copy sends nothing; the tick runs it first
  6  a per-agent reason (the agent is not in a FRESH snapshot) still alarms the lead and tells the mover, as before
  7  after an outage the first per-agent unread line is run 1, not a continuation of the lines written during the outage

    tests/run-suite stale_passes       -> exit 0 / 1"""
    import io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="stalefeed-"); T = pathlib.Path(tmp)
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
    NAMES = ("home-front", "team-back", "home-peer", "home-peer2", "home-stew")
    U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
    now0 = float(int(time.time()))
    # Not near a local midnight: a row's words carry a date once its time is on another day than the clock it is read at, and check 16 reads an event 80 minutes before
    # `now0` (and the row 2 minutes after it). The distance is 100 minutes either side and a hit moves the clock back four hours, which lands 140 to 240 minutes before a
    # midnight (a smaller step, or a distance of 4000 seconds, left a clock at 01:07 local with that event on the day before).
    if min((now0 + 4 * 3600) % 86400, 86400 - (now0 + 4 * 3600) % 86400) < 6000: now0 -= 4 * 3600
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    ALPHA = {"home-front": "the front", "team-back": "builds, merges and releases the code"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                      "agents": ALPHA, "back_agents": {"team-back": ALPHA["team-back"]}}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
    (T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    MIN = 60.0; H = 3600.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.service import gates
    from stackshot.core import members as _members
    from stackshot.web import server, wiring
    from stackshot.service import answer as answer_svc
    from stackshot.service import event_activity as event_activity_svc
    from stackshot.service import audit_ticks as audit_ticks_svc
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.web.tools import notes as _notes_tool
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc, recycle as recycle_svc, merge_progress as mprog_svc
    from stackshot.service import asks as asks_svc, wait_gates as wait_gates_svc, answer_handover as handover_svc
    from stackshot.service import messaging as _messaging
    from stackshot.fleet import sessions_registry as SR24
    from stackshot.service import writes as WR24
    from stackshot.core import readonly as _ro
    from stackshot.service import store as _service_store
    from stackshot.core import instance as _core_instance
    from stackshot.core import config as _cfg
    from stackshot.model import model as _model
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
    from stackshot.service import ladder as ladder_svc, stall as stall_svc, stall_tick as stalltick_svc
    from stackshot.web.tools import sessions as _wt_sessions
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    from stackshot.audit import hourly as HR, silence as SL
    from stackshot.waits import stall as ST, handoff as HO
    from stackshot.audit import hourly_log as HL
    from stackshot.model import last_activity as LA, activity as ACT
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.PUSH = [sys.executable, "-c", "pass"]
    class _Clock:
        """The server's `time` module for the saves below: the pass is given its `now`, and the saves stamp from the server's own clock."""
        t = None
        def __getattr__(self, n): return getattr(time, n)
        def time(self): return time.time() if self.t is None else self.t
    CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = client_reads_svc.time = recycle_svc.time = mprog_svc.time = _wait_fixes_svc.time = _notes_tool.time = _get_tool.time = fleetev.time = migsvc.time = stamp_svc.time = retire_svc.time = ghev_svc.time = pdebt_svc.time = handoff_svc.time = hcold_svc.time = checks_svc.time = proofs_svc.time = released_svc.time = asks_svc.time = audit_ticks_svc.time = wait_gates_svc.time = handover_svc.time = _pane_recovery.time = _mover_steps.time = _owner_words.time = stall_svc.time = stalltick_svc.time = CLK
    _cfg.CFG["audit"]["pattern_review"] = "off"
    _cfg.CFG["audit"]["mode"] = "script"
    sent = []                                                          # every message the server was asked to send: none is expected from this pass
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
    telling.tell_woken = lambda *a, **k: sent.append(("tell_woken", a))
    fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", a))
    panes = {}                                                         # mover -> the pane's status as the hourly line reads it ("busy" for a pane in a turn); "boom" = unreadable
    def fake_status(who, idx=None):
        st = panes.get(who, "")
        if st == "boom": raise OSError("registry unreadable")
        return (st, now0 - 3600) if st else ("", 0.0)
    handoff_svc.handoff_status = fake_status
    def fake_pane(who):
        """The pane read the hourly line is given by `tick`: what the agent-state snapshot would say (busy | idle | shell, "" unknown); this suite gives the pane and the subagents itself, tests/agent_state_scenario.py reads the snapshot."""
        st = panes.get(who, "")
        if st == "boom": raise OSError("agent state unreadable")
        return st
    REAL_SR_INDEX, REAL_SR_LABEL = SR24._sessions_index, SR24._session_label      # the registry's own reader and the label that reads it inside the module: the index this suite replaces below is the one the server's callers read, and the label keeps the real one
    def label_on_real_index(name):
        cur = SR24._sessions_index; SR24._sessions_index = REAL_SR_INDEX
        try: return REAL_SR_LABEL(name)
        finally: SR24._sessions_index = cur
    SR24._session_label = label_on_real_index
    SR24._sessions_index =fleetev._sessions_index = pdebt_svc._sessions_index = _wt_sessions._sessions_index = handoff_svc._sessions_index = hcold_svc._sessions_index = proofs_svc._sessions_index = stalltick_svc._sessions_index = ladder_svc._sessions_index = lambda: {}

    def put(i, mover="home-peer", status="open", act=90, **meta):
        """An open doing item on `mover`; its last real activity was `act` minutes before now0 (a bare confirm and the server's saves are recent)."""
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
        base.update(meta)
        at = now0 - act * MIN
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 2 * MIN, "state_updated": at, "confirmed": now0 - 2 * MIN,
                                                           "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def lines(i): return HL.log_of(mt(i))
    SUBS = {}; ANCH = {}                                                  # mover -> its running subagents ([{"text": description and brief}]); item id -> the pull requests anchored to it
    def BID(n): return "board" + "#" + str(n)                              # an item id as a brief names it, built from pieces
    def run_on(mover, *words): SUBS.setdefault(mover, []).append({"id": f"s{len(SUBS.get(mover, []))}", "text": "\n".join(words), "at": now0 - 60})
    def tick(at=None, **kw):
        """One pass of the hourly line at `at` (default now0), the server's clock set to it → the ids written. The mover's running subagents and the anchored pull requests are the dicts above."""
        at = now0 if at is None else at
        CLK.t = at
        kw.setdefault("subagents", lambda who: SUBS.get(who, [])); kw.setdefault("anchored", ANCH); kw.setdefault("pane", fake_pane)
        try: return audit_ticks_svc._hourly_tick(now=at, **kw)
        finally: CLK.t = None
    def on(): _cfg.CFG["audit"]["hourly_line"] = True
    def off(): _cfg.CFG["audit"]["hourly_line"] = False
    def hm(at): return time.strftime("%H:%M", time.gmtime(at + 4 * 3600))      # the instance zone is Asia/Dubai, UTC+4
    def clean_pane(): panes.clear(); SUBS.clear(); ANCH.clear()
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()


    # ---------------------------------------------------------------- the fixture of this suite
    from stackshot.audit import agent_state as AS
    from stackshot.service import agents as _agents
    STATE = T / "state"; MARKER = STATE / "agent-state-stale.json"
    PROJECT = "projects/box-a"                                         # what [audit] stale_feed_project names in this suite
    BUILDER = "builder-x"
    asked = []                                                         # the project every `_builder_for` was asked about
    builder_now = [BUILDER]
    def fake_builder(project): asked.append(project); return builder_now[0]
    _agents._builder_for = fake_builder
    msgs = []                                                          # what the default sender (the filing deliver) gave the message route: (to, text, fyi)
    _messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (msgs.append((to, text, fyi)), "delivered to " + to)[1]
    SNAP = [None]                                                      # what the audit's reader returns as the stored snapshot
    AS.snapshot = lambda: SNAP[0]
    def ag(): return {"state": "idle", "since": now0 - 3600, "why": "", "pane": "idle", "read": True}
    def snap_of(written, agents=None): return {"schema": 1, "written": written, "agents": {"somebody-else": ag()} if agents is None else agents}
    got = []; mode = ["ok"]                                            # every notice the sender was given; "ok" delivers, "refuse" answers (False, ..), "raise" raises
    def send(to, text):
        if mode[0] == "raise": raise RuntimeError("the sender broke")
        if mode[0] == "refuse": return False, "refused"
        got.append((to, text)); return True, "delivered"
    MOVERS = ("home-peer", "home-peer", "home-peer", "home-peer2", "home-peer2", "team-back")
    def put_n(n_items):
        """Up to six items on three movers (three, two and one) and two projects (the first three on projects/alpha, the rest on projects/beta), each idle for 90 minutes, so each is owed a line."""
        for i in range(1, n_items + 1): put(i, mover=MOVERS[i - 1], act=90, project="projects/alpha" if i <= 3 else "projects/beta")
    def clear_items():
        for p_ in (T / "store/a").glob("*.json"): p_.unlink()
    def htick(at):
        """The real hourly pass at `at`: no pane and no subagents given, so it reads the snapshot the way the server does."""
        CLK.t = at
        try:
            with _Err(): return audit_ticks_svc._hourly_tick(now=at, anchored={})
        finally: CLK.t = None
    def alarms(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" not in x[1][2]]
    def mover_tells(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" in x[1][2]]
    def feed(at, snap, **kw):
        kw.setdefault("send", send)
        with _Err() as e: out = audit_ticks_svc._stale_feed_tick(now=at, snap=snap, **kw)
        feed.err = e.text; return out
    def reset():
        _cfg.CFG["audit"]["stale_feed_project"] = PROJECT; clear_items(); sent.clear(); got.clear(); asked.clear(); msgs.clear(); mode[0] = "ok"; builder_now[0] = BUILDER; SNAP[0] = None; MARKER.unlink(missing_ok=True)

    # ================================================================ 1. the reasons of the feed, in one place
    FRESH = snap_of(now0 - 60)
    cases = {"absent": None, "torn": {"agents": "x"}, "no agents": {"written": now0}, "no time": {"agents": {}}, "huge": {"written": 1e30, "agents": {}},
             "old": snap_of(now0 - 40 * MIN), "just over 15": snap_of(now0 - 15 * MIN - 5), "ahead": snap_of(now0 + 3600)}
    check("1 a fresh snapshot (one minute old) has no feed reason, and neither has one 3 minutes ahead (a skew of clocks)", AS.feed_why(now0, FRESH) == "" and AS.feed_why(now0, snap_of(now0 + 3 * MIN)) == "", (AS.feed_why(now0, FRESH),))
    check("1 every feed case has a reason, `feed_fault` knows it, and it is the very `why` `state_of` gives an agent", all(AS.feed_why(now0, s) and AS.feed_fault(AS.feed_why(now0, s)) and AS.state_of("somebody-else", now0, s).why == AS.feed_why(now0, s) for s in cases.values()), {k: AS.feed_why(now0, s) for k, s in cases.items()})
    check("1 the reasons read as before (none sent, no time, N minutes old (over 15), dated ahead)",
          AS.feed_why(now0, None) == "the fleet's session manager has sent no agent state the server can read" and AS.feed_why(now0, cases["no time"]) == "the agent-state snapshot has no time"
          and AS.feed_why(now0, cases["old"]) == "the agent-state snapshot is 40 minutes old (over 15)" and AS.feed_why(now0, cases["ahead"]) == "the agent-state snapshot is dated ahead of the clock")
    per_agent = ["the agent is not in the agent-state snapshot", "the agent's state was not read: x", "the agent's state is unknown", "the agent's entry holds a since that is no time", "", "boom", "the mover's subagents could not be read"]
    check("1 a per-agent reason is no feed fault", not any(AS.feed_fault(w) for w in per_agent), [w for w in per_agent if AS.feed_fault(w)])
    check("1 an agent absent from a fresh snapshot has a per-agent reason", AS.feed_why(now0, FRESH) == "" and not AS.feed_fault(AS.state_of("home-peer", now0, FRESH).why) and AS.state_of("home-peer", now0, FRESH).why == "the agent is not in the agent-state snapshot")

    # ================================================================ 2. a quiet push with six due items: one notice, no alarm and no tell
    reset(); put_n(6)
    stale = snap_of(now0 - 40 * MIN); SNAP[0] = stale
    w1 = htick(now0); w2 = htick(now0 + 50 * MIN)
    check("2 the hourly pass still writes its unknown line for each of the six items, twice (kind audit_unknown, nothing verified)", len(w1) == 6 and len(w2) == 6 and all(len(lines(i)) == 2 and all(l["kind"] == "audit_unknown" and "nothing verified" in l["text"] for l in lines(i)) for i in range(1, 7)), (w1, w2, lines(1)))
    check("2 …and none carries `unread`, so a run of two never forms", all("unread" not in l for i in range(1, 7) for l in lines(i)) and all(HR.unread_run(mt(i), now0 + 50 * MIN) == (0, False) for i in range(1, 7)), lines(1))
    check("2 …the lead's alarm and the mover's tell send nothing at either pass (six items, two projects, three movers)", sent == [], sent)
    out = feed(now0 + 50 * MIN, stale)
    check("2 the tick sends ONE message, to the builder of the configured project (asked for the key's value)", len(got) == 1 and got[0][0] == BUILDER and asked == [PROJECT] and out and out["delivered"] is True, (got, asked, out))
    txt = got[0][1] if got else ""
    check("2 …it says in plain words that the push has been quiet, how long (90 minutes by the snapshot's own time), what is held back and where to look", "gone quiet" in txt and "90 minutes" in txt and "held back" in txt and "could not be read" in txt and "docs/agents-box.md" in txt, txt)
    check("2 …the marker records the outage (since, told, why, to), written after the delivery", MARKER.exists() and json.loads(MARKER.read_text()).get("to") == BUILDER and json.loads(MARKER.read_text()).get("since") == now0 + 50 * MIN and "90 minutes old" in json.loads(MARKER.read_text()).get("why", "x"), MARKER.read_text() if MARKER.exists() else None)
    MARKER.unlink(); msgs.clear()
    feed(now0, stale, send=None)
    check("2 the tick's own sender is the filing deliver: one message to the builder that asks the engineer to check the push (not an fyi)", len(msgs) == 1 and msgs[0][0] == BUILDER and msgs[0][2] is False and "Please check" in msgs[0][1] and MARKER.exists(), msgs)

    # ================================================================ 3. the same outage tells once; the end of it clears the marker
    r2 = feed(now0 + 60 * MIN, stale); r3 = feed(now0 + 70 * MIN, snap_of(now0 - 55 * MIN))
    check("3 a second and a third tick in the same outage (the snapshot older still) send nothing more", len(got) == 1 and r2 is None and r3 is None, got)
    back = feed(now0 + 80 * MIN, snap_of(now0 + 79 * MIN))
    check("3 a fresh snapshot removes the marker and sends nothing", back is None and not MARKER.exists() and len(got) == 1, (back, MARKER.exists(), got))
    check("3 …a fresh snapshot with no marker is a plain no-op", feed(now0 + 90 * MIN, snap_of(now0 + 89 * MIN)) is None and len(got) == 1)
    feed(now0 + 140 * MIN, snap_of(now0 + 100 * MIN))
    check("3 a NEW outage tells again: two messages in all, the marker back", len(got) == 2 and got[1][0] == BUILDER and "40 minutes" in got[1][1] and MARKER.exists(), got)
    MARKER.write_text("{torn")
    check("3 a marker that does not read (torn) reads as none: the next quiet tick tells again and writes it whole", feed(now0 + 150 * MIN, snap_of(now0 + 100 * MIN)) is not None and len(got) == 3 and json.loads(MARKER.read_text())["to"] == BUILDER)

    # ================================================================ 4. a delivery that failed is tried again
    reset(); mode[0] = "refuse"
    o1 = feed(now0, stale)
    check("4 a refused delivery writes no marker and says it will try again", not MARKER.exists() and got == [] and o1 and o1["delivered"] is False and "tries again" in feed.err, (o1, feed.err))
    mode[0] = "raise"
    o2 = feed(now0 + 10 * MIN, snap_of(now0 - 50 * MIN))
    check("4 a sender that raises is the same: no marker, nothing raised into the tick", not MARKER.exists() and got == [] and o2 and o2["delivered"] is False, (o2, feed.err))
    mode[0] = "ok"
    o3 = feed(now0 + 20 * MIN, snap_of(now0 - 60 * MIN))
    check("4 the next tick delivers, once, and then writes the marker", len(got) == 1 and MARKER.exists() and o3["delivered"] is True and "80 minutes" in got[0][1], (got, o3))
    check("4 …and the one after it sends nothing", feed(now0 + 30 * MIN, snap_of(now0 - 70 * MIN)) is None and len(got) == 1)
    MARKER.unlink()
    check("4 a sender that answers a bare True counts as delivered", feed(now0, stale, send=lambda to, text: True)["delivered"] is True and MARKER.exists())

    # ================================================================ 5. a missing snapshot; no builder; a read-only copy; the tick
    reset()
    feed(now0, None)
    check("5 a missing snapshot is one notice that says none could be read", len(got) == 1 and "No snapshot could be read" in got[0][1] and "gone quiet" in got[0][1] and MARKER.exists(), got)
    check("5 …and the next tick, still with none, sends nothing", feed(now0 + 10 * MIN, None) is None and len(got) == 1)
    reset(); builder_now[0] = ""
    o = feed(now0, None)
    check("5 no builder found: a stderr line, no message, no marker, and the next tick looks again", o is None and got == [] and not MARKER.exists() and "no builder is found" in feed.err, (o, feed.err))
    builder_now[0] = BUILDER; feed(now0 + 10 * MIN, None)
    check("5 …a builder found by then is told", len(got) == 1 and MARKER.exists())
    reset(); _cfg.CFG["audit"]["stale_feed_project"] = ""
    o = feed(now0, None)
    check("5 [audit] stale_feed_project unset: no builder asked, no message, no marker, only a stderr line that says why", o is None and got == [] and msgs == [] and asked == [] and not MARKER.exists() and "stale_feed_project" in feed.err and "quiet" in feed.err, (o, asked, feed.err))
    o = feed(now0 + 10 * MIN, None)
    check("5 …the same on the next tick (nothing is marked, so setting the key later tells)", o is None and got == [] and not MARKER.exists())
    _cfg.CFG["audit"]["stale_feed_project"] = PROJECT; feed(now0 + 20 * MIN, None)
    check("5 …and with the key set the outage is told", len(got) == 1 and asked == [PROJECT] and MARKER.exists(), (got, asked))
    reset(); real_ro = _ro.is_read_only; _ro.is_read_only = lambda: True
    try: o = feed(now0, None)
    finally: _ro.is_read_only = real_ro
    check("5 a read-only copy sends nothing and writes nothing", o is None and got == [] and not MARKER.exists() and asked == [])
    reset()
    def boom_snapshot(): raise OSError("disk gone")
    AS.snapshot = boom_snapshot
    try:
        with _Err() as e: o = audit_ticks_svc._stale_feed_tick(now=now0, send=send)
    finally: AS.snapshot = lambda: SNAP[0]
    check("5 a read that raises never raises into the tick", o is None and got == [] and "not run" in e.text, e.text)
    order = []
    real = {n: getattr(audit_ticks_svc, n) for n in ("_stale_feed_tick", "_hourly_tick", "_hand_idle_tick", "_mover_tell_tick", "_front_handon_tick", "_front_pickup_tick", "_busy_tell_tick", "_anchor_daily_tick", "_twin_daily_tick")}
    for n in real: setattr(audit_ticks_svc, n, (lambda n: lambda *a, **k: order.append(n))(n))
    try: audit_ticks_svc._silence_tick()
    finally:
        for n, f in real.items(): setattr(audit_ticks_svc, n, f)
    check("5 the audit tick runs the stale-feed notice first, before the hourly line", order[:2] == ["_stale_feed_tick", "_hourly_tick"] and len(order) == 9, order)
    def bad_feed(*a, **k): raise RuntimeError("x")
    for n in real: setattr(audit_ticks_svc, n, (lambda n: lambda *a, **k: order.append(n))(n))
    order.clear(); audit_ticks_svc._stale_feed_tick = bad_feed
    try:
        with _Err(): audit_ticks_svc._silence_tick()
    finally:
        for n, f in real.items(): setattr(audit_ticks_svc, n, f)
    check("5 a stale-feed notice that raises stops no other pass", order[0] == "_hourly_tick" and len(order) == 8, order)

    # ================================================================ 6. a per-agent reason still alarms exactly as before
    reset(); put_n(6)
    def fresh_other(at): return snap_of(at - 60)                      # a fresh snapshot that names somebody else: every mover is "not in the agent-state snapshot"
    SNAP[0] = fresh_other(now0); htick(now0)
    check("6 a fresh snapshot that does not name the movers: the unknown lines carry `unread` with the per-agent reason", all(lines(i)[0].get("unread") is True and lines(i)[0]["kind"] == "audit_unknown" for i in range(1, 7)), lines(1))
    a1 = alarms()
    check("6 …most of one mover's items are unread: the lead is told (the alarm as it was), and the three movers are told they are idle over an hour", len(a1) >= 1 and "Audit fault" in a1[0][1][2] and len(mover_tells()) == 3, (len(a1), len(mover_tells())))
    check("6 …and the stale-feed notice has nothing to say about it", feed(now0, fresh_other(now0)) is None and got == [] and not MARKER.exists())
    sent.clear(); SNAP[0] = fresh_other(now0 + 50 * MIN); htick(now0 + 50 * MIN)
    check("6 the next pass with the same reason makes a run of two, and a mover told for the run is not told again", all(HR.unread_run(mt(i), now0 + 50 * MIN)[0] == 2 for i in range(1, 7)) and mover_tells() == [], [HR.unread_run(mt(i), now0 + 50 * MIN) for i in (1, 2)])

    # ================================================================ 7. after an outage the first per-agent unread line is run 1
    reset(); put_n(2)
    for k in (0, 1):                                                   # two lines written during the outage: a stale snapshot
        SNAP[0] = snap_of(now0 + k * 50 * MIN - 40 * MIN); htick(now0 + k * 50 * MIN)
    check("7 two feed-fault lines are written, none a fault", all(len(lines(i)) == 2 and all("unread" not in l for l in lines(i)) for i in (1, 2)) and sent == [], (lines(1), sent))
    at = now0 + 100 * MIN; SNAP[0] = fresh_other(at); htick(at)
    check("7 the first per-agent unread line after the outage is run 1, not 3: no alarm yet", all(HR.unread_run(mt(i), at)[0] == 1 for i in (1, 2)) and alarms() == [], ([HR.unread_run(mt(i), at) for i in (1, 2)], alarms()))
    at = now0 + 150 * MIN; SNAP[0] = fresh_other(at); htick(at)
    check("7 the second one is run 2 and now tells the lead, once", all(HR.unread_run(mt(i), at)[0] == 2 for i in (1, 2)) and len(alarms()) == 1, ([HR.unread_run(mt(i), at) for i in (1, 2)], alarms()))
    reset()
    check("7 no stray temp file is left in the state folder", not any(p.name.endswith(".tmp") for p in STATE.iterdir()), sorted(p.name for p in STATE.iterdir()))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_stale_waits():
    """Scenario test for the stale-waits check (stackshot/audit/stale_waits.py, stackshot/audit/stale_waits_boards.py, stackshot/service/stale_wait_close.py).

The check finds WAITING or PARKED items whose wait no longer stands. The judge (a model call) is a fake here; the store, the cache, the log, the orders, the digest and the server's close are the real ones.
The records are copies of real shapes with generic names: a calendar wait to delete a snapshot whose other steps are all done, and a wait that cites an item that was closed.

  1  reword          a calendar wait whose steps are all done but one date-bound delete: REWORD with a quote from the evidence is listed in one digest and the item stays open
  2  bad quote       the same item, the judge's quote is not in the evidence: downgraded to UNCLEAR
  3  order and close a wait that cites a closed item is judged first (stage 1); DEFUNCT twice 12 hours apart in close mode closes it once, with the reason; one DEFUNCT closes nothing
  4  cache           a second run on unchanged evidence makes no model call; changed evidence does; a board with no waiting item makes none
  5  keeper board    a board whose record one session keeps: DEFUNCT is messaged, never closed, and the server refuses a close there
  6  judge failure   an error, a timeout and junk are logged, the run finishes the other items and the command exits 0
  7  boards          the all-boards runner runs each board once, skips one with no store, and one board's failure does not stop the next
  8  recipient       with no keeper the digest goes to a live agent of this board that the project record names, never a retired or unlisted name from a setting or a default
  9  redelivery      a digest that was not delivered is sent on the next run, with no new model call
 10  exit codes      an undelivered digest, a crashed board and a failed board in the all-boards runner exit non-zero

    tests/run-suite stale_passes          → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="stalewaits-"); T = pathlib.Path(tmp)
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
    NAMES = ("home-owner", "home-front", "team-back")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time(); DAY = 86400.0; HOUR = 3600.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    def proj(session, agents, back):
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "background": back, "back_agents": back}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back"}, {"team-back": "the back"})}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-owner\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n---\n\n## Current state\n\n- Alpha runs.\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server
    from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import telling
    from stackshot.github import ghsync as _gh
    from stackshot.core import config as _cfg
    from stackshot.audit import stale_waits as sw
    from stackshot.audit import stale_waits_boards as swb
    from stackshot.service import stale_wait_close as swc
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: None

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
    def SH(n): return _gh.shown(f"g{n}")
    def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
    def day(offset): return time.strftime("%Y-%m-%d", time.gmtime(now0 + offset * DAY))
    OWNER, FRONT = U["home-owner"], U["home-front"]

    def step(text, status="done"): return {"text": text, "status": status, "by": "home-front", "at": now0 - 20 * DAY}
    def waiting(i, subject, open_text, done=(), until=40, desc=None, extra=None, status="open"):
        steps = [step(t) for t in done] + [step(open_text, "open")]
        meta = {"owner": FRONT, "mover": "home-front", "project": "projects/alpha", "until": day(until), "wait_kind": "time", "steps": steps, "next": open_text,
                "wait_basis": {"text": "The snapshot is kept for the retention period", "wake": day(until), "by": "home-front", "at": now0 - 15 * DAY}}
        meta.update(extra or {})
        su = now0 - 15 * DAY
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": desc or "- The old snapshot costs a little each month\n- Delete it once the retention period ends\n- Done when the snapshot is gone",
                                                           "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": meta}))
    def closed(i, reason="the migration was dropped", outcome="dropped"):
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": "Migrate the storage", "description": "- one", "status": "completed", "updated": now0 - 5 * DAY, "state_updated": now0 - 5 * DAY,
                                                           "metadata": {"outcome": outcome, "reason": reason, "project": "projects/alpha"}}))
    def clear():
        for p in (T / "store/g").glob("*.json"): p.unlink()
        for n in ("stale-waits.jsonl", "stale-waits-cache.json"):
            (T / "state" / n).unlink(missing_ok=True)
        _cfg.CFG.pop("stale_waits", None)
    def conf(**kw): _cfg.CFG["stale_waits"] = dict(kw)
    def log(): 
        p = T / "state/stale-waits.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    PAGE = ("- The snapshot work is finished except the delete", ["2026-12-01 snapshot copied and verified"], now0 - 2 * DAY)
    class Judge:
        def __init__(self, answer): self.answer, self.packs = answer, []
        def __call__(self, message):
            self.packs.append(message)
            a = self.answer(message) if callable(self.answer) else self.answer
            if isinstance(a, Exception): raise a
            return a
    def ok(verdict, quote="", reason="r"): return {"status": "ok", "text": json.dumps({"verdict": verdict, "quote": quote, "reason": reason})}
    def env(call, sent=None, clock=None, close=None, send_ok=True):
        s = sent if sent is not None else []
        return sw.Env(page_of=lambda p: PAGE, call=call, send=lambda to, text: (s.append((to, text)), (send_ok, "ok" if send_ok else "[400] not passed on"))[1], close=close or (lambda g, r: (False, "no close here")), allow=lambda: True, clock=clock or (lambda: now0))
    def real_close(gid, row):
        st, d = swc.close_post("testbox", {"item": _gh.shown(gid), **row, "sender": "x"})
        return st == 200, str(d)
    def item_in(message): return re.findall(r"ITEM (\S+):", message)

    AUDIT = _cfg.CFG.setdefault("audit", {}); AUDIT["builder"] = "team-back"; AUDIT["project"] = "projects/alpha"      # a live agent of this board's page
    try:
        # ---- 1. REWORD with a quote from the evidence: listed once, nothing closed
        clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot", "home-front: Verify the copy"))
        conf(keeper="keeper-session")
        sent = []; j = Judge(ok("REWORD", "Delete the cloud snapshot after the retention date", "only the dated delete is left"))
        r = sw.run(env(j, sent))
        check("1 one waiting item, one call", r["waiting"] == 1 and r["calls"] == 1 and len(j.packs) == 1, r)
        check("1 the evidence pack carries the steps, the wait and the page", all(w in j.packs[0] for w in ("step (done): home-front: Copy the snapshot", "wait: until " + day(40), "page current state:", "page timeline:")), j.packs[0][:600])
        check("1 REWORD is listed in one digest to the keeper, naming the item and the quote", len(sent) == 1 and sent[0][0] == "keeper-session" and SH(10) in sent[0][1] and "Delete the cloud snapshot after the retention date" in sent[0][1], sent)
        check("1 the item stays open", rd(10)["status"] == "open")
        check("1 the verdict is in the log with its quote", [x["verdict"] for x in log()] == ["REWORD", "digest-sent"] and log()[0]["quote"].startswith("Delete the cloud"), log())
        sent.clear(); r = sw.run(env(Judge(ok("REWORD", "Delete the cloud snapshot after the retention date")), sent, clock=lambda: now0 + 8 * DAY))
        check("1 asked again after the cache ran out with the same finding: nothing is sent (new findings only)", r["calls"] == 1 and not sent, (r, sent))

        # ---- 2. the quote is not in the evidence: downgraded
        clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",)); conf(keeper="keeper-session")
        sent = []; r = sw.run(env(Judge(ok("DEFUNCT", "The snapshot was deleted last week by hand", "done")), sent))
        row = log()[0]
        check("2 a DEFUNCT with a quote that is not in the evidence is UNCLEAR", row["verdict"] == "UNCLEAR" and "downgraded from DEFUNCT" in row["reason"] and r["verdicts"] == {"UNCLEAR": 1}, row)
        check("2 whitespace and case do not matter for the quote", sw.quote_in("DELETE the cloud  snapshot AFTER", "step (open): home-front: Delete the cloud snapshot after the retention date"))
        check("2 a short or empty quote never counts", not sw.quote_in("the", "the the the the") and not sw.quote_in("", "x"))

        # ---- 3. a wait citing a closed item is judged first; DEFUNCT twice, 12 hours apart, closes once
        clear(); closed(30)
        waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",), until=40)
        waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over", until=40)
        waiting(12, "[home] Rotate a key", "home-front: Rotate the key on the due date", done=("home-front: Make the new key",), until=40)
        conf(mode="close")
        def ans(m):
            if f"ITEM {SH(11)}" in m: return ok("DEFUNCT", f"{SH(30)} is closed as dropped", "the migration was dropped")
            return ok("LIVE", "Rotate the key on the due date" if f"ITEM {SH(12)}" in m else "Delete the cloud snapshot after the retention date")
        j = Judge(ans)
        sent = []; t1 = now0 - 13 * HOUR
        r1 = sw.run(env(j, sent, clock=lambda: t1, close=real_close))
        order = [item_in(p)[0] for p in j.packs]
        check("3 stage 1 puts the item that cites a closed item first; all three are judged", order[0] == SH(11) and sorted(order) == sorted(SH(n) for n in (10, 11, 12)), order)
        check("3 one DEFUNCT closes nothing and tells no one", rd(11)["status"] == "open" and r1["closed"] == [] and not sent, (rd(11)["status"], sent))
        j2 = Judge(lambda m: ok("DEFUNCT", f"{SH(30)} is closed as dropped", "the migration was dropped"))
        r2 = sw.run(env(j2, sent, clock=lambda: t1 + 1 * HOUR, close=real_close))
        check("3 an hour later nothing is asked again (the second look waits 12 hours)", r2["calls"] == 0 and rd(11)["status"] == "open", r2)
        r3 = sw.run(env(j2, sent, clock=lambda: now0, close=real_close))
        check("3 DEFUNCT twice, 13 hours apart, closes the item once; only that item is asked again", r3["closed"] == ["g11"] and r3["calls"] == 1 and item_in(j2.packs[0]) == [SH(11)], (r3, j2.packs and item_in(j2.packs[0]), log()[-3:]))
        it = rd(11); m = it["metadata"]
        check("3 the close is a close of the server: status, outcome, reason, outcome text, timeline", it["status"] == "completed" and m.get("outcome") == "dropped" and "already done" in str(m.get("reason")) and "is closed as dropped" in str(m.get("outcome_text") or it.get("outcome_text") or json.dumps(it)) and any("stale waits check" in str(e.get("text")) for e in (m.get("timeline") or [])), json.dumps(it)[:1500])
        check("3 the other items stay open", rd(10)["status"] == "open" and rd(12)["status"] == "open")
        r4 = sw.run(env(j2, sent, clock=lambda: now0 + 2 * HOUR, close=real_close))
        check("3 a closed item is not asked or closed again", r4["calls"] == 0 and r4["closed"] == [], r4)
        check("3 the log says closed once", [x["verdict"] for x in log()].count("closed") == 1, [x["verdict"] for x in log()])

        # ---- 3b. report mode (the default): a repeated DEFUNCT never closes
        clear(); closed(30); waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over")
        sent = []; jr = Judge(ok("DEFUNCT", f"{SH(30)} is closed as dropped"))
        sw.run(env(jr, sent, clock=lambda: now0 - 13 * HOUR, close=real_close)); (T / "state/stale-waits-cache.json").unlink(); sw.run(env(jr, sent, close=real_close))
        check("3b report mode (no setting) closes nothing, and tells the builder what looks done", rd(11)["status"] == "open" and any("looks done" in t for _to, t in sent), sent)
        st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0})
        check("3b the server refuses a close on a board whose mode is not close", st == 400 and "mode" in d["error"] and rd(11)["status"] == "open", (st, d))
        conf(mode="close"); st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 1 * HOUR, "second_at": now0})
        check("3b the server refuses two verdicts less than 12 hours apart", st == 400 and "hours apart" in d["error"] and rd(11)["status"] == "open", (st, d))
        conf(mode="close", bogus=1); conf(mode="clos")
        check("3b a mistyped mode reads as report", sw.mode() == "report")

        # ---- 4. the cache
        clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",)); conf(keeper="keeper-session")
        sent = []; j = Judge(ok("LIVE", "Delete the cloud snapshot after the retention date"))
        sw.run(env(j, sent)); r = sw.run(env(j, sent, clock=lambda: now0 + 3 * DAY))
        check("4 unchanged evidence: no second call", len(j.packs) == 1 and r["calls"] == 0, (len(j.packs), r))
        r = sw.run(env(j, sent, clock=lambda: now0 + 8 * DAY))
        check("4 a verdict older than 7 days is asked again", len(j.packs) == 2 and r["calls"] == 1, len(j.packs))
        it = rd(10); it["description"] += "\n- The retention period was extended"; (T / "store/g/10.json").write_text(json.dumps(it))
        r = sw.run(env(j, sent, clock=lambda: now0 + 8 * DAY + 60))
        check("4 changed evidence is asked again", len(j.packs) == 3 and r["calls"] == 1, len(j.packs))
        clear(); (T / "store/g/20.json").write_text(json.dumps({"id": "20", "subject": "Plain work", "description": "- x", "status": "open", "updated": now0, "state_updated": now0, "metadata": {"owner": FRONT, "next": "home-front: do it", "project": "projects/alpha"}}))
        j = Judge(ok("LIVE", "x")); r = sw.run(env(j))
        check("4 a board with no waiting item makes no call", r["waiting"] == 0 and not j.packs, r)
        conf(mode="off"); waiting(10, "[home] a", "home-front: Delete the cloud snapshot after the date"); j = Judge(ok("LIVE", "x")); sw.run(env(j))
        check("4 mode off does nothing", not j.packs and not log())
        conf(max_calls=2); [waiting(40 + k, f"[home] wait {k}", f"home-front: Do the dated step {k} later") for k in range(5)]; j = Judge(ok("LIVE", "Do the dated step")); r = sw.run(env(j))
        check("4 a run makes at most max_calls calls, the rest wait", len(j.packs) == 2 and any(x["verdict"] == "capped" for x in log()), (len(j.packs), [x["verdict"] for x in log()]))
        clear(); waiting(10, "[home] a", "home-front: Delete the cloud snapshot after the retention date"); j = Judge(ok("LIVE", "Delete the cloud snapshot after the retention date"))
        r = sw.run(sw.Env(page_of=lambda p: PAGE, call=j, send=lambda *a: (True, ""), allow=lambda: False, clock=lambda: now0))
        check("4 the hourly cap of the model calls stops the run, logged", r["calls"] == 0 and not j.packs and log()[-1]["verdict"] == "capped", log())
        real_time, at = time.time, [now0]
        time.time = lambda: at[0]
        try:
            allow = sw.Env().allow
            got = [allow() for _ in range(31)]
            at[0] = now0 + HOUR; again = allow()
        finally: time.time = real_time
        check("4 the real cap: 30 calls an hour, the 31st refused, the next hour starts again", got == [True] * 30 + [False] and again, (got, again))
        for n in ("stale-waits.jsonl", "stale-waits-cache.json"): (T / "state" / n).unlink(missing_ok=True)
        r = sw.run(env(j), dry=True)
        check("4 a dry run counts the calls it would make and makes none", not j.packs and r["calls"] == 1 and not (T / "state/stale-waits.jsonl").exists(), r)

        # ---- 5. a board whose record one session keeps: DEFUNCT is messaged, never closed
        clear(); closed(30); waiting(11, "[home] Cut over the storage", f"home-front: Wait for {SH(30)} to finish, then cut over")
        conf(mode="close", keeper="record-keeper"); sent = []; j = Judge(ok("DEFUNCT", f"{SH(30)} is closed as dropped", "dropped"))
        sw.run(env(j, sent, clock=lambda: now0 - 13 * HOUR, close=real_close)); (T / "state/stale-waits-cache.json").unlink(); r = sw.run(env(j, sent, close=real_close))
        check("5 DEFUNCT on a keeper board is messaged to the keeper", sent and sent[0][0] == "record-keeper" and "looks done" in sent[0][1] and SH(11) in sent[0][1], sent)
        check("5 it is never closed", rd(11)["status"] == "open" and r["closed"] == [], r)
        st, d = swc.close_post("testbox", {"item": SH(11), "reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0})
        check("5 the server refuses a close on a keeper board", st == 400 and "kept by one named session" in d["error"] and rd(11)["status"] == "open", (st, d))


        # ---- 5b. what the server's close refuses: nothing is written, the item stays open
        clear(); conf(mode="close")
        row = {"reason": "r", "quote": "q", "first_at": now0 - 13 * HOUR, "second_at": now0}
        def refused(label, i, text, **kw):
            st, d = swc.close_post("testbox", {"item": SH(i), **row})
            check(f"5b refused: {label}", st == 400 and text in d.get("error", "") and rd(i)["status"] == ("completed" if i == 55 else "open"), (st, d))
        waiting(50, "[home] Mine only", "home-front: Delete it after the date")
        st, d = swc.close_post("testbox", {"item": SH(50), **row})
        check("5b the mover's own open step is closed", st == 200 and rd(50)["status"] == "completed", (st, d))
        waiting(51, "[home] Another session owes a step", "team-back: Hand over the key")
        refused("an open step of another session", 51, "not the mover's")
        waiting(52, "[home] A person owes a step", f"you: Choose the date")
        refused("an open step of the owner", 52, "not the mover's")
        waiting(53, "[home] A decision", "home-front: Delete it after the date", extra={"needs": ["decision"], "ask": "Keep it?", "options": ["yes", "no"]})
        refused("a decision with an ask and options", 53, "decision or a need")
        waiting(54, "[home] A need", "home-front: Delete it after the date", extra={"needs": ["team-back"]})
        refused("a need", 54, "decision or a need")
        waiting(55, "[home] Done already", "home-front: Delete it after the date", status="completed")
        refused("an item that is not open", 55, "is not open")
        clear_wait = {"until": None, "wait_kind": None, "wait_basis": None}
        waiting(56, "[home] Not waiting", "home-front: Delete it after the date"); it = rd(56); [it["metadata"].pop(k) for k in ("until", "wait_kind", "wait_basis")]; (T / "store/g/56.json").write_text(json.dumps(it))
        refused("an item that no longer waits", 56, "no longer waits")
        waiting(57, "[home] Personal board", "home-front: Delete it after the date"); conf(mode="close"); _cfg.CFG.setdefault("board", {})["kind"] = "personal"
        try: refused("a board that is a person's own, whatever its mode", 57, "never closes")
        finally: _cfg.CFG["board"].pop("kind", None)
        waiting(58, "[home] Named board", "home-front: Delete it after the date"); _cfg.CFG.setdefault("behind_frontdoor", {})["board_name"] = "kept-board"; conf(mode="close", never_close=["Kept-Board"])
        try: refused("a board the setting names, whatever its mode", 58, "never closes")
        finally: _cfg.CFG["behind_frontdoor"].pop("board_name", None)

        # ---- 6. a failing judge: logged, the run goes on, exit 0
        clear(); conf(keeper="keeper-session")
        for k, t in enumerate(("Delete the cloud snapshot after the retention date", "Rotate the key on the due date", "Renew the certificate on the due date", "Archive the old logs on the due date")):
            waiting(10 + k, f"[home] wait {k}", f"home-front: {t}", until=40 + k)
        seq = iter([RuntimeError("boom"), {"status": "timeout"}, {"status": "ok", "text": "not json at all"}])
        def flaky(message):
            try: a = next(seq)
            except StopIteration: return ok("LIVE", "Archive the old logs on the due date")
            if isinstance(a, Exception): raise a
            return a
        sent = []; r = sw.run(env(flaky, sent))
        vs = [x["verdict"] for x in log()]
        check("6 an error, a timeout and junk are logged and the fourth item is still judged", r["failed"] == 3 and r["calls"] == 4 and vs == ["error", "timeout", "badjson", "LIVE"], (r, vs))
        check("6 nothing is told for a failed call", not sent, sent)
        p = subprocess.run([sys.executable, "-m", "stackshot.audit.stale_waits", "--dry-run"], capture_output=True, text=True, cwd=STACK, env=os.environ, timeout=120)
        check("6 the command exits 0 and says what it would do", p.returncode == 0 and "stale waits: mode report" in p.stdout, (p.returncode, p.stdout[-300:], p.stderr[-300:]))
        check("6 a wrong argument is exit 2", subprocess.run([sys.executable, "-m", "stackshot.audit.stale_waits", "--nope"], capture_output=True, text=True, cwd=STACK, env=os.environ, timeout=120).returncode == 2)

        # ---- 7. every board, once
        from stackshot.core.boards import Board
        bs = [Board("main", "", T / "store", T / "state", "", "shared"), Board("two", str(T / "two.toml"), T / "store", T / "state", "", "shared"), Board("client", "", None, None, "x"), Board("three", "c.toml", T / "store", T / "state", "", "shared")]
        seen = []
        def runner(b):
            seen.append(b.name)
            if b.name == "two": raise RuntimeError("one board fails")
            return 0, f"ran {b.name}"
        out = swb.run(runner=runner, boards=bs)
        check("7 each board with a store is run once, in order, and one failure stops no other", seen == ["main", "two", "three"] and [(n, c) for n, c, _t in out] == [("main", 0), ("two", None), ("client", 0), ("three", 0)], out)
        cmd, e = swb._child(bs[1], False)
        check("7 each board runs as a process of its own with its own config", cmd[-1] == "stackshot.audit.stale_waits" and e["STACKSHOT_CONFIG"] == str(T / "two.toml"), (cmd, e.get("STACKSHOT_CONFIG")))
        check("7 the main board keeps the environment's config", "STACKSHOT_CONFIG" in swb._child(bs[0], False)[1] and swb._child(bs[0], False)[1]["STACKSHOT_CONFIG"] == os.environ["STACKSHOT_CONFIG"])

        # ---- 8. who the digest goes to when no keeper is configured
        import _stored_roles
        def finding():
            clear(); waiting(10, "[home] Delete the old cloud snapshot", "home-front: Delete the cloud snapshot after the retention date", done=("home-front: Copy the snapshot",))
            return Judge(ok("REWORD", "Delete the cloud snapshot after the retention date", "only the dated delete is left"))
        def told_to():
            sent = []; r = sw.run(env(finding(), sent))
            return [to for to, _text in sent], r
        def record_board(**fields):
            path = T / "store/project-record.json"
            doc = json.loads(path.read_text()) if path.exists() else {"projects": {}}
            doc.pop("board", None)
            if fields: doc["board"] = fields
            path.write_text(json.dumps(doc))
        AUDIT["builder"] = "gone-engineer"; record_board(builder="team-back")
        got, r = told_to()
        check("8 a setting that names no agent of this board is passed over for the record's builder", got == ["team-back"], (got, r))
        AUDIT["builder"] = ""; record_board(builder="gone-engineer"); _stored_roles.write(T / "store", {"projects/alpha": {"team-back": "builder"}})
        got, r = told_to()
        check("8 a retired builder in the record is passed over for the builder of the audit's project", got == ["team-back"], (got, r))
        record_board(); _stored_roles.forget(T / "store")
        got, r = told_to()
        check("8 with no agent to name, nothing is sent to a default name", got == [] and r["told"] == 0 and r.get("undelivered") == 1 and log()[-1]["verdict"] == "digest-failed", (got, r, log()[-1:]))

        # ---- 9. a digest that was not delivered is sent again
        AUDIT["builder"] = "team-back"
        j = finding(); sent = []; r = sw.run(env(j, sent, send_ok=False))
        check("9 a refused digest is counted as undelivered", len(sent) == 1 and r["told"] == 0 and r.get("undelivered") == 1, (sent, r))
        sent = []; r = sw.run(env(j, sent, clock=lambda: now0 + HOUR))
        check("9 the next run sends the finding again, without asking the model again", len(sent) == 1 and SH(10) in sent[0][1] and r["told"] == 1 and r["calls"] == 0 and len(j.packs) == 1, (sent, r))
        sent = []; r = sw.run(env(j, sent, clock=lambda: now0 + 2 * HOUR))
        check("9 a delivered finding is not sent again", not sent and r["told"] == 0, (sent, r))
        clear(); conf(keeper="keeper-session", max_calls=30)
        for k in range(30):
            waiting(100 + k, f"[home] Delete the old cloud snapshot number {k} " + "x" * 60, "home-front: Delete the cloud snapshot after the retention date")
        j = Judge(ok("REWORD", "Delete the cloud snapshot after the retention date", "only the dated delete is left " * 8))
        sent = []; rounds = []
        for k in range(8):
            before = len(sent); r = sw.run(env(j, sent, clock=lambda k=k: now0 + k * 60))
            if len(sent) == before: break
            rounds.append(r["told"])
        named = [n for n in range(30) if sum(f"- {SH(100 + n)} " in text for _to, text in sent) == 1]
        check("9 many findings go in digests a message holds, each named once", all(len(text) <= 4000 for _to, text in sent) and len(named) == 30 and sum(rounds) == 30, (rounds, [len(text) for _to, text in sent], len(named)))

        # ---- 10. exit codes
        real_env, real_run = sw.Env, sw.run
        try:
            j = finding(); sw.Env = lambda: env_of(j, False)
            def env_of(judge, delivered): sw.Env = real_env; return env(judge, [], send_ok=delivered)
            code = sw.main([])
            check("10 an undelivered digest exits non-zero", code == 1, code)
            sw.run = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
            code = sw.main([])
            check("10 a crashed board exits non-zero", code == 1, code)
        finally: sw.Env, sw.run = real_env, real_run
        real_listing, real_one = swb._boards.listing, swb._run_one
        try:
            swb._boards.listing = lambda *a, **k: ([bs[0], bs[1]], [])
            swb._run_one = lambda b, dry=False: (1, "failed") if b.name == "two" else (0, "ran")
            code = swb.main([])
            check("10 the all-boards runner exits non-zero when a board failed", code == 1, code)
            swb._boards.listing = lambda *a, **k: ([bs[0]], [("five", "no toml")])
            code = swb.main([])
            check("10 and when a board cannot be read", code == 1, code)
            swb._boards.listing = lambda *a, **k: ([bs[0]], [])
            code = swb.main([])
            check("10 and 0 when every board ran", code == 0, code)
        finally: swb._boards.listing, swb._run_one = real_listing, real_one
    finally:
        import _scratch as _s; _s.cleanup()

    print(("ok" if not fails else "FAILED") + f": stale waits scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_stale_wake():
    """Scenario test for the stale wake (audit/stale_wake.py, service/audit_ticks._stale_wake_tick, run from the ten-minute audit tick): an open item a session moves, with no visible activity (`metadata.last_activity`)
for more than 60 minutes, wakes its mover ONCE with a message naming the item and quoting its last line, and records `metadata.stale_wake = {at, for}` and a History line "woke <mover> at <time>". A later write moves the
last-activity record on, so a second stale spell wakes again; one spell wakes once. The rule has no key of its own and is the same on every board where `[audit] enabled` is true. Fixture items in a temporary store, a
fake clock, no live store, no network, no message really sent.

  1  an item whose mover is a session, last activity 61 minutes ago: woken once, the message names the item and quotes its last line, one History line, the record is saved, last_activity is not moved by it; a second tick wakes nobody
  2  59 minutes and exactly 60 minutes: not woken (strictly more than an hour, as the row reads red)
  3  an item already woken for its last-activity record: not woken
  4  an item parked on a time wait (`until`), and one on hold: not woken, however old
  5  an item whose mover is the owner: not woken
  6  a completed item: not woken
  7  an item written after its wake and stale again: woken a second time, once
  8  a front agent's item and an item queued nowhere else: only the session mover is woken; one message for a mover with two stale items
  9  two boards (two names): the rule fires on both, with the same text
  10 an audit that is off does nothing; the ten-minute tick runs the rule
  11 an offline mover: the wake is recorded and the History line is written (the message waits in the mover's queue)"""
    import io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="stalewake-"); T = pathlib.Path(tmp)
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
    _stored_roles.backfill(T / "store")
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
        from stackshot.audit import stale_wake as SW
    except ImportError:
        SW = None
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

    def put(i, mover="builder-a", status="open", act=61, description=DESC, la=True, what="step 2 done", **meta):
        """An item on `mover`; its last visible activity was `act` minutes before now0 (the record `last_activity`, kind update, `what` its words; `la=False` stores none)."""
        base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
        base.update(meta)
        at = now0 - act * MIN
        if la: base.setdefault("last_activity", {"at": at, "kind": "update", "what": what})
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                           "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
    def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
    def mt(i): return rd(i)["metadata"]
    def wipe():
        for p_ in (T / "store/g").glob("*.json"): p_.unlink()
        sent.clear()
    def tick(at=None, env=None):
        """One pass of the stale wake at `at` (default now0) -> the ids woken (None when the pass does not exist)."""
        at = now0 if at is None else at
        CLK.t = at
        try: return audit_ticks_svc._stale_wake_tick(now=at, env=env)
        except AttributeError: return None
        finally: CLK.t = None
    def to(name): return [x for x in sent if x[1] == U[name]]
    def history(i): return [e["text"] for e in ST.log_of(mt(i))]
    class _Err:
        def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
        def __exit__(self, *a): sys.stderr = self.old
        @property
        def text(self): return self.buf.getvalue()
    def until(minutes_ahead):
        import datetime as _dt
        return _dt.datetime.fromtimestamp(now0 + minutes_ahead * MIN, _cfg.tz()).strftime("%Y-%m-%dT%H:%M")

    # ================================================================ 1. 61 minutes: woken once
    wipe(); put(7, act=61, what="verified the export on staging")
    la_before = mt(7)["last_activity"]
    got = tick()
    told = to("builder-a"); text = told[0][2] if told else ""
    check("1 item 7 is woken", got == ["g7"], got)
    check("1 the mover alone is told, once", len(told) == 1 and len(sent) == 1, sent)
    check("1 the message names the item and quotes its last line", _gh.shown("g7") in text and "verified the export on staging" in text and "over an hour" in text, text)
    check("1 the message says what to do", "Write where it really stands" in text and "do its next step" in text, text)
    check("1 the record is saved: when, and the activity it was for", mt(7).get("stale_wake") == {"at": now0, "for": la_before["at"]}, mt(7).get("stale_wake"))
    check("1 one History line says who was woken and when", len([h for h in history(7) if h.startswith("woke ")]) == 1 and "woke builder-a at " in " ".join(history(7)), history(7))
    check("1 the wake is no activity: last_activity is as it was", mt(7)["last_activity"] == la_before, mt(7)["last_activity"])
    check("1 the item is not edited: open, next as written", rd(7)["status"] == "open" and mt(7)["next"] == "builder-a: do the thing")
    n = len(sent)
    check("1 the next ticks of the same spell wake nobody", tick(now0 + 10 * MIN) == [] and tick(now0 + 50 * MIN) == [] and len(sent) == n and len(history(7)) == 1, (sent, history(7)))

    # ================================================================ 2. 59 minutes and exactly 60
    wipe(); put(7, act=59)
    check("2 59 minutes is not woken", tick() == [] and sent == [], sent)
    wipe(); put(7, act=60)
    check("2 exactly 60 minutes is not woken (strictly more)", tick() == [] and sent == [], sent)
    check("2 a minute later it is", tick(now0 + MIN) == ["g7"], sent)

    # ================================================================ 3. already woken
    wipe(); put(7, act=90, stale_wake={"at": now0 - 20 * MIN, "for": now0 - 90 * MIN})
    check("3 an item already woken for its record is not woken again", tick() == [] and sent == [] and history(7) == [], sent)

    # ================================================================ 4. parked
    wipe(); put(7, act=120, wait_kind="time", until=until(300), next="builder-a: wait for the date")
    check("4 an item parked on a time wait (until) is not woken", tick() == [] and sent == [] and "stale_wake" not in mt(7), (sent, mt(7)))
    wipe(); put(7, act=120, hold=True)
    check("4 an item on hold is not woken", tick() == [] and sent == [], sent)

    # ================================================================ 5. the owner's item
    owner = _cfg.owner()
    wipe(); put(7, mover=owner, act=120, needs=[owner])
    check("5 an item whose mover is the owner is not woken", tick() == [] and sent == [], (sent, owner))

    # ================================================================ 6. completed
    wipe(); put(7, status="completed", act=120, outcome="done")
    check("6 a completed item is not woken", tick() == [] and sent == [], sent)

    # ================================================================ 7. written after its wake, stale again
    wipe(); put(7, act=130, what="first spell line", stale_wake={"at": now0 - 100 * MIN, "for": now0 - 130 * MIN})
    check("7 the first spell is woken already: nobody is told", tick() == [] and sent == [], sent)
    d = rd(7); d["metadata"]["last_activity"] = {"at": now0 - 70 * MIN, "kind": "update", "what": "wrote the real state"}; (T / "store/g/7.json").write_text(json.dumps(d))
    got = tick(); text = to("builder-a")[0][2] if to("builder-a") else ""
    check("7 a write after the wake, stale again 70 minutes on: woken a second time", got == ["g7"] and len(sent) == 1 and "wrote the real state" in text, (got, sent))
    check("7 the record is for the new activity", mt(7)["stale_wake"]["for"] == now0 - 70 * MIN and mt(7)["stale_wake"]["at"] == now0, mt(7)["stale_wake"])
    check("7 ...and the same spell wakes once", tick(now0 + 10 * MIN) == [] and len(sent) == 1, sent)

    # ================================================================ 8. one mover, two items; a front agent
    wipe(); put(7, act=70, what="line seven"); put(9, act=80, what="line nine")
    got = tick(); told = to("builder-a")
    check("8 both items woken, one message for the mover", got == ["g7", "g9"] and len(told) == 1 and "line seven" in told[0][2] and "line nine" in told[0][2], (got, sent))
    import stackshot.audit.audit_run as _arun
    wipe(); put(7, mover="home-main", act=120)
    check("8 a front agent's item is not woken", tick(env=_arun.Env(front=lambda who, project: who == "home-main")) == [] and sent == [], sent)
    wipe(); put(7, act=120, la=False)
    check("8 an item with no activity record is not woken (nothing is made up)", tick() == [] and sent == [], sent)

    # ================================================================ 9. two boards
    texts = {}
    for name in ("alpha", "beta"):
        _bn_old = _bn._own_name; _bn._own_name = lambda name=name: name
        try:
            wipe(); put(7, act=61)
            got = tick(); texts[name] = to("builder-a")[0][2] if to("builder-a") else ""
            check(f"9 board {name}: woken once", got == ["g7"] and len(sent) == 1, (got, sent))
        finally: _bn._own_name = _bn_old
    check("9 the text is the same on both boards", texts.get("alpha", "x").replace("projects/alpha", "P").replace("alpha", "<b>") == texts.get("beta", "y").replace("projects/alpha", "P").replace("beta", "<b>") and bool(texts.get("alpha")), texts)

    # ================================================================ 10. audit off; the tick runs it
    wipe(); put(7, act=61)
    _cfg.CFG["audit"]["enabled"] = False
    try: r = audit_ticks_svc._silence_tick()
    finally: _cfg.CFG["audit"]["enabled"] = True
    check("10 an audit that is off does nothing", r is None and sent == [] and "stale_wake" not in mt(7) and history(7) == [], (r, sent))
    with _Err() as e10:
        try: audit_ticks_svc._silence_tick()
        except Exception as ex: print(ex)
    check("10 the ten-minute tick wakes the mover", any(x[1] == U["builder-a"] and "nothing visible has happened" in x[2] for x in sent) and "stale_wake" in mt(7), (sent, e10.text[-400:]))

    # ================================================================ 11. an offline mover
    handoff_svc.handoff_status = lambda who, idx=None: ("", 0)
    wipe(); put(7, act=61, what="waiting for its turn")
    check("11 an offline mover: the wake is recorded and the History line says so", tick() == ["g7"] and "stale_wake" in mt(7) and any(h.startswith("woke builder-a at ") for h in history(7)), (sent, history(7)))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "stale_passes", [("stale_feed", part_stale_feed, []), ("stale_waits", part_stale_waits, []), ("stale_wake", part_stale_wake, [])])
