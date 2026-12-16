"""Scenario tests for the picker of a waiting item (who takes the item when its wait ends: stored as `mover`, the one field for whose move it is), in three parts that each run in a process of their own: fixture data, no live store, no network, no server socket.
The first two parts were parts of the suite mover_writers (picker_one_reader and mover_picker), the third was the suite picker_stored_as_mover. They set up different instances (the first switches the audit on and gives the process a HOME of its own, and replaces the senders of a wake and the fleet's liveness; the second leaves the audit off
and replaces neither), and the server modules read their config and keep module state when they are imported, so each part runs in a process of its own (this file started again with `--part <name>`), and the parent adds their checks up:
the final line is the sum. The old key `post_wake_mover` is retired: nothing reads it, writes it or takes it as a parameter (the part picker_stored_as_mover is the scenario that proves that).

Part `picker_one_reader` (formerly the suite picker_one_reader):

Scenario test for the one reader of a waiting item's stored picker, and the safe `settle` — fixture data, no live store, no network, no server socket.

A waiting item's picker (who takes it when the wait ends) is stored under `mover`. Every reader goes through `model.stored_picker` (and
`watchers.was_picker` for a `watch.was` snapshot), so the two forms read the same everywhere. `model.settle`'s waiting branch (a stored mover that is he, on an item that stood his and now waits)
runs only from the update path (`waiting=True`): the on-save backstop and the start repair leave a waiting item's stored mover alone, since that is where "he picks it up when the wait ends" is written. Covered:

  1  one reader     the picker table through stored_picker, derive, Wait.mover, the view-only wait, waiting.mover_of, telling.held_by, the orphan hand-over's keys and was_picker (old and new snapshot)
  2  end of a wait  a wait on a date alone with a stored mover and external in needs ends through end_date; with nothing stored through end_date; with a stored mover and no external through turn_alive
  3  settle         the waiting branch only with waiting=True; the alive branches as they were; the on-save backstop and the start repair leave a waiting item's stored mover alone
  4  writers        each writer that turns an item that stood his into a waiting one, and what it leaves stored: the update path, a decision's hand-over, the watchers' turn to him, the board answer, the wait-end fix
  5  phase          waiting before your move before on agent, for a table of items

Part `mover_picker` (formerly the suite mover_picker):

Scenario test for the picker: on a waiting item `mover` is who picks it up when the wait ends (the read side of "one mover") — fixture data, no live store, no network, no server socket.

An item has one mover field. While it is alive it says who moves the item now; while it waits it says who picks the item up when the wait ends. `then` stands only while the owner is the effective mover (an alive item he moves, a waiting one he picks up). Covered:

  * model.derive: the picker is the stored mover (the word none is no mover), else the default (the builder or -main agent; the owner for a relay); the item's own `mover` stays empty while it waits; no conflict is named for a mover on a waiting item or a `then` beside an agent.
  * `then`: read beside the owner (alive, or the waiting item he picks up), not beside an agent, not stored-and-ignored into a conflict.
  * model.words: `· mover X`, `· mover <owner> (then Y)`.
  * model.settle (waiting=True, the update path's call): a wait that replaces his state makes the agent in `then` the picker; a stored agent mover on a waiting item is never dropped.
  * the server readers: `held_by`, get's mover and then lines, the model-conflict lines.
  * the watchers: a wake the owner picks up keeps the stored `then`; "not yet" keeps the picker (mover) the wait had.
  * the renderer's who line.

Part `picker_stored_as_mover` (formerly the suite picker_stored_as_mover):

Scenario test: the agent a waiting item was handed to stays its live mover when the wait or the hold ends — fixture data, no live store, no network, no server socket.

A waiting item stores who picks it up when the wait ends as `mover`. A wait or a hold never changes who moves the item: only a `mover` write or a hand-over
does. So `clear_wait` and `clear_hold` leave the agent the item was handed to as the mover, never the default mover (the project's builder),  Covered:

  A  hand-over       a decision's hand-over of a hold with a wake, a parked item and a wait on a date alone, then clear_hold / clear_wait, with the guards off and on
  B  wait-end fix    the filing pass's fix of an after, event and anchor wait stores the picker as `mover`; clear_wait leaves that agent as the mover
  C  snapshot        remember and restore_wait hold and put back the picker as `mover` (an old snapshot too); the server's own answers on a snapshot
  D  stored picker   an item whose picker is its `mover`: clear_wait and clear_hold keep its agent as the mover; an owner picker, a `mover=` in the same call, clear_mover
  E  no fallback     none of the above makes the default mover the mover or tells it
  F  every shape     an old plain hold, a wait that goes on beside external, a hold beside a time wait, the picker read before the write is the mover after it
  F+ same call       a hand-off by needs or agent in the same call decides who moves, so no picker is kept; clear_wait beside clear_hold on a relay wait with no flag keeps it

    tests/run-suite picker_reader        -> exit 0 / 1"""
import datetime, json, logging, os, pathlib, re, shutil, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)
NAMES = ("zed-stew", "zed-back", "zed-helper", "zed-front")
DAY = 86400.0
DESC = "- A thing\n- It lives here\n- Done when done"


def _setup(prefix, *, audit, home):
    """The part's scratch folder with its instance (stackshot.toml, every path inside the folder, the fixtures' timezone and prefixes, transcripts inside the folder, the marks switch off; audit: the audit on),
    RULES.md, the environment the server reads (home: the process gets a HOME of its own in the folder), the fleet, the project page and the registry. Returns (tmp, T, U, now0)."""
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp); _made.append(tmp)
    toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[zed] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    if audit:
        toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    env = dict(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    if home:
        (T / "home/.claude/sessions").mkdir(parents=True); env["HOME"] = str(T / "home")
    os.environ.update(env); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-zed"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/zedwork": {"title": "Zedwork", "name": "Zedwork", "org": "zed", "tags": [], "type": "project",
                                                                                       "session": "zed-stew", "status": "active", "board": [], "board_open": 0,
                                                                                       "agents": {"zed-front": "the front", "zed-back": "the back", "zed-helper": "the helper"},
                                                                                       "back_agents": {"zed-back": "the back", "zed-helper": "the helper"}}}}))
    (T / "brain/projects/zedwork.md").write_text("---\ntitle: Zedwork\ndisplay-name: zed-stew\nagents:\n  zed-front: the front\n  background:\n    zed-back: the back\n    zed-helper: the helper\n---\n\n# Zedwork\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    return tmp, T, U, now0


def _store_helpers(T, now0, U):
    """item(i, ...) writes an item of the fixture store (store a, or `store`), rd(i) reads it back, mt(i) is its metadata."""
    def item(i, status="open", subject=None, store="a", **meta):
        su = now0 - 10 * DAY
        (T / f"store/{store}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[zed] item {i}", "description": DESC, "status": status,
                                                                 "updated": su, "state_updated": su, "confirmed": su,
                                                                 "metadata": {"owner": U["zed-front"], "project": "projects/zedwork", "next": "zed-back: do the thing", **meta}}))
    def rd(i, store="a"): return json.loads((T / f"store/{store}/{i}.json").read_text())
    def mt(i, store="a"): return rd(i, store)["metadata"]
    return item, rd, mt


def _checker():
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    return check, fails, ran


