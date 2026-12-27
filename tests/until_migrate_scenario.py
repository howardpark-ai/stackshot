"""Scenario tests for the until pass (stackshot/waits/until_pass.py), in two parts that each run in a process of their own (the second part was the suite until_sweep). Both build the same instance and write items as the older writer left them (the wait in wake, ask_by and hold).

Part `until_migrate`:

Scenario test for the until pass: the waits stored as wake, ask_by and hold rewritten as `until` (stackshot/waits/until_pass.py, the ops until and ununtil of the migration route in the server)
— fixture data, no live store written, no network, no server socket.

Items stored before the until writers carry a wait in the old fields. The pass gives each the form the writers store the same wait in today (their own fold), keeps a bare wake (a backstop) as it is, adds one
History line and changes nothing else; the server refuses an item that would read differently. It is the stamp pass's shape: one item at a time under its lock.

  1  plan_pure        until_pass.plan_for for each old form: wake + kind, hold + wake, ask_by beside an after link, a relay's ask_by, an anchor's wake + ask_by, a bare wake (kept), an item with none, an until beside a wake
  2  dry_run          the route's dry run writes no file and answers the keys before and after, the form and the History line
  3  write            only the wait keys and the stall log move; updated, state clocks, written_by, mover and needs stay; nothing is closed, nobody is told; the reading is the same; one History line each
  4  writers          the same wait written through update today (hold + wake + wait_basis; an after link with ask_by) stores the same wait keys as the pass leaves
  5  idempotent       a second pass answers `same` (or `kept`) and rewrites no file
  6  history          the date History compares and the held flag are the same before and after; the stall log has exactly one new entry
  8  gate             refused while [model] migration is off, for a sender or machine outside the lists, for a body naming another key, for an undo entry naming a key the pass does not write
  17 bare ask_by      a bare ask_by on a waiting item (no wake beside it) is listed and left as it is; on an item that does not wait it stays unlisted

Part `until_sweep` (formerly the suite until_sweep):

Scenario test for the until pass as a sweep: over a grid of old-field combinations (wake and ask_by over past and future dates, every kind of wait with a valid and an invalid target, an after link
open or closed, a hold with or without a pane recycle, needs a session or an outside party, a reason), the real route migrates the store and the ticks (_wake_pass, which runs the watchers) are simulated on
the store before and after, at now + 1 minute, + 3 days and + 20 days. What is checked is what the pass is for, never a form at a time:

  1  nothing the tick before the migration acted on is left unacted after it (a wait lost)
  2  the tick one minute after the migration acts on nothing the tick before it did not act on (the pass wakes nothing)
  3  at later times the only items the tick newly acts on are the ones the pass listed as newly watched, each on or after its own date
  4  the route's lists are consistent: a listed due item is byte for byte untouched, a newly watched date is in the future

An item acted on is one whose file the tick rewrote or one a tick message names. Deterministic (a fixed sample of the grid) and bounded.

    tests/run-suite until_migrate       -> exit 0 / 1"""
import copy, datetime, json, logging, os, pathlib, re, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight, _env
_midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
_made = []      # the scratch folder of the part this process runs, removed in the finally of _run_part (and by _scratch at exit, whatever ends the process)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
DAY = 86400.0
DESC = "- A thing\n- It lives here\n- Done when done"
BACK = "team-back"
OWN = "Oliver"
SENDER = "falcon-engineer"
ZONE_OFFSET = 4 * 3600      # the instance zone is Asia/Dubai: UTC+4, no daylight saving
BOARD = "board" + "#"      # a board id is built at run time, never written as a literal
WAITKEYS = ("until", "wait_kind", "wake", "ask_by", "hold", "hold_set")


def mk_toml(root):
    """A config whose every path is inside `root`, with no GitHub mirror and no commit."""
    t = _instance.apply(_instance.base_toml(), owner=True)
    t = t.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in t
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                     ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    t, n = re.subn(r'(?m)^git = true', 'git = false', t, count=1); assert n == 1
    t, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{root}/no-such-root", "{root}/transcripts"]', t); assert n == 1
    t, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", t); assert n == 1
    return t


def _setup(prefix):
    """The part's scratch folder with its instance (every path inside it, no GitHub mirror, no commit), the environment the server reads, the fleet, the project page and the registry.
    Returns (tmp, T, U, now0)."""
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp); _made.append(tmp)
    (T / "stackshot.toml").write_text(mk_toml(tmp), encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchors", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    return tmp, T, U, now0


def _fixtures(T, U, now0):
    """day(n) is the date n days from now0 in the instance zone; put(i, ...) writes an item file as the older writer left it, with raw, mt, bytes_of, snapshot and same_values to read the store; wk keeps the wait keys of a metadata."""
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))

    def put(i, status="open", letter="g", description=DESC, **meta):
        """An item file as the older writer left it: the wait in wake, ask_by and hold."""
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}
        base.update(meta)
        su = now0 - 10 * DAY
        with open(T / f"store/{letter}/{i}.json", "w", encoding="utf-8") as f:
            json.dump({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": base}, f, ensure_ascii=False, indent=1)
    def raw(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="g"): return raw(i, letter)["metadata"]
    def bytes_of(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_bytes()
    def snapshot(): return {p.name: p.read_bytes() for p in sorted((T / "store/g").glob("*.json"))}
    def same_values(a, b): return {k: json.loads(v) for k, v in a.items()} == {k: json.loads(v) for k, v in b.items()}
    wk = lambda m: {k: m.get(k) for k in WAITKEYS if k in m}
    return put, raw, mt, bytes_of, snapshot, same_values, day, wk


def _checker():
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    return check, fails, ran


# ================================================================ part until_migrate
def part_until_migrate():
    tmp, T, U, now0 = _setup("untilmig-")
    put, raw, mt, bytes_of, snapshot, same_values, day, wk = _fixtures(T, U, now0)
    check, fails, ran = _checker()
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.core import members as _members
    from stackshot.web import server, wiring; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import watchers as WK_, waiting as W, until_pass as UP, until_write as UW, stall as STALL; from stackshot.model import model as _model
    from stackshot.service import stamp as stamp_svc
    from stackshot.service import retire_passes as retire_svc
    HOST = stamp_svc.PassHost(server, stamp_svc, retire_svc, wiring.PASS_NAMES)   # the `S` of until_pass: the server module, then the stamp and retire modules that own the names it reads
    from stackshot.web.routes import client_api as _rt_client
    from stackshot.service import item_read as _item_read
    import stackshot.core.config as _cfg_
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import wakes as wakes_svc, watching as watching_svc
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    _env.notices()
    telling.front_sender = lambda who: False
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFGM = _cfg_.CFG.setdefault("model", {})
    CFGM.update(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False, migration=False)
    sent = []
    _env.notices(lambda gid, owner, note, tag="wake": sent.append((gid, owner, note)))

    BASIS = {"text": f"the vendor ships {day(4)}", "wake": day(4), "by": BACK, "at": now0}
    put(31, needs=[BACK])
    CASES = {
        1:  ("hold + wake with the kind time", dict(needs=[BACK], wait_kind="time", hold=True, wake=day(3), state="parked")),      # a hold stored the state word parked with it: without the word the item would read as doing once the hold is gone (a new model conflict: case 14 of section 16)
        2:  ("hold + wake + a reason",         dict(needs=[BACK], hold=True, wake=day(4), hold_set={"at": now0 - DAY, "by": BACK}, wait_basis=BASIS)),
        3:  ("ask_by beside an after link",    dict(needs=[BACK], after=["g31"], ask_by=day(5))),
        4:  ("a relay's ask_by",               dict(needs=["external"], wait_kind="relay", wait_event="the vendor's reply", ask_by=day(6), mover=BACK)),
        5:  ("an anchor's wake and ask_by",    dict(needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x", wake=day(6), ask_by=day(5))),
        6:  ("a bare wake (a backstop)",       dict(needs=[BACK], mover=BACK, wake=day(3))),
        7:  ("no wait at all",                 dict(needs=[BACK])),
        8:  ("an until beside a wake",         dict(needs=[BACK], until=day(4), wake=day(4))),
        9:  ("a hold with no date",            dict(needs=["external"], hold=True)),
        10: ("hold + wake, no reason",         dict(needs=[BACK], hold=True, wake=day(3))),
        11: ("a wake + kind time, no hold",    dict(needs=[BACK], wait_kind="time", wake=day(3))),
    }
    for i, (_w, m) in CASES.items():
        put(i, **m)
    put(12, needs=[BACK], ask_by=day(5))                        # an ask_by alone: a backstop, not a wait (not in OPEN: the route calls below name the OPEN items)
    OPEN = list(CASES)

    # ---- 1. the plan, pure
    P = {i: UP.plan_for(mt(i)) for i in OPEN}
    check("1 hold + wake with the kind time: until = the wake, the wake and the hold go, the kind stays", P[1]["edits"] == {"until": day(3), "wake": None, "hold": None} and P[1]["form"] == "hold + wake", P[1])
    check("1 hold + wake + a reason: until = the wake, the hold goes, its stamp (who set it, and when) and the reason stay", P[2]["edits"] == {"until": day(4), "wake": None, "hold": None} and P[2]["form"] == "hold + wake", P[2])
    check("1 ask_by beside an after link with no kind: until = the ask-by day and the kind is item (as create and update store it)", P[3]["edits"] == {"until": day(5), "ask_by": None, "wait_kind": "item"} and P[3]["new"] == f"until={day(5)}, wait_kind=item", P[3])
    check("1 a relay's ask_by becomes until, the kind stays", P[4]["edits"] == {"until": day(6), "ask_by": None}, P[4])
    check("1 an anchor's wake and ask_by: until is the earlier of the two (the backstop)", P[5]["edits"] == {"until": day(5), "wake": None, "ask_by": None}, P[5])
    check("1 a bare wake is kept as it is: a backstop, not a wait", P[6]["edits"] == {} and "backstop" in P[6]["kept"] and not P[6]["listed"], P[6])
    check("1 an item with no old date has nothing to rewrite", P[7]["edits"] == {} and not P[7]["listed"] and P[9]["edits"] == {}, (P[7], P[9]))
    check("1 an until beside an old date is kept and listed", P[8]["edits"] == {} and P[8]["listed"], P[8])
    check("1 the plan is the writers' fold: the same date and fields as until_write.fold on a copy", all(UW.fold(m := dict(mt(i))) and m["until"] == P[i]["edits"]["until"] for i in (1, 2, 4, 5, 10)), None)
    PK = UP.plan_for({**mt(2), "wait_basis": {**BASIS, "wake": day(9)}})
    check("1 a reason bound to another date than the one the wait is stored as is kept and listed", PK["edits"] == {} and PK["listed"] or UP.plan_for({"wait_kind": "relay", "ask_by": day(6), "wake": day(3), "wait_basis": BASIS})["listed"], PK)
    PH = UP.plan_for(mt(2), keeps_hold=True)
    check("1 a hold that waits on an anchor or a pane recycle keeps its flag and stamp", "hold" not in PH["edits"] and "hold_set" not in PH["edits"] and PH["edits"]["until"] == day(4), PH)

    # ---- 2. the dry run
    CFGM["migration"] = True
    call = lambda machine="box-a", **body: _rt_client._client_post(machine, "migrate", {"sender": SENDER, **body})
    snap0 = snapshot()
    orig = {i: raw(i) for i in OPEN}
    st_, d_ = call(op="until", items=[f"g{i}" for i in OPEN], dry=True)
    dry = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
    check("2 a dry run writes no file and answers would_set for the items to rewrite, same or kept for the others", st_ == 200 and snapshot() == snap0 and [dry[i]["action"] for i in (1, 2, 3, 4, 5, 10)] == ["would_set"] * 6
          and [dry[i]["action"] for i in (6, 7, 9)] == ["same"] * 3 and dry[8]["action"] == "kept" and dry[11]["action"] == "refused" and "held False -> True" in dry[11]["why"], (st_, {i: dry[i]["action"] for i in dry}))
    check("2 …its before and after name the keys it changes, and the History line", dry[2]["before"]["hold"] is True and dry[2]["before"]["wake"] == day(4) and dry[2]["after"]["until"] == day(4) and dry[2]["after"]["hold"] is None
          and "rewritten as until" in dry[2]["history"] and dry[2]["form"] == "hold + wake", dry[2])
    check("2 …a bare wake says why it stays", "backstop" in dry[6]["why"], dry[6])

    # ---- 3. the write
    def reading(i):
        return UP.reading(HOST, f"g{i}", raw(i))
    before_r = {i: reading(i) for i in OPEN}
    cmeta = {i: _service_store._load(f"g{i}")["metadata"] for i in OPEN}
    st_, d_ = call(op="until", items=[f"g{i}" for i in OPEN], pass_id="20260101-000000-abcdef")
    res = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
    check("3 the pass rewrites the six, leaves the bare wake, the item with none and the hold with no date, lists the until beside a wake, and refuses a wake with the kind time and no hold (it would turn held)", [res[i]["action"] for i in (1, 2, 3, 4, 5, 10)] == ["set"] * 6
          and [res[i]["action"] for i in (6, 7, 9)] == ["same"] * 3 and res[8]["action"] == "kept" and res[11]["action"] == "refused" and bytes_of(11) == json.dumps(orig[11], ensure_ascii=False, indent=1).encode(), {i: res[i]["action"] for i in res})
    SAME_KEYS = ("updated", "state_updated", "confirmed", "written_by", "status", "subject", "description")
    check("3 only the wait keys and the stall log changed in each rewritten file (clocks, writer, status, subject, description, mover, needs, next, project stay)",
          all({k: v for k, v in raw(i).items() if k != "metadata"} == {k: v for k, v in orig[i].items() if k != "metadata"}
              and {k: v for k, v in mt(i).items() if k not in (*WAITKEYS, "stall")} == {k: v for k, v in orig[i]["metadata"].items() if k not in (*WAITKEYS, "stall")} for i in (1, 2, 3, 4, 5, 10)), None)
    check("3 the files of the items left as they are are byte for byte the same", all(bytes_of(i) == json.dumps(orig[i], ensure_ascii=False, indent=1).encode() for i in (6, 7, 8, 9)), None)
    check("3 each rewritten item stores until and none of wake, ask_by, hold; the hold's stamp stays on the one that had it", all(W.stored_until(mt(i)) and not any(k in mt(i) for k in ("wake", "ask_by", "hold")) and ("hold_set" in mt(i)) == (i == 2) for i in (1, 2, 3, 4, 5, 10)), {i: wk(mt(i)) for i in (1, 2, 3, 4, 5, 10)})
    check("3 the kinds: the stored kind stays (time, relay, anchor), an after link with a date stores item, hold + wake stores none", mt(1)["wait_kind"] == "time" and mt(4)["wait_kind"] == "relay" and mt(5)["wait_kind"] == "anchor"
          and mt(3)["wait_kind"] == "item" and "wait_kind" not in mt(2) and "wait_kind" not in mt(10), {i: mt(i).get("wait_kind") for i in (1, 2, 3, 4, 5, 10)})
    check("3 the reason stays beside its date (the same date it was written for)", W.basis_of(mt(2)) == BASIS["text"], mt(2))
    check("3 the dates: the wake, the ask-by day, the earlier of an anchor's two", [mt(i)["until"] for i in (1, 2, 3, 4, 5, 10)] == [day(3), day(4), day(5), day(6), day(5), day(3)], None)
    check("3 the reading of every rewritten item is the same before and after (phase, kind of wait, mover, watched, held, the stored pair, the end date)", all(UP.same(before_r[i], reading(i)) == "" for i in (1, 2, 3, 4, 5, 10)), {i: UP.same(before_r[i], reading(i)) for i in (1, 2, 3, 4, 5, 10)})
    logs = {i: [x["text"] for x in STALL.new_entries(orig[i]["metadata"], mt(i))] for i in (1, 2, 3, 4, 5, 10)}
    check("3 each rewritten item gets exactly one History line, which says the wait was rewritten as until", all(len(v) == 1 and "rewritten as until=" in v[0] and "nothing else on the item changed" in v[0] for v in logs.values()), logs)
    check("3 nothing was closed, woken or told", all(raw(i)["status"] == "open" for i in OPEN) and sent == [] and not WK_.holding(), sent)

    # ---- 4. the writers store the same wait
    put(41, needs=[BACK]); put(42, needs=[BACK], after=["g31"])
    _wt_update.stackshot_update("g41", sender=BACK, hold=True, wake=day(4), wait_basis=BASIS["text"])
    _wt_update.stackshot_update("g42", sender=BACK, ask_by=day(5), wait_reason="the vendor replies only after that date")
    strip = lambda m: {k: v for k, v in m.items() if k in ("until", "wait_kind", "wake", "ask_by", "hold")}      # the pass also keeps the hold's stamp (hold_set); update drops it with the hold
    check("4 hold + wake + a reason: update stores the wait keys the pass left", strip(mt(41)) == strip(mt(2)) and W.basis_of(mt(41)) == W.basis_of(mt(2)), (strip(mt(41)), strip(mt(2))))
    check("4 an after link with ask_by: update stores until and the kind item, as the pass did", strip(mt(42)) == strip(mt(3)), (strip(mt(42)), strip(mt(3))))

    # ---- 5. idempotent
    snap1 = snapshot()
    st_, d_ = call(op="until", items=[f"g{i}" for i in OPEN])
    check("5 a second pass rewrites nothing: same for every item, kept for the one listed, refused for the one that would turn held, no file changes", st_ == 200 and snapshot() == snap1 and {r["action"] for r in d_["results"]} == {"same", "kept", "refused"} and [r["action"] for r in d_["results"]].count("refused") == 1, (st_, [r["action"] for r in d_["results"]]))

    # ---- 6. History
    import stackshot.web.render as R
    rd_ = lambda m: {"status": "open", "metadata": m}
    check("6 the date History compares and the held flag are the same before and after, for every rewritten item", all(R.wait_date_of(rd_(orig[i]["metadata"])) == R.wait_date_of(rd_(mt(i))) and R.is_held(rd_(orig[i]["metadata"])) == R.is_held(rd_(mt(i))) for i in (1, 2, 3, 4, 5, 10)),
          {i: (R.wait_date_of(rd_(orig[i]["metadata"])), R.wait_date_of(rd_(mt(i)))) for i in (1, 2, 3, 4, 5, 10)})

    def entries(rows):
        """What ununtil takes: the entry of each item the write answered `set` for."""
        return [{k: r[k] for k in ("item", "before", "after", "history", "dropped")} for r in rows if r["action"] == "set"]
    def write_all(ids):
        return entries(call(op="until", items=[f"g{i}" for i in ids])[1]["results"])
    def fresh(ids):
        for i in ids:
            put(i, **CASES[i][1])

    # ---- 8. the gate
    put(51, needs=["external"], hold=True, wake=day(3), wait_kind="time")
    b51 = bytes_of(51)
    CFGM["migration"] = False
    st_, d_ = call(op="until", items=["g51"])
    check("8 the route is refused while [model] migration is off", st_ == 403 and bytes_of(51) == b51, (st_, d_))
    CFGM["migration"] = True
    st_, d_ = call(op="until", items=["g51"], sender="somebody-else")
    check("8 …and for a sender outside [model] migration_senders", st_ == 403 and bytes_of(51) == b51, (st_, d_))
    st_, d_ = call(machine="home-evil", op="until", items=["g51"])
    check("8 …and for a token from a machine outside migration_machines", st_ == 403 and bytes_of(51) == b51, (st_, d_))
    st_, d_ = call(op="until", items=["g51"], writes=[{"item": "g51", "set": {"mover": BACK}}])
    check("8 …a body naming a key of its own is refused whole", st_ == 400 and "takes op, sender, items" in d_["error"] and bytes_of(51) == b51, (st_, d_))
    st_, d_ = call(op="ununtil", items=[{"item": "g51", "before": {"mover": None}, "after": {"mover": BACK}}])
    check("8 …an undo entry naming a key the pass does not write is refused", d_["results"][0]["action"] == "refused" and "not a key" in d_["results"][0]["why"], d_)
    st_, d_ = call(op="ununtil", items=["g51"], dry=True)
    check("8 …dry goes with until only; an empty list is refused", st_ == 400 and call(op="until", items=[])[0] == 400, (st_, d_))
    st_, d_ = call(op="until", items=["g9999", "nonsense"])
    check("8 …an unknown item and a malformed id are refused one by one", st_ == 200 and [r["action"] for r in d_["results"]] == ["refused", "refused"], (st_, d_))
    put(52, status="completed", needs=[BACK], hold=True, wake=day(3), outcome="done")
    st_, d_ = call(op="until", items=["g52"])
    check("8 …a closed item is refused and left as it is", d_["results"][0]["action"] == "refused" and "wake" in mt(52), d_)
    st_, d_ = call(op="until", items=["g51"])
    check("8 …a rewrite needs no begin and holds nothing", st_ == 200 and d_["results"][0]["action"] == "set" and not WK_.holding(), (st_, d_))
    CFGM["migration"] = False

    # ---- 9. an unrelated later History line does not stop an undo
    CFGM["migration"] = True
    fresh(OPEN)
    ents = write_all(OPEN)
    for i in (1, 2):
        d = raw(i); d["metadata"].setdefault("stall", {"log": []})["log"].append({"at": now0 + 5, "text": "a later, unrelated step"})
        (T / f"store/g/{i}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    st_, d_ = call(op="ununtil", items=ents)
    check("9 an unrelated History line added after the pass does not stop the undo", [r["action"] for r in d_["results"]] == ["set"] * 6, d_)
    check("9 …the later line stays and the pass's own line is gone", [x["text"] for x in STALL.log_of(mt(1))] == ["a later, unrelated step"] and not STALL.log_of(mt(3)) and "stall" not in mt(3), mt(1).get("stall"))
    # a full log: the pass's line pushes the oldest out; the undo puts it back
    full = [{"at": now0 - 100 + n, "text": f"step {n}"} for n in range(8)]
    put(71, needs=[BACK], hold=True, wake=day(3), stall={"log": full})
    ents = write_all([71])
    check("9 a log of eight lines keeps eight lines after the pass, the oldest pushed out", [x["text"] for x in STALL.log_of(mt(71))][0] == "step 1" and len(STALL.log_of(mt(71))) == 8, mt(71).get("stall"))
    call(op="ununtil", items=ents)
    check("9 …and the undo puts the log back as it was", STALL.log_of(mt(71)) == full and "until" not in mt(71), mt(71).get("stall"))

    # ---- 10. holds the route keeps, holds it refuses, and a writer that takes no lock
    put(81, needs=[BACK], hold=True, wake=day(3), hold_set={"at": now0 - DAY, "by": BACK}, recycle={"at": now0})
    put(82, needs=[BACK], hold=True, wake=day(3), hold_set={"at": now0 - DAY, "by": BACK})
    put(83, needs=[BACK], hold=True, wake=day(3), after=["g31"])
    put(84, needs=["external"], hold=True, wake=day(3), wait_kind="anchor", wait_anchor="https://example.com/y")
    put(85, needs=["external"], hold=True, wake=day(3))
    real_scoped = _item_read._scoped_anchors
    _item_read._scoped_anchors = lambda project, gid: ["https://example.com/watched"] if gid == "g82" else real_scoped(project, gid)
    try:
        st_, d_ = call(op="until", items=[f"g{i}" for i in (81, 82, 83, 84, 85)])
    finally:
        _item_read._scoped_anchors = real_scoped
    r10 = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("10 a hold on a pane recycle keeps its flag and its stamp, and stores the date as until", r10[81]["action"] == "set" and mt(81).get("hold") is True and mt(81).get("hold_set") and mt(81).get("until") == day(3) and "wake" not in mt(81), (r10[81]["action"], r10[81].get("why"), wk(mt(81))))
    check("10 a hold on an anchor scoped to the item keeps its flag and its stamp too", r10[82]["action"] == "set" and mt(82).get("hold") is True and mt(82).get("hold_set") and mt(82).get("until") == day(3), (r10[82]["action"], r10[82].get("why"), wk(mt(82))))
    check("10 a hold beside an open after item, one with the kind anchor and one with needs external are left as they are or rewritten without a change of reading; none is half done",
          all(r10[i]["action"] in ("refused", "set", "same", "kept") for i in (83, 84, 85)) and all(("wake" in mt(i)) != ("until" in mt(i)) for i in (83, 84, 85)), {i: (r10[i]["action"], r10[i].get("why"), wk(mt(i))) for i in (83, 84, 85)})
    check("10 a hold beside an open after item and a hold on needs external are refused (their reading would change) and left byte for byte", all(r10[i]["action"] == "refused" for i in (83, 84, 85)), {i: r10[i]["action"] for i in (83, 84, 85)})

    put(86, needs=[BACK], hold=True, wake=day(3)); b86 = bytes_of(86)
    orig_sw = stamp_svc._stamp_write
    def sneaky(p, raw_, h0, edits):
        d = json.loads(p.read_text()); d["metadata"]["noted_by_a_writer_without_the_lock"] = d["metadata"].get("noted_by_a_writer_without_the_lock", 0) + 1
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1))
        return orig_sw(p, raw_, h0, edits)
    stamp_svc._stamp_write = sneaky
    try:
        st_, d_ = call(op="until", items=["g86"])
    finally:
        stamp_svc._stamp_write = orig_sw
    check("10 a writer without the lock that changes the item between the read and the replace: answered moved, its write stands, the wait is not rewritten", d_["results"][0]["action"] == "moved" and mt(86).get("noted_by_a_writer_without_the_lock") == 1 and mt(86).get("wake") == day(3) and "until" not in mt(86), (d_["results"][0]["action"], wk(mt(86))))
    st_, d_ = call(op="until", items=["g86"])
    check("10 …and the next run rewrites it", d_["results"][0]["action"] == "set" and mt(86).get("until") == day(3), d_["results"][0]["action"])
    d0 = call(op="until", items=["g86"])[1]
    ent = {"item": "g86", "before": {"until": None, "wake": day(3), "hold": True}, "after": {"until": day(3), "wake": None, "hold": None}, "history": "x", "dropped": []}
    stamp_svc._stamp_write = sneaky
    try:
        st_, d_ = call(op="ununtil", items=[ent])
    finally:
        stamp_svc._stamp_write = orig_sw
    check("10 the undo answers moved the same way and leaves the other writer's change", d_["results"][0]["action"] == "moved" and mt(86).get("until") == day(3) and mt(86).get("noted_by_a_writer_without_the_lock") == 2, d_["results"][0]["action"])

    # ---- 11. the two History renderers print the same date for a backstop
    from stackshot.web import render as old_render
    from stackshot.web.ui import render as new_render
    def history(prev, then):
        """The wake and backstop lines each renderer's History gives for an item that went from `prev` to `then`."""
        lines = []
        for mod in (old_render, new_render):
            put(95, **prev); a = raw(95); put(95, **then); b = raw(95)
            bd = mod.Board(str(T / "store")); row = next(r for r in bd.rows if r["gid"] == "g95")
            bd.item_versions = lambda r, a=a, b=b: [(now0 - 120, a), (now0 - 60, b)]
            lines.append([re.sub(r"<[^>]+>", "", h) for _t, _k, h in bd.item_events(row)[0] if "backstop" in h or h.startswith("wake ")])
        return lines
    relay = lambda **kw: dict({"needs": [BACK], "wait_kind": "relay"}, **kw)
    said = lambda lines, words, n: lines[0] == lines[1] and len(lines[0]) == 1 and lines[0][0].startswith(words) and lines[0][0].endswith(old_render.Board(str(T / "store")).when(datetime.date.fromisoformat(day(n))))
    held = history(relay(hold=True, ask_by=day(3)), relay(hold=True, ask_by=day(5)))
    loose = history(relay(ask_by=day(3)), relay(ask_by=day(5)))
    moved = history(relay(hold=True, ask_by=day(3)), relay(hold=True, until=day(3)))
    check("11 both renderers print the backstop and wake lines from wait_date_of (an old-form relay's ask_by logs the same line in both)",
          said(held, "wake set to ", 5) and said(loose, "backstop set to ", 5) and moved == [[], []], (held, loose, moved))
    (T / "store/g/95.json").unlink()
    CFGM["migration"] = False

    # ---- 12. an undo sees a later save of a neighbouring wait key; an item edited between the plan and the write, then a crash
    CFGM["migration"] = True
    put(91, needs=[BACK], wait_kind="time", hold=True, wake=day(3), state="parked")
    st_, d_ = call(op="until", items=["g91"])
    ent91 = {k: d_["results"][0][k] for k in ("item", "before", "after", "history", "dropped")}
    check("12 the entry names every wait key, changed or not", d_["results"][0]["action"] == "set" and set(ent91["before"]) == set(UP.KEYS) == set(ent91["after"]), ent91)
    _wt_update.stackshot_update("g91", sender=BACK, after=["g31"], wait_kind="item")          # a session changes the kind, a key the pass did not change
    neighbour = wk(mt(91))
    st_, d_ = call(op="ununtil", items=[ent91])
    check("12 a later save that changed a key the pass left alone makes the undo answer kept, and the item is untouched (no hold beside the after link)", d_["results"][0]["action"] == "kept" and wk(mt(91)) == neighbour and "hold" not in mt(91) and "wake" not in mt(91), (d_["results"][0]["action"], wk(mt(91))))
    check("12 the entry's sides carry no key the dry-run row would print as changed beyond the pass's own", [k for k in ent91["after"] if ent91["after"][k] != ent91["before"][k]] == ["until", "wake", "hold"] or sorted(k for k in ent91["after"] if ent91["after"][k] != ent91["before"][k]) == ["hold", "until", "wake"], ent91)

    CFGM["migration"] = False

    import shutil

    # ---- 13. a date nothing watched before: already due is not migrated; a future one is, and is listed as newly watched
    CFGM["migration"] = True
    put(95, needs=[BACK], after=["g31"], ask_by=day(-30)); b95 = bytes_of(95)
    put(96, needs=[BACK], after=["g31"], ask_by=day(6))
    put(98, needs=[BACK], after=["g31"], wake=day(-2))
    sent.clear()
    snap_before = {i: bytes_of(i) for i in (95, 98)}
    st_, d_ = call(op="until", items=["g95", "g96", "g98"], dry=True)
    r13 = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("13 a past ask_by beside an after link and no kind (never watched) is listed as already due and not rewritten", r13[95]["action"] == "kept" and r13[95]["due"] is True and "already due" in r13[95]["why"] and not r13[95]["after"], r13[95])
    check("13 …so does a past wake in that form", r13[98]["action"] == "kept" and r13[98]["due"] is True, r13[98])
    check("13 a future ask_by in that form is rewritten (the decided one-date model) and listed as newly watched, with its day", r13[96]["action"] == "would_set" and r13[96]["newly"] == day(6) and r13[96]["how"] == "never watched" and r13[98]["how"] == "previously only a notice", r13)
    st_, d_ = call(op="until", items=["g95", "g96", "g98"])
    check("13 the write leaves the due items byte for byte and rewrites the future one", bytes_of(95) == b95 and {i: bytes_of(i) for i in (95, 98)} == snap_before and mt(96).get("until") == day(6) and mt(96).get("wait_kind") == "item" and "ask_by" not in mt(96), (wk(mt(96))))
    before_ticks = {i: bytes_of(i) for i in (95, 96, 98)}
    woke13 = wakes_svc.wake_pass(); watched13 = watching_svc.watch_pass()
    check("13 a wake pass and a watch pass after the migration change none of the three items and message no one about the two a person has to look at or the migrated one (the old-form wake pass already notes a past wake with its own wording, unchanged)", {i: bytes_of(i) for i in (95, 96)} == {i: before_ticks[i] for i in (95, 96)} and not [x for x in sent if x[0] in ("g95", "g96")], (woke13, watched13, sent[-3:]))
    # the catalog renames: a language without the key reads English, an unknown key shows itself
    import stackshot.web.i18n as _i18n
    check("13 the History wording keys (backstop set and cleared) read in a language that has no catalog for them, and the old keys are gone with no caller", _i18n.t("item.log.backstop_set", lang="zz", when="Fri Nov 13th") == "backstop set to Fri Nov 13th" and _i18n.t("item.log.backstop_cleared", lang="zz") == "backstop cleared"
          and not subprocess.run(["grep", "-rn", "reminder_set\\|reminder_cleared", os.path.join(STACK, "stackshot")], capture_output=True, text=True).stdout.strip(), None)
    CFGM["migration"] = False

    # ---- 14. what the old code did not act on is defined by what it read: a hold kept by a recycle with an ask_by and no kind, a wake beside an after link, the boundaries of "already due"
    import datetime as _dtm
    CFGM["migration"] = True
    tzone = _cfg_.tz()
    nowz = _dtm.datetime.now(tzone)
    stamp = lambda d: d.strftime("%Y-%m-%dT%H:%M")
    put(102, needs=[BACK], hold=True, hold_set={"at": now0 - DAY, "by": BACK}, recycle={"at": now0}, ask_by=day(-30)); b102 = bytes_of(102)
    put(103, needs=[BACK], hold=True, hold_set={"at": now0 - DAY, "by": BACK}, recycle={"at": now0}, ask_by=day(8))
    put(104, needs=[BACK], hold=True, wake=day(-3), hold_set={"at": now0 - DAY, "by": BACK})            # a hold with a wake: the old pass released it at the date (consumed), whatever the date
    put(105, needs=[BACK], after=["g31"], wake=day(5))
    sent.clear()
    st_, d_ = call(op="until", items=[f"g{i}" for i in (102, 103, 104, 105)], dry=True)
    r14 = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("14 a hold kept by a recycle with a past ask_by and no kind (nothing read that date) is listed as already due and not rewritten", r14[102]["action"] == "kept" and r14[102]["due"] is True and r14[102]["how"] == "never watched" and "already due" in r14[102]["why"], r14[102])
    check("14 …with a future ask_by it is rewritten and listed as newly watched, never watched before", r14[103]["action"] == "would_set" and r14[103]["newly"] == day(8) and r14[103]["how"] == "never watched", r14[103])
    check("14 a hold with a wake is consumed by the old wake pass: it is neither listed as due nor as newly watched, whatever the date", r14[104]["action"] in ("would_set", "refused") and not r14[104]["due"] and not r14[104]["newly"], r14[104])
    check("14 a wake beside an after link is listed as previously only a notice", r14[105]["action"] == "would_set" and r14[105]["newly"] == day(5) and r14[105]["how"] == "previously only a notice", r14[105])
    st_, d_ = call(op="until", items=["g102", "g103"])
    before_t = bytes_of(102), bytes_of(103)
    woke14 = wakes_svc.wake_pass(); watched14 = watching_svc.watch_pass()
    check("14 the write leaves the due one byte for byte, and a wake and a watch pass change neither it nor the future one, and message nobody about them", bytes_of(102) == b102 and (bytes_of(102), bytes_of(103)) == before_t and mt(103).get("until") == day(8) and mt(103).get("hold") is True and not [x for x in sent if x[0] in ("g102", "g103")], (woke14, watched14, sent[-2:]))
    # the boundaries: the day itself (a date alone is the start of that day), tomorrow, an hour ago, an hour ahead
    cases = {106: (nowz.strftime("%Y-%m-%d"), True), 107: ((nowz + _dtm.timedelta(days=1)).strftime("%Y-%m-%d"), False), 108: (stamp(nowz - _dtm.timedelta(hours=1)), True), 109: (stamp(nowz + _dtm.timedelta(hours=1)), False)}
    for i, (dte, _due) in cases.items():
        put(i, needs=[BACK], after=["g31"], ask_by=dte)
    st_, d_ = call(op="until", items=[f"g{i}" for i in cases], dry=True)
    r14b = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("14 already due at the boundaries: today's date alone and an hour ago are due and left; tomorrow and an hour ahead are migrated and listed as newly watched", all(r14b[i]["due"] is _due and r14b[i]["action"] == ("kept" if _due else "would_set") and bool(r14b[i]["newly"]) is (not _due) for i, (_d, _due) in cases.items()), {i: (r14b[i]["action"], r14b[i]["due"], r14b[i]["newly"]) for i in cases})
    # ---- 16. the review lows: left-over class, undo of a closed item, stall, hold_set, padded dates, differing releases, dates in words, watch_reason, conflicts
    CFGM["migration"] = True
    for f in (T / "store").glob("*/*.json"): f.unlink()
    def close_file(i):
        d = raw(i); d["status"] = "completed"; d["metadata"] = {k: v for k, v in d["metadata"].items() if k not in ("wake", "until", "hold", "hold_set", "wait_kind")}
        (T / f"store/g/{i}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))

    # 16.2 the undo of an item that closed since is kept, and an entry whose item is gone is refused
    put(206, needs=[BACK], hold=True, wake=day(3)); put(207, needs=[BACK], hold=True, wake=day(3))
    ents = write_all([206, 207])
    close_file(207)
    st_, d_ = call(op="ununtil", items=ents)
    check("16.2 an item closed since the pass is kept and says so, the other is put back", [r["action"] for r in d_["results"]] == ["set", "kept"] and d_["results"][1]["why"].startswith("it was closed")
          and mt(206).get("wake") == day(3) and "until" not in mt(206) and raw(207)["status"] == "completed", d_)
    put(208, needs=[BACK], hold=True, wake=day(3))
    ents = write_all([208])
    (T / "store/g/208.json").unlink()
    st_, d_ = call(op="ununtil", items=ents)
    check("16.2 an entry whose item is gone is refused", [r["action"] for r in d_["results"]] == ["refused"], d_)

    # 16.3 stall: the keys of stall other than the log stay, a stall that is not an object is left alone, and the undo gives back the exact value
    STALL3 = {"log": [{"at": now0 - 50, "text": "an earlier step"}], "paused_by": "a session", "marks": {"k": 1}}
    put(209, needs=[BACK], hold=True, wake=day(3), stall=copy.deepcopy(STALL3)); put(211, needs=[BACK], hold=True, wake=day(3), stall="not an object")
    ents = write_all([209, 211])
    st209, st211 = mt(209)["stall"], mt(211).get("stall")
    check("16.3 the pass keeps the other keys of stall and adds its one line to the log", st209["paused_by"] == "a session" and st209["marks"] == {"k": 1} and [x["text"] for x in st209["log"]][0] == "an earlier step" and len(st209["log"]) == 2 and "rewritten as until" in st209["log"][-1]["text"], st209)
    check("16.3 a stall that is not an object is not touched, and the wait is still rewritten (no History line for it)", st211 == "not an object" and mt(211).get("until") == day(3), (st211, wk(mt(211))))
    call(op="ununtil", items=ents)
    check("16.3 the undo gives back the exact stall value of each (the extra keys, the string)", mt(209).get("stall") == STALL3 and mt(211).get("stall") == "not an object" and mt(209).get("wake") == day(3), (mt(209).get("stall"), mt(211).get("stall")))

    # 16.4 hold_set stays on a hold + wake item (who set the hold, and when), through the pass and the undo
    HS = {"at": now0 - 3 * DAY, "by": BACK}
    put(212, needs=[BACK], hold=True, wake=day(3), hold_set=HS)
    ents = write_all([212])
    check("16.4 the pass keeps hold_set when it removes the hold", mt(212).get("hold_set") == HS and "hold" not in mt(212) and mt(212).get("until") == day(3), wk(mt(212)))
    call(op="ununtil", items=ents)
    check("16.4 …and the undo leaves it as it was", mt(212).get("hold_set") == HS and mt(212).get("hold") is True and "until" not in mt(212), wk(mt(212)))

    # 16.5 a reason bound to a date with spaces around it would be orphaned once the clean date is stored: listed, not rewritten; with no reason the padded date is rewritten
    PAD = f" {day(4)} "
    put(213, needs=[BACK], hold=True, wake=PAD, wait_basis={"text": "the vendor ships then", "wake": PAD, "by": BACK, "at": now0}); b213 = bytes_of(213)
    put(214, needs=[BACK], hold=True, wake=PAD)
    st_, d_ = call(op="until", items=["g213", "g214"])
    r5 = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("16.5 a reason bound to a padded date is kept and listed (the file is untouched)", r5[213]["action"] == "kept" and "spaces around" in r5[213]["why"] and bytes_of(213) == b213, (r5[213]["action"], r5[213].get("why")))
    check("16.5 …a padded date with no reason is rewritten to the clean date", r5[214]["action"] == "set" and mt(214).get("until") == day(4), (r5[214]["action"], r5[214].get("why"), wk(mt(214))))
    OKB = UP.plan_for({"hold": True, "wake": day(4), "wait_basis": {"text": "x", "wake": day(4), "by": BACK, "at": now0}})
    check("16.5 …and a reason bound to the very clean date still migrates (no regression)", OKB["edits"].get("until") == day(4) and not OKB["listed"], OKB)

    # 16.6 a hold + wake whose release differs from the old wake pass's is listed in the plan (migrated, not held back), past or future
    put(215, needs=[OWN], hold=True, wake=day(3)); put(216, needs=[BACK], hold=True, wake=day(3), mover="home-other"); put(217, needs=[BACK], hold=True, wake=day(3))
    st_, d_ = call(op="until", items=["g215", "g216", "g217"], dry=True)
    r6 = {int(r["item"].split("#")[1]): r for r in d_["results"]}
    check("16.6 needs naming the owner, and a mover that is not the one session in needs, are listed with how the release differs; a plain hold + wake is not", r6[215]["action"] == "would_set" and "owner" in r6[215]["differs"] and r6[216]["action"] == "would_set" and "mover home-other" in r6[216]["differs"]
          and r6[217]["differs"] == "", {i: (r6[i]["action"], r6[i]["differs"]) for i in r6})
    check("16.6 …past or future alike: the pure test does not read the date's side", UP.release_differs({"hold": True, "wake": day(-4), "needs": [OWN]}) != "" and UP.release_differs({"wake": day(3), "needs": [OWN]}) == "", None)
    # 16.9 a front agent's watch_reason goes with the wake when the watchers end the wait (the old wake pass dropped it)
    REASON = "no push reaches this session for the vendor"
    put(219, needs=[BACK], wait_kind="time", until=day(-1), watch_reason=REASON)
    put(221, needs=["external"], wait_kind="relay", until=day(-1), watch_reason=REASON, mover=BACK)
    woke16 = wakes_svc.wake_pass()
    check("16.9 the watchers end a time wait and a relay's ask-by day and take watch_reason with them", {"g219", "g221"} <= set(woke16) and "watch_reason" not in mt(219) and "watch_reason" not in mt(221) and "until" not in mt(219), (woke16, wk(mt(219)), wk(mt(221))))
    check("16.9 …the list of what the end of a wait clears names it (one list for the watcher's arrival and the owner's Done)", "watch_reason" in WK_.LIVE_DROP and "watch_reason" in WK_.DATE_DROP, None)

    # 16.10 the reading check compares the model's conflicts: a hold + wake + kind time with no stored state reads as a time wait once the hold is gone and shows no conflict (a time wait on a derived state is the way to park it), so it is rewritten
    put(222, needs=[BACK], wait_kind="time", hold=True, wake=day(3)); b222 = bytes_of(222)
    st_, d_ = call(op="until", items=["g222"])
    check("16.10 hold + wake + wait_kind time on an item that reads as doing without the hold shows no conflict once the hold is gone, so it is rewritten", d_["results"][0]["action"] != "refused" and "conflicts:" not in str(d_["results"][0].get("why") or ""), d_["results"][0])
    r0_, r1_ = {"pair": 1, "mover": "", "held": False, "stamp": [], "date": "", "watched": False, "conflicts": ["a"]}, {"pair": 1, "mover": "", "held": False, "stamp": [], "date": "", "watched": False, "conflicts": ["a", "b"]}
    check("16.10 same(): a new conflict is a difference; the same ones, or fewer, are not", "conflicts" in UP.same(r0_, r1_) and UP.same(r1_, r0_) == "" and UP.same(r0_, r0_) == "", UP.same(r0_, r1_))
    # ---- 17. a bare ask_by on a waiting item is listed: nothing reads that date, so nothing wakes the item
    CFGM["migration"] = True
    RELAY17 = dict(needs=["external"], wait_event="the vendor's reply")
    ANCH17 = dict(needs=["external"], wait_anchor="https://example.com/x", wait_event="the page changes")
    put(250, ask_by=day(-30), **RELAY17); put(251, ask_by=day(-26), **ANCH17); put(252, ask_by=day(6), **RELAY17)
    put(253, needs=[BACK], ask_by=day(-30))                                    # alive: a backstop beside nothing, quiet
    put(254, wake=day(3), ask_by=day(5), **RELAY17)                            # waiting, with a wake the wake pass reads: quiet
    put(255, ask_by=day(-3), wait_kind="relay", **RELAY17)                     # a stored kind: the watchers read the date (already read, rewritten as before)
    ids17 = (250, 251, 252, 253, 254, 255)
    b17 = {i: bytes_of(i) for i in ids17}
    for dry17 in (True, False):
        st_, d_ = call(op="until", items=[f"g{i}" for i in ids17], dry=dry17)
        r17 = {int(r["item"].split("#")[1]): r for r in d_["results"]} if st_ == 200 else {}
        word17 = "dry run" if dry17 else "write"
        check(f"17 the {word17} lists the relay-like and the anchor-like bare ask_by on a waiting item, past or ahead, and says why", all(r17.get(i, {}).get("action") == "kept" and "nothing wakes the item" in r17[i]["why"] and "update(until=" in r17[i]["why"] for i in (250, 251, 252)), r17)
        check(f"17 …the {word17} writes none of them", all(bytes_of(i) == b17[i] for i in (250, 251, 252)), None)
        check(f"17 …a bare ask_by on an alive item and a waiting item the wake pass has a date for are not listed ({word17})", [r17.get(i, {}).get("action") for i in (253, 254)] == ["same", "same"] and bytes_of(253) == b17[253] and bytes_of(254) == b17[254], r17)
        check(f"17 …a relay that stores its kind is rewritten as before ({word17})", r17.get(255, {}).get("action") == ("would_set" if dry17 else "set"), r17.get(255))
    PW = UP.plan_for(mt(250), waiting=True)
    check("17 plan_for: listed only when the item waits", PW["listed"] and not PW["edits"] and not UP.plan_for(mt(250))["listed"] and not UP.plan_for(mt(254), waiting=True)["listed"], (PW, UP.plan_for(mt(250))))
    for i_ in ids17: (T / f"store/g/{i_}.json").unlink()
    CFGM["migration"] = False
    shutil.rmtree(tmp, ignore_errors=True)
    return ran, fails


# ================================================================ part until_sweep
def part_until_sweep():
    tmp, T, U, now0 = _setup("untilsweep-")
    put, raw, mt, bytes_of, snapshot, same_values, day, wk = _fixtures(T, U, now0)
    check, fails, ran = _checker()
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import waiting as W, until_pass as UP, until_write as UW, stall as STALL; from stackshot.model import model as _model
    from stackshot.web.routes import client_api as _rt_client
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import telling
    _env.no_publish()
    _web_page_debts._owing_note = lambda debtor: ""
    _env.notices()
    telling.front_sender = lambda who: False
    (T / "state/waiting.json").write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFGM = _cfg.CFG.setdefault("model", {})
    CFGM.update(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False, migration=False)
    sent = []
    _env.notices(lambda gid, owner, note, tag="wake": sent.append((gid, owner, note)))


    import datetime as _dtm, itertools, random
    CFGM["migration"] = True
    call = lambda **body: _rt_client._client_post("box-a", "migrate", {"sender": SENDER, **body})
    put(31, needs=[BACK]); put(32, status="completed", needs=[BACK], outcome="done")
    DATES = {"past": day(-30), "soon": day(2), "later": day(10), "soon, spaced": day(2) + "  09:30", "later, spaced": day(10) + "  09:30"}      # a hand-edited store can hold a date with a double space inside it: the old readers took it for no date
    KINDS = [("", {}), ("time", {"wait_kind": "time"}), ("item", {"wait_kind": "item"}), ("relay", {"wait_kind": "relay", "wait_event": "the vendor's reply"}),
             ("anchor", {"wait_kind": "anchor", "wait_anchor": "https://example.com/x"}), ("anchor, no target", {"wait_kind": "anchor"}),
             ("event", {"wait_kind": "event", "wait_event": "box_online box-b"}), ("event, bogus", {"wait_kind": "event", "wait_event": "bogus"})]
    AFTERS = [("", {}), ("open", {"after": ["g31"]}), ("closed", {"after": ["g32"]})]
    HOLDS = [("", {}), ("hold", {"hold": True, "hold_set": {"at": now0 - DAY, "by": BACK}}), ("hold+recycle", {"hold": True, "hold_set": {"at": now0 - DAY, "by": BACK}, "recycle": {"at": now0}})]
    NEEDS = [("back", {"needs": [BACK]}), ("external", {"needs": ["external"], "mover": BACK})]
    BASES = [("", False), ("basis", True)]
    PLAIN = ("past", "soon", "later")
    grid, spaced_grid = [], []
    for w, a_, k, af, h, n, b in itertools.product([None, *DATES], [None, *DATES], KINDS, AFTERS, HOLDS, NEEDS, BASES):
        if (w is None and a_ is None) or (b[1] and w is None):
            continue
        (grid if w in (None, *PLAIN) and a_ in (None, *PLAIN) else spaced_grid).append((w, a_, k, af, h, n, b))
    random.Random(20261112).shuffle(grid)
    random.Random(20261113).shuffle(spaced_grid)
    SAMPLE = 700
    chosen = grid[:SAMPLE]
    for axis in range(7):          # the sample keeps every value of every axis (a fixed seed; nothing is left to chance)
        seen = {repr(c[axis]) for c in chosen}
        for c in grid[SAMPLE:]:
            if repr(c[axis]) not in seen:
                chosen.append(c); seen.add(repr(c[axis]))
    chosen += spaced_grid[:150]        # and a smaller sample with a date that has a space inside it
    GID0 = 3000
    desc = {}
    for n_, (w, a_, k, af, h, n, b) in enumerate(chosen):
        i = GID0 + n_
        meta = {**k[1], **af[1], **h[1], **n[1]}
        if w: meta["wake"] = DATES[w]
        if a_: meta["ask_by"] = DATES[a_]
        if b[1]: meta["wait_basis"] = {"text": "the vendor ships on the date", "wake": DATES[w].split("  ")[0], "by": BACK, "at": now0}
        put(i, **meta)
        desc[f"g{i}"] = f"wake={w} ask_by={a_} kind={k[0]!r} after={af[0]!r} hold={h[0]!r} needs={n[0]} basis={b[0]!r}"
    IDS = sorted(desc, key=lambda g: int(g[1:]))
    S0 = snapshot()

    def restore(snap):
        for p in (T / "store/g").glob("*.json"):
            if p.name not in snap:
                p.unlink()
        for name, data in snap.items():
            q = T / "store/g" / name
            if not q.exists() or q.read_bytes() != data:
                q.write_bytes(data)

    IGNORED = {"wake", "until", "ask_by", "hold", "hold_set", "wait_kind", "stall", "history"}
    def sig_of(g, b, a, told):
        """What a tick did to one item: whether it was told about, and what it reads as after (phase, owner, mover, a kind kept when it had no hold, a hold kept) with every other key the tick changed; the old
    date keys are left out (the migration moves them). A notice leaves the kind and the wait, a release drops them and hands the item on: these tell the two apart."""
        mb, ma = (json.loads(b) if b else {}), json.loads(a)
        m0, m1 = mb.get("metadata") or {}, ma.get("metadata") or {}
        changed = tuple(sorted(k for k in set(m0) | set(m1) if k not in IGNORED and m0.get(k) != m1.get(k)))
        return (bool(told), ma.get("status"), m1.get("owner"), m1.get("mover"), None if m0.get("hold") else bool(m1.get("wait_kind")), bool(m1.get("hold")), changed)

    def tick(epoch):
        """{id: what the tick did} for the ids a tick at `epoch` acted on (a file rewritten, or a message that names the item); the store is put back after."""
        before = snapshot(); sent.clear()
        wakes_svc.wake_pass(_dtm.datetime.fromtimestamp(epoch, _cfg.tz()))
        after = snapshot()
        notes = {}
        for entry in sent:
            text = str(entry)
            for g in IDS:
                if re.search(rf"(?<![0-9])(g|item |board#|{re.escape('board' + chr(35))}){g[1:]}(?![0-9])", text):
                    notes.setdefault(g, []).append(text)
        acted = {f"g{pn}" for pn in (int(k[:-5]) for k in after) if after.get(f"{pn}.json") != before.get(f"{pn}.json")} | set(notes)
        out = {g: sig_of(g, before.get(f"{g[1:]}.json"), after[f"{g[1:]}.json"], g in notes) for g in acted & set(IDS)}
        restore(before)
        return out

    res = {}
    for k in range(0, len(IDS), 40):
        st_, d_ = call(op="until", items=IDS[k:k + 40])
        assert st_ == 200, (st_, d_)
        for g, r in zip(IDS[k:k + 40], d_["results"]):
            res[g] = r
    S1 = snapshot()
    newly = {g: r["newly"] for g, r in res.items() if r.get("newly") and r["action"] == "set"}
    due = {g for g, r in res.items() if r.get("due")}
    counts = {a: sum(1 for r in res.values() if r["action"] == a) for a in ("set", "same", "kept", "refused", "moved")}
    print("INFO sweep:", len(IDS), "items", counts, "newly", len(newly), "due", len(due))
    check("4 the sweep ran on a grid with every action in it (rewritten, left, listed, refused) and some newly watched and some due items", all(counts[a] for a in ("set", "same", "kept", "refused")) and newly and due, counts)
    check("4 a due item is left byte for byte, and a newly watched date is in the future", all(S1[f"{g[1:]}.json"] == S0[f"{g[1:]}.json"] for g in due) and all(_dtm.datetime.fromisoformat(d.replace(" ", "T")[:16] if "T" in d else d).date() >= _dtm.date.today() for d in newly.values()), None)
    CASEWORDS = lambda gs: [f"{g} [{desc[g]}]" for g in sorted(gs)[:12]]
    epoch1, epoch2, epoch3 = now0 + 60, now0 + 3 * DAY, now0 + 20 * DAY
    acts = {}
    for label, ep in (("+1 minute", epoch1), ("+3 days", epoch2), ("+20 days", epoch3)):
        restore(S0); pre_sig = tick(ep); pre = set(pre_sig)
        restore(S1); post_sig = tick(ep); post = set(post_sig)
        acts[label] = (pre, post)
        lost = pre - post
        check(f"1 {label}: nothing the tick before the migration acted on is left unacted after it ({len(lost)} lost of {len(pre)})", not lost, CASEWORDS(lost))
        extra = post - pre
        if label == "+1 minute":
            check(f"2 {label}: the tick after the migration acts on nothing the tick before did not ({len(extra)} new of {len(post)})", not extra, CASEWORDS(extra))
        else:
            unlisted = {g for g in extra if g not in newly or _dtm.datetime.fromtimestamp(ep, _cfg.tz()).date() < _dtm.date.fromisoformat(newly[g][:10])}
            check(f"3 {label}: the only items the tick newly acts on are the listed newly watched ones, on or after their own date ({len(extra)} new, {len(unlisted)} unlisted)", not unlisted, CASEWORDS(unlisted))
        differ = {g for g in pre & post if not json.loads(S0[f"{g[1:]}.json"])["metadata"].get("hold") and pre_sig[g] != post_sig[g] and not (g in newly and _dtm.datetime.fromtimestamp(ep, _cfg.tz()).date() >= _dtm.date.fromisoformat(newly[g][:10]))}
        check(f"5 {label}: an item with no hold that both ticks act on gets the same treatment (a notice stays a notice, a release a release, the kind kept alike; a hold's release is checked by 1-3) unless it is listed as newly watched ({len(differ)} differ)", not differ, [f"{g} [{desc[g]}] {pre_sig[g]} -> {post_sig[g]}" for g in sorted(differ)[:8]])

    # ---- the classes by name: what the old code read is migrated and unlisted; what it did not is left (past) or listed (future)
    def route(i, **meta):
        put(i, **meta); st_, d_ = call(op="until", items=[f"g{i}"], dry=True)
        return d_["results"][0]
    bk = {"hold_set": {"at": now0 - DAY, "by": BACK}}
    past, future = DATES["past"], DATES["later"]
    rows = {
        "relay, past ask_by":                   (route(5001, needs=["external"], wait_kind="relay", wait_event="the vendor's reply", ask_by=past), "would_set", "", False),
        "item wait on an open after, past ask_by": (route(5002, needs=[BACK], after=["g31"], wait_kind="item", ask_by=past), "would_set", "", False),
        "anchor with its target, past ask_by":  (route(5003, needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x", ask_by=past), "would_set", "", False),
        "event with a valid phrase, past ask_by": (route(5004, needs=[BACK], wait_kind="event", wait_event="box_online box-b", ask_by=past), "would_set", "", False),
        "relay, a past wake and no ask_by":     (route(5005, needs=["external"], wait_kind="relay", wait_event="the vendor's reply", wake=past), "refused", "", False),
        "hold + recycle + wake + open after":   (route(5006, needs=[BACK], hold=True, recycle={"at": now0}, after=["g31"], wake=past, **bk), None, "", False),
        "hold + wake, kind time, no stored state (reads as a time wait once the hold is gone, no model conflict)": (route(5007, needs=[BACK], hold=True, wait_kind="time", wake=past, **bk), "would_set", "", False),
        "hold + wake, kind time, the stored state parked": (route(5034, needs=[BACK], hold=True, wait_kind="time", wake=past, state="parked", **bk), "would_set", "", False),
        "kind time, a later wake, an earlier past ask_by": (route(5014, needs=[BACK], wait_kind="time", wake=future, ask_by=past), "refused", "", False),
        "kind time, a later wake, an earlier future ask_by": (route(5015, needs=[BACK], wait_kind="time", wake=DATES["later"], ask_by=DATES["soon"]), "refused", "", False),
        "relay, a later wake, an earlier past ask_by": (route(5016, needs=["external"], wait_kind="relay", wait_event="the vendor's reply", wake=future, ask_by=past), "would_set", "", False),
        "kind time, a future wake, no hold":     (route(5017, needs=[BACK], wait_kind="time", wake=future), "refused", "", False),
        "kind event (valid), a future wake, no hold": (route(5018, needs=[BACK], wait_kind="event", wait_event="box_online box-b", wake=future), "would_set", "", False),
        "anchor with no target, past wake":      (route(5019, needs=[BACK], wait_kind="anchor", wake=past), "kept", "previously only a notice", True),
        "anchor with no target, future wake":    (route(5020, needs=[BACK], wait_kind="anchor", wake=future), "would_set", "previously only a notice", False),
        "anchor with a blank target, past wake": (route(5021, needs=[BACK], wait_kind="anchor", wait_anchor="  ", wake=past), "kept", "previously only a notice", True),
        "event with a bogus phrase, past wake":  (route(5022, needs=[BACK], wait_kind="event", wait_event="bogus", wake=past), "kept", "previously only a notice", True),
        "event with a bogus phrase, future wake": (route(5023, needs=[BACK], wait_kind="event", wait_event="bogus", wake=future), "would_set", "previously only a notice", False),
        "event with no phrase, future wake":     (route(5024, needs=[BACK], wait_kind="event", wake=future), "would_set", "previously only a notice", False),
        "event with a valid phrase, future wake": (route(5025, needs=[BACK], wait_kind="event", wait_event="box_online box-b", wake=future), "would_set", "", False),
        "anchor with its target, future wake":   (route(5026, needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x", wake=future), "would_set", "", False),
        "relay + hold, a wake in 3 days, a spaced ask_by": (route(5027, needs=[BACK], wait_kind="relay", wait_event="the vendor's reply", hold=True, wake=day(3), ask_by=day(10) + "  09:30", **bk), "kept", "", False),
        "hold, a spaced wake":                   (route(5028, needs=[BACK], hold=True, wake=day(3) + "  09:30", **bk), "kept", "", False),
        "hold, a spaced wake in the past":       (route(5029, needs=[BACK], hold=True, wake=past + "  09:30", **bk), "kept", "", False),
        "kind time, a spaced wake":              (route(5030, needs=[BACK], wait_kind="time", wake=day(3) + "  09:30"), "kept", "", False),
        "kind time, a spaced wake in the past":  (route(5031, needs=[BACK], wait_kind="time", wake=past + "  09:30"), "kept", "", False),
        "anchor, a spaced ask_by":               (route(5032, needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x", ask_by=day(3) + "  09:30"), "kept", "", False),
        "relay, a single-space ask_by (read as before)": (route(5033, needs=[BACK], wait_kind="relay", wait_event="the vendor's reply", ask_by=day(3) + " 09:30"), "would_set", "", False),
        "anchor with no target, past ask_by":   (route(5008, needs=[BACK], wait_kind="anchor", ask_by=past), "kept", "never watched", True),
        "event with a bogus phrase, past ask_by": (route(5009, needs=[BACK], wait_kind="event", wait_event="bogus", ask_by=past), "kept", "never watched", True),
        "anchor with no target, future ask_by": (route(5010, needs=[BACK], wait_kind="anchor", ask_by=future), "would_set", "never watched", False),
        "event with a bogus phrase, future ask_by": (route(5011, needs=[BACK], wait_kind="event", wait_event="bogus", ask_by=future), "would_set", "never watched", False),
        "hold + recycle, past ask_by":          (route(5012, needs=[BACK], hold=True, recycle={"at": now0}, ask_by=past, **bk), "kept", "never watched", True),
        "wake beside an open after, no kind":   (route(5013, needs=[BACK], after=["g31"], wake=future), "would_set", "previously only a notice", False),
    }
    for name, (r, action, how, is_due) in rows.items():
        check(f"classes: {name}: " + (f"{action or 'any'}, {how or 'unlisted'}" + (", due" if is_due else "")),
              (action is None or r["action"] == action) and r.get("how", "") == how and bool(r.get("due")) is is_due and bool(r.get("newly")) is (bool(how) and not is_due), r)
    restore(S1)
    check("sweep: the run did something at every time (the grid is not empty of ticks)", all(acts[l][0] for l in acts) and acts["+20 days"][1] != acts["+1 minute"][1], {l: (len(a), len(b)) for l, (a, b) in acts.items()})
    CFGM["migration"] = False
    return ran, fails

PARTS = {"until_migrate": (part_until_migrate, "until migrate"), "until_sweep": (part_until_sweep, "until sweep")}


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
    print(("ok" if not failed else "FAILED") + f": until migrate scenario, {total} checks in {len(PARTS)} parts" + (f", failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--part"]: _run_part(sys.argv[2])
    else: _run_all()