# ================================================================ part picker_one_reader
def part_picker_one_reader():
    tmp, T, U, now0 = _setup("pickerone-", audit=True, home=True)
    item, rd, mt = _store_helpers(T, now0, U)
    check, fails, ran = _checker()
    OLD = now0 - 3 * 3600.0          # last written three hours ago: past the settle window
    logging.disable(logging.INFO)
    from stackshot.core import members as _members
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model; from stackshot.waits import waiting, watchers as wk
    from stackshot.service import answer as answer_svc
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.service import mover_steps as _mover_steps
    from stackshot.waits import handoff as _ho
    from stackshot.audit import audit_run as AR
    from stackshot.core import config as _cfg
    from stackshot.service import store as _service_store
    from stackshot.service import handoff as handoff_svc
    from stackshot.service import migrations as migsvc
    from stackshot.service import watching as watching_svc
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import writes
    from stackshot.service import event_waits as evwaits_svc
    from stackshot.service import telling
    from stackshot.service import wait_gates as wait_gates_svc, released as released_svc
    from stackshot.service import answer_handover as handover_svc
    from stackshot.fleet import liveness as LV
    from stackshot.web import home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    SENT = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag))
    telling.front_sender = lambda who: False
    released_svc._own_repo = lambda: "acme/widgets"
    wait_gates_svc._evwait_preread = lambda kind, phrase: None
    evwaits_svc.evw_boxes = lambda: {}
    LV.puller_online = lambda rec: bool(rec)
    (T / "state").mkdir(parents=True, exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFG = _cfg.CFG.setdefault("model", {}); CFG.update(guards=False, watchers=True, pause=False)
    ZONE_HOURS = 4
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, HELP, FRONT = "zed-back", "zed-helper", "zed-front"
    OWN = model.item_person().name
    FB = telling.fallback_mover("projects/zedwork")
    assert FB, FB
    FUT = day(5)
    D = lambda **m: model.derive({"status": "open", "metadata": {"project": "projects/zedwork", **m}}, now0)
    def its(**meta): return {"status": "open", "metadata": {"project": "projects/zedwork", **meta}}
    def guards(on):
        CFG["guards"] = on

    # ================================================================ 1. one reader
    # the picker as stored → what every reader says. (stored mover) → the picker; "" is no stored picker.
    TABLE = [
                ("mover only",                           dict(mover=HELP),                                 HELP),
        ("a mover that is he, no legacy key",    dict(mover=OWN),                                  OWN),
        ("the word none as a mover",             dict(mover="None"),                               ""),
                ("neither",                              dict(),                                           ""),
        ("whitespace is collapsed",              dict(mover="  zed-helper  "),                     HELP),
    ]
    for label, st, want in TABLE:
        check(f"1 stored_picker: {label}", model.stored_picker(st) == want, model.stored_picker(st))
    check("1 stored_picker: a missing metadata reads as nothing stored", model.stored_picker({}) == "" and model.stored_picker(None) == "", None)

    BASE = dict(needs=[BACK], hold=True, wake=FUT, wait_kind="time")
    for label, st, want in TABLE:
        mod = D(**BASE, **st)
        exp = want or BACK        # the default picker when none is stored: the first session in needs
        check(f"1 derive: {label}: the wait's mover is the picker, explicit exactly when one is stored", mod.wait.mover == exp and mod.wait.mover_explicit == bool(want) and mod.picker == exp, mod)
        check(f"1 derive: {label}: the item's own mover stays empty while it waits", mod.mover == "", mod)
        # the reading of a stored wait the clock has outdated (a view-only wait), read by the same helper
        alive_mod = D(needs=[BACK], **st)
        wm = model._wait_of(its(needs=[BACK], **st), alive_mod, "time")
        check(f"1 view-only wait: {label}", wm.wait.mover == (want or alive_mod.mover) and wm.wait.mover_explicit == bool(want), wm)
        mo = waiting.mover_of({"needs": [], "project": "projects/zedwork", **st})
        exp_mo = (want if want and want != OWN else (model.pick_who(st.get("mover")) if model.pick_who(st.get("mover")) and model.pick_who(st.get("mover")) != OWN else "")) or waiting.fallback_mover("projects/zedwork")
        check(f"1 mover_of: {label}", mo == {"kind": "session", "who": exp_mo}, mo)
        check(f"1 mover_of: {label}: the owner is never returned as a session name", not _members.is_member(mo["who"]), mo)

    # a stored picker the item never names in needs is who holds a waiting item (held_by): a stored mover reads as `mover`
    item(1, needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP, subject="[zed] a picker by mover")
    item(2, needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP, subject="[zed] a picker by the old name")
    item(4, needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=OWN, then=HELP, subject="[zed] he picks it up")
    HB = lambda n: telling.held_by(_service_store._load(f"a{n}"))
    check("1 held_by: a picker stored as mover holds the item, worded mover (the notice text does not change)", HB(1) == (HELP, "mover"), HB(1))
    check("1 held_by: …he picks it up: the then beside him holds it", HB(4) == (HELP, "then"), HB(4))
    check("1 held_by: the same agent through either key", HB(1)[0] == HB(2)[0] == HELP, (HB(1), HB(2)))

    # the audit's hand-over to the closest live agent follows the stored mover
    def orphan(**meta):
        it = {"id": "950", "gid": "a950", "subject": "[zed] orphan", "status": "open", "metadata": {"project": "projects/zedwork", "needs": [BACK], **meta}}
        handoff_svc.handoff_write_move(it, _ho.Step("move", "a950", "its holder is gone", frm=BACK, to=HELP, via="orphan"), now0)
        return it["metadata"]
    m_ = orphan(mover=BACK, hold=True, wake=FUT, wait_kind="time")
    m_ = orphan(mover=BACK, hold=True, wake=FUT, wait_kind="time")

    # a watch.was snapshot: under mover
    check("1 was_picker: …a new one (mover)", wk.was_picker({"mover": HELP, "wait_kind": "relay"}) == HELP, None)
    check("1 was_picker: …none, or no snapshot, names nobody", wk.was_picker({"mover": "none"}) == "" and wk.was_picker({}) == "" and wk.was_picker(None) == "", None)
    # and the server's read of it: his "arrived" or his words on a relay go to the agent the snapshot names, either form
    for n, was in ((7, {"mover": HELP}),):
        key = sorted(was)[0]
        ASKED = dict(needs=["decision"], ask="Did it arrive?", options=[{"label": "Arrived"}],
                     watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), **was}, "at": now0})
        item(n, subject=f"[zed] was {n}", **ASKED)
        m_ = dict(mt(n))
        r = wait_gates_svc._watch_answer(rd(n), m_, {"do": "arrived", "text": "", "date": ""}, now0)
        check(f"1 _watch_answer arrived: a snapshot under {key}: the item goes to the agent it names, alive", m_.get("mover") == HELP and m_.get("needs") == [HELP] and HELP in r, (r, m_))
        item(n + 10, subject=f"[zed] was words {n}", **ASKED)
        m_ = dict(mt(n + 10))
        r = wait_gates_svc._watch_answer(rd(n + 10), m_, {"do": "words", "text": "not yet", "date": ""}, now0)
        check(f"1 _watch_answer words: a snapshot under {key}: the agent it names has the item", m_.get("mover") == HELP and m_.get("needs") == [HELP] and HELP in r, (r, m_))

    # ================================================================ 2. the end of a wait on a date alone
    def fire(n, **meta):
        """an item that waits on a date alone (no wait_kind), the date passed: run the watchers' pass and return what was stored."""
        item(n, needs=[BACK], until=day(-1), **meta)
        SENT.clear(); moved = watching_svc.watch_pass()
        return f"a{n}" in moved, mt(n)
    ok_, m_ = fire(20, mover=HELP)
    ok_, m_ = fire(21, mover=HELP, then=FRONT)
    check("2 …a then stored beside it goes with the wait, as turn_alive drops it", ok_ and m_.get("mover") == HELP and "then" not in m_, m_)
    ok_, m_ = fire(22)
    check("2 a date-only wait with nothing stored ends through end_date: needs stays as stored, the arrival is recorded, no mover is written",
          ok_ and m_.get("needs") == [BACK] and "mover" not in m_ and m_.get("woke", {}).get("to") == BACK and "until" not in m_, m_)
    ok_, m_ = fire(23, mover=HELP)
    ok_, m_ = fire(24, mover="none")
    check("2 …the word none as a mover is no stored picker: end_date, needs stays", ok_ and m_.get("needs") == [BACK] and m_.get("mover") == "none", m_)
    ok_, m_ = fire(25, mover=OWN, then=HELP)
    check("2 a date-only wait he picks up turns to him with his ask, the then kept beside him (unchanged)", ok_ and m_.get("needs") == ["decision"] and m_.get("then") == HELP and "mover" not in m_, m_)
    item(26, needs=[BACK], wait_kind="time", wake=day(-1), mover=HELP, hold=True)
    moved = watching_svc.watch_pass()
    check("2 a wait with a kind and a stored mover still ends through turn_alive (unchanged)", "a26" in moved and mt(26).get("needs") == [HELP] and mt(26).get("mover") == HELP, mt(26))

    # the end of a wait on a date alone, by what the item stores and whether `external` is in its needs. With external the item goes back to others at its date, as it always did: a stored mover alone ends it on the date
    # (end_date, needs as stored). Without external a stored mover turns it. Two forms of the date: until, and a hold with a wake.
    PICKERS = (("stored mover only", dict(mover=HELP), True, False), ("neither", dict(), False, False))
    NUM = 200
    for ext_, needs_ in ((True, ["external"]), (False, [BACK])):
        for plabel, st, has_any, has_legacy in PICKERS:
            for dlabel, date in (("until", dict(until=day(-1))), ("wake", dict(hold=True, wake=day(-1)))):
                NUM += 1
                item(NUM, needs=list(needs_), **date, **st)
                SENT.clear(); moved = watching_svc.watch_pass() if dlabel == "until" else wakes_svc.wake_pass(); m_ = mt(NUM)      # a stored until is the watchers' pass; a hold with a wake is the wake pass's
                turns = False if ext_ else has_any          # with external the date ends it as stored; without, a stored mover turns it
                want_needs = [HELP] if turns else list(needs_)
                if dlabel == "until":
                    check(f"2 external={ext_}, {plabel}, a kind-less until: {'turns to the picker (needs is the picker)' if turns else 'ends on the date (needs stays as stored)'}",
                          f"a{NUM}" in moved and m_.get("needs") == want_needs and "woke" in m_ and "until" not in m_
                          and (m_.get("mover") == HELP if turns else m_.get("mover") == st.get("mover")), m_)
                else:      # a hold with a wake and no kind is the wake pass's (no watcher owns it): the hold and wake go, and needs and the stored picker keys stay exactly as stored, on main and here
                    check(f"2 external={ext_}, {plabel}, a kind-less hold with a wake: released by the wake pass, needs and the stored mover as stored",
                          f"a{NUM}" in moved and m_.get("needs") == list(needs_) and "hold" not in m_ and "wake" not in m_ and m_.get("mover") == st.get("mover"), m_)
    check("2 _ends_on_the_date: a wait with a kind never ends on the date; a missing needs reads as no external",
          not watching_svc._ends_on_the_date({"wait_kind": "time"}, D(needs=[BACK], hold=True, wake=FUT, wait_kind="time")) and watching_svc._ends_on_the_date({}, D(hold=True, wake=FUT)), None)

    # ================================================================ 3. settle
    WAITING_HIS = lambda **m: its(mover=OWN, until=FUT, **m)
    check("3 settle: the waiting branch is off by default: a waiting item that stood his keeps its stored mover=he (mover only)", model.settle(WAITING_HIS(needs=[BACK]), True) is None, None)
    check("3 settle: …also with an agent in then", model.settle(WAITING_HIS(needs=[BACK], then=BACK), True) is None, None)
    check("3 settle: waiting=True, an agent in then: it picks the item up, then goes", model.settle(WAITING_HIS(needs=[BACK], then=BACK), True, waiting=True) == {"mover": BACK, "then": ""}, None)
    check("3 settle: waiting=True, no agent in then: only the mover goes", model.settle(WAITING_HIS(needs=[BACK]), True, waiting=True) == {"mover": ""}, None)
    check("3 settle: waiting=True still needs the proof that it stood his, and leaves an agent's stored mover alone", model.settle(WAITING_HIS(needs=[BACK], then=BACK), False, waiting=True) is None
          and model.settle(its(mover=HELP, needs=[BACK], until=FUT), True, waiting=True) is None, None)
    # the alive branches are as they were, with the parameter either way
    for w_ in (False, True):
        check(f"3 settle alive (waiting={w_}): an agent mover on an item in his state becomes he, the agent in then", model.settle(its(mover=BACK, needs=["decision"], ask="Decide: x"), False, waiting=w_) == {"mover": OWN, "then": BACK}, None)
        check(f"3 settle alive (waiting={w_}): the hand-back: he as mover on an agent's item that stood his: the agent in then is the mover, then goes", model.settle(its(mover=OWN, then=BACK, needs=[BACK]), True, waiting=w_) == {"mover": BACK, "then": ""}, None)
        check(f"3 settle alive (waiting={w_}): …with no agent in then only the mover goes", model.settle(its(mover=OWN, needs=[BACK]), True, waiting=w_) == {"mover": ""}, None)
        check(f"3 settle alive (waiting={w_}): …and with no proof it stood his nothing changes", model.settle(its(mover=OWN, then=BACK, needs=[BACK]), False, waiting=w_) is None, None)

    # the on-save backstop: an item that stood his is saved as a waiting one with his stored mover: it is left alone
    guards(True)
    try:
        before = its(needs=["decision"], mover=OWN, then=BACK, ask="Decide: x")
        after_ = its(needs=[BACK], mover=OWN, then=BACK, until=FUT)
        check("3 _settle_mover_on_save: a waiting item that stood his keeps its stored mover and then (nothing settled)", _mover_steps._settle_mover_on_save(after_, before) is False and after_["metadata"]["mover"] == OWN and after_["metadata"]["then"] == BACK, after_)
        alive_ = its(needs=[BACK], mover=OWN, then=BACK)
        check("3 _settle_mover_on_save: …an alive agent's item still hands back as before", _mover_steps._settle_mover_on_save(alive_, before) is True and alive_["metadata"].get("mover") == BACK and "then" not in alive_["metadata"], alive_)
        inhis = its(needs=["decision"], mover=BACK, ask="Decide: x")
        check("3 _settle_mover_on_save: …and an agent mover on his item still becomes he", _mover_steps._settle_mover_on_save(inhis, None) is True and inhis["metadata"]["mover"] == OWN and inhis["metadata"]["then"] == BACK, inhis)
        # the real save path
        item(30, needs=[BACK], mover=BACK)
        it_ = _service_store._load("a30"); it_["metadata"]["needs"] = ["decision", BACK]; it_["metadata"]["ask"] = "Decide: x"
        writes.save("a30", it_)
        check("3 writes.save: (probe) his state makes him the mover, the agent in then", mt(30).get("mover") == OWN and mt(30).get("then") == BACK, mt(30))
        it_ = _service_store._load("a30"); it_["metadata"].update(needs=[BACK], until=FUT); it_["metadata"].pop("ask", None)
        writes.save("a30", it_)
        check("3 writes.save: a save where a wait replaces his state leaves his stored mover and then (he picks it up when the wait ends)", mt(30).get("mover") == OWN and mt(30).get("then") == BACK, mt(30))
        # the start repair
        AN = [{"ts": now0 - 3600, "text": "ok", "choice": "Approve"}]
        item(31, needs=[BACK], mover=OWN, then=BACK, until=FUT, answers=AN, subject="[zed] waiting, his stored mover")
        item(32, needs=[BACK], mover=OWN, then=BACK, answers=AN, subject="[zed] alive, his stale mover")
        before31 = (T / "store/a/31.json").read_bytes()
        done = migsvc.migrate_owner_mover()
        check("3 the start repair: a waiting item's stored mover=he is left byte for byte", (T / "store/a/31.json").read_bytes() == before31 and "a31" not in done, (done, mt(31)))
        check("3 the start repair: …an alive agent's item with his stale mover is still handed back", "a32" in done and mt(32).get("mover") == BACK and "then" not in mt(32), (done, mt(32)))
    finally:
        guards(False)

    # ================================================================ 4. the writers: each ends with no stray stored mover
    # the update path: a write that leaves an item that stood his as a waiting one and names no mover (_owner_state_mover → settle(waiting=True))
    guards(True)
    try:
        was_ = {"id": "40", "status": "open", "metadata": {"project": "projects/zedwork", "needs": ["decision"], "mover": OWN, "then": BACK, "ask": "Decide: x"}}
        now_ = {"id": "40", "status": "open", "metadata": {"project": "projects/zedwork", "needs": [BACK], "mover": OWN, "then": BACK, "until": FUT}}
        meta_ = dict(now_["metadata"])
        note = _mover_steps._owner_state_mover({**now_, "metadata": meta_}, meta_, False, was_)
        check("4 update path: the stale mover=he is replaced by the agent in then, then goes, and the model reads the agent as the picker", meta_.get("mover") == BACK and "then" not in meta_ and "mover" in note
              and model.derive({**now_, "metadata": meta_}).wait.mover == BACK, (meta_, note))
        meta_ = {**now_["metadata"], "mover": HELP}
        _mover_steps._owner_state_mover({**now_, "metadata": meta_}, meta_, False, was_)
        meta_ = dict(now_["metadata"])
        note = _mover_steps._owner_state_mover({**now_, "metadata": meta_}, meta_, True, was_)
        check("4 update path: a write that names a mover itself is left alone (named)", note == "" and meta_["mover"] == OWN and meta_["then"] == BACK, (meta_, note))
        meta_ = {k: v for k, v in now_["metadata"].items() if k != "then"}
        _mover_steps._owner_state_mover({**now_, "metadata": meta_}, meta_, False, was_)
        check("4 update path: …no agent in then: only the mover goes", "mover" not in meta_, meta_)
    finally:
        guards(False)

    # a decision's hand-over: his answer on an item that now waits (a park, a pick carrying a wake) pops the mover itself
    for label, kw in (("waiting", dict(waiting=True)), ("parked", dict(parked=True))):
        meta_ = {"project": "projects/zedwork", "needs": [BACK], "mover": OWN, "then": BACK, "hold": True, "wake": FUT, "wait_kind": "time"}
        handover_svc._decision_hand_over(meta_, OWN, BACK, now=now0, **kw)
        check(f"4 _decision_hand_over ({label}): no stored mover=he is left, and the item reads as waiting with an agent picker", "mover" not in meta_ and model.derive(its(**meta_), now0).state == "waiting", meta_)
    meta_ = {"project": "projects/zedwork", "needs": [BACK], "mover": OWN, "then": OWN, "until": FUT}
    handover_svc._decision_hand_over(meta_, OWN, OWN, waiting=True, now=now0)
    check("4 _decision_hand_over: …he as then too: both go", "mover" not in meta_ and "then" not in meta_, meta_)
    meta_ = {"project": "projects/zedwork", "needs": [BACK], "mover": OWN, "then": BACK, "until": FUT}
    handover_svc._decision_hand_over(meta_, OWN, BACK, waiting=True, now=now0)

    # the watchers' turn to him: a wait that ends on a question to him leaves no stored mover (he is the mover by needs=decision), the agent that picks it up after is `then`
    meta_ = {"project": "projects/zedwork", "needs": [BACK], "mover": HELP, "wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1)}
    wk.turn_to_owner(meta_, HELP, "Did it arrive?", [{"label": "Arrived"}], "it is due", now0)
    check("4 turn_to_owner: the stored mover goes, the picker is the then beside him, needs is decision alone", "mover" not in meta_ and meta_.get("then") == HELP and meta_.get("needs") == ["decision"], meta_)

    # the board answer: a watcher ask answered "not yet" puts the wait back with its picker (no stray mover=he), "arrived" gives the item to the picker
    item(41, needs=["decision"], ask="Did it arrive?", options=[{"label": "Arrived"}], subject="[zed] relay answered",
         watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), "mover": HELP}, "at": now0}, then=HELP, mover=OWN)
    m_ = dict(mt(41))
    r = wait_gates_svc._watch_answer(rd(41), m_, {"do": "wait", "text": "", "date": day(9)}, now0)
    check("4 _watch_answer (not yet): the wait is back with its own picker as mover, then goes, no stray mover=he", m_.get("mover") == HELP and "then" not in m_ and m_.get("ask_by") == day(9) and "waits again" in r, (r, m_))
    item(42, needs=["decision"], ask="Did it arrive?", options=[{"label": "Arrived"}], subject="[zed] relay arrived", then=HELP, mover=OWN,
         watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), "mover": HELP}, "at": now0})
    m_ = dict(mt(42))
    r = wait_gates_svc._watch_answer(rd(42), m_, {"do": "arrived", "text": "", "date": ""}, now0)
    check("4 _watch_answer (arrived): the agent has it, alive, no stray mover=he", m_.get("mover") == HELP and m_.get("needs") == [HELP], (r, m_))
    # a decision item parked by his answer through the board's own entry
    item(43, needs=["decision"], mover=OWN, then=BACK, ask="Decide: whether to go ahead \u00b7 Recommend: go \u00b7 Stakes: a day either way \u00b7 By: no date",
         options=[{"label": "Approve", "line": "Go ahead as proposed", "recommended": True}, {"label": "Decline", "line": "Do not go ahead", "recommended": False}],
         hold=True, wake=day(30), hold_set={"by": "t", "at": now0}, subject="[zed] a decision on a parked item")
    r = answer_svc._answer("a43", "Approve", "", "")

    # the wait-end fix: a step in words that waits for another item gets its wait stored with the mover as the picker, never a mover=he
    for p in (T / "store/g").glob("*.json"): p.unlink()
    ROLES = {BACK: {"role": "background"}, HELP: {"role": "background"}, FRONT: {"role": "front"}}
    def env(**kw): return AR.Env(roles=ROLES, fallback=lambda p: FRONT, builder=lambda p: BACK, page_of=lambda p: ("", None), deliver=lambda to, text, fyi=False: (True, "[200] ok"), sessions=lambda: None,
                                 pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}}, **kw)
    def gitem(i, nxt, **meta):
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[zed] item {i}", "description": DESC, "status": "open", "updated": OLD, "written_at": OLD, "written_by": BACK,
                                                        "state_updated": OLD, "confirmed": OLD,
                                                        "metadata": {"owner": U[FRONT], "project": "projects/zedwork", "state": "doing", "needs": [BACK], "next": nxt, **meta}}))
    gitem(9202, "zed-helper: build the thing")
    gitem(9201, "zed-back: wait for board#" "9202 to close, then write the summary")
    (T / "state/audit").mkdir(parents=True, exist_ok=True)
    items_ = {f"g{p.stem}": json.loads(p.read_text()) for p in (T / "store/g").glob("*.json")}
    r = AR.filing_pass(now=now0, items=items_, anchors={}, env=env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=_wait_fixes_svc._wait_end_facts))
    m_ = mt(9201, "g")

    # ================================================================ 5. the phase reads
    PH = [
        ("until set, mover he",                 dict(until=FUT, mover=OWN, needs=[BACK]),                      home.WAITING),
        ("until set, an agent's picker",        dict(until=FUT, mover=HELP, needs=[BACK]),                     home.WAITING),
        ("mover stored, until set",               dict(until=FUT, mover=HELP, needs=[BACK]),           home.WAITING),
        ("a wait with a kind and mover he",     dict(hold=True, wake=FUT, wait_kind="time", mover=OWN, needs=[BACK]), home.WAITING),
        ("alive, mover he",                     dict(mover=OWN, needs=[BACK]),                                 home.YOUR_MOVE),
        ("alive, needs decision",               dict(needs=["decision"], ask="Decide: x"),                     home.YOUR_MOVE),
        ("alive, an agent",                     dict(mover=HELP, needs=[HELP]),                                home.AGENTS),
        ("alive, nothing stored",               dict(needs=[BACK]),                                            home.AGENTS),
    ]
    for label, st, want in PH:
        got = home.list_of(D(**st))
        check(f"5 phase: {label}: {want}", got == want, got)

    return ran, fails


# ================================================================ part mover_picker
def part_mover_picker():
    tmp, T, U, now0 = _setup("moverpicker-", audit=False, home=False)
    item, rd, mt = _store_helpers(T, now0, U)
    check, fails, ran = _checker()
    logging.disable(logging.INFO)
    from stackshot.core import members as _members
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model; from stackshot.waits import waiting, watchers as wk; from stackshot.web import render
    from stackshot.service import answer as answer_svc
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import item_read as _item_read
    from stackshot.core import config as _cfg
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import watching as watching_svc
    from stackshot.web.tools import get as _wt_get
    from stackshot.service import telling
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    SENT = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag))
    (T / "state").mkdir(parents=True, exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFG = _cfg.CFG.setdefault("model", {}); CFG.update(guards=False, watchers=True, pause=False)
    ZONE_HOURS = 4
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, HELP, FRONT = "zed-back", "zed-helper", "zed-front"
    OWN = model.item_person().name
    FB = telling.fallback_mover("projects/zedwork")
    assert FB, FB
    D = lambda **m: model.derive({"status": "open", "metadata": {"project": "projects/zedwork", **m}}, now0)
    W_ = lambda mod: model.words(mod)
    FUT = day(5)

    # ================================================================ derive: the picker
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP)
    check("picker: a stored mover on a waiting item is who picks it up; it is explicit, no conflict is named, and the item's own mover stays empty while it waits",
          m_.state == "waiting" and m_.wait.mover == HELP and m_.wait.mover_explicit and m_.picker == HELP and m_.mover == "" and not m_.conflicts, m_)
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP)
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover="none")
    check("picker: the literal word none stored as a mover is no picker: the default takes it, not explicit, no conflict", m_.wait.mover == BACK and not m_.wait.mover_explicit and not m_.conflicts, m_)
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time")
    check("picker: …neither stored: the default (the first session in needs), not explicit", m_.wait.mover == BACK and not m_.wait.mover_explicit and not m_.conflicts, m_)
    m_ = D(hold=True, wake=FUT, wait_kind="time")
    check("picker: …neither stored and no session in needs: the project's builder or -main agent", m_.wait.mover == FB and not m_.wait.mover_explicit, m_)
    m_ = D(needs=[BACK], wait_kind="relay", wait_event="the reply", ask_by=FUT)
    check("picker: a relay with nothing stored: the owner (the ask-by day turns the item to him)", m_.wait.mover == OWN and not m_.wait.mover_explicit, m_)
    m_ = D(needs=[BACK], wait_kind="relay", wait_event="the reply", ask_by=FUT, mover=HELP)
    check("picker: …a relay with a stored mover: that agent picks it up after his answer", m_.wait.mover == HELP and m_.wait.mover_explicit, m_)
    m_ = D(needs=[BACK], mover=HELP)
    check("picker: an alive item: the picker is the mover (an agent), or `then` while the owner moves it", m_.picker == HELP and D(needs=["decision"], ask="Decide: x", then=BACK).picker == BACK, m_)
    check("picker: next_mover reads the same", D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP).next_mover == HELP, None)

    # ================================================================ `then` stands only beside the owner
    m_ = D(needs=["decision"], ask="Decide: x", then=BACK)
    check("then: an alive item the owner moves reads its stored then", m_.mover == OWN and m_.then == BACK and m_.then_explicit and not m_.conflicts, m_)
    m_ = D(needs=[BACK], mover=HELP, then=BACK)
    check("then: …an alive item an agent moves reads none (a stored one is not read), and no conflict is named", m_.mover == HELP and m_.then == "" and not m_.then_explicit and not m_.conflicts, m_)
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=OWN, then=BACK)
    check("then: a waiting item he picks up reads its stored then", m_.wait.mover == OWN and m_.then == BACK and m_.then_explicit and m_.picker == OWN, m_)
    m_ = D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP, then=BACK)
    check("then: …a waiting item an agent picks up reads none", m_.wait.mover == HELP and m_.then == "" and not m_.conflicts, m_)
    m_ = D(needs=[BACK], wait_kind="relay", wait_event="the reply", ask_by=FUT, then=HELP)
    check("then: …a relay (he is the default picker) reads its then", m_.wait.mover == OWN and m_.then == HELP, m_)

    # ================================================================ words
    check("words: a waiting item says who picks it up as its mover", W_(D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP)) == f"model: waiting on a time (wake {FUT}) · mover zed-helper", W_(D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=HELP)))
    check("words: …he picks it up, with the then beside him", W_(D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=OWN, then=BACK)) == f"model: waiting on a time (wake {FUT}) · mover {OWN} (then zed-back)", W_(D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=OWN, then=BACK)))
    check("words: …a mover the item does not store is named in the derived tail", W_(D(needs=[BACK], hold=True, wake=FUT)).endswith("· derived: wait_kind, mover") and "derived" not in W_(D(needs=[BACK], hold=True, wake=FUT, wait_kind="time", mover=BACK)), W_(D(needs=[BACK], hold=True, wake=FUT)))
    check("words: an alive item an agent moves shows no then", W_(D(needs=[BACK], mover=HELP, then=BACK)) == "model: alive · mover zed-helper", W_(D(needs=[BACK], mover=HELP, then=BACK)))

    # ================================================================ settle
    def S(meta, was_his=True, waiting=True): return model.settle({"status": "open", "metadata": {"project": "projects/zedwork", **meta}}, was_his, waiting=waiting)      # a waiting item settles only from the update path (waiting=True)
    check("settle: a wait replaces his state (mover him, an agent in then): the agent picks it up, then goes", S({"mover": OWN, "then": BACK, "hold": True, "wake": FUT, "wait_kind": "time"}) == {"mover": BACK, "then": ""}, S({"mover": OWN, "then": BACK, "hold": True, "wake": FUT, "wait_kind": "time"}))
    check("settle: …with no agent in then only the stale mover goes", S({"mover": OWN, "hold": True, "wake": FUT, "wait_kind": "time"}) == {"mover": ""}, None)
    check("settle: …a stored agent mover on a waiting item is never dropped", S({"mover": HELP, "needs": [BACK], "hold": True, "wake": FUT, "wait_kind": "time"}) is None and S({"mover": HELP, "needs": [BACK], "hold": True, "wake": FUT, "wait_kind": "time"}, False) is None, None)
    check("settle: …nor a mover he stored on a waiting item that never stood in his state", S({"mover": OWN, "then": BACK, "hold": True, "wake": FUT, "wait_kind": "time"}, False) is None, None)

    # ================================================================ the server's readers
    item(1, needs=[BACK], hold=True, wake=day(5), wait_kind="time", mover=HELP, subject="[zed] a picker by mover")
    item(2, needs=[BACK], hold=True, wake=day(5), wait_kind="time", mover=HELP, subject="[zed] a picker by the old name")
    item(3, needs=[BACK], hold=True, wake=day(5), wait_kind="time", mover=OWN, then=HELP, subject="[zed] he picks it up")
    item(5, needs=[BACK], mover=HELP, then=BACK, subject="[zed] an agent moves it, with a then")
    L = lambda n: _wt_get.stackshot_get(f"a{n}").split("\n")
    check("held_by: the picker holds a waiting item, as its mover when it is stored under that name", telling.held_by(_service_store._load("a1")) == (HELP, "mover"), telling.held_by(_service_store._load("a1")))
    check("held_by: …when he picks it up, the then beside him holds it", telling.held_by(_service_store._load("a3")) == (HELP, "then"), telling.held_by(_service_store._load("a3")))
    check("held_by: an alive item an agent moves is held by its mover", telling.held_by(_service_store._load("a5")) == (HELP, "mover"), telling.held_by(_service_store._load("a5")))
    g1, g3, g5 = L(1), L(3), L(5)
    check("get: a waiting item shows who picks it up as its mover, and no then line", "mover: zed-helper (picks it up when the wait ends)" in g1 and not any(x.startswith("then:") for x in g1), g1[:6])
    check("get: …with the owner as picker, the then is shown", f"mover: {OWN} (picks it up when the wait ends)" in g3 and "then: zed-helper" in g3, g3[:6])
    check("get: …the model line says so, and no model-conflict line is printed for a mover on a waiting item", any(x.startswith("model: waiting") and x.endswith("· mover zed-helper") for x in g1) and not any("model conflict" in x for x in g1), g1)
    check("get: an alive item an agent moves shows no then line and no conflict", "mover: zed-helper" in g5 and not any(x.startswith("then:") for x in g5) and not any("model conflict" in x for x in g5), g5)
    check("roles: a waiting item's picker has the role then; with him as picker, the then beside him", client_reads_svc._then_label_raw({**rd(1), "gid": "a1"}) == HELP and client_reads_svc._then_label_raw({**rd(3), "gid": "a3"}) == HELP and client_reads_svc._then_label_raw({**rd(5), "gid": "a5"}) == "", None)
    check("then label: the notice's then names the picker of a waiting item", telling.then_label({**rd(1), "gid": "a1"}) != "" and telling.then_label({**rd(5), "gid": "a5"}) == "", None)

    # ================================================================ the renderer's who line
    strip = lambda s: re.sub(r"<[^>]+>", "", s)
    bd = ui_render.Board(str(T / "store"), now=datetime.datetime.now(datetime.timezone.utc))
    r_ = {"gid": "a1", "metadata": {}}
    mk = lambda **kw: model.Model(model.WAITING, then=kw.pop("then", ""), wait=model.Wait(kind="time", kind_explicit=True, until=FUT, **kw))
    check("who line: a session picks it up, and the line does not name it", strip(bd.wait_who(r_, mk(mover=HELP))) == "watched by the scheduler", strip(bd.wait_who(r_, mk(mover=HELP))))
    check("who line: the owner picks it up, and the then, a session, is not named", strip(bd.wait_who(r_, mk(mover=OWN, then=BACK))) == f"{OWN} picks it up · watched by the scheduler", strip(bd.wait_who(r_, mk(mover=OWN, then=BACK))))
    check("who line: …the owner alone", strip(bd.wait_who(r_, mk(mover=OWN))).startswith(f"{OWN} picks it up"), strip(bd.wait_who(r_, mk(mover=OWN))))
    check("who line: nobody", strip(bd.wait_who(r_, mk(mover=""))).startswith("nobody set to pick it up"), strip(bd.wait_who(r_, mk(mover=""))))

    # ================================================================ the watchers
    # a wake the owner picks up keeps the then stored beside him
    item(10, needs=[BACK], hold=True, wake=day(-1), wait_kind="time", mover=OWN, then=HELP, subject="[zed] he picks it up after the wake")
    item(11, needs=[BACK], hold=True, wake=day(-1), wait_kind="time", mover=HELP, subject="[zed] an agent picks it up after the wake")
    SENT.clear(); moved = watching_svc.watch_pass()
    m = mt(10)
    check("watch fire: a time wait the owner picks up turns to him and keeps the then stored beside it", "a10" in moved and m.get("needs") == ["decision"] and m.get("then") == HELP and "mover" not in m and "wait_kind" not in m, m)
    m = mt(11)
    check("watch fire: …one an agent picks up turns alive with him as mover", "a11" in moved and m.get("mover") == HELP and m.get("needs") == [HELP] and "then" not in m, m)

    # a relay: the agent stored as its mover picks it up after his answer; "not yet" keeps the wait's picker
    item(20, wait_kind="relay", wait_event="the parcel", ask_by=day(-1), mover=HELP, needs=[], subject="[zed] relay with a mover")
    item(21, wait_kind="relay", wait_event="the quote", ask_by=day(-1), mover=HELP, needs=[], subject="[zed] relay with the old name")
    SENT.clear(); moved = watching_svc.watch_pass()
    m = mt(20)
    check("relay fire: the question goes to him with the picker as then; the record of the wait keeps the mover", "a20" in moved and m.get("needs") == ["decision"] and m.get("then") == HELP and m["watch"]["was"].get("mover") == HELP, m)
    m = mt(21)
    answer_svc._answer("a20", "Wait 1 more week: next check in a week", "", "answer")
    m = mt(20)
    check("relay one more week: the wait is back on a week from today with its picker kept as the mover", m.get("wait_kind") == "relay" and m.get("ask_by") == day(7) and m.get("mover") == HELP and "then" not in m and "ask" not in m, m)
    check("relay one more week: …and the model reads the picker", _item_read._model_of({**rd(20), "gid": "a20"}).wait.mover == HELP and _item_read._model_of({**rd(20), "gid": "a20"}).mover == "", None)
    SENT.clear(); answer_svc._answer("a21", "arrived", "", "answer")
    m = mt(21)
    item(22, wait_kind="relay", wait_event="the contract", ask_by=day(-1), mover=BACK, needs=[], subject="[zed] relay, arrived")
    watching_svc.watch_pass(); SENT.clear(); answer_svc._answer("a22", "arrived", "", "answer")
    m = mt(22)
    check("relay arrived: …and one stored under mover goes to the mover", m.get("mover") == BACK and m.get("needs") == [BACK], m)

    return ran, fails


# ================================================================ part picker_stored_as_mover
def part_picker_stored_as_mover():
    tmp, T, U, now0 = _setup("pickeramover-", audit=True, home=True)
    item, rd, mt = _store_helpers(T, now0, U)
    check, fails, ran = _checker()
    logging.disable(logging.INFO)
    from stackshot.core import members as _members
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model; from stackshot.waits import waiting, watchers as wk
    from stackshot.model import cold_call as cold
    from stackshot.model import holders as _holders
    from stackshot.model import migration as M
    from stackshot.audit import audit_run as AR
    from stackshot.core import config as _cfg
    from stackshot.service import store as _service_store
    from stackshot.service import update as _update_svc
    from stackshot.service import migrations as migsvc
    from stackshot.service import watching as watching_svc
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import event_waits as evwaits_svc
    from stackshot.service import telling
    from stackshot.service import answer_handover as handover_svc
    from stackshot.service import wait_gates as wait_gates_svc, released as released_svc
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.fleet import liveness as LV
    from stackshot.web import home
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    SENT = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag))
    telling.front_sender = lambda who: False
    released_svc._own_repo = lambda: "acme/widgets"
    wait_gates_svc._evwait_preread = lambda kind, phrase: None
    evwaits_svc.evw_boxes = lambda: {}
    LV.puller_online = lambda rec: bool(rec)
    (T / "state").mkdir(parents=True, exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFG = _cfg.CFG.setdefault("model", {}); CFG.update(guards=False, watchers=True, pause=False)
    ZONE_HOURS = 4
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, HELP, FRONT = "zed-back", "zed-helper", "zed-front"
    OWN = model.item_person().name
    LEG = "post_wake_mover"      # the retired key: stored data may still carry it, and nothing reads or writes it
    FUT = day(5)
    D = lambda **m: model.derive({"status": "open", "metadata": {"project": "projects/zedwork", **m}}, now0)
    def its(**meta): return {"status": "open", "metadata": {"project": "projects/zedwork", **meta}}
    def guards(on): CFG["guards"] = on
    def stores_mover(meta, who): return meta.get("mover") == who and LEG not in meta

    # ================================================================ 1. the wait-end fix (the filing pass)
    ROLES = {BACK: {"role": "background"}, HELP: {"role": "background"}, FRONT: {"role": "front"}}
    def env(**kw): return AR.Env(roles=ROLES, fallback=lambda p: FRONT, builder=lambda p: BACK, page_of=lambda p: ("", None), deliver=lambda to, text, fyi=False: (True, "[200] ok"), sessions=lambda: None,
                                 pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}}, **kw)
    OLD = now0 - 3 * 3600.0
    def gitem(i, nxt, **meta):
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[zed] item {i}", "description": DESC, "status": "open", "updated": OLD, "written_at": OLD, "written_by": BACK,
                                                        "state_updated": OLD, "confirmed": OLD,
                                                        "metadata": {"owner": U[FRONT], "project": "projects/zedwork", "state": "doing", "needs": [BACK], "next": nxt, **meta}}))
    ref = lambda n: f"board#{n}"      # an item reference built at run time, so no literal id sits in the file
    gid = lambda n: f"g{n}"
    def fix_pass():
        items_ = {f"g{p.stem}": json.loads(p.read_text()) for p in (T / "store/g").glob("*.json")}
        return AR.filing_pass(now=now0, items=items_, anchors={}, env=env(wait_end=_wait_fixes_svc._wait_end_fix, wait_facts=_wait_fixes_svc._wait_end_facts))
    def clear_g():
        for p in (T / "store/g").glob("*.json"): p.unlink()
    (T / "state/audit").mkdir(parents=True, exist_ok=True)

    # ================================================================ the writers' own helpers
    def hand(meta, mover_in, then_in, **kw):
        m_ = dict(meta); handover_svc._decision_hand_over(m_, mover_in, then_in, now=now0, **kw); return m_
    BASE = {"project": "projects/zedwork", "needs": [BACK]}
    def upd(n, **kw): return _update_svc._update(f"a{n}", sender=BACK, **kw)
    def remembered(meta):
        m_ = dict(meta); wk.remember(m_, "relay", now0); return m_
    def restored(m_):
        m_ = dict(m_); wk.restore_wait(m_, day(9), True, now0); return m_
    def fixed(n, nxt, **meta):
        clear_g(); gitem(9202, "zed-helper: build the thing"); gitem(n, nxt, **meta); fix_pass(); return mt(n, "g")
    N = [1000]
    def cleared(meta, **kw):
        """store `meta` as an item, write `kw` (a clear) on it: → the item's metadata after, its reading, the messages sent."""
        N[0] += 1
        item(N[0], subject=f"[zed] picker {N[0]}", **{k: v for k, v in meta.items() if k != "next"})
        SENT.clear(); upd(N[0], **kw)
        return mt(N[0]), model.derive(rd(N[0]), now0), [x[0] for x in SENT]
    def waiting_who(mod_): return mod_.wait.mover if mod_.wait else mod_.mover
    def never_default(label, m_, mod_, who, alive=True):
        """the one rule: the agent the item was handed to stays its mover, the default mover (the project's builder) never takes it, and no old key is left."""
        check(f"{label}: {who} stays the mover, the old key is gone", m_.get("mover") == who and LEG not in m_, m_)
        check(f"{label}: the item reads as moved by {who}, not by the default mover ({BACK})", waiting_who(mod_) == who and (mod_.state == "alive") == alive, (mod_.state, mod_.mover, waiting_who(mod_)))

    # ================================================================ A. a hand-over, then clear_wait / clear_hold, with the guards off and on
    HAND_SHAPES = (("a hold with a wake", {"hold": True, "wake": FUT}, dict(waiting=True)), ("a parked item", {"hold": True, "wake": FUT}, dict(parked=True)), ("a wait on a date alone", {"until": FUT}, dict(waiting=True)))
    for g_ in (False, True):
        guards(g_)
        tag = f"(guards {'on' if g_ else 'off'})"
        for label, extra, kw in HAND_SHAPES:
            stored = hand({**BASE, "mover": OWN, "then": HELP, **extra}, OWN, HELP, **kw)
            check(f"A hand-over of {label} stores the picker as `mover`, the old key never {tag}", stores_mover(stored, HELP) and "then" not in stored, stored)
            for clear in ("clear_hold", "clear_wait"):
                if clear == "clear_wait" and "hold" in extra:
                    continue          # clear_wait leaves a hold's own flag and date alone (they are cleared with clear_hold)
                m_, mod_, sent = cleared(stored, **{clear: True})
                never_default(f"A hand-over of {label}, {clear} {tag}", m_, mod_, HELP)
                check(f"A hand-over of {label}, {clear} {tag}: nothing of the wait is left stored", not any(k in m_ for k in (*model.WAIT_GROUP, "hold", "wake")), m_)
    guards(False)
    # the hand-over of an item waiting on others, or one with a stored wait of its own, stores nothing new for the picker
    for label, meta in (("external in needs", {**BASE, "needs": [BACK, "external"], "mover": OWN, "then": HELP, "until": FUT}), ("an open after link", {**BASE, "mover": OWN, "then": HELP, "hold": True, "wake": FUT, "after": ["a1"]})):
        item(1, subject="[zed] an open item the others wait after")
        m_ = hand(meta, OWN, HELP, waiting=True)
        if "after" in meta:      # a wait on a link opens a wait of its own: the picker is stored as `mover` (never the old key), and the `then` is gone
            check(f"A hand-over with {label}: the picker is stored as `mover`, no old key, no `then`", LEG not in m_ and m_.get("mover") == HELP and "then" not in m_, m_)
        else:
            check(f"A hand-over with {label}: no picker is stored as before", LEG not in m_ and "mover" not in m_, m_)

    # ================================================================ B. the wait-end fix (the filing pass; its after wait has no end the guards would accept, so the guards stay off here)
    for g_ in (False,):
        guards(g_)
        tag = f"(guards {'on' if g_ else 'off'})"
        for n, label, nxt in ((9301, "after", f"zed-back: wait for {ref(9202)} to close, then write the summary"),
                              (9302, "event", "zed-back: wait for other/repo#7 to be merged, then write the summary"),
                              (9303, "anchor", "zed-back: wait for the reply in https://github.com/acme/widgets/issues/5")):
            m0 = fixed(n, nxt)
            check(f"B the wait-end fix ({label}) stores the picker as `mover` and no old key {tag}", stores_mover(m0, BACK) and "wait_kind" in m0, m0)
            m_, mod_, sent = cleared(m0, clear_wait=True)
            never_default(f"B the wait-end fix ({label}), clear_wait {tag}", m_, mod_, BACK, alive=label != "after")   # an after link to an open item still holds the item
            check(f"B the wait-end fix ({label}), clear_wait {tag}: no old key and no wait are stored", not any(k in m_ for k in model.WAIT_GROUP), m_)
    guards(False)
    clear_g()
    m0 = fixed(9305, f"zed-back: wait for {ref(9202)} to close, then write the summary")
    check("B the wait-end fix with the default mover as the picker: stored as `mover` too", stores_mover(m0, BACK), m0)
    clear_g()

    # ================================================================ C. remember and restore_wait: the snapshot holds the picker as `mover`, the round trip puts it back
    RW = {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), "needs": [BACK]}
    for label, meta in (("stored as mover", {**RW, "mover": HELP}),):
        snap = remembered(meta)["watch"]["was"]
        check(f"C remember, {label}: the snapshot holds `mover`={HELP} and no old key", stores_mover(snap, HELP), snap)
        now = {"project": "projects/zedwork", "needs": ["decision"], "ask": "x", "watch": remembered(meta)["watch"]}
        back = restored(now)
        check(f"C round trip, {label}: the wait is back with the picker stored as `mover` and the new date", stores_mover(back, HELP) and back.get("wait_kind") == "relay" and back.get("ask_by") == day(9), back)
        for g_ in (False, True):
            guards(g_)
            m_, mod_, sent = cleared({**back, "needs": [BACK]}, clear_wait=True)
            never_default(f"C round trip, {label}, clear_wait (guards {'on' if g_ else 'off'})", m_, mod_, HELP)
        guards(False)
    # the server's own end of a watcher ask: "not yet" puts the wait back, "arrived" hands the item to the picker
    for n, was in ((21, {"mover": HELP}),):
        item(n, subject=f"[zed] was {n}", needs=["decision"], ask="Did it arrive?", options=[{"label": "Arrived"}], watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), **was}, "at": now0})
        m_ = dict(mt(n)); r = wait_gates_svc._watch_answer(rd(n), m_, {"do": "wait", "text": "", "date": day(9)}, now0)
        check(f"C 'not yet' on a snapshot of {sorted(was)[0]}: the wait is back with the picker stored as `mover`", stores_mover(m_, HELP) and m_.get("ask_by") == day(9), (r, m_))
        item(n + 10, subject=f"[zed] was again {n}", needs=["decision"], ask="Did it arrive?", options=[{"label": "Arrived"}], watch={"asked": "relay", "was": {"wait_kind": "relay", "wait_event": "the reply", "ask_by": day(-1), **was}, "at": now0})
        m_ = dict(mt(n + 10)); r = wait_gates_svc._watch_answer(rd(n + 10), m_, {"do": "arrived", "text": "", "date": ""}, now0)
        check(f"C 'arrived' on a snapshot of {sorted(was)[0]}: the agent it names has the item", m_.get("mover") == HELP and m_.get("needs") == [HELP], (r, m_))

    # ================================================================ D. an item whose picker is its `mover`
    OLD_WAITS = (("a relay wait", {"wait_kind": "relay", "wait_event": "the reply", "ask_by": FUT}, "clear_wait"),
                 ("an anchor wait", {"wait_kind": "anchor", "wait_anchor": "https://github.com/acme/widgets/issues/5", "wait_event": "the reply", "ask_by": FUT}, "clear_wait"),
                 ("an event wait", {"wait_kind": "event", "wait_event": "pr_merged other/repo#7", "until": FUT}, "clear_wait"),
                 ("a time wait on a hold", {"wait_kind": "time", "hold": True, "wake": FUT}, "clear_hold"),
                 ("a wait on a date alone", {"until": FUT}, "clear_hold"),
                 ("a wait on a date alone", {"until": FUT}, "clear_wait"),
                 )
    for g_ in (False, True):
        guards(g_)
        tag = f"(guards {'on' if g_ else 'off'})"
        for label, wait, clear in OLD_WAITS:
            meta = {**BASE, **wait, "mover": HELP}
            m_, mod_, sent = cleared(meta, **{clear: True})
            never_default(f"D an old item, {label}, {clear} {tag}", m_, mod_, HELP)
            check(f"D an old item, {label}, {clear} {tag}: nothing of the wait is left stored", not any(k in m_ for k in (*model.WAIT_GROUP, "hold", "wake")), m_)
    guards(False)
    # what a clear does not keep
    WAITS_ = {"wait_kind": "relay", "wait_event": "the reply", "ask_by": FUT}
    m_, mod_, sent = cleared({**BASE, **WAITS_, "mover": OWN}, clear_wait=True)
    check("D an old key that names he: he picked the item up when the wait ended, so no mover is kept", "mover" not in m_ and LEG not in m_ and "wait_kind" not in m_, m_)
    m_, mod_, sent = cleared({**BASE, **WAITS_, "mover": HELP}, clear_wait=True, mover=BACK)
    check("D a clear that names a mover: the mover the write names is the one (no pick-up is kept over it)", m_.get("mover") == BACK and LEG not in m_, m_)
    m_, mod_, sent = cleared({**BASE, **WAITS_, "mover": HELP}, clear_wait=True, clear_mover=True)
    check("D a clear beside clear_mover: nobody is kept", "mover" not in m_ and LEG not in m_ and "wait_kind" not in m_, m_)

    # ================================================================ E. no fallback: a clear that ends a wait never hands the item to the project's builder
    for label, meta, clear in (("a hand-over (a hold with a wake)", hand({**BASE, "mover": OWN, "then": HELP, "hold": True, "wake": FUT}, OWN, HELP, waiting=True), "clear_hold"),
                               ("an old item (a relay wait)", {**BASE, **WAITS_, "mover": HELP}, "clear_wait")):
        m_, mod_, sent = cleared(meta, **{clear: True})
        check(f"E {label}, {clear}: the default mover ({BACK}) is not made the mover, and is told nothing it did not have", m_.get("mover") != BACK and waiting_who(mod_) != BACK and BACK not in sent, (m_, sent))

    # ================================================================ F. whatever shape the old item has, the picker the reader answered before the write is the mover after it, stored as `mover`
    for g_ in (False, True):
        guards(g_)
        tag = f"(guards {'on' if g_ else 'off'})"
        # F1 an old plain hold (no wait_kind) with the old key: clear_hold alone releases it, and the agent stays the mover with no old key left on the alive item
        m_, mod_, sent = cleared({**BASE, "hold": True, "wake": FUT, "mover": HELP}, clear_hold=True)
        never_default(f"F1 an old plain hold, the old key, clear_hold {tag}", m_, mod_, HELP)
        check(f"F1 …the hold and its wake are gone {tag}", "hold" not in m_ and "wake" not in m_, m_)
        # F2 external still in needs: the wait goes on, and so does the picker (as mover); with the guards on, the model refuses clear_wait while external stays (it would leave a wait with no input), so only the guards-off write exists
        for label, wait in ((("a date alone", {"until": FUT}), ("a relay wait", {"wait_kind": "relay", "wait_event": "the reply", "ask_by": FUT})) if not g_ else ()):
            m_, mod_, sent = cleared({**BASE, "needs": [BACK, "external"], **wait, "mover": HELP}, clear_wait=True)
            check(f"F2 external still in needs, {label}, the old key, clear_wait: {HELP} stays as mover, the old key is gone {tag}", stores_mover(m_, HELP) and not any(k in m_ for k in model.WAIT_GROUP), m_)
            check(f"F2 …the item reads as picked up by {HELP}, never by the default mover {tag}", waiting_who(mod_) == HELP and BACK not in sent, (mod_.state, mod_.mover, waiting_who(mod_), sent))
        # F3 a hold with a time wait and the old key: clear_wait ends the wait, the hold stays, the picker stays as mover
        m_, mod_, sent = cleared({**BASE, "hold": True, "wake": FUT, "wait_kind": "time", "wait_basis": {"text": f"the soak ends {FUT}", "wake": FUT, "by": BACK, "at": now0}, "mover": HELP}, clear_wait=True)
        check(f"F3 a hold beside a time wait, the old key, clear_wait: the hold stays, {HELP} stays as mover, the old key is gone {tag}", m_.get("hold") and "wait_kind" not in m_ and stores_mover(m_, HELP), m_)
        check(f"F3 …and the item reads as picked up by {HELP} {tag}", waiting_who(mod_) == HELP and BACK not in sent, (mod_.state, mod_.mover, waiting_who(mod_), sent))
        # F6 a hand-off in the same call decides who moves: needs or agent names another session, so the picker is not kept (the new holder moves it, as on an item with no picker)
        for how, kw in (("needs=[back]", dict(needs=[BACK])), ("agent=back", dict(agent=BACK))):
            for shape, st in (("a stored mover", {"mover": HELP}),):
                m_, mod_, sent = cleared({**BASE, "needs": [HELP], "wait_kind": "time", "hold": True, "wake": FUT, **st}, clear_hold=True, **kw)
                check(f"F6 clear_hold beside {how}, picker as {shape}: {BACK} moves it, no {HELP} mover is kept {tag}", m_.get("needs") == [BACK] and m_.get("mover") != HELP and mod_.state == "alive" and mod_.mover == BACK, (m_, mod_.state, mod_.mover))
        # F7 clear_wait with clear_hold on a relay wait that holds no flag: the wait ends, so the picker is kept (only a clear_hold alone changes nothing there)
        m_, mod_, sent = cleared({**BASE, "wait_kind": "relay", "wait_event": "the reply", "ask_by": FUT, "mover": HELP}, clear_wait=True, clear_hold=True)
        check(f"F7 clear_wait and clear_hold on a relay wait with no hold flag: {HELP} is kept as mover, the old key is gone {tag}", stores_mover(m_, HELP) and "wait_kind" not in m_, m_)
        # F8 again with the picker stored as `mover` (the form every item stores now): the same guard has to hold, or clear_hold hands the item from him to the agent
        if not g_:      # with the guards on, a decision beside a hold is refused whatever the write is, so the stored shape is only reachable (an older item) with them off
            m_, mod_, sent = cleared({**BASE, "needs": ["decision"], "hold": True, "wake": FUT, "wait_kind": "time", "wait_basis": {"text": f"the soak ends {FUT}", "wake": FUT, "by": BACK, "at": now0}, "mover": HELP}, clear_hold=True)
            check(f"F8 decision in needs, the picker stored as `mover`={HELP}, clear_hold: {HELP} is not kept as the mover {tag}", m_.get("mover") != HELP, m_)
            check(f"F8 …he stays the mover of the item, and no notice goes out {tag}", _members.is_member(model.norm_who(mod_.mover)) and not sent, (mod_.state, mod_.mover, m_, sent))
            m_, mod_, sent = cleared({**BASE, "needs": ["decision"], "hold": True, "wake": FUT, "wait_kind": "time", "wait_basis": {"text": f"the soak ends {FUT}", "wake": FUT, "by": BACK, "at": now0}, "mover": HELP}, clear_wait=True)
            check(f"F8 …clear_wait too {tag}", m_.get("mover") != HELP and _members.is_member(model.norm_who(mod_.mover)) and not sent, (mod_.state, mod_.mover, m_, sent))
    guards(False)

    # ================================================================ G. the retired key is nobody's picker
    legacy = {**BASE, "wait_kind": "relay", "wait_event": "the reply", "ask_by": FUT, LEG: HELP}
    check("G a stored post_wake_mover is not read: the waiting item's picker is its owner default, not that agent", D(**legacy).wait.mover != HELP and not D(**legacy).wait.post_explicit, D(**legacy).wait)
    check("G ...and it is not written: a clear_wait on it keeps no picker and stores no new copy", "mover" not in cleared(legacy, clear_wait=True)[0], cleared(legacy, clear_wait=True)[0])
    check("G the write helpers no longer name it: a snapshot of the wait carries `mover` only", LEG not in remembered({**RW, "mover": HELP})["watch"]["was"] and wk.was_picker({LEG: HELP}) == "", None)
    try:
        upd(1, post_wake_mover=HELP); refused_ = False
    except TypeError:
        refused_ = True
    except Exception as e:      # noqa: BLE001
        refused_ = "unexpected keyword" in str(e)
    check("G the update tool takes no post_wake_mover parameter any more", refused_, None)

    clear_g()
    return ran, fails


PARTS = {"picker_one_reader": (part_picker_one_reader, "picker one reader"), "mover_picker": (part_mover_picker, "mover picker"),
         "picker_stored_as_mover": (part_picker_stored_as_mover, "picker stored as mover")}


def _run_part(name):
    fn, label = PARTS[name]; code = 1
    try:
        ran, fails = fn()
        print(("ok" if not fails else "FAILED") + f": {label} scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
        code = 1 if fails else 0
    finally:      # the folder goes whatever happened (a failing check, an exception); _scratch removes it at exit as well
        for d in _made: shutil.rmtree(d, ignore_errors=True)
    os._exit(code)      # as the suites always ended: nothing a thread of the part left behind holds the process


def _run_all():
    total = 0; failed = []
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], capture_output=True, text=True, timeout=1500)
        sys.stdout.write(r.stdout); sys.stdout.flush(); sys.stderr.write(r.stderr); sys.stderr.flush()
        m = re.search(r"^(ok|FAILED): .*? scenario, (\d+) checks", r.stdout, re.M)
        if m: total += int(m.group(2))
        if r.returncode != 0 or not m or m.group(1) != "ok":
            failed.append(name); print(f"FAIL part {name}: exit {r.returncode}, summary {m.group(0) if m else 'missing'}" + (f"\n{r.stderr[-600:]}" if not m else ""))
    print(("ok" if not failed else "FAILED") + f": picker reader scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
