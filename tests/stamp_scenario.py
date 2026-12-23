"""Scenario tests for the stored phase of an open item (metadata.phase: alive | waiting, and waits_on, the kind of its wait), in four parts that each run in a process of their own (the last three formerly the suites phase, phase_sweep and stored_pair): the stamp pass that writes the pair on the items nobody has saved since (part `stamp`), the pair every save writes (part `phase`), the minute sweep that keeps it true as the clock moves (part `phase_sweep`) and the readers that take the decision from the stored pair alone (part `stored_pair`). Fixture data, no live store, no network. The parts set up their own stores and change module state of the code under test (the clock, the stubs of the writers), so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails. The config and the store the parts start from are written once below.

Part `stamp` - Scenario test for the stamp of the stored phase and the kind of its wait on the open items (metadata.phase, metadata.waits_on; stamp_svc._stamp_one, the stamp and unstamp ops of the migration
route, tools/stamp_phase.py) — fixture data, no live store written, no network, no server socket.

An open item stores `phase` (alive | waiting) and, when waiting, `waits_on` (time | anchor | item | relay | event): what the board shows it as. A save writes both (stamp_svc._phase_stamp); the stamp pass
writes them on the items nobody has saved since, without being an event on the item: the server works the values out at write time under the item's lock and writes those two keys and nothing else.

  1  kind_stamped_per_case      waits_on equals the kind the board shows for all 23 cases (event too); an alive item has none; phase is right; model.stamp_values says the same
  2  wait_kind_never_added      wait_kind, watches, can_end, basis_wait and derive are identical before and after, per case
  3  only_two_keys_move         each item's JSON without the two keys deep-equals the original (an item with no activity clock gets none)
  4  no_side_effects            no GitHub job, no notice, no For you or landed row, no hand-off record, no search touch, writes.save never called; written_by unchanged; the state folder unchanged
  5  closed_untouched           a closed item is byte-identical and answers `refused`, a stale stamp on it included
  6  idempotent                 a second stamp answers `same` for all and rewrites no file
  7  stale_fixed                a stored waiting the fields no longer read is a `fix`: a read shows the stored waiting before and the fields' alive after
  8  dry_run_read_only          the script's dry run over a copy writes nothing, has the table's columns, flags `edge` for a wait ending within 24 hours, and its proof lines read 0
  9  undo_roundtrip             apply then undo gives byte-identical files (items stamped before return to their old values); twice is a no-op; after a session's write: `kept`
  9b apply_later_save_and_crash a session's save on a stamped item between batches is informational (exit 0), a stamp that itself changed the file still fails; undo after a crash between the server's write and
                                the script's record reads the server's pass record, not the planned keys
  10 race_moved                a writer between the read and the replace: the stamp answers `moved`, the write survives, the next run stamps it
  11 race_lock                  a thread updating the item while the stamp loops: the file ends with the update and the right stamp
  12 stored_waits_on            the stored kind is the one shown; a value that is no kind is half a pair, read from the fields and counted (model.UNSTAMPED)
  13 history_no_line            a stamp-only revision adds no History line and the first confirm still shows `confirm`, on both renderers
  14 gate                       refused with [model] migration off, for a sender or a machine outside the lists, for a body naming any key but the two, for an unknown item; no pause is taken
  8b frozen_clock              the dry run's before and after display passes read one clock: with the clock moving 61 s between them, two unfrozen passes differ on a floor-bound item and two frozen ones do not, and the
                                tool's own report (a copy with no waiting.json baseline) reads display_diff 0
  15 replay_zero_diff           the live store copied (cp -a) into a folder of its own: every open item shown as before after the stamp, only the two keys changed, the counts equal the dry run's
                                (skipped when PHASE_REPLAY_STORE names no store to copy, as in part `phase`)

Part `phase` - Scenario test for the stored phase (metadata.phase: alive | waiting) — fixture data, no live store, no network, no server socket.

An open item stores what the board shows it as, beside the fields that board reading is made from. Every save writes it (stamp_svc._phase_stamp, called from the one save path, writes.save);
model.view takes the alive-or-waiting decision and the kind of the wait from it and from nothing else (an item that stores no usable pair is shown as the writer would store it, and counted). The
older fields are stored exactly as before. A waiting item also stores `waits_on`, the kind of its wait as the board shows it (time | anchor | item | relay | event),
beside the phase and under the same rules (tests/stamp_scenario.py is the suite of the pass that stamps it on items nobody has saved since).

  1  the phase is stored on every save of an open item, for each of the seven stored states, for an item that stores none, and for each stored wait kind (time, anchor, item, relay, event),
     and for the three ways a doing item reads as waiting (a held doing item, a wake that carries a wait_basis, a wake with every open step dated for a later day)
  2  a closed item stores neither phase nor wait; a close drops the phase an open item stored
  3  a create and an update store it: alive to waiting and back as the fields change (an old state word an item stores is fixture data: no call sets one any more)
  4  the older fields are stored exactly as before (the same save with the stamp off writes the same item, bar the phase), and the wait_kind is never added to an item that stores none
     (a stored wait_kind hands the item to the watchers, and makes derive read a doing item as a conflict)
  5  model.view with the phase stored reads exactly as the fields do, for every case above, and the tool-facing lines (the list word, the model line) are the same
  6  the stored pair decides: a stored phase or kind the fields no longer give (an item written before a later change to them, a wake that has since passed) is what is shown until the sweep restamps it;
     half a pair, or a value that is no phase, is read as the writer would store it and counted (model.UNSTAMPED)
  8  History: the first confirm of an item written before the phase still shows its `confirm` line on both renderers (the phase is left out of the comparison, like `activity`), a phase flip alone adds none, and a stamp that raises never fails the save
  7  the replay: a read-only copy of the live store (the folder named by PHASE_REPLAY_STORE; skipped when it is not set) is read through the old derivation and
     through the new read path, and the displayed state, kind, reason, list word and model line are identical for every item

Part `phase_sweep` - Scenario test for the phase sweep (stamp_svc._phase_sweep, _phase_tick; the minute set's tick `phase_sweep`): the stored phase and waits_on kept true as the clock moves, and the readers take the decision from the pair, so the sweep is what moves the display at an edge.
Fixture data, no live store written, no network, no server socket. The clock is held (tools/stamp_phase.frozen) at every step, so an edge is crossed by choosing the time, never by waiting.

An open item stores `phase` and `waits_on` (parts `phase` and `stamp` of this file). A save restamps them, but the clock moves what the board shows an item as without any write. Once a minute, at the
start and after a config reload the sweep works every open item's pair out again WITHOUT the item lock, compares it with the stored one and calls the stamp pass's own writer (_stamp_one) only for a difference.

  1  edge_E1..E3        a stored value goes stale at the edge (E1 the wake coming within dated_wait_min_hours, E2 a wait_basis wake passing, E3 local midnight of the day a dated step waits for): the sweep just
                        before the edge writes nothing, one sweep after it restamps the item, a second writes nothing (bytes and mtimes equal); only the two keys change
  2  edge_E4..E6        E4 an `after` item closed while the old release stands down, E5 an anchor scoped to / taken off an item with no wait_kind, E6 a changed `dated_wait_min_hours` and a config reload
  3  no_lock            a sweep with nothing to stamp never takes `writes.ITEM_LOCK`; one that stamps waits for it
  4  not_an_event        no save, no GitHub job, no notice, no For you or landed row, no hand-off record, no search touch, no written_by, no state file; no History line on either renderer
  5  closed_untouched   a closed item (a stale stamp on it too) is byte-identical, an unreadable file is skipped
  6  moved              a writer between the read and the replace: `moved`, the write stands, the next sweep stamps it
  7  standby            STACKSHOT_READ_ONLY: no sweep, no write
  8  tick_and_status    the tick is in the table after the anchor pass and skipped while the board is held; one publish only when something was stamped; `phase_sweep` in GET /audit/status
  9  shifts             the fixture store (and a copy of the live store, when PHASE_REPLAY_STORE names one) at +30 min, +1 h, +6 h, the next local midnight, +3 days and +40 days: after one sweep every open
                        item stores the pair derived now, a second sweep writes nothing, nothing but the two keys changed, and the displayed output after the sweep is byte-equal to what the fields alone gave before it

Part `stored_pair` - Scenario test for the stored pair as the only source of the alive-or-waiting decision (model.view reading `phase` and `waits_on`, nothing else): the lists, the item page, the wire `list`, get's `model:` line, the home
page, every item page, the projects page and board.md show a stamped store byte-for-byte as the fields read it, at the clock now and at six later clocks once the minute sweep has run. Fixture data, no live store written, no
network, no server socket; the clock is held (tools/stamp_phase.frozen) so an edge is crossed by choosing the time.

There is no switch and no fallback to the fields: a stored pair decides, even where the fields say otherwise (until the sweep restamps it, within a minute); only an item that stores no usable pair is shown as the writer
would store it, and counts in model.UNSTAMPED. Everything else (until, event, the basis text, the watched set, the guards, the audit's filing rules) still comes from the fields.

  1  gone                 [model] read_stored, model.read_stored, check_stored, DISAGREEMENTS and STALE_AT_EDGE are gone, the example config has no such key, and /audit/status counts unstamped reads instead
  2  same_output          on a swept store (every pair stamped by one sweep at the clock) every surface (display_of: state word, kind, list word, model line, get, brief; named-in-next lines; the wire fields; the home
                          page, every item page, the projects page, board.md on both renderers; `_world_waits_text`) is byte-equal to the same store read from the fields alone, the watched map and the store bytes are equal
  3  stored_decides       a wrong, stale or half-stored pair: the stored one decides (g43 stored waiting on a plain doing item lists as waiting, g44 stored alive on a relay wait as agents, g50 and g49 likewise), a
                          phase with no waits_on or a value that is no phase is read from the fields and counted, and one sweep restamps every one of them to the fields' reading, after which the surfaces equal the fields'
  4  shifts               +30 min, +1 h, +6 h, the next local midnight, +3 days, +40 days: with a sweep at the clock every surface equals the fields' reading; without one, the pair stored at the clock now still decides
                          (the stale ones are the ones the sweep restamps), and nothing is written by reading; a copy of the live store when PHASE_REPLAY_STORE names one
  5  anchored             an outside item with no wait_kind: the item page's reading of "an anchor is scoped to it" and the server's give the same kind
  6  mutations            the checks above fail for a reader that works the decision out from the fields and ignores the stored pair, and for one that takes the stored waiting without its kind

    tests/run-suite stamp        -> exit 0 / 1"""
import collections, contextlib, copy, datetime, datetime as dt, fcntl, inspect, io, json, logging, os, pathlib, re, shutil, subprocess, sys, threading, time, zoneinfo
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share

NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
DESC = "- A thing\n- It lives here\n- Done when done"
BACK = "team-back"; OWN = "Oliver"


def _mk_toml(root, base=None, git_off=True, min_hours=None):
    """A config whose every path is inside `root` (the test's own, or a copy the script is pointed at), with no GitHub mirror and, unless `git_off` is False, no commit.
    `base` is the text it starts from (the example config read through the link by default); `min_hours` sets dated_wait_min_hours."""
    import _instance
    t = _instance.apply(_instance.base_toml() if base is None else base, owner=True)
    t = t.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in t
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                     ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
    if git_off:
        t, n = re.subn(r'(?m)^git = true', 'git = false', t, count=1); assert n == 1
    t, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{root}/no-such-root", "{root}/transcripts"]', t); assert n == 1   # never the host's transcripts
    t, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", t); assert n == 1
    if min_hours is not None:
        t, n = re.subn(r'(?m)^dated_wait_min_hours = \d+(\.\d+)?', f'dated_wait_min_hours = {min_hours}', t); assert n == 1
    return t


def _boot(prefix, anchors="{}", base=None, git_off=True):
    """A temporary config and store: the owner set, the five sessions of NAMES on one machine, the project page alpha with its agents, the rulebook, `anchors` as the anchor store.
    Points the connector at it and returns (tmp, T)."""
    import _scratch
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    (T / "stackshot.toml").write_text(_mk_toml(tmp, base=base, git_off=git_off), encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None); os.environ.pop("STACKSHOT_READ_ONLY", None)
    for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text(anchors)
    return tmp, T


def _checker():
    """The check recorder of a part: (ran, fails, check)."""
    ran = []; fails = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    return ran, fails, check


# ================================================================ part stamp
def part_stamp():
    import collections, contextlib, copy, datetime, fcntl, io, json, logging, os, pathlib, re, shutil, subprocess, sys, threading, time
    import _scratch, _instance
    tmp, T = _boot("pr2stamp-")
    now0 = time.time()
    DAY = 86400.0
    SENDER = "falcon-engineer"
    ran, fails, check = _checker()

    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server, wiring; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W; from stackshot.model import model as _model; from stackshot.waits import dated_wait as _dw; from stackshot.waits import watchers as wk; from stackshot.tools import stamp_phase as SP
    from stackshot.service import stamp as stamp_svc
    from stackshot.web.routes import client_api as _rt_client
    from stackshot.service import update as _update_svc
    from stackshot.web import search as _search
    from stackshot.github import ghsync as _gh
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import migrations as migsvc
    from stackshot.service import handoff as handoff_svc, foryou_events as fyev
    from stackshot.service import telling
    from stackshot.core import store as _core_store
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.front_sender = lambda who: False
    ST = T / "state/waiting.json"
    ST.write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    CFGM = _cfg.CFG.setdefault("model", {})
    CFGM.update(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False)
    ZONE_OFFSET = 4 * 3600      # the instance zone is Asia/Dubai: UTC+4, no daylight saving
    hrs = lambda n: time.strftime("%Y-%m-%d %H:%M", time.gmtime(now0 + n * 3600 + ZONE_OFFSET))      # n hours after the suite started
    wk_ = lambda h: hrs(h).replace(" ", "T")
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    now_ = time.time()


    def put(i, status="open", letter="g", **meta):
        """An item file as an older writer left it: no phase, no waits_on, no activity clock; in the format the server writes (so a byte-for-byte comparison means something)."""
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}
        base.update(meta)
        su = now0 - 10 * DAY
        with open(T / f"store/{letter}/{i}.json", "w", encoding="utf-8") as f:
            json.dump({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": base}, f, ensure_ascii=False, indent=1)
    def raw(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="g"): return raw(i, letter)["metadata"]
    def bytes_of(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_bytes()
    def shown(i, letter="g"): return dict(raw(i, letter), gid=f"{letter}{i}")
    def AO(i):
        return [x for x in W.after_of(i["metadata"]) if (T / f"store/{x[0]}/{x[1:]}.json").exists() and raw(int(x[1:]), x[0])["status"] == "open"]
    def old_of(it, now=None):
        now = now_ if now is None else now
        return _model.view(it, _model.derive(it, now, after_open=AO, anchored=lambda i: False), now, AO, check=False)
    def new_of(it, now=None):
        now = now_ if now is None else now
        return _model.view(it, _model.derive(it, now, after_open=AO, anchored=lambda i: False), now, AO)
    def bare(it):
        out = copy.deepcopy(it); out.get("metadata", {}).pop("phase", None); out.get("metadata", {}).pop("waits_on", None); return out
    KEYS = ("phase", "waits_on")
    def without(d): return {**d, "metadata": {k: v for k, v in d["metadata"].items() if k not in KEYS}}
    def snapshot(): return {p.name: p.read_bytes() for p in sorted((T / "store/g").glob("*.json"))}
    def state_listing(): return sorted(str(p.relative_to(T / "state")) for p in (T / "state").rglob("*"))

    put(31, needs=[BACK], state="doing")
    put(32, status="completed", needs=[BACK], state="doing", outcome="done")
    NEXT_FAR = "team-back: check the build later and report back to the owner"
    BASIS = {"text": "the subscription renews on 2099-01-20", "wake": wk_(24 * 30), "by": BACK, "at": now0}
    STEP_DAY = day(8)
    # (id, what it is, the metadata, the phase it shows, the wait kind it shows ("" = alive), the wait_kind it stores)
    CASES = [
        (1, "doing, stored",                                     dict(needs=[BACK], state="doing"),                                                                   "alive", "", ""),
        (2, "doing, no stored state (read from the fields)",     dict(needs=[BACK]),                                                                                  "alive", "", ""),
        (3, "your-call",                                         dict(needs=["decision", BACK], state="your-call", ask="Decide: ship it · Recommend: ship it · Stakes: a week · By: no date"), "alive", "", ""),
        (4, "your-step",                                         dict(needs=[BACK], state="your-step", step="Run the thing once", mover=OWN, next=f"{OWN}: run the thing once"), "alive", "", ""),
        (5, "outside (external, a party and a chase day)",       dict(needs=["external"], state="outside", party="Acme legal", chase=day(5)),                       "waiting", "relay", ""),
        (6, "outside, with an anchor stored",                    dict(needs=["external"], state="outside", party="Acme legal", chase=day(5), wait_anchor="https://example.com/x/1"), "waiting", "anchor", ""),
        (7, "blocked (an open after link)",                      dict(needs=[BACK], state="blocked", after=["g31"], supplies="its output"),                           "waiting", "item", ""),
        (8, "parked (a hold, a wake, the owner's words)",        dict(needs=[BACK], state="parked", hold=True, wake=day(20), cap_ok={"wake": day(20), "by": "the owner", "quote": "park it until then"}), "waiting", "time", ""),
        (9, "verifying (an end date)",                           dict(needs=[BACK], state="verifying", proof="the run lands", end=day(5)),                            "waiting", "time", ""),
        (10, "a stored wait_kind=time",                          dict(needs=[BACK], wait_kind="time", wake=day(9)),                                                   "waiting", "time", "time"),
        (11, "a stored wait_kind=anchor",                        dict(needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x/2", wait_event="a reply", ask_by=day(9)), "waiting", "anchor", "anchor"),
        (12, "a stored wait_kind=item",                          dict(needs=[BACK], wait_kind="item", after=["g31"]),                                                 "waiting", "item", "item"),
        (13, "a stored wait_kind=relay",                         dict(needs=[BACK], wait_kind="relay", wait_event="Acme's reply", ask_by=day(9)),                    "waiting", "relay", "relay"),
        (14, "a stored wait_kind=event",                         dict(needs=[BACK], wait_kind="event", wait_event="recycle", ask_by=day(9)),                          "waiting", "event", "event"),
        (15, "a held doing item with a far wake",                dict(needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5)),                                      "waiting", "time", ""),
        (16, "a doing item whose wake carries a wait_basis",     dict(needs=[BACK], state="doing", wake=wk_(24 * 30), wait_basis=BASIS, next=NEXT_FAR),               "waiting", "time", ""),
        (17, "a doing item with every open step dated later",    dict(needs=[BACK], state="doing", wake=wk_(24 * 7), next=f"team-back: after {STEP_DAY} run the check"), "waiting", "time", ""),
        (18, "a doing item with a near wake (a reminder)",       dict(needs=[BACK], state="doing", wake=wk_(0.5)),                                                     "alive", "", ""),
        (19, "a doing item with a far wake and no basis",        dict(needs=[BACK], state="doing", wake=wk_(24 * 5), next=NEXT_FAR),                                  "alive", "", ""),
        (20, "a doing item on hold with no wake",                dict(needs=[BACK], state="doing", hold=True),                                                       "alive", "", ""),
        (21, "no stored state, on hold with a wake (parked)",    dict(needs=[BACK], hold=True, wake=day(20), cap_ok={"wake": day(20), "by": "the owner", "quote": "park it until then"}), "waiting", "time", ""),
        (22, "no stored state, an open after link (blocked)",    dict(needs=[BACK], after=["g31"]),                                                                   "waiting", "item", ""),
        (23, "no stored state, a closed after link",             dict(needs=[BACK], after=["g32"]),                                                                   "alive", "", ""),
    ]
    for i, _name, meta, *_ in CASES:
        put(i, **meta)
    # closed items: one clean, one carrying a stale stamp
    put(33, status="completed", needs=[BACK], state="doing", phase="waiting", waits_on="time", outcome="done")
    orig = {i: copy.deepcopy(raw(i)) for i, *_ in CASES}
    orig_bytes = {i: bytes_of(i) for i, *_ in CASES}
    pre = {}
    def probe_of(i):
        it = shown(i)
        return {"wait_kind": it["metadata"].get("wait_kind"), "watches": wk.watches(it), "can_end": wk.can_end(it["metadata"]), "basis": _dw.basis_wait(it, now_, AO) is not None,
                "derive": _model.derive(it, now_, AO, anchored=lambda i_: False)}
    for i, *_ in CASES:
        pre[i] = probe_of(i)

    # ---- 1. the stamp writes the kind the board shows
    for i, name, meta, phase, kind, stored_kind in CASES:
        it = shown(i)
        check(f"1 fixture {i} ({name}) stores neither key before the stamp", not any(k in it["metadata"] for k in KEYS), it["metadata"])
        mod = old_of(it)
        check(f"1 {i} {name}: model.stamp_values gives ({phase}, {kind or 'none'})", _model.stamp_values(it, mod) == (phase, kind), _model.stamp_values(it, mod))
        r = stamp_svc._stamp_one(f"g{i}")
        m = mt(i)
        check(f"1 {i} {name}: the stamp answers set and stores phase {phase}", r["action"] == "set" and m.get("phase") == phase, (r, m))
        check(f"1 {i} {name}: …and waits_on {kind or '(none: alive)'}", m.get("waits_on") == (kind or None) and ("waits_on" not in m or phase == "waiting"), m)
        check(f"1 {i} {name}: …the answer names the keys before (absent) and after", r["before"] == {"phase": None, "waits_on": None} and r["after"] == {"phase": phase, "waits_on": kind or None}, r)
    closed_item = shown(32)
    check("1 model.stamp_values gives nothing for a closed item", _model.stamp_values(closed_item, old_of(closed_item)) == ("", ""), None)

    # ---- 2. wait_kind and what the watchers do with an item are not touched
    for i, name, meta, phase, kind, stored_kind in CASES:
        post = probe_of(i)
        check(f"2 {i} {name}: wait_kind, watches, can_end, basis_wait and derive are the same after the stamp", post == pre[i], (pre[i], post))
        check(f"2 {i} {name}: …a wait_kind is stored only when the item stored one ({stored_kind or 'none'})", (mt(i).get("wait_kind") or "") == stored_kind, mt(i))

    # ---- 3. only the two keys move
    for i, name, *_ in CASES:
        check(f"3 {i} {name}: the file without the two keys equals the original, field for field (no activity clock seeded, no clock moved)", without(raw(i)) == without(orig[i]) and "activity" not in raw(i), None)
        check(f"3 {i} {name}: …and the metadata keeps its order, a new key last", list(mt(i))[:len(orig[i]["metadata"])] == list(orig[i]["metadata"]), list(mt(i)))

    # ---- 4. a stamp is not an event on the item
    for n in (51, 52, 53):
        put(n, needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5)) if n != 53 else put(n, needs=[BACK], state="doing")
    calls = []
    real = {(m, k): getattr(m, k) for m, k in ((fyev, "_foryou_on_save"), (fyev, "_landed_on_save"), (handoff_svc, "handoff_on_save"))}; real_tw = telling.tell_woken
    real_gh = (_gh.enabled, _gh.on_change); real_touch = _search.touch; real_save = writes.save
    def spy(name):
        def f(*a, **k): calls.append(name); return None
        return f
    for m, k in real:
        setattr(m, k, spy(k))
    telling.tell_woken = spy("_tell_woken")
    _gh.enabled = lambda: True; _gh.on_change = spy("gh.on_change"); _search.touch = spy("search.touch"); writes.save = spy("save")
    state0 = state_listing(); b0 = {n: bytes_of(n) for n in (51, 52, 53)}
    try:
        res = [stamp_svc._stamp_one(f"g{n}") for n in (51, 52, 53)]
    finally:
        for (m, k), v in real.items(): setattr(m, k, v)
        telling.tell_woken = real_tw
        _gh.enabled, _gh.on_change = real_gh; _search.touch = real_touch; writes.save = real_save
    check("4 a stamp calls no save, no GitHub job, no notice, no For you or landed row, no hand-off, no search touch", calls == [] and [r["action"] for r in res] == ["set"] * 3, (calls, res))
    check("4 …no writer is recorded, no hand-off record is made, no clock moves", all("written_by" not in raw(n) and "handoff" not in mt(n) and raw(n)["updated"] == json.loads(b0[n])["updated"] for n in (51, 52, 53)), [raw(n) for n in (51,)])
    check("4 …and the state folder is as it was", state_listing() == state0, (state0, state_listing()))
    check("4 …no temporary file is left in the store", not list((T / "store/g").glob(".*")), list((T / "store/g").glob(".*")))

    # ---- 5. a closed item is left as it is
    b32, b33 = bytes_of(32), bytes_of(33)
    r32, r33 = stamp_svc._stamp_one("g32"), stamp_svc._stamp_one("g33")
    check("5 a closed item is refused (closed) and its file is byte-identical", r32["action"] == "refused" and "closed" in r32["why"] and bytes_of(32) == b32, r32)
    check("5 …a closed item that carries a stale stamp is refused too and keeps it (its next save drops it)", r33["action"] == "refused" and bytes_of(33) == b33 and mt(33).get("phase") == "waiting", (r33, mt(33)))
    check("5 …an item that is not there is refused", stamp_svc._stamp_one("g9999")["action"] == "refused", None)

    # ---- 6. a second stamp changes nothing
    mt0 = {i: (T / f"store/g/{i}.json").stat().st_mtime_ns for i, *_ in CASES}
    b_all = {i: bytes_of(i) for i, *_ in CASES}
    res2 = [stamp_svc._stamp_one(f"g{i}") for i, *_ in CASES]
    check("6 a second stamp answers same for every case", [r["action"] for r in res2] == ["same"] * len(CASES), [r["action"] for r in res2 if r["action"] != "same"])
    check("6 …and rewrites no file (bytes and mtimes equal)", all(bytes_of(i) == b_all[i] and (T / f"store/g/{i}.json").stat().st_mtime_ns == mt0[i] for i, *_ in CASES), None)

    # ---- 7. a stored waiting the fields no longer read is a fix
    put(61, needs=[BACK], state="doing", phase="waiting", waits_on="time")           # stored waiting, but the fields read alive (its wake has passed, say)
    check("7 a stale stamp is what a read shows until the stamp (the stored waiting decides; the fields alone read alive)", new_of(shown(61)).state == _model.WAITING and old_of(shown(61)).state == _model.ALIVE, new_of(shown(61)))
    r61 = stamp_svc._stamp_one("g61")
    check("7 …the stamp fixes it: phase alive, waits_on gone, the answer names what it was", r61["action"] == "set" and mt(61).get("phase") == "alive" and "waits_on" not in mt(61) and r61["before"] == {"phase": "waiting", "waits_on": "time"}, (r61, mt(61)))
    check("7 …and a read after it shows alive, as the fields do", new_of(shown(61)).state == _model.ALIVE and new_of(shown(61)) == old_of(shown(61)), None)

    # ---- 8. the script's dry run over a copy
    put(62, needs=[BACK], state="doing")                                                  # nothing stored, alive: an add
    put(63, needs=[BACK], state="doing", hold=True, wake=wk_(12))                         # nothing stored, a held doing item waking in 12 hours: an edge
    put(64, needs=[BACK], state="doing", phase="waiting", waits_on="time")                # stale: a fix
    CP = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-copy-"))
    shutil.rmtree(CP); shutil.copytree(T, CP)
    (CP / "stackshot.toml").write_text(_mk_toml(str(CP)), encoding="utf-8")
    RDIR = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-rep-"))
    env_ = {k: v for k, v in os.environ.items() if k != "STACKSHOT_CONFIG"}; env_["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
    run = lambda *a, **kw: subprocess.run([sys.executable, os.path.join(STACK, "stackshot/tools/stamp_phase.py"), *a], capture_output=True, text=True, env={**env_, **kw.get("env", {})}, timeout=600)
    def tree(root): return {str(p.relative_to(root)): p.read_bytes() for p in sorted(pathlib.Path(root).rglob("*")) if p.is_file()}
    live_before, copy_before = tree(T / "store"), tree(CP)
    p = run("--dry-run", "--store", str(CP), "--report-dir", str(RDIR))
    reps = sorted(RDIR.glob("*.json"))
    check("8 a dry run over a copy ends well and writes its report (JSON and markdown)", p.returncode == 0 and len(reps) == 1 and reps[0].with_suffix(".md").exists(), (p.returncode, p.stderr[-800:], p.stdout[-400:]))
    check("8 …it writes nothing: neither the original store nor the copy changed by a byte", tree(T / "store") == live_before and tree(CP) == copy_before, None)
    if reps:
        rj = json.loads(reps[0].read_text()); md = reps[0].with_suffix(".md").read_text()
        row = {r["gid"]: r for r in rj["rows"]}
        check("8 …the table has the columns (item, old display, stored before, shown now, stored after, watches before=after, change) in the markdown",
              all(w in md for w in ("| item | old display (state, list) | stored before (phase / waits_on / wait_kind) | shown now (phase / kind) | stored after | watches before=after | change |",)), md[:1500])
        check("8 …and in the JSON rows", all({"item", "old_state", "old_list", "before", "wait_kind", "shown", "after", "watches", "change"} <= set(r) for r in rj["rows"]) and len(rj["rows"]) == rj["counts"]["open"], rj["rows"][:1])
        check("8 …a stamped item is `same`, one with nothing stored an `add`, a stale one a `fix`", row["g1"]["change"] == "same" and row["g62"]["change"] == "add" and row["g64"]["change"] == "fix" and row["g61"]["change"] == "same", {g: row[g]["change"] for g in ("g1", "g61", "g62", "g64")})
        check("8 …a wait ending within 24 hours is flagged `edge`, and an alive item is not", row["g63"]["change"] == "edge" and row["g63"]["shown"] == {"phase": "waiting", "waits_on": "time"} and row["g62"]["shown"] == {"phase": "alive", "waits_on": None}, row["g63"])
        check("8 …the proof lines read 0 (display, watches, files outside the two keys, the store written)", all(len(v) == 0 for v in rj["proofs"].values()), rj["proofs"])
        check("8 …a closed item carrying a stamp is counted and not changed", "board#33" in rj["closed_with_a_stale_stamp"] or "g33" in rj["closed_with_a_stale_stamp"], rj["closed_with_a_stale_stamp"])
        check("8 …the items that store a wait_kind are listed and equal to waits_on (no exception)", len(rj["stored_wait_kind"]) == 5 and rj["stored_wait_kind_exceptions"] == [], rj["stored_wait_kind"])
        wk_counts = collections.Counter(w["waits_on"] for w in (row[g]["shown"] for g in row) if w.get("phase") == "waiting")
        check("8 …the waiting-by-kind totals add up to the rows", rj["waiting_by_kind"] == dict(sorted(wk_counts.items())), (rj["waiting_by_kind"], wk_counts))
        pe = run("--dry-run", "--store", str(CP), "--report-dir", str(RDIR), "--expect-waiting", ",".join(f"{k}={v}" for k, v in sorted(wk_counts.items())))
        check("8 …--expect-waiting compares the counts with a figure named", pe.returncode == 0 and any("equal" in (json.loads(f.read_text()).get("expect") or "") for f in sorted(RDIR.glob("*.json"))), pe.stderr[-300:])
    pl = run("--dry-run", "--store", str(T), "--report-dir", str(RDIR))
    check("8 …a store that is the live store is refused", pl.returncode != 0 and "live store" in (pl.stderr + pl.stdout), (pl.returncode, pl.stderr[-300:]))
    check("8 …a dry run needs --store; --apply and --undo need --sender", run("--dry-run").returncode != 0 and run("--apply").returncode != 0 and run("--undo", "x.json").returncode != 0, None)

    # ---- 8b. one clock for both display passes of the proof
    SEED = "g9999"
    def clock_diff(freeze):
        """display_of over every open item twice with the clock moved on 61 s between the passes (the stamp between them takes that long), the way the dry run reads them: → the items whose display differs, and how many were read.
    `freeze` holds one clock for both passes (SP.frozen), as the dry run does. The board prints no computed date and no past-due mark, so what the clock still moves is the age in words of a stale item: one seeded copy of an item (SEED) was confirmed 30 s short of two days before the first pass, which reads "stale 1 d" and, 61 s later, "stale 2 d"."""
        its = SP.load_dir(T / "store"); gids = sorted((g for g, it in its.items() if it.get("status") == "open"), key=SP.num)
        t_a = time.time(); clk = [t_a]; real_time = time.time; time.time = lambda: clk[0]
        seed = copy.deepcopy(its["g8"]); seed["confirmed"] = t_a - 2 * 86400 + 30
        for k in ("hold", "wake", "after", "cap_ok", "end"): seed["metadata"].pop(k, None)            # not held (a held item is never stale), so its age shows
        seed["metadata"]["needs"] = "decision"; seed["metadata"]["mover"] = _own_members.first_name()
        its[SEED] = seed; gids.append(SEED)
        def read():
            with (SP.frozen(t_a) if freeze else contextlib.nullcontext()):
                return {g: SP.display_of(server, its[g], g) for g in gids}
        try:
            d_a = read(); clk[0] += 61; d_b = read()
        finally:
            time.time = real_time
        return [g for g in gids if d_a[g] != d_b[g]], len(gids)
    st_text = ST.read_text(encoding="utf-8")
    try:
        ST.write_text("{}")                                          # no baseline, as in a copy of the store
        moved, n_open = clock_diff(False); held, _ = clock_diff(True)
    finally:
        ST.write_text(st_text, encoding="utf-8")
    check("8b the clock moves 61 s between two unfrozen display passes: the seeded item whose age in words rolls over between them reads differently (the test bites)", moved == [SEED] and n_open > 20, (moved, n_open))
    check("8b …with SP.frozen holding one clock for both passes, no item reads differently", held == [], held)
    with SP.frozen(123.0):
        in_ = (time.time(), time.time())
    check("8b …inside the block the clock reads the one value every time", in_ == (123.0, 123.0), in_)
    try:
        with SP.frozen(1.0):
            raise RuntimeError("x")
    except RuntimeError:
        pass
    check("8b …and an error inside the block puts the real clock back", time.time() > 1e9, time.time())
    CP2 = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-nobase-"))
    shutil.rmtree(CP2); shutil.copytree(CP, CP2)
    (CP2 / "stackshot.toml").write_text(_mk_toml(str(CP2)), encoding="utf-8"); (CP2 / "state/waiting.json").unlink(missing_ok=True)
    RDIR2 = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-rep2-"))
    p2 = run("--dry-run", "--store", str(CP2), "--report-dir", str(RDIR2))
    reps2 = sorted(RDIR2.glob("*.json"))
    rj2 = json.loads(reps2[0].read_text()) if reps2 else {}
    check("8b the dry run over a copy with no waiting.json baseline reports its display diff proof as 0 and ends well", p2.returncode == 0 and len(reps2) == 1 and (rj2.get("proofs") or {}).get("display_diff") == [] and rj2.get("display_diff_detail") == {}, (p2.returncode, (rj2.get("proofs") or {}), p2.stderr[-400:]))

    # ---- 9. apply then undo
    class DirectApp:
        """The live server's route, called in this process (what LiveApplier does over HTTP)."""
        def __init__(self): self.log = []
        def call(self, body):
            self.log.append(body["op"] + ("-dry" if body.get("dry") else ""))
            return _rt_client._client_post("box-a", "migrate", {**body, "sender": SENDER})
    CFGM["migration"] = True
    RUN = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-run-"))
    import argparse
    args = argparse.Namespace(sender=SENDER, run_dir=str(RUN), undo="")
    put(71, needs=[BACK], state="doing", phase="alive")                                         # stamped before, agrees: nothing to do
    put(72, needs=[BACK], state="doing", phase="waiting")                                       # stamped before, the fields read alive: a fix
    put(73, needs=[BACK], state="parked", hold=True, wake=day(20), cap_ok={"wake": day(20), "by": "the owner", "quote": "park it until then"}, phase="alive")      # stamped before, wrong
    put(74, needs=[BACK], state="parked", hold=True, wake=day(21), cap_ok={"wake": day(21), "by": "the owner", "quote": "park it until then"})               # nothing stored, waiting
    put(75, needs=[BACK], state="doing")                                                        # nothing stored, alive
    snap0 = snapshot()
    def cli(fn, app=None, **kw):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = fn(argparse.Namespace(**{**vars(args), **kw}), app or DirectApp())
        cli.err = err.getvalue()
        try: return rc, json.loads(out.getvalue())
        except ValueError: return rc, out.getvalue()
    rc1, out1 = cli(SP.apply)
    snap1 = snapshot()
    undo_file = pathlib.Path(out1["undo"]) if isinstance(out1, dict) else pathlib.Path("/nonexistent")
    check("9 apply ends well, asks for the plan first and writes an undo file", rc1 == 0 and undo_file.is_file() and out1["written"] >= 5 and out1["files_changed_outside_the_two_keys"] == 0, (rc1, out1))
    uj = json.loads(undo_file.read_text()) if undo_file.is_file() else {"items": []}
    check("9 …the undo file names each item with its keys before and after, the sha256 of the file before and the real result", {"pass_id", "by", "when", "store", "items"} <= set(uj) and all({"item", "before", "after", "sha256_before", "result"} <= set(e) and set(e["before"]) == set(KEYS) for e in uj["items"]) and all(e["result"] in ("set", "same") for e in uj["items"]), uj["items"][:2])
    check("9 …the three items stamped before are in it with their old values, and a stamp-ready one is stored", {e["item"]: e["before"] for e in uj["items"]}.get("g72") == {"phase": "waiting", "waits_on": None} and {e["item"]: e["before"] for e in uj["items"]}.get("g73") == {"phase": "alive", "waits_on": None}
          and mt(74).get("waits_on") == "time" and mt(75).get("phase") == "alive" and mt(72).get("phase") == "alive" and "g71" not in {e["item"] for e in uj["items"]}, (mt(72), mt(73), mt(74)))
    check("9 …and the pass kept its results on the server (<state>/migration/<pass id>.json)", (T / "state/migration" / f"{uj.get('pass_id')}.json").is_file() and len(json.loads((T / "state/migration" / f"{uj['pass_id']}.json").read_text())["items"]) == out1["written"], uj.get("pass_id"))
    rc2, out2 = cli(SP.apply)
    check("9 a second apply stamps nothing and writes no file", rc2 == 0 and snapshot() == snap1 and out2.get("stamped") == 0, (rc2, out2))
    rc3, out3 = cli(SP.undo, undo=str(undo_file))
    check("9 undo puts every file back byte for byte, the items stamped before returning to their old values", rc3 == 0 and snapshot() == snap0 and out3["results"].get("set") == out1["written"], (rc3, out3, [k for k in snap0 if snap0[k] != snapshot().get(k)][:5]))
    rc4, out4 = cli(SP.undo, undo=str(undo_file))
    check("9 …undo twice is a no-op (every answer is same)", rc4 == 0 and snapshot() == snap0 and set(out4["results"]) == {"same"}, (rc4, out4))
    rc5, out5 = cli(SP.apply)
    undo2 = pathlib.Path(out5["undo"])
    _update_svc._update("g75", sender="home-front", hold=True, wake=day(30), wait_basis=f"the vendor ships on {day(33)}")         # a session parks it after the stamp: the save restamps it waiting
    snap_s = snapshot()
    rc6, out6 = cli(SP.undo, undo=str(undo2))
    check("9 …after a session's write the item answers kept and is left as the session saved it; the others are put back", rc6 == 0 and out6["results"].get("kept") == 1 and "board#75" in " ".join(out6["kept_because_a_later_save_restamped_them"]) and bytes_of(75) == snap_s["75.json"]
          and mt(74).get("waits_on") is None and out6["results"].get("set") == out5["written"] - 1, (rc6, out6))
    _update_svc._update("g75", sender="home-front", clear_hold=True)

    # ---- 9b. a session saves an already-stamped item between batches; and a run that dies after the server wrote a batch
    def item_file(g): return T / f"store/{g[0]}/{g[1:]}.json"
    class Hooked(DirectApp):
        """DirectApp with a hook around each real stamp batch (one with a pass_id and no dry)."""
        def __init__(self, before=None, after=None): super().__init__(); self.before, self.after, self.n = before, after, 0
        def call(self, body):
            real = body["op"] == "stamp" and body.get("pass_id") and not body.get("dry")
            if real:
                self.n += 1
                if self.before: self.before(self.n, body)
            r = super().call(body)
            if real and self.after: self.after(self.n, body)
            return r
    orig_chunks = SP.chunks
    SP.chunks = lambda xs, n=2: orig_chunks(xs, n)          # batches of two, so there is a "between batches"
    for i in (91, 92, 93, 94, 95, 96): put(i, needs=[BACK], state="doing")
    saved = {}
    def session_saves(n, body):
        if n == 1:
            g = saved["g"] = body["items"][0]
            d = json.loads(item_file(g).read_text()); d["updated"] += 5; d["metadata"]["next"] = "team-back: a session saved this between batches"
            item_file(g).write_text(json.dumps(d, ensure_ascii=False, indent=1))
    rcA, outA = cli(SP.apply, app=Hooked(after=session_saves))
    errA = cli.err
    check("9b a session's save on an already-stamped item between batches: exit 0, not counted outside the two keys, listed as informational", rcA == 0 and isinstance(outA, dict) and outA["files_changed_outside_the_two_keys"] == 0
          and outA["saved_by_a_session_since_our_stamp"] == [_gh.shown(saved["g"])] and "informational, not a failure" in errA and _gh.shown(saved["g"]) in errA and outA["written"] >= 6, (rcA, outA, errA[-300:]))
    check("9b …and the session's save stands in the file", raw(int(saved["g"][1:]))["metadata"]["next"] == "team-back: a session saved this between batches", None)
    # the control: a stamp that itself changes something outside the two keys still fails the run
    for i in (97, 98): put(i, needs=[BACK], state="doing")
    real_sw = stamp_svc._stamp_write
    stamp_svc._stamp_write = lambda p, raw_, h0, edits: real_sw(p, dict(raw_, description="changed by a faulty stamp"), h0, edits)
    try: rcB, outB = cli(SP.apply)
    finally: stamp_svc._stamp_write = real_sw
    check("9b the control: a stamp that changed the file outside the two keys (nothing else saved it) still counts and exits 1", rcB == 1 and outB["files_changed_outside_the_two_keys"] == 2 and outB["saved_by_a_session_since_our_stamp"] == [], (rcB, outB))
    # a run that dies after the server wrote its batch and before the script recorded it
    put(74, needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5))
    tweaked = {}
    def drift(n, body):                       # between the plan (waiting / time) and the write the item reads alive: the real stamp is not the planned one
        d = json.loads(item_file("g74").read_text()); d["metadata"].pop("hold"); d["metadata"].pop("wake")
        item_file("g74").write_text(json.dumps(d, ensure_ascii=False, indent=1)); tweaked["bytes"] = bytes_of(74)
    def die(n, body): raise RuntimeError("the run died after the server wrote the batch")
    crashed = False
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try: SP.apply(argparse.Namespace(**vars(args)), Hooked(before=drift, after=die))
        except RuntimeError: crashed = True
    ufile = max(RUN.glob("*/undo.json"), key=lambda p: p.stat().st_mtime)
    uc = json.loads(ufile.read_text()); ent = {e["item"]: e for e in uc["items"]}
    check("9b a crashed run leaves the entry with no result and the planned keys, while the file holds the real ones", crashed and ent["g74"]["result"] is None and ent["g74"]["after"] == {"phase": "waiting", "waits_on": "time"}
          and (mt(74).get("phase"), mt(74).get("waits_on")) == ("alive", None), (crashed, ent.get("g74"), mt(74)))
    rcU, outU = cli(SP.undo, undo=str(ufile))
    check("9b undo of it reads the server's pass record: the entry is put back (set, not kept) and the file is byte for byte what it was before the stamp", rcU == 0 and outU["results"] == {"set": 1} and outU["kept_because_a_later_save_restamped_them"] == []
          and bytes_of(74) == tweaked["bytes"] and "taken from the server's pass record" in cli.err, (rcU, outU, cli.err[-300:]))
    SP.chunks = orig_chunks
    CFGM["migration"] = False

    # ---- 10. a writer between the read and the replace
    put(81, needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5))
    real_commit = stamp_svc._stamp_commit
    def racing(p, tmpf, h0):
        d = json.loads(p.read_text()); d["metadata"]["next"] = "team-back: a session wrote this meanwhile"; d["updated"] = d["updated"] + 5
        p.write_text(json.dumps(d, ensure_ascii=False, indent=1))
        return real_commit(p, tmpf, h0)
    stamp_svc._stamp_commit = racing
    try:
        r81 = stamp_svc._stamp_one("g81")
    finally:
        stamp_svc._stamp_commit = real_commit
    check("10 a write between the read and the replace: the stamp answers moved, the write stands and nothing was stamped", r81["action"] == "moved" and mt(81)["next"] == "team-back: a session wrote this meanwhile" and "phase" not in mt(81), (r81, mt(81)))
    check("10 …no temporary file is left", not list((T / "store/g").glob(".*")), list((T / "store/g").glob(".*")))
    r81b = stamp_svc._stamp_one("g81")
    check("10 …the next run stamps it, and the session's write survives", r81b["action"] == "set" and mt(81)["next"] == "team-back: a session wrote this meanwhile" and mt(81)["phase"] == "waiting", (r81b, mt(81)))

    # ---- 11. a session's update while the stamp loops
    put(82, needs=[BACK], state="doing")
    stop = threading.Event(); errs = []; done = []
    def worker():
        try:
            for n in range(50):
                _update_svc._update("g82", sender="home-front", next=f"team-back: step {n}")
            done.append(1)
        except Exception as e:  # noqa: BLE001
            errs.append(repr(e))
        finally:
            stop.set()
    th = threading.Thread(target=worker); th.start()
    acts = collections.Counter()
    rounds = 0
    while rounds < 50 or not stop.is_set():
        acts[stamp_svc._stamp_one("g82")["action"]] += 1; rounds += 1
    th.join()
    acts[stamp_svc._stamp_one("g82")["action"]] += 1
    f82 = raw(82)
    check("11 a thread updating the item while the stamp loops: no error, and no round was moved or refused", not errs and done and set(acts) <= {"set", "same"}, (errs, acts))
    check("11 …the file ends with the last update and the right stamp", "step 49" in f82["metadata"]["next"] and (f82["metadata"].get("phase"), f82["metadata"].get("waits_on")) == (("alive", None)) and
          stamp_svc._stamp_values("g82", f82) == ("alive", ""), (f82["metadata"], acts))

    # ---- 12. the read-back check of waits_on
    it10 = shown(10)
    u0 = _model.UNSTAMPED["count"]
    got = new_of(it10)
    check("12 a waits_on that agrees: the stored kind is read, and nothing is counted", _model.UNSTAMPED["count"] == u0 and got == old_of(bare(it10)) and _model.stored_waits_on(it10) == "time", _model.UNSTAMPED)
    wrong = shown(10); wrong["metadata"]["waits_on"] = "item"
    got = new_of(wrong)
    check("12 a waits_on of another kind than the fields read: the stored kind is the one shown, nothing counted", got.wait.kind == "item" and old_of(bare(wrong)).wait.kind == "time" and _model.UNSTAMPED["count"] == u0, (got, _model.UNSTAMPED))
    alive_w = shown(1); alive_w["metadata"]["waits_on"] = "time"
    got = new_of(alive_w)
    check("12 a waits_on on an item stored alive is not read: the item is alive (a phase alive carries no kind)", got.state == _model.ALIVE and _model.UNSTAMPED["count"] == u0, got)
    odd = shown(10); odd["metadata"]["waits_on"] = "sleeping"
    check("12 a value that is no kind is read as none: half a pair, read as the writer would store it and counted", _model.stored_waits_on(odd) == "" and new_of(odd) == old_of(bare(odd)) and _model.UNSTAMPED["count"] == u0 + 1, _model.UNSTAMPED)
    closed_w = shown(32); closed_w["metadata"]["waits_on"] = "time"
    check("12 a closed item reads no stored waits_on", _model.stored_waits_on(closed_w) == "" and new_of(closed_w).state == _model.DEAD, None)

    # ---- 14. the gate
    call = lambda machine="box-a", **body: _rt_client._client_post(machine, "migrate", {"sender": SENDER, **body})
    put(91, needs=[BACK], state="doing")
    b91 = bytes_of(91)
    CFGM["migration"] = False
    st_, d_ = call(op="stamp", items=["g91"])
    check("14 the route is refused while [model] migration is off", st_ == 403 and "off" in d_["error"] and bytes_of(91) == b91, (st_, d_))
    CFGM["migration"] = True
    st_, d_ = call(op="stamp", items=["g91"], sender="somebody-else")
    check("14 …and for a sender outside [model] migration_senders", st_ == 403 and "migration_senders" in d_["error"] and bytes_of(91) == b91, (st_, d_))
    st_, d_ = call(machine="home-evil", op="stamp", items=["g91"])
    check("14 …and for a token from a machine outside migration_machines", st_ == 403 and bytes_of(91) == b91, (st_, d_))
    st_, d_ = call(op="stamp", items=["g91"], writes=[{"item": "g91", "set": {"mover": BACK}}])
    check("14 …a body naming any key but the two (a write, a set) is refused whole", st_ == 400 and "phase and waits_on and nothing else" in d_["error"] and bytes_of(91) == b91, (st_, d_))
    st_, d_ = call(op="unstamp", items=[{"item": "g91", "before": {"phase": None, "waits_on": None, "wait_kind": None}, "after": {"phase": "alive", "waits_on": None}}])
    check("14 …an undo entry naming a third key (wait_kind) is refused", st_ == 200 and d_["results"][0]["action"] == "refused" and "no other key" in d_["results"][0]["why"], (st_, d_))
    st_, d_ = call(op="unstamp", items=[{"item": "g91", "before": {"phase": None, "waits_on": None}, "after": {"phase": "dead", "waits_on": None}}])
    check("14 …and one naming a value no stamp writes", d_["results"][0]["action"] == "refused", d_)
    st_, d_ = call(op="unstamp", items=[{"item": "g91", "extra": 1, "before": {"phase": None, "waits_on": None}, "after": {"phase": None, "waits_on": None}}])
    check("14 …and an entry with a key of its own", d_["results"][0]["action"] == "refused", d_)
    st_, d_ = call(op="stamp", items=["g9999", "nonsense"])
    check("14 …an unknown item and a malformed id are refused one by one", st_ == 200 and [r["action"] for r in d_["results"]] == ["refused", "refused"], (st_, d_))
    st_, d_ = call(op="stamp", items=[])
    check("14 …an empty list is refused", st_ == 400, (st_, d_))
    st_, d_ = call(op="unstamp", items=["g91"], dry=True)
    check("14 …dry goes with stamp only", st_ == 400 and "dry" in d_["error"], (st_, d_))
    st_, d_ = call(op="stamp", items=["g91"], dry=True)
    check("14 …a dry stamp answers what it would do and writes nothing", st_ == 200 and d_["results"][0]["action"] == "would_set" and d_["results"][0]["after"] == {"phase": "alive", "waits_on": None} and bytes_of(91) == b91, (st_, d_))
    st_, d_ = call(op="stamp", items=["g91"])
    check("14 …a stamp needs no begin and holds nothing", st_ == 200 and d_["results"][0]["action"] == "set" and not wk.holding() and mt(91)["phase"] == "alive", (st_, d_, wk.holding()))
    CFGM["migration"] = False

    # ---- 13. History
    from stackshot.web import render as root_render
    from stackshot.web.ui import render as ui_render
    STORE_DIR = str(T / "store")
    gitc = lambda *a: subprocess.run(["git", "-C", STORE_DIR, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    def distinct(i):
        d = raw(i); d["description"] = "\n".join(f"- line {n} of item {i}: " + "x%d" % ((n * 7919 + i * 104729) % 100003) * 3 for n in range(12)); d["subject"] = f"[home] history item {i} " + "y%d" % (i * 31337)
        (T / f"store/g/{i}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    def events(bd, gid): return [k for _t, k, _h in bd.item_events(next(r for r in bd.rows if r["gid"] == gid))[0]]
    put(101, needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5)); distinct(101)
    put(102, needs=[BACK], state="doing", hold=True, wake=wk_(24 * 5)); distinct(102)
    gitc("init", "-q"); gitc("add", "-A"); gitc("commit", "-q", "-m", "older revisions")
    r_stamp = stamp_svc._stamp_one("g101")
    check("13 a stamp-only revision adds phase waiting and waits_on time", r_stamp["action"] == "set" and mt(101).get("phase") == "waiting" and mt(101).get("waits_on") == "time", mt(101))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        kinds = events(mod_.Board(STORE_DIR), "g101")
        check(f"13 {label}: …and adds no History line", kinds == ["created"], kinds)
    def confirm_revision(i, when):
        d = raw(i); d["confirmed"] = when; stamp_svc._phase_stamp(f"g{i}", d); (T / f"store/g/{i}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    confirm_revision(102, now0 - 5 * DAY)
    check("13 the confirm revision of a waiting item moved `confirmed` and added the phase and waits_on, nothing else", mt(102).get("phase") == "waiting" and mt(102).get("waits_on") == "time" and raw(102)["confirmed"] == now0 - 5 * DAY, raw(102))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        kinds = events(mod_.Board(STORE_DIR), "g102")
        check(f"13 {label}: the first confirm of an item written before the stamp still shows the `confirm` line", "confirm" in kinds, kinds)
    gitc("add", "-A"); gitc("commit", "-q", "-m", "confirmed once")
    confirm_revision(102, now0 - 4 * DAY)
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        kinds = events(mod_.Board(STORE_DIR), "g102")
        check(f"13 {label}: …and a second confirm shows a second line", kinds.count("confirm") == 2, kinds)

    # ---- 15. the replay over a copy of the live store
    src = pathlib.Path(os.environ.get("PHASE_REPLAY_STORE") or "/nonexistent").expanduser()
    if src.is_dir() and any(q.is_dir() and len(q.name) == 1 for q in src.iterdir()):
        R = pathlib.Path(_scratch.mkdtemp(prefix="pr2stamp-replay-"))
        lockfd = os.open(R, os.O_RDONLY | os.O_DIRECTORY); fcntl.flock(lockfd, fcntl.LOCK_SH)          # tmpfiles ageing skips a locked folder
        real_store = _core_store.STORE
        try:
            subprocess.run(["cp", "-a", str(src), str(R / "store")], check=True)
            shutil.rmtree(R / "store" / ".git", ignore_errors=True)
            for d in ("state", "brain/projects", "secrets", "fleet"): (R / d).mkdir(parents=True, exist_ok=True)
            (R / "stackshot.toml").write_text(_mk_toml(str(R)), encoding="utf-8")
            pr = run("--dry-run", "--store", str(R), "--report-dir", str(RDIR / "replay"))
            rep_j = sorted((RDIR / "replay").glob("*.json"))
            check("15 replay: the dry run over the copy of the live store ends well with every proof at 0", pr.returncode == 0 and len(rep_j) == 1, (pr.returncode, ({k: v for k, v in (json.loads(rep_j[0].read_text()).get("proofs") or {}).items() if v}, json.loads(rep_j[0].read_text()).get("display_diff_detail")) if rep_j else None, pr.stderr[-300:]))
            _core_store.STORE = R / "store"
            items0 = SP.load_dir(R / "store")
            opens = sorted((g for g, it in items0.items() if it.get("status") == "open"), key=SP.num)
            t_ = time.time()                                              # one clock for both reads: the stamp between them takes a while and a minute edge is no change of the stamp's
            with SP.frozen(t_):
                d0 = {g: SP.display_of(server, items0[g], g) for g in opens}; w0 = {g: bool(wk.watches(items0[g])) for g in opens}
            applied = []
            for k in range(0, len(opens), 40):
                applied += migsvc.migrate_write({"op": "stamp", "items": opens[k:k + 40], "sender": SENDER}, "box-a")["results"]
            items1 = SP.load_dir(R / "store")
            with SP.frozen(t_):
                d1 = {g: SP.display_of(server, items1[g], g) for g in opens}; w1 = {g: bool(wk.watches(items1[g])) for g in opens}
            kinds1 = collections.Counter(items1[g]["metadata"].get("waits_on") for g in opens if items1[g]["metadata"].get("phase") == "waiting")
            check("15 replay: every open item is shown exactly as before the stamp (state, kind, list word, model line, get's text, the brief's block)", all(d0[g] == d1[g] for g in opens), [g for g in opens if d0[g] != d1[g]][:8])
            check("15 replay: …the watchers own the same items", w0 == w1, [g for g in opens if w0[g] != w1[g]][:8])
            check("15 replay: …only the two keys changed in the files, and no closed item was touched", SP.files_outside(items0, items1) == [] and all(items0[g] == items1[g] for g in items0 if g not in opens), SP.files_outside(items0, items1)[:8])
            check("15 replay: …every open item stores a phase, and a waits_on exactly when it is waiting", all(items1[g]["metadata"].get("phase") in ("alive", "waiting") and ("waits_on" in items1[g]["metadata"]) == (items1[g]["metadata"]["phase"] == "waiting") for g in opens), None)
            rj_ = json.loads(rep_j[0].read_text()) if rep_j else {"waiting_by_kind": None}
            check("15 replay: …the waiting-by-kind counts equal the dry run's", rj_["waiting_by_kind"] == dict(sorted(kinds1.items())), (rj_["waiting_by_kind"], dict(kinds1)))
            stored_wk = [g for g in opens if items0[g]["metadata"].get("wait_kind")]
            check("15 replay: …every stored wait_kind equals the waits_on stamped beside it, and wait_kind was added to no item", all(items1[g]["metadata"].get("waits_on") == items0[g]["metadata"]["wait_kind"] for g in stored_wk)
                  and all((items1[g]["metadata"].get("wait_kind") or "") == (items0[g]["metadata"].get("wait_kind") or "") for g in opens), [g for g in stored_wk if items1[g]["metadata"].get("waits_on") != items0[g]["metadata"]["wait_kind"]])
            check("15 replay: …the pass wrote nothing it refused", all(r["action"] in ("set", "same") for r in applied), [r for r in applied if r["action"] not in ("set", "same")][:3])
            print(f"replay: {len(items0)} items copied, {len(opens)} open stamped ({collections.Counter(r['action'] for r in applied)}); waiting by kind {dict(kinds1)}; storing a wait_kind {len(stored_wk)}; "
              f"changes by row {rj_.get('by_change')}")
        finally:
            _core_store.STORE = real_store
            os.close(lockfd)
            shutil.rmtree(R, ignore_errors=True)
    else:
        print("replay: skipped (PHASE_REPLAY_STORE names no store here)")

    # ---- the names the passes written against the server module read off `S` all resolve on the host the server hands them (stamp.PassHost), and the project-id pass's own `S` (the stamp module) holds its own
    from stackshot.service import retire_passes as retire_svc
    from stackshot.service import merge_progress as mprog_svc
    _HOST = stamp_svc.PassHost(server, stamp_svc, retire_svc, mprog_svc, wiring.PASS_NAMES)
    def _reads(rel): return sorted(set(re.findall(r"\bS\.([A-Za-z_][A-Za-z_0-9]*)", open(f"{STACK}/stackshot/{rel}", encoding="utf-8").read())))
    for _rel in ("waits/until_pass.py", "model/last_activity_pass.py", "waits/members_pass.py"):
        _gone = [n for n in _reads(_rel) if not hasattr(_HOST, n)]
        check(f"the names {_rel} reads off S all resolve on the host (stamp.PassHost over the server, the stamp and the retire modules)", not _gone and len(_reads(_rel)) >= 7, _gone)
    _gone = [n for n in _reads("model/item_project_pass.py") if not hasattr(stamp_svc, n)]
    check("the names model/item_project_pass.py reads off S all resolve on the stamp module", not _gone and len(_reads("model/item_project_pass.py")) >= 2, _gone)
    check("the host answers a name that is on none of its modules with AttributeError (hasattr False), and prefers the server's own", not hasattr(_HOST, "_no_such_name_s9") and _HOST._gh is server._gh and _HOST._stamp_write is stamp_svc._stamp_write)
    return ran, fails



# ================================================================ part phase
def part_phase():
    import contextlib, copy, io, json, logging, os, pathlib, re, shutil, sys, time
    import _scratch, _instance
    tmp, T = _boot("phasetest-", git_off=False)
    now0 = time.time()
    DAY = 86400.0
    ran, fails, check = _checker()

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W; from stackshot.model import model as _model; from stackshot.waits import dated_wait as _dw; from stackshot.model import ids as _model_ids
    from stackshot.web.tools import notes as _notes_tool
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import stamp as stamp_svc
    from stackshot.service import item_read as _item_read
    from stackshot.service import update as _update_svc
    from stackshot.service import store as _service_store
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    from stackshot.core import store as _core_store
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.front_sender = lambda who: False
    ST = T / "state/waiting.json"
    ST.parent.mkdir(parents=True, exist_ok=True); ST.write_text(json.dumps({"baseline": now0 - 100 * DAY, "seen": {}, "reported": []}))
    ZONE_OFFSET = 4 * 3600      # the pinned instance timezone, Asia/Dubai: UTC+4, no DST
    hrs = lambda n: time.strftime("%Y-%m-%d %H:%M", time.gmtime(now0 + n * 3600 + ZONE_OFFSET))      # n hours after the suite started, in the instance timezone
    wk = lambda h: hrs(h).replace(" ", "T")
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
    now_ = time.time()


    def put(i, status="open", letter="g", **meta):
        """An item file as an older writer left it: no phase."""
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}
        base.update(meta)
        su = now0 - 10 * DAY
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
    def raw(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="g"): return raw(i, letter)["metadata"]
    def AO(i):                      # the items an item waits after that are still open, read from the store as the server reads them
        return [x for x in W.after_of(i["metadata"]) if (T / f"store/{x[0]}/{x[1:]}.json").exists() and raw(int(x[1:]), x[0])["status"] == "open"]
    def old_of(it, now=None):
        """The old derivation: the fields alone decide (no phase read), as model.view of model.derive gave before the phase was stored."""
        now = now_ if now is None else now
        return _model.view(it, _model.derive(it, now, after_open=AO, anchored=lambda i: False), now, AO, check=False)
    def new_of(it, now=None):
        """The new read path: model.view as every reader calls it, with the stored phase beside the fields."""
        now = now_ if now is None else now
        return _model.view(it, _model.derive(it, now, after_open=AO, anchored=lambda i: False), now, AO)
    def bare(it):
        """The item as a writer from before the phase left it."""
        out = copy.deepcopy(it); out.get("metadata", {}).pop("phase", None); return out
    def save(i, letter="g"):
        gid = f"{letter}{i}"
        writes.save(gid, _service_store._load(gid))
        return raw(i, letter)
    def shown(i, letter="g"): return dict(raw(i, letter), gid=f"{letter}{i}")

    # an open item for the blocked and the item-wait cases to wait after, and a closed one
    put(31, needs=[BACK], state="doing")
    put(32, status="completed", needs=[BACK], state="doing", outcome="done")

    NEXT_FAR = "worker-b: check the build later and report back to the owner"     # no date a step could be read for
    BASIS = {"text": "the contract renews on 2099-01-20", "wake": wk(24 * 30), "by": BACK, "at": now0}
    STEP_DAY = day(8)
    # (id, what it is, the metadata, the phase it stores, the wait kind the board shows ("" = alive), the wait_kind it stores after the save ("" = none))
    CASES = [
        (1, "doing, stored",                                     dict(needs=[BACK], state="doing"),                                                                   "alive", "", ""),
        (2, "doing, no stored state (read from the fields)",     dict(needs=[BACK]),                                                                                  "alive", "", ""),
        (3, "your-call",                                         dict(needs=["decision", BACK], state="your-call", ask="Decide: ship it · Recommend: ship it · Stakes: a week · By: no date"), "alive", "", ""),
        (4, "your-step",                                         dict(needs=[BACK], state="your-step", step="Run the thing once", mover=OWN, next=f"{OWN}: run the thing once"), "alive", "", ""),
        (5, "outside (external, a party and a chase day)",       dict(needs=["external"], state="outside", party="Acme legal", chase=day(5)),                       "waiting", "relay", ""),
        (6, "outside, with an anchor stored",                    dict(needs=["external"], state="outside", party="Acme legal", chase=day(5), wait_anchor="https://example.com/x/1"), "waiting", "anchor", ""),
        (7, "blocked (an open after link)",                      dict(needs=[BACK], state="blocked", after=["g31"], supplies="its output"),                           "waiting", "item", ""),
        (8, "parked (a hold, a wake, the owner's words)",        dict(needs=[BACK], state="parked", hold=True, wake=day(20), cap_ok={"wake": day(20), "by": "the owner", "quote": "park it until then"}), "waiting", "time", ""),
        (9, "verifying (an end date)",                           dict(needs=[BACK], state="verifying", proof="the run lands", end=day(5)),                            "waiting", "time", ""),
        (10, "a stored wait_kind=time",                          dict(needs=[BACK], wait_kind="time", wake=day(9)),                                                   "waiting", "time", "time"),
        (11, "a stored wait_kind=anchor",                        dict(needs=[BACK], wait_kind="anchor", wait_anchor="https://example.com/x/2", wait_event="a reply", ask_by=day(9)), "waiting", "anchor", "anchor"),
        (12, "a stored wait_kind=item",                          dict(needs=[BACK], wait_kind="item", after=["g31"]),                                                 "waiting", "item", "item"),
        (13, "a stored wait_kind=relay",                         dict(needs=[BACK], wait_kind="relay", wait_event="Acme's reply", ask_by=day(9)),                    "waiting", "relay", "relay"),
        (14, "a stored wait_kind=event",                         dict(needs=[BACK], wait_kind="event", wait_event="recycle", ask_by=day(9)),                          "waiting", "event", "event"),
        (15, "a held doing item with a far wake",                dict(needs=[BACK], state="doing", hold=True, wake=wk(24 * 5)),                                      "waiting", "time", ""),
        (16, "a doing item whose wake carries a wait_basis",     dict(needs=[BACK], state="doing", wake=wk(24 * 30), wait_basis=BASIS, next=NEXT_FAR),               "waiting", "time", ""),
        (17, "a doing item with every open step dated later",    dict(needs=[BACK], state="doing", wake=wk(24 * 7), next=f"team-back: after {STEP_DAY} run the check"), "waiting", "time", ""),
        (18, "a doing item with a near wake (a reminder)",       dict(needs=[BACK], state="doing", wake=wk(0.5)),                                                     "alive", "", ""),
        (19, "a doing item with a far wake and no basis",        dict(needs=[BACK], state="doing", wake=wk(24 * 5), next=NEXT_FAR),                                  "alive", "", ""),
        (20, "a doing item on hold with no wake",                dict(needs=[BACK], state="doing", hold=True),                                                       "alive", "", ""),
        (21, "no stored state, on hold with a wake (parked)",    dict(needs=[BACK], hold=True, wake=day(20), cap_ok={"wake": day(20), "by": "the owner", "quote": "park it until then"}), "waiting", "time", ""),
        (22, "no stored state, an open after link (blocked)",    dict(needs=[BACK], after=["g31"]),                                                                   "waiting", "item", ""),
        (23, "no stored state, a closed after link",             dict(needs=[BACK], after=["g32"]),                                                                   "alive", "", ""),
    ]
    for i, _name, meta, *_ in CASES:
        put(i, **meta)
    before = {i: copy.deepcopy(raw(i)) for i, *_ in CASES}

    # ---- 1. every save of an open item stores the phase (and nothing the older fields did not already say)
    for i, name, meta, phase, kind, stored_kind in CASES:
        it = raw(i)
        check(f"1 fixture {i} ({name}) stores no phase before the save, as an older writer left it", "phase" not in it["metadata"], it["metadata"])
        old = old_of(shown(i))
        saved = save(i)
        m = saved["metadata"]
        check(f"1 {i} {name}: the save stores phase {phase}", m.get("phase") == phase, m)
        check(f"1 {i} {name}: …and the old derivation reads the same ({phase}, wait {kind or 'none'})", _model.shown_pair(old) == (phase, kind), (_model.shown_pair(old), old))
        check(f"1 {i} {name}: …a wait_kind is stored only when the item already stored one ({stored_kind or 'none'})", (m.get("wait_kind") or "") == stored_kind, m)
        check(f"1 {i} {name}: …and waits_on is the kind the board shows ({kind or 'none: alive'})", m.get("waits_on") == (kind or None) and ("waits_on" not in m or phase == "waiting"), m)

    # ---- 2. a closed item stores neither phase nor wait; a close drops the phase
    c = save(32)
    check("2 a closed item's save stores no phase, no waits_on and no wait_kind", "phase" not in c["metadata"] and "waits_on" not in c["metadata"] and "wait_kind" not in c["metadata"], c["metadata"])
    put(33, status="completed", needs=[BACK], state="doing", phase="waiting", waits_on="time", wait_kind="time", outcome="done")
    c = save(33)
    check("2 …a closed item that carried a phase and a waits_on loses both at the next save (the wait_kind the close drops is not this stamp's to touch)", "phase" not in c["metadata"] and "waits_on" not in c["metadata"], c["metadata"])
    check("2 …model.view reads a closed item as dead with the phase stored or not", old_of(shown(32)).state == _model.DEAD and new_of(shown(32)).state == _model.DEAD and _model.stored_phase(shown(33)) == "", None)

    # ---- 3. a create and an update store it, as the fields change
    def created(out):
        m = re.search(r"created ([a-z]\d+)", out); assert m, out
        return _model_ids._norm_id(m.group(1))
    def uptd(gid, **kw): return _update_svc._update(gid, sender="home-front", **kw)
    out = _wt_create._create(subject="[home] phase create alive", description=DESC, project="projects/alpha", owner="home-front", next="team-back: write it", needs=[BACK])
    gid = created(out)
    check("3 a create of a doing item stores phase alive and no wait_kind", _service_store._load(gid)["metadata"].get("phase") == "alive" and "wait_kind" not in _service_store._load(gid)["metadata"], _service_store._load(gid)["metadata"])
    uptd(gid, hold=True, wake=day(30), wait_basis=f"the vendor ships on {day(33)}")
    m = _service_store._load(gid)["metadata"]
    check("3 …an update that parks it (a hold, a wake, a wait_basis) stores phase waiting and waits_on time, and still no wait_kind", m.get("phase") == "waiting" and m.get("waits_on") == "time" and "wait_kind" not in m, m)
    uptd(gid, clear_hold=True)
    m = _service_store._load(gid)["metadata"]
    check("3 …releasing the hold stores phase alive again, and drops the waits_on", m.get("phase") == "alive" and "waits_on" not in m and not m.get("hold"), m)
    put(46, needs=[BACK], state="doing")          # an item that stores the old word doing (fixture data: no call sets a state any more)
    uptd("g46", hold=True, wake=wk(24 * 5), wait_basis=f"the vendor ships on {day(7)}")
    m = mt(46)
    check("3 …a stored doing item put on hold with a far wake stores waiting, and the hold ends the stored doing word (the item reads from its fields)", m.get("phase") == "waiting" and m.get("waits_on") == "time" and "state" not in m, m)
    out = _wt_create._create(subject="[home] phase create blocked", description=DESC, project="projects/alpha", owner="home-front", next="team-back: write it", needs=[BACK], after=["g31"], ask_by=day(9))
    gid_b = created(out)
    check("3 a create with an open after link stores phase waiting and waits_on item", _service_store._load(gid_b)["metadata"].get("phase") == "waiting" and _service_store._load(gid_b)["metadata"].get("waits_on") == "item", _service_store._load(gid_b)["metadata"])
    out = _wt_create._create(subject="[home] phase create decision", description=DESC, project="projects/alpha", owner="home-front", next=f"{OWN}: decide", needs=["decision"],
                         ask="Decide: ship it · Recommend: yes · Stakes: a week · By: no date")
    gid_d = created(out)
    check("3 a create that asks the owner stores phase alive", _service_store._load(gid_d)["metadata"].get("phase") == "alive", _service_store._load(gid_d)["metadata"])
    out = _wt_create._create(subject="[home] phase create relay", description=DESC, project="projects/alpha", owner="home-front", next="team-back: wait for the reply", needs=[BACK],
                         wait_kind="relay", wait_event="Acme's reply", ask_by=day(6), mover=BACK)
    gid_r = created(out)
    m = _service_store._load(gid_r)["metadata"]
    check("3 a create with a wait_kind stores phase waiting and a waits_on equal to the wait_kind it was given", m.get("phase") == "waiting" and m.get("wait_kind") == "relay" and m.get("waits_on") == "relay", m)
    uptd(gid, status="completed", outcome="done", reason="finished", description="- The thing is done and closed")
    c = _service_store._load(gid)
    check("3 an update that closes it leaves no phase, no waits_on and no wait_kind", c["status"] == "completed" and "phase" not in c["metadata"] and "waits_on" not in c["metadata"] and "wait_kind" not in c["metadata"], c["metadata"])
    uptd(gid_d, priority="p2")
    check("3 a filing edit on an open item keeps the phase (a save restamps it)", _service_store._load(gid_d)["metadata"].get("phase") == "alive", _service_store._load(gid_d)["metadata"])

    # ---- 4. the older fields are stored exactly as before: the same save with the stamp off writes the same item, bar the phase
    real_stamp = stamp_svc._phase_stamp
    for i, name, *_ in CASES:
        put(i, **before[i]["metadata"])
        stamp_svc._phase_stamp = lambda gid_, it_: None
        try:
            off = save(i)
        finally:
            stamp_svc._phase_stamp = real_stamp
        put(i, **before[i]["metadata"])
        on = save(i)
        strip = lambda d: {k: v for k, v in d.items() if k not in ("updated", "written_at")} | {"metadata": {k: v for k, v in d["metadata"].items() if k not in ("phase", "waits_on", "written_at", "asked_at", "decided_at")}}
        check(f"4 {i} {name}: the same save with the stamp off writes the same item, bar the phase and the waits_on", strip(on) == strip(off) and "phase" not in off["metadata"] and "waits_on" not in off["metadata"], (strip(on), strip(off)))
        check(f"4 {i} {name}: …every field the fixture stored is stored still", all(on["metadata"].get(k) == v for k, v in before[i]["metadata"].items() if k != "next"), on["metadata"])      # `next` apart: the owner-step pass of the save adds his step's line to it, as it always did

    # ---- 5. the new read path reads exactly as the old derivation, with the phase stored
    for i, name, meta, phase, kind, stored_kind in CASES:
        it = shown(i)
        check(f"5 {i} {name}: model.view with the phase stored equals the old derivation, field for field (state, wait kind, until, basis, post-wake mover, today's state)", new_of(it) == old_of(bare(it)), (new_of(it), old_of(bare(it))))
        check(f"5 {i} {name}: …the wire list word and the model line are the same with the phase stored or not", client_reads_svc._item_list(it) == client_reads_svc._item_list(bare(it))
              and _notes_tool._model_lines(it, short=True) == _notes_tool._model_lines(bare(it), short=True) and _model.words(new_of(it)) == _model.words(old_of(bare(it))), None)
        check(f"5 {i} {name}: …and so are get's text and the brief's item block", _get_tool._fmt(it) == _get_tool._fmt(bare(it)) and _get_tool._fmt(it, brief=True) == _get_tool._fmt(bare(it), brief=True), None)
        check(f"5 {i} {name}: …the pair read back is the stored one", _model.shown_pair(new_of(it)) == (phase, kind), _model.shown_pair(new_of(it)))
    u0_ = _model.UNSTAMPED["count"]
    for i, name, *_r in CASES: new_of(shown(i))
    check("5 no unstamped read was counted reading what the saves wrote", _model.UNSTAMPED["count"] == u0_, _model.UNSTAMPED)
    check("5 derive is unchanged by the stored phase (the guards read it as stored): a held doing item is still alive to derive", _model.derive(shown(15), now_, AO).state == _model.ALIVE and _model.derive(shown(16), now_, AO).state == _model.ALIVE
          and _model.derive(shown(17), now_, AO).state == _model.ALIVE, None)
    check("5 …and the dated step wait still reads as one: dated_wait finds it", _dw.of(shown(17), now_) is not None and _dw.basis_wait(shown(16), now_) is not None and _dw.held_wait(shown(15), now_) is not None, None)

    # ---- 6. the stored pair decides: where the fields say otherwise, what the item stores is what the board shows, until the sweep restamps it
    buf = io.StringIO()
    wrong = shown(1); wrong["metadata"]["phase"] = "waiting"; wrong["metadata"]["waits_on"] = "time"          # an alive item that stores waiting
    got = new_of(wrong)
    check("6 a stored waiting on an item the fields read as alive: the stored pair decides (waiting on a time)", _model.shown_pair(got) == ("waiting", "time") and old_of(bare(wrong)).state == _model.ALIVE, got)
    late = shown(16); late["metadata"]["phase"] = "alive"; late["metadata"].pop("waits_on", None)             # a waiting item stored alive
    late_got = new_of(late)
    check("6 …a stored alive on an item the fields read as waiting: alive, with the mover the defaults give", late_got.state == _model.ALIVE and late_got.mover and old_of(bare(late)).state == _model.WAITING, late_got)
    since = shown(16)                                                  # the wake the phase stood on has since passed: the stored waiting is stale, the fields read alive
    since_got = _model.view(since, _model.derive(since, now_ + 40 * DAY, after_open=AO, anchored=lambda i: False), now_ + 40 * DAY, AO)
    check("6 …a stored waiting the clock has outdated (the wake has passed) still shows waiting, on its stored kind, until the sweep restamps it", since_got.state == _model.WAITING and since_got.wait.kind == "time"
          and _model.view(since, _model.derive(since, now_ + 40 * DAY, after_open=AO, anchored=lambda i: False), now_ + 40 * DAY, AO, check=False).state == _model.ALIVE, since_got)
    u0 = _model.UNSTAMPED["count"]
    odd = shown(1); odd["metadata"]["phase"] = "sleeping"
    check("6 …a stored value that is no phase is read as none: the item is shown as the writer would store it, and counted as an unstamped read", _model.stored_phase(odd) == "" and new_of(odd) == old_of(bare(odd)) and _model.UNSTAMPED["count"] == u0 + 1, _model.UNSTAMPED)
    half = shown(13); half["metadata"].pop("waits_on", None)           # a phase waiting with no kind
    check("6 …a stored waiting with no waits_on is half a pair: read as the writer would store it, and counted", new_of(half) == old_of(bare(half)) and _model.UNSTAMPED["count"] == u0 + 2, _model.UNSTAMPED)
    kind_wrong = shown(10); kind_wrong["metadata"]["waits_on"] = "item"
    k_got = _model.view(kind_wrong, old_of(bare(shown(10))), now_, AO)       # a model read from the fields (kind time) beside a stored waits_on of item
    check("6 …a stored waits_on of another kind than the fields read: the stored kind is the one shown, the wake it stands on kept", k_got.wait.kind == "item" and old_of(bare(shown(10))).wait.kind == "time", k_got)
    done_it = shown(32); done_it["metadata"]["phase"] = "alive"
    done_it["metadata"]["waits_on"] = "time"
    check("6 …a closed item that carries a phase reads as no stored phase and no stored waits_on and is dead", _model.stored_phase(done_it) == "" and _model.stored_waits_on(done_it) == "" and new_of(done_it).state == _model.DEAD, None)
    check("6 …an item that stores nothing is read as the fields do (the writer's reading), and a closed item is dead", new_of(bare(shown(10))) == old_of(bare(shown(10))) and new_of(shown(32)).state == _model.DEAD, None)
    # every other case of the fixture: the stored pair is the one the fields give, so the Model is the same either way
    check("6 no model.read_stored, check_stored or DISAGREEMENTS is left: the decision has one source", not any(hasattr(_model, n) for n in ("read_stored", "check_stored", "DISAGREEMENTS", "STALE_AT_EDGE")), None)

    # ---- 8. History: a confirm of an item written before the phase is still a confirm; a phase flip alone is no History line
    import subprocess; from stackshot.web import render as root_render
    from stackshot.web.ui import render as ui_render
    STORE_DIR = str(T / "store")
    gitc = lambda *a: subprocess.run(["git", "-C", STORE_DIR, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    gitc("init", "-q"); gitc("add", "-A"); gitc("commit", "-q", "-m", "fixture")
    def distinct(i):                # the log follows a file across a rename by similarity, and the fixture items are near copies: give each History item a body of its own
        d = raw(i); d["description"] = "\n".join(f"- line {n} of item {i}: " + "x%d" % ((n * 7919 + i * 104729) % 100003) * 3 for n in range(12)); d["subject"] = f"[home] history item {i} " + "y%d" % (i * 31337)
        (T / f"store/g/{i}.json").write_text(json.dumps(d))
    def events(bd, gid): return [k for _t, k, _h in bd.item_events(next(r for r in bd.rows if r["gid"] == gid))[0]]
    put(41, needs=[BACK], state="doing"); distinct(41)                 # an item an older writer left: no phase
    put(42, needs=[BACK], state="doing"); distinct(42)
    gitc("add", "-A"); gitc("commit", "-q", "-m", "older revisions")
    check("8 the older revision of the item to confirm holds no phase", "phase" not in mt(41), mt(41))
    def confirm_revision(i, when):   # the revision a bare confirm writes: `confirmed` moved, the phase stamped by the save, nothing else (the writer stamp a session's confirm adds is no part of this check)
        d = raw(i); d["confirmed"] = when; stamp_svc._phase_stamp(f"g{i}", d); (T / f"store/g/{i}.json").write_text(json.dumps(d))
    confirm_revision(41, now0 - 5 * DAY)
    check("8 …the confirm revision moved `confirmed` and added the phase, nothing else", mt(41).get("phase") == "alive" and raw(41)["confirmed"] == now0 - 5 * DAY, raw(41))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        bd = mod_.Board(STORE_DIR)
        kinds = events(bd, "g41")
        check(f"8 {label}: the first confirm of an item written before the phase shows the History `confirm` line", "confirm" in kinds, kinds)
    # the same item confirmed a second time, now that the previous revision carries the phase
    gitc("add", "-A"); gitc("commit", "-q", "-m", "confirmed once")
    confirm_revision(41, now0 - 4 * DAY)
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        bd = mod_.Board(STORE_DIR)
        kinds = events(bd, "g41")
        check(f"8 {label}: …and a second confirm shows a second line", kinds.count("confirm") == 2, kinds)
    # a confirm that also changed something else is not a bare confirm: no confirm line
    d_ = raw(42); d_["confirmed"] = now0; d_["metadata"]["phase"] = "alive"; d_["metadata"]["next"] = "team-back: do another thing"
    (T / "store/g/42.json").write_text(json.dumps(d_))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        bd = mod_.Board(STORE_DIR)
        kinds = events(bd, "g42")
        check(f"8 {label}: a confirm that also edits next is no bare confirm", "confirm" not in kinds and any(k == "edit" for k in kinds), kinds)
    # a phase flip alone: alive stored, then waiting stored, nothing else changed
    put(43, needs=[BACK], state="doing"); distinct(43); d_ = raw(43); d_["metadata"]["phase"] = "alive"; (T / "store/g/43.json").write_text(json.dumps(d_))
    gitc("add", "-A"); gitc("commit", "-q", "-m", "phase alive")
    d_["metadata"]["phase"] = "waiting"; (T / "store/g/43.json").write_text(json.dumps(d_))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        bd = mod_.Board(STORE_DIR)
        kinds = events(bd, "g43")
        check(f"8 {label}: a phase flip alone (alive to waiting, nothing else) adds no History line", kinds == ["created"], kinds)
    # a failing stamp never fails the save
    put(44, needs=[BACK], state="doing")
    real_pair = _model.shown_pair
    def boom(*a, **k): raise RuntimeError("stamp broke")
    _model.shown_pair = boom
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf):
            got44 = save(44)
    finally:
        _model.shown_pair = real_pair
    put(45, needs=[BACK], state="doing"); ref45 = save(45)
    check("8 a phase stamp that raises is caught: the save lands, with no phase and the other fields as a normal save writes them, and a log line says so",
          "phase" not in got44["metadata"] and "phase: g44 not stamped" in buf.getvalue() and ref45["metadata"].get("phase") == "alive"
          and got44["metadata"] == {k: v for k, v in ref45["metadata"].items() if k != "phase"}, (got44, buf.getvalue()))

    # ---- 7. the replay: a read-only copy of the live store, old derivation against the new read path
    live = pathlib.Path(os.environ.get("PHASE_REPLAY_STORE") or "/nonexistent")
    if live.is_dir() and any(p.is_dir() and len(p.name) == 1 for p in live.iterdir()):
        copy_dir = pathlib.Path(_scratch.mkdtemp(prefix="phasereplay-")) / "store"
        shutil.copytree(live, copy_dir, ignore=shutil.ignore_patterns("*.tmp", ".*"))
        for p in copy_dir.rglob("*"):
            if p.is_file():
                p.chmod(0o444)                  # a read-only copy: the replay never writes it, and a write would fail
        real_store = _core_store.STORE
        _core_store.STORE = copy_dir
        rows = []
        try:
            for gid, _path in _core_store._item_files():
                try:
                    it = _service_store._load(gid)
                except Exception as e:  # noqa: BLE001
                    rows.append((gid, None, f"load: {e}")); continue
                it = dict(it, gid=gid)
                after = lambda i_: _item_read._after_open(i_.get("metadata") or {})
                old = _model.view(bare(it), _model.derive(bare(it), now_, after_open=after, anchored=lambda i: False), now_, after, check=False)
                stamped = copy.deepcopy(it)
                stamp_svc._phase_stamp(gid, stamped)
                new = _model.view(stamped, _model.derive(stamped, now_, after_open=after, anchored=lambda i: False), now_, after)
                rows.append((gid, it, (old, new, stamped, client_reads_svc._item_list(bare(it)), client_reads_svc._item_list(stamped), _notes_tool._model_lines(bare(it), short=True), _notes_tool._model_lines(stamped, short=True),
                                             _get_tool._fmt(bare(it)) + _get_tool._fmt(bare(it), brief=True), _get_tool._fmt(stamped) + _get_tool._fmt(stamped, brief=True))))
        finally:
            _core_store.STORE = real_store
        bad = [g for g, it, r in rows if it is None]
        check("7 replay: every item of the copy loads", not bad, bad[:5])
        got = [(g, it, r) for g, it, r in rows if it is not None]
        opens = [(g, it, r) for g, it, r in got if it.get("status") == "open"]
        same_state = [g for g, it, (old, new, st, l0, l1, m0, m1, f0, f1) in got if old == new]
        check("7 replay: the new read path equals the old derivation for every item (state, kind, reason, mover, today's state)", len(same_state) == len(got), [g for g, *_ in got if g not in same_state][:10])
        check("7 replay: …the wire list word, the model line, get's text and the brief's item block are identical for every item", all(l0 == l1 and m0 == m1 and f0 == f1 for g, it, (old, new, st, l0, l1, m0, m1, f0, f1) in got), [g for g, it, (old, new, st, l0, l1, m0, m1, f0, f1) in got if l0 != l1 or m0 != m1 or f0 != f1][:10])
        check("7 replay: every open item stores a phase after a save, equal to what the old derivation shows; no closed item does",
              all(st["metadata"].get("phase") == _model.shown_pair(old)[0] for g, it, (old, new, st, *_r) in opens)
              and not any("phase" in st["metadata"] for g, it, (old, new, st, *_r) in got if it.get("status") != "open"), None)
        check("7 replay: every open item stores a waits_on equal to the kind it shows (none for an alive one); no closed item does",
              all((st["metadata"].get("waits_on") or "") == _model.shown_pair(old)[1] for g, it, (old, new, st, *_r) in opens)
              and not any("waits_on" in st["metadata"] for g, it, (old, new, st, *_r) in got if it.get("status") != "open"), None)
        check("7 replay: …and a wait_kind was added to no item that stored none", all((st["metadata"].get("wait_kind") or "") == (it["metadata"].get("wait_kind") or "") for g, it, (old, new, st, *_r) in got), None)
        import collections
        by_phase = collections.Counter(_model.shown_pair(old)[0] for g, it, (old, *_r) in opens)
        by_kind = collections.Counter(_model.shown_pair(old)[1] or "-" for g, it, (old, *_r) in opens if _model.shown_pair(old)[0] == "waiting")
        by_state = collections.Counter(old.today or "-" for g, it, (old, *_r) in opens)
        stored_kind_n = sum(1 for g, it, r in opens if (it["metadata"].get("wait_kind") or ""))
        view_only = sum(1 for g, it, (old, *_r) in opens if _model.derive(bare(it), now_, after_open=lambda i_: _item_read._after_open(i_.get('metadata') or {}), anchored=lambda i: False).state == _model.ALIVE and old.state == _model.WAITING)
        print(f"replay: {len(got)} items read, {len(opens)} open, {len(got) - len(opens)} closed; identical {len(same_state)}/{len(got)} (open {sum(1 for g, it, (old, new, *_r) in opens if old == new)}/{len(opens)}); "
          f"open by phase {dict(by_phase)}; waiting by kind {dict(by_kind)}; open by state read {dict(by_state)}; storing a wait_kind {stored_kind_n}; waiting only by the view {view_only}")
    else:
        print("replay: skipped (PHASE_REPLAY_STORE names no store here)")
    return ran, fails



# ================================================================ part phase_sweep
def part_phase_sweep():
    import collections, contextlib, copy, datetime as dt, inspect, io, json, logging, os, pathlib, re, shutil, subprocess, sys, threading, time, zoneinfo
    import _scratch, _instance
    tmp, T = _boot("phasesweep-")
    ran, fails, check = _checker()

    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.core import runner as R; from stackshot.model import model as _model; from stackshot.tools import stamp_phase as SP
    from stackshot.service import stamp as stamp_svc
    from stackshot.web import search as _search
    from stackshot.github import ghsync as _gh
    from stackshot.core import config as _cfg
    from stackshot.core import readonly as _ro
    from stackshot.service import store as _service_store
    from stackshot.anchors import anchors as _anc
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.service import handoff as handoff_svc, foryou_events as fyev
    from stackshot.service import wakes as wakes_svc
    from stackshot.service import runner as runner_svc
    from stackshot.service import telling
    from stackshot.core import store as _core_store
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.front_sender = lambda who: False
    (T / "state/waiting.json").write_text(json.dumps({"baseline": time.time() - 100 * 86400, "seen": {}, "reported": []}))
    _cfg.CFG.setdefault("model", {}).update(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False)
    ZONE = zoneinfo.ZoneInfo("Asia/Dubai"); H = 3600.0; DAY = 86400.0
    T0 = float(int(time.time() // 60 * 60))                                   # the suite's clock, on a minute
    local_str = lambda ep: dt.datetime.fromtimestamp(ep, ZONE).strftime("%Y-%m-%dT%H:%M")
    day_of = lambda ep: dt.datetime.fromtimestamp(ep, ZONE).date()
    def midnight(d): return dt.datetime(d.year, d.month, d.day, tzinfo=ZONE).timestamp()
    frozen = SP.frozen

    def put(i, status="open", **meta):
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}; base.update(meta)
        su = T0 - 10 * DAY
        with open(T / f"store/g/{i}.json", "w", encoding="utf-8") as f:
            json.dump({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": base}, f, ensure_ascii=False, indent=1)
    def raw(i): return json.loads((T / f"store/g/{i}.json").read_text())
    def mt(i): return raw(i)["metadata"]
    def bytes_of(i): return (T / f"store/g/{i}.json").read_bytes()
    def ns(i): return (T / f"store/g/{i}.json").stat().st_mtime_ns
    def pair(i): return (mt(i).get("phase"), mt(i).get("waits_on"))
    KEYS = ("phase", "waits_on")
    def without(d): return {**d, "metadata": {k: v for k, v in d["metadata"].items() if k not in KEYS}}
    def want(i, t):
        with frozen(t): return stamp_svc._stamp_values(f"g{i}", _service_store._load(f"g{i}"))
    def sweep(t):
        with frozen(t): return stamp_svc._phase_sweep()
    def state_listing(): return sorted(str(p.relative_to(T / "state")) for p in (T / "state").rglob("*"))

    # ---- fixtures: one item for each edge, a few that never move, and the cases of the earlier suites
    D = day_of(T0) + dt.timedelta(days=3)                     # the day a dated step waits for
    MID_D = midnight(D)
    BASIS = {"text": "the contract renews on 2099-01-20", "wake": local_str(T0 + 3 * H), "by": BACK, "at": T0}
    NEXT_FAR = "worker-b: check the build later and report back to the owner"
    put(1, needs=[BACK], state="doing", hold=True, wake=local_str(T0 + 3 * H))                                                    # E1: waiting until the hour before the wake
    put(2, needs=[BACK], state="doing", wake=local_str(T0 + 3 * H), wait_basis=BASIS, next=NEXT_FAR)                              # E2: the wake itself
    put(3, needs=[BACK], state="doing", wake=local_str(MID_D + 12 * H), next=f"team-back: after {D.isoformat()} run the check")   # E3: midnight of the day
    put(10, needs=[BACK], state="doing")
    put(11, needs=["decision", BACK], state="your-call", ask="Decide: ship it · Recommend: ship it · Stakes: a week · By: no date")
    put(12, needs=[BACK], state="parked", hold=True, wake=local_str(T0 + 20 * DAY), cap_ok={"wake": local_str(T0 + 20 * DAY), "by": "the owner", "quote": "park it until then"})
    put(13, needs=[BACK], wait_kind="relay", wait_event="Acme's reply", ask_by=day_of(T0 + 9 * DAY).isoformat())
    put(14, needs=[BACK], state="verifying", proof="the run lands", end=day_of(T0 + 30 * DAY).isoformat())
    put(15, needs=["external"], state="outside", party="Acme legal", chase=day_of(T0 + 5 * DAY).isoformat())                  # E5 (relay until an anchor is scoped to it)
    put(16, needs=[BACK], state="doing", hold=True, wake=local_str(T0 + 90 * DAY))
    put(17, needs=[BACK], state="your-step", step="Run the thing once", mover=OWN, next=f"{OWN}: run the thing once")
    put(30, needs=[BACK], state="doing")                                                                                     # E4: the item that closes
    put(31, needs=[BACK], after=["g30"])                                                                                     # E4: no stored state, waits after g30
    put(40, status="completed", needs=[BACK], state="doing", outcome="done")
    put(41, status="completed", needs=[BACK], state="doing", outcome="done", phase="waiting", waits_on="time")               # closed, a stale stamp on it
    OPEN = [1, 2, 3, 10, 11, 12, 13, 14, 15, 16, 17, 30, 31]
    b40, b41 = bytes_of(40), bytes_of(41)

    first = sweep(T0)
    check("0 the first sweep stamps every open fixture and nothing else, and the stored pair is the derived one", sorted(first) == sorted(f"g{i}" for i in OPEN) and all(pair(i) == (lambda p: (p[0] or None, p[1] or None))(want(i, T0)) for i in OPEN), first)
    check("0 …the E1/E2/E3 items start waiting on a time, and a closed item is not touched", [pair(i) for i in (1, 2, 3)] == [("waiting", "time")] * 3 and bytes_of(40) == b40 and bytes_of(41) == b41, [pair(i) for i in (1, 2, 3)])
    check("0 …a second sweep writes nothing", sweep(T0) == [], None)

    # ---- 1. the clock edges
    def edge(label, i, t_before, t_after, was, now_is):
        gid = f"g{i}"
        b, m = bytes_of(i), ns(i)
        check(f"{label}: just before the edge the stored pair is true and a sweep writes nothing", want(i, t_before) == (was[0], was[1] or "") and sweep(t_before) == [] and bytes_of(i) == b and ns(i) == m, (want(i, t_before), pair(i)))
        st = want(i, t_after)
        check(f"{label}: past the edge the derived pair is {now_is} and the stored one is stale", (st[0], st[1] or None) == now_is and pair(i) == was, (st, pair(i)))
        pre = raw(i)
        done = sweep(t_after)
        check(f"{label}: one sweep restamps exactly this item", done == [gid] and pair(i) == now_is, (done, pair(i)))
        check(f"{label}: …only the two keys changed (updated, written_by, activity, hand-off and every other field as they were)", without(raw(i)) == without(pre) and "written_by" not in raw(i) and "activity" not in raw(i), raw(i))
        b, m = bytes_of(i), ns(i)
        check(f"{label}: a second sweep writes nothing (bytes and mtime equal)", sweep(t_after) == [] and bytes_of(i) == b and ns(i) == m, None)

    edge("1 E1 (the wake comes within dated_wait_min_hours: 2 h before it)", 1, T0 + 2 * H - 60, T0 + 2 * H + 60, ("waiting", "time"), ("alive", None))
    edge("1 E2 (a wait_basis wake passes)", 2, T0 + 3 * H - 60, T0 + 3 * H + 60, ("waiting", "time"), ("alive", None))
    edge("1 E3 (local midnight: the day a dated step waits for becomes today)", 3, MID_D - 60, MID_D + 60, ("waiting", "time"), ("alive", None))

    # ---- 2. the edges no clock marks
    TL = MID_D + 120                                                       # one clock for the rest: after every edge above, so the items above stay as they are
    # E4: g30 closes while the old release stands down (switchover on, no fallback): only the sweep restamps g31
    CFGM = _cfg.CFG["model"]; CFGM.update(switchover=True, switchover_fallback=False)
    try:
        d30 = raw(30); d30["status"] = "completed"; d30["metadata"]["outcome"] = "done"
        (T / "store/g/30.json").write_text(json.dumps(d30, ensure_ascii=False, indent=1))
        with frozen(TL):
            released = wakes_svc.release_after("g30", "done", "", "")
    finally:
        CFGM.update(switchover=False); CFGM.pop("switchover_fallback", None)
    check("2 E4: the item g31 waits after closed; the old release stood down, so g31 still stores waiting/item", released == [] and pair(31) == ("waiting", "item"), (released, pair(31)))
    pre = raw(31); b30 = bytes_of(30); done = sweep(TL)
    check("2 E4: the sweep restamps it alive, and g30 (closed) is left as it is", done == ["g31"] and pair(31) == ("alive", None) and without(raw(31)) == without(pre) and bytes_of(30) == b30, (done, pair(31), mt(30)))
    # E5: an anchor scoped to g15 (state outside, no wait_kind): relay -> anchor, and back when it is taken off
    check("2 E5: g15 stores waiting/relay", pair(15) == ("waiting", "relay"), pair(15))
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://example.com/x/1", "items": ["g15"], "added": T0, "by": "home-front"}]}))
    pre = raw(15); done = sweep(TL)
    check("2 E5: an anchor scoped to it changes the kind to anchor on the next sweep, nothing else", done == ["g15"] and pair(15) == ("waiting", "anchor") and without(raw(15)) == without(pre), (done, pair(15)))
    (T / "store/anchors.json").write_text("{}")
    done = sweep(TL)
    check("2 E5: …and removing the anchor changes it back to relay", done == ["g15"] and pair(15) == ("waiting", "relay"), (done, pair(15)))
    # E6: [waiting] dated_wait_min_hours (and a config reload)
    put(50, needs=[BACK], state="doing", hold=True, wake=local_str(TL + 3 * H))
    check("2 E6: a held item waking in 3 hours is waiting under the default of 1 hour", sweep(TL) == ["g50"] and pair(50) == ("waiting", "time") and sweep(TL) == [], pair(50))
    (T / "stackshot.toml").write_text(_mk_toml(tmp, min_hours=4), encoding="utf-8")
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf), frozen(TL):
        server._on_hup()
    check("2 E6: a reload with dated_wait_min_hours = 4 restamps the item alive at once (no minute to wait)", pair(50) == ("alive", None) and "phase sweep: g50 stamped waiting/time -> alive/-" in buf.getvalue(), (pair(50), buf.getvalue()[-400:]))
    check("2 E6: …and the sweep that follows finds nothing", sweep(TL) == [], None)
    (T / "stackshot.toml").write_text(_mk_toml(tmp), encoding="utf-8")
    with contextlib.redirect_stderr(buf), frozen(TL):
        server._on_hup()
    check("2 E6: …the reload that puts it back restamps it waiting", pair(50) == ("waiting", "time"), pair(50))
    check("2 the start runs the sweep after the wake pass and before the runner starts", (lambda s: 0 < s.index("wake_pass()") < s.index("_phase_tick()") < s.index("_runner.start()"))(inspect.getsource(server._start_background)), None)
    import ast as _ast, textwrap
    _start_tree = _ast.parse(textwrap.dedent(inspect.getsource(server._start_background)))
    _start_calls = [_ast.unparse(n.func) for n in sorted((n for n in _ast.walk(_start_tree) if isinstance(n, _ast.Call)), key=lambda n: (n.lineno, n.col_offset))]
    _start_order = [c for c in _start_calls if c in ("_migrations.migrate_holds", "_migrations.migrate_needs", "_migrations._session_ids_pass", "_migrations.migrate_owner_mover", "_migrations._retire_rank_pass",
                    "_migrations._mover_backfill_pass", "_handoff.handoff_repair_pass", "_migrations._close_marks_pass", "_migrations._nested_steps_pass", "_wakes.wake_pass", "_stamp_svc._phase_tick", "_runner.start")]
    check("2 the start passes run in the order they always did (holds, needs, session ids, owner mover, retire ranks, mover backfill, hand-off repair, wake pass, phase sweep), then the runner starts; the close marks and nested steps passes are not among them: they run after the server answers",
          _start_order == ["_migrations.migrate_holds", "_migrations.migrate_needs", "_migrations._session_ids_pass", "_migrations.migrate_owner_mover", "_migrations._retire_rank_pass", "_migrations._mover_backfill_pass",
                           "_handoff.handoff_repair_pass", "_wakes.wake_pass", "_stamp_svc._phase_tick", "_runner.start"], _start_order)
    # the order the server's import wires itself in (web/wiring.py: the write path's steps, the GitHub mirror's two hooks, the default mover, the page gate's switch, the router's and the queue's switches, THEN the MCP build, THEN
    # the hand-off clock's name and the thirteen other hook tables) is the order it had in server.py before the move: read from the source of both files, in the order the statements run
    _wiring_tree = _ast.parse(pathlib.Path(STACK, "stackshot/web/wiring.py").read_text(encoding="utf-8"))
    def _wiring_step(st):
        if isinstance(st, _ast.Expr) and isinstance(st.value, _ast.Call) and isinstance(st.value.func, _ast.Attribute) and st.value.func.attr in ("install", "configure") and isinstance(st.value.func.value, _ast.Name):
            return f"{st.value.func.attr} {st.value.func.value.id}"
        if isinstance(st, _ast.Assign) and isinstance(st.targets[0], _ast.Attribute) and isinstance(st.targets[0].value, _ast.Name):
            return f"set {st.targets[0].value.id}.{st.targets[0].attr}"
        if isinstance(st, _ast.Return) and isinstance(st.value, _ast.Call) and _ast.unparse(st.value.func) == "_app.build":
            return "build"
        return None
    _wiring_seq = [(fn.name, [w for w in map(_wiring_step, fn.body) if w]) for fn in _wiring_tree.body if isinstance(fn, _ast.FunctionDef) and fn.name in ("install_early", "build", "install_late")]
    _server_tree = _ast.parse(pathlib.Path(STACK, "stackshot/web/server.py").read_text(encoding="utf-8"))
    _server_steps = [(_ast.unparse(st.value.func) if isinstance(st, _ast.Expr) else "mcp = " + _ast.unparse(st.value.func)) for st in _server_tree.body
                     if (isinstance(st, _ast.Expr) and isinstance(st.value, _ast.Call) and _ast.unparse(st.value.func) in ("_wiring.install_early", "_wiring.install_late"))
                     or (isinstance(st, _ast.Assign) and isinstance(st.value, _ast.Call) and _ast.unparse(st.value.func) == "_wiring.build" and _ast.unparse(st.targets[0]) == "mcp")]
    check("2 the wiring runs its statements in the order they had in server.py (the write path's steps, the mirror's two hooks, the default mover, the page gate's switch, the router's and the queue's switches; the build; the hand-off clock's name and the fourteen tables, the item readers first and the update's last), and the server calls its three steps once each, at the top of its module, in that order",
          _wiring_seq == [("install_early", ["install _writes", "set _gh.on_rekey", "set _gh.on_comment", "set _wt.FALLBACK_MOVER", "set _pages.LOCAL_ONLY", "configure _router_live", "configure _queued"]),
                          ("build", ["build"]),
                          ("install_late", ["set _ho.SERVER", "install _item_read", "install _telling", "install _runner", "install _wake_hooks", "install _handoff_hooks", "install _stall_hooks", "install _checks_hooks", "install _passes_hooks",
                                            "install _foryou_hooks", "install _save_hooks", "install _create_svc", "install _gates", "install _update_svc"])]
          and _server_steps == ["_wiring.install_early", "mcp = _wiring.build", "_wiring.install_late"], (_wiring_seq, _server_steps))

    # ---- 3. no item lock unless something is stamped
    res = {}
    def worker():
        res["done"] = sweep(TL)
    with writes.ITEM_LOCK:
        th = threading.Thread(target=worker, daemon=True); th.start(); th.join(10)
        check("3 a sweep with nothing to stamp finishes while another thread holds the item lock", not th.is_alive() and res.get("done") == [], res)
        d = raw(10); d["metadata"]["phase"] = "waiting"; d["metadata"]["waits_on"] = "time"
        (T / "store/g/10.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
        th = threading.Thread(target=worker, daemon=True); th.start(); th.join(0.7)
        blocked = th.is_alive()
    check("3 …a sweep with a difference waits for the lock (the stamp is made under it), then stamps", blocked and (th.join(10) or True) and not th.is_alive() and res["done"] == ["g10"] and pair(10) == ("alive", None), (blocked, res, pair(10)))

    # ---- 4. a stamp is not an event on the item
    put(60, needs=[BACK], state="doing", hold=True, wake=local_str(TL + 3 * H)); sweep(TL)
    d = raw(60); d["metadata"]["phase"] = "alive"; d["metadata"].pop("waits_on")
    (T / "store/g/60.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))                     # stale: the fields read waiting
    calls = []
    real = {(m, k): getattr(m, k) for m, k in ((fyev, "_foryou_on_save"), (fyev, "_landed_on_save"), (handoff_svc, "handoff_on_save"), (telling, "tell_woken"), (telling, "push_noted"), (wakes_svc, "wake_tell"))}
    real_gh = (_gh.enabled, _gh.on_change); real_touch = _search.touch; real_save = writes.save
    def spy(name):
        def f(*a, **k): calls.append(name)
        return f
    for m, k in real: setattr(m, k, spy(k))
    _gh.enabled = lambda: True; _gh.on_change = spy("gh.on_change"); _search.touch = spy("search.touch"); writes.save = spy("save")
    state0 = state_listing()
    try:
        done = sweep(TL)
    finally:
        for (m, k), v in real.items(): setattr(m, k, v)
        _gh.enabled, _gh.on_change = real_gh; _search.touch = real_touch; writes.save = real_save
    check("4 a sweep that stamps calls no save, no GitHub job, no notice, no For you or landed row, no hand-off, no search touch", done == ["g60"] and calls == [], (done, calls))
    check("4 …no writer is recorded, no clock moves, the state folder is as it was, no temporary file is left", "written_by" not in raw(60) and raw(60)["updated"] == T0 - 10 * DAY and state_listing() == state0 and not list((T / "store/g").glob(".*")), raw(60))
    from stackshot.web import render as root_render
    from stackshot.web.ui import render as ui_render
    STORE_DIR = str(T / "store")
    gitc = lambda *a: subprocess.run(["git", "-C", STORE_DIR, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    def distinct(i):
        d = raw(i); d["description"] = "\n".join(f"- line {n} of item {i}: " + "x%d" % ((n * 7919 + i * 104729) % 100003) * 3 for n in range(12)); d["subject"] = f"[home] history item {i} " + "y%d" % (i * 31337)
        (T / f"store/g/{i}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    def events(bd, gid): return [k for _t, k, _h in bd.item_events(next(r for r in bd.rows if r["gid"] == gid))[0]]
    put(61, needs=[BACK], state="doing", hold=True, wake=local_str(TL + 3 * H)); distinct(61); sweep(TL)
    gitc("init", "-q"); gitc("add", "-A"); gitc("commit", "-q", "-m", "older revisions")
    done = sweep(TL + 2 * H + 60)                                                                         # g61's wake is within the hour now, and g60's, g50's, g1's own
    check("4 a sweep at the edge restamps the item with a stamp-only revision", "g61" in done and pair(61) == ("alive", None), (done, pair(61)))
    for label, mod_ in (("ui/render.py", ui_render), ("render.py", root_render)):
        kinds = events(mod_.Board(STORE_DIR), "g61")
        check(f"4 {label}: …and the revision adds no History line", kinds == ["created"], kinds)
    shutil.rmtree(T / "store/.git")
    TL = TL + 2 * H + 60                                                                                 # the clock the store stands true at now

    # ---- 5. closed items and unreadable files
    (T / "store/g/98.json").write_text("{ not json")
    check("5 a closed item (a stale stamp on it too) is byte-identical after every sweep, and a file that does not read is skipped without a crash", sweep(TL) == [] and bytes_of(40) == b40 and bytes_of(41) == b41, None)
    (T / "store/g/98.json").unlink()

    # ---- 6. a writer between the read and the replace
    put(70, needs=[BACK], state="doing"); sweep(TL)
    d = raw(70); d["metadata"]["hold"] = True; d["metadata"]["wake"] = local_str(TL + 5 * DAY)                      # a session put it on hold: the fields now read waiting, the stored pair says alive
    (T / "store/g/70.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    real_commit = stamp_svc._stamp_commit
    def racing(p, tmpf, h0):
        x = json.loads(p.read_text()); x["metadata"]["next"] = "team-back: a session wrote this meanwhile"; x["updated"] += 5
        p.write_text(json.dumps(x, ensure_ascii=False, indent=1)); return real_commit(p, tmpf, h0)
    moved0 = stamp_svc._PHASE_SWEEP["moved"]; stamp_svc._stamp_commit = racing
    try:
        done = sweep(TL)
    finally:
        stamp_svc._stamp_commit = real_commit
    check("6 a write between the read and the replace: nothing stamped, `moved` counted, the session's change stands, no temporary file left",
          done == [] and stamp_svc._PHASE_SWEEP["moved"] == moved0 + 1 and mt(70)["next"] == "team-back: a session wrote this meanwhile" and pair(70) == ("alive", None) and not list((T / "store/g").glob(".*")), (done, mt(70)))
    done = sweep(TL)
    check("6 …the next sweep stamps it, and the session's change survives", done == ["g70"] and pair(70) == ("waiting", "time") and mt(70)["next"] == "team-back: a session wrote this meanwhile", (done, mt(70)))

    # ---- 7. the standby copy
    d = raw(10); d["metadata"]["hold"] = True; d["metadata"]["wake"] = local_str(TL + 5 * DAY); (T / "store/g/10.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    b, runs0 = bytes_of(10), stamp_svc._PHASE_SWEEP["runs"]
    _ro._reload_for_test(True)
    try:
        got = (sweep(TL), stamp_svc._phase_tick(), stamp_svc._stamp_one("g10")["action"])
    finally:
        _ro._reload_for_test(False)
    check("7 STACKSHOT_READ_ONLY: the sweep and the tick return nothing, count no run, and write nothing (the stamp itself is refused)", got == ([], [], "refused") and bytes_of(10) == b and stamp_svc._PHASE_SWEEP["runs"] == runs0, got)
    check("7 …off the standby the same sweep stamps it", sweep(TL) == ["g10"] and pair(10) == ("waiting", "time"), pair(10))

    # ---- 8. the tick and the status
    ticks = runner_svc.ticks(); names = [t.name for t in ticks]
    tk = ticks[names.index("phase_sweep")]
    check("8 the tick is in the minute set right after the anchor pass, in the settle group, paced, skipped while the board is held", names[names.index("anchor_pass") + 1] == "phase_sweep" and (tk.group, tk.pace, tk.board) == ("settle", "paced", True), names)
    d = raw(10); d["metadata"].pop("hold"); d["metadata"].pop("wake")
    (T / "store/g/10.json").write_text(json.dumps(d, ensure_ascii=False, indent=1))
    held = [True]; clk = [100000.0]
    rn = R.Runner([tk], holding=lambda: held[0], clock=lambda: clk[0]); rn.run_round()
    st = rn.status()["ticks"][0]; b = bytes_of(10)
    check("8 while the migration holds the board the tick is skipped and writes nothing", st["skipped"] == 1 and st["runs"] == 0 and bytes_of(10) == b, st)
    held[0] = False; pubs = []; _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: pubs.append(1)
    try:
        with frozen(TL):
            clk[0] += 61; rn.run_round()
            clk[0] += 61; rn.run_round()
    finally:
        _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    check("8 …released, the first round stamps it and publishes once; the second finds nothing and publishes nothing", pair(10) == ("alive", None) and pubs == [1], (pair(10), pubs))
    from starlette.testclient import TestClient
    with TestClient(server.mcp.http_app()) as tc:
        js = tc.get("/audit/status").json()
    ps = js.get("phase_sweep") or {}
    check("8 GET /audit/status carries phase_sweep (runs, swept, stamped, moved, refused, disagreements, last_run, last_stamped, last_ms, unstamped_reads) and the audit's own keys and runner as before",
          set(ps) == {"runs", "swept", "stamped", "moved", "refused", "disagreements", "last_run", "last_stamped", "last_ms", "unstamped_reads"} and "runner" in js and "enabled" in js, js.keys())
    check("8 …its numbers are the sweep's own: runs and stamps counted, the last run's open items, and a difference seen for every stamp or move",
          ps["runs"] >= 10 and ps["swept"] == len([p for p in (T / "store/g").glob("*.json") if json.loads(p.read_text())["status"] == "open"]) and ps["stamped"] >= 16
          and ps["disagreements"] >= ps["stamped"] + ps["moved"] and isinstance(ps["last_run"], float) and isinstance(ps["last_stamped"], float), ps)

    # ---- 9. the same store at several clocks: one sweep makes the stored pair the derived one, the display is byte-equal
    put(80, needs=[BACK], state="doing", hold=True, wake=local_str(TL + 90 * 60))                                                    # a held wake that comes within the hour before the +30 min clock
    put(81, needs=[BACK], state="doing", hold=True, wake=local_str(TL + 4 * H))                                                      # …before the +6 h clock
    put(82, needs=[BACK], state="doing", wake=local_str(TL + 2 * DAY), wait_basis={**BASIS, "wake": local_str(TL + 2 * DAY)}, next=NEXT_FAR)  # a basis wake that passes before the +3 days clock
    tomorrow = day_of(TL) + dt.timedelta(days=1)
    put(83, needs=[BACK], state="doing", wake=local_str(midnight(tomorrow) + 12 * H), next=f"team-back: after {tomorrow.isoformat()} run the check")   # a dated step whose day starts at the next local midnight
    check("9 the four items for the clocks start waiting on a time", sweep(TL) == ["g80", "g81", "g82", "g83"] and [pair(i) for i in (80, 81, 82, 83)] == [("waiting", "time")] * 4, [pair(i) for i in (80, 81, 82, 83)])
    @contextlib.contextmanager
    def fields_only():
        """Every reader works the decision out from the fields alone (model.view patched to the writer's reading): what the board showed before the pair was stored."""
        real = _model.view
        _model.view = lambda item, mod, now=None, after_open=None, check=True: _model._shown(item, mod, now, after_open)
        try:
            yield
        finally:
            _model.view = real
    def shift_proof(label, src_store, base, anchors_file=None):
        nxt_mid = midnight(day_of(base + 60) + dt.timedelta(days=1)) + 60
        shifts = (("+30 min", base + 1800), ("+1 h", base + H), ("+6 h", base + 6 * H), ("next local midnight", nxt_mid), ("+3 days", base + 3 * DAY), ("+40 days", base + 40 * DAY))
        stamped_total = 0
        for name, t in shifts:
            R_ = pathlib.Path(_scratch.mkdtemp(prefix="phasesweep-shift-"))
            real_store, real_anc = _core_store.STORE, _anc.FILE
            try:
                shutil.copytree(src_store, R_ / "store", ignore=shutil.ignore_patterns(".git", "*.tmp", ".*"))
                _core_store.STORE = R_ / "store"; _anc.FILE = R_ / "store/anchors.json"
                items0 = SP.load_dir(R_ / "store")
                opens = sorted((g for g, it in items0.items() if it.get("status") == "open"), key=SP.num)
                with frozen(t):
                    with fields_only():
                        d0 = {g: SP.display_of(server, items0[g], g) for g in opens}      # what the fields give at this clock, before the sweep
                    first_ = stamp_svc._phase_sweep()
                    items1 = SP.load_dir(R_ / "store")
                    d1 = {g: SP.display_of(server, items1[g], g) for g in opens}
                    derived = {g: stamp_svc._stamp_values(g, _service_store._load(g)) for g in opens}
                stamped_total += len(first_)
                check(f"9 {label} {name}: after one sweep every open item ({len(opens)}) stores the pair derived now", all((items1[g]["metadata"].get("phase") or "", items1[g]["metadata"].get("waits_on") or "") == derived[g] for g in opens), [g for g in opens if (items1[g]["metadata"].get("phase") or "", items1[g]["metadata"].get("waits_on") or "") != derived[g]][:5])
                check(f"9 {label} {name}: …only the two keys changed, on the items stamped alone, and no closed item was touched", SP.files_outside(items0, items1) == [] and all(items0[g] == items1[g] for g in items0 if g not in opens) and sorted(first_) == sorted(g for g in opens if SP.pair(items0[g]) != SP.pair(items1[g])), (SP.files_outside(items0, items1)[:5], first_[:5]))
                check(f"9 {label} {name}: …the displayed output (state, kind, list word, model line, get's text, the brief's block) after it is byte-equal to what the fields gave before it", d0 == d1, [g for g in opens if d0[g] != d1[g]][:5])
                ms = {p: p.stat().st_mtime_ns for p in (R_ / "store").rglob("*.json")}
                with frozen(t):
                    again = stamp_svc._phase_sweep()
                check(f"9 {label} {name}: …and a second sweep writes nothing (mtimes equal)", again == [] and ms == {p: p.stat().st_mtime_ns for p in (R_ / "store").rglob("*.json")}, again)
            finally:
                _core_store.STORE, _anc.FILE = real_store, real_anc
                shutil.rmtree(R_, ignore_errors=True)
        return stamped_total

    n_fix = shift_proof("fixture", T / "store", TL)
    print(f"fixture shifts: {n_fix} stamps over six clocks")
    check("9 the fixture clocks crossed edges: at least the four items above (and g70 at +40 days) were restamped", n_fix >= 5, n_fix)
    src = pathlib.Path(os.environ.get("PHASE_REPLAY_STORE") or "/nonexistent").expanduser()
    if src.is_dir() and any(q.is_dir() and len(q.name) == 1 for q in src.iterdir()):
        n_live = shift_proof("live copy", src, time.time())
        print(f"live copy shifts: {n_live} stamps over six clocks")
    else:
        print("replay: skipped (PHASE_REPLAY_STORE names no store here)")
    return ran, fails



# ================================================================ part stored_pair
def part_stored_pair():
    import collections, contextlib, copy, datetime as dt, io, json, logging, os, pathlib, re, shutil, sys, time, zoneinfo
    import _scratch, _instance
    tmp, T = _boot("storedpair-", anchors=json.dumps({"projects/alpha": [{"url": "https://example.invalid/x/9", "items": ["g52"], "added": 1, "by": "t"}]}),
                   base=pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
    ran, fails, check = _checker()

    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.core import config; from stackshot.model import model as _model; from stackshot.tools import stamp_phase as SP; from stackshot.web import render as root_render
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import stamp as stamp_svc
    from stackshot.service import agents as _agents
    from stackshot.service import item_read as _item_read
    from stackshot.anchors import anchors as _anc
    from stackshot.service import store as _service_store
    from stackshot.waits import watchers as _watch
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import brief as _wt_brief
    from stackshot.service import telling
    from stackshot.core import store as _core_store
    from stackshot.web.ui import render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    telling.front_sender = lambda who: False
    (T / "state/waiting.json").write_text(json.dumps({"baseline": time.time() - 100 * 86400, "seen": {}, "reported": []}))
    MODEL_CFG = dict(guards=True, watchers=True, pause=False, one_mover=True, handoff=True, switchover=False)
    config.CFG.setdefault("model", {}).update(MODEL_CFG)
    ZONE = zoneinfo.ZoneInfo("Asia/Dubai"); H = 3600.0; DAY = 86400.0
    T0 = float(int(time.time() // 60 * 60))
    local = lambda ep: dt.datetime.fromtimestamp(ep, ZONE).strftime("%Y-%m-%dT%H:%M")
    day_of = lambda ep: dt.datetime.fromtimestamp(ep, ZONE).date()
    midnight = lambda d: dt.datetime(d.year, d.month, d.day, tzinfo=ZONE).timestamp()
    frozen = SP.frozen


    @contextlib.contextmanager
    def reading(stored):
        """True: the readers as they are (the stored pair decides). False: every reader works the decision out from the fields alone, as the board did before the pair was stored (model.view patched to the writer's reading)."""
        real = _model.view
        if not stored:
            _model.view = lambda item, mod, now=None, after_open=None, check=True: _model._shown(item, mod, now, after_open)
        try:
            yield
        finally:
            _model.view = real

    def put(i, status="open", **meta):
        base = {"owner": U["home-front"], "project": "projects/alpha", "next": "team-back: do the thing"}; base.update(meta)
        su = T0 - 10 * DAY
        (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su, "metadata": base}, ensure_ascii=False, indent=1))
    def raw(i): return json.loads((T / f"store/g/{i}.json").read_text())

    # ---- the fixture: every kind of wait and of alive, the three ways a doing item reads as waiting (each with an edge), stamped by one sweep; then items an older writer or a stale value left
    D3 = day_of(T0) + dt.timedelta(days=3); MID3 = midnight(D3)
    BASIS = {"text": "the subscription renews on 2099-01-20", "wake": local(T0 + 3 * H), "by": BACK, "at": T0}
    NEXT_FAR = "team-back: check the build later and report back to the owner"
    put(1, needs=[BACK], state="doing", hold=True, wake=local(T0 + 3 * H))                                                  # held, a wake: alive again an hour-ish before it
    put(2, needs=[BACK], state="doing", wake=local(T0 + 3 * H), wait_basis=BASIS, next=NEXT_FAR)                            # a wait_basis wake
    put(3, needs=[BACK], state="doing", wake=local(MID3 + 12 * H), next=f"team-back: after {D3.isoformat()} run the check")  # a dated step: alive at ZONE midnight of the day
    put(4, needs=[BACK], state="doing", hold=True, wake=local(T0 + 90 * DAY))                                                # held far out
    put(10, needs=[BACK], state="doing"); put(11, needs=["decision", BACK], state="your-call", ask="Decide: ship it · Recommend: ship it · Stakes: a week · By: no date")
    put(12, needs=[BACK], state="parked", hold=True, wake=local(T0 + 20 * DAY), cap_ok={"wake": local(T0 + 20 * DAY), "by": "the owner", "quote": "park it until then"})
    put(13, needs=[BACK], wait_kind="relay", wait_event="Acme's reply", ask_by=day_of(T0 + 9 * DAY).isoformat())
    put(14, needs=[BACK], state="verifying", proof="the run lands", end=day_of(T0 + 30 * DAY).isoformat())
    put(15, needs=["external"], state="outside", party="Acme legal", chase=day_of(T0 + 5 * DAY).isoformat())             # a relay
    put(16, needs=["external"], state="outside", party="Acme legal", chase=day_of(T0 + 5 * DAY).isoformat(), wait_anchor="https://example.invalid/x/1")   # an anchor
    put(17, needs=[BACK], state="your-step", step="Run the thing once", mover=OWN, next=f"{OWN}: run the thing once")
    put(18, needs=[BACK], wait_kind="item", after=["g30"]); put(19, needs=[BACK], wait_kind="anchor", wait_anchor="https://example.invalid/x/2", wait_event="a reply", ask_by=day_of(T0 + 9 * DAY).isoformat())
    put(20, needs=[BACK], wait_kind="event", wait_event="recycle", ask_by=day_of(T0 + 9 * DAY).isoformat()); put(21, needs=[BACK], wait_kind="time", wake=local(T0 + 9 * DAY))
    put(22, needs=[BACK], state="doing", wake=local(T0 + 1800))                                                              # a near wake: a reminder, alive
    put(30, needs=[BACK], state="doing"); put(31, needs=[BACK], after=["g30"])                                             # blocked by the view alone: no stored state, an open after link
    put(32, needs=[BACK], state="doing", next="team-back: wait for board#1, then board#10 and board#31 and board#99 and board#40")      # the lines `named in next:` shows
    put(52, needs=["external"], state="outside", party="Acme legal", chase=day_of(T0 + 5 * DAY).isoformat())              # an anchor is scoped to it in anchors.json: an anchor wait with no wait_anchor
    put(40, status="completed", needs=[BACK], state="doing", outcome="done"); put(41, status="completed", needs=[BACK], state="doing", outcome="done", phase="waiting", waits_on="time")
    with contextlib.redirect_stderr(io.StringIO()), frozen(T0):
        stamp_svc._phase_sweep()
    # items nobody stamped, and values that are wrong or half there: the fields must win
    put(42, needs=[BACK], state="doing", hold=True, wake=local(T0 + 5 * DAY))                                                # never stamped, a view-only wait
    put(43, needs=[BACK], state="doing", phase="waiting", waits_on="time")                                                 # stored waiting, the fields alive
    put(44, needs=[BACK], wait_kind="relay", wait_event="Acme", ask_by=day_of(T0 + 9 * DAY).isoformat(), phase="alive")    # stored alive, the fields waiting
    put(45, needs=[BACK], wait_kind="relay", wait_event="Acme", ask_by=day_of(T0 + 9 * DAY).isoformat(), phase="waiting")  # a phase with no waits_on
    put(46, needs=[BACK], wait_kind="relay", wait_event="Acme", ask_by=day_of(T0 + 9 * DAY).isoformat(), phase="waiting", waits_on="time")      # the wrong kind
    put(47, needs=[BACK], state="doing", phase="sleeping", waits_on="soon")                                                # values that are not a phase
    put(48, needs=[BACK], state="doing", hold=True, wake=local(T0 + 5 * DAY), phase="alive")                                 # stored alive, the fields now make it a held wait
    put(49, needs=["decision", BACK], state="your-call", ask="Decide: ship it · Recommend: ship it · Stakes: a week · By: no date", phase="waiting", waits_on="time")   # a non-doing item stored waiting
    put(50, needs=[BACK], state="doing", phase="waiting", waits_on="item")                                                 # an `after` item that has closed: stored waiting on an item, the fields alive
    STORE = T / "store"


    # ---- the surfaces: everything a reader of the model shows, keyed by what it is
    def surfaces(store, t, on):
        """The output of every reader of model.view for the store at `store`, the clock held at `t`, the decision read from the stored pair (`on`) or from the fields alone: {surface: text}."""
        out = {}
        with frozen(t), reading(on):
            items = SP.load_dir(store); opens = sorted((g for g, it in items.items() if it.get("status") == "open"), key=SP.num)
            ctx = _agents._WaitCtx(t)
            for g in opens:
                it = items[g]; probe = dict(it, gid=g)
                out[f"display {g}"] = json.dumps(SP.display_of(server, it, g, stored=on), sort_keys=True, ensure_ascii=False)
                out[f"named {g}"] = "\n".join(_get_tool._next_names_lines(probe))
                out[f"wire {g}"] = json.dumps([client_reads_svc._item_list(probe), client_reads_svc._basis_wait_of(probe), client_reads_svc._wait_fields(g, it, ctx)], sort_keys=True, default=str)
            for k in ("team-back", "home-front", "home-other", "home-owner", OWN):
                out[f"items? {k}"] = client_reads_svc._client_items(k)[2]
            out["world"] = _wt_brief._world_waits_text()
            now = dt.datetime.fromtimestamp(t, ZONE)
            ub = ui_render.Board(str(store), now=now)
            out["home"] = ub.html(); out["projects"] = ub.projects_html(); out["board.md"] = ub.markdown()
            out["kinds"] = json.dumps({r["gid"]: ub.state_kind(r) for r in ub.rows if r.get("status") == "open"}, sort_keys=True, default=str)
            for g in opens:
                out[f"page {g}"] = ub.item_html(g)
            out["old board.md"] = root_render.Board(str(store), now=now).markdown()
        return out
    def differ(a, b, skip=()): return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k) and not any(k.endswith(" " + s) for s in skip))
    def hashes(store): return {str(p): p.read_bytes() for p in pathlib.Path(store).rglob("*.json")}
    def counts(store, t, on):
        with frozen(t), reading(on):
            items = SP.load_dir(store)
            c = collections.Counter(); w = {}
            for g, it in items.items():
                if it.get("status") != "open": continue
                m = _model.view(dict(it, gid=g), _item_read._model_of(dict(it, gid=g)), after_open=lambda i_: _item_read._after_open(i_.get("metadata") or {}), check=False)
                c[_model.shown_pair(m)] += 1; w[g] = bool(_watch.watches(it))
            return dict(c), w
    def with_store(src, fn):
        """fn(path) on a private copy of `src`, the server pointed at it and removed after, whatever happens."""
        R_ = pathlib.Path(_scratch.mkdtemp(prefix="storedpair-copy-")); real, anc = _core_store.STORE, _anc.FILE
        try:
            shutil.copytree(src, R_ / "store", ignore=shutil.ignore_patterns(".git", "*.tmp", ".*"))
            _core_store.STORE = R_ / "store"; _anc.FILE = R_ / "store/anchors.json"
            return fn(R_ / "store")
        finally:
            _core_store.STORE, _anc.FILE = real, anc
            shutil.rmtree(R_, ignore_errors=True)
    def counters(): return _model.UNSTAMPED["count"]
    def quietly(fn, *a):
        with contextlib.redirect_stderr(io.StringIO()):
            return fn(*a)


    # ---- 1. no switch, no counters of the old reading
    src_toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    check("1 [model] read_stored, read_stored(), _read_stored, check_stored, DISAGREEMENTS and STALE_AT_EDGE are gone from model.py", not any(hasattr(_model, n) for n in ("read_stored", "_read_stored", "check_stored", "DISAGREEMENTS", "STALE_AT_EDGE", "stored_wait_kind")), None)
    check("1 …the example config has no read_stored key", "read_stored" not in src_toml, None)
    st = stamp_svc._phase_sweep_status()
    check("1 …/audit/status phase_sweep counts unstamped reads and no longer the display's disagreements or stale-at-edge reads", "unstamped_reads" in st and "model_disagreements" not in st and "stale_at_edge" not in st, sorted(st))


    # ---- 2. a swept store: the stored pair and the fields give the same output on every surface
    def swept_at(src, t, fn):
        """A private copy of `src` swept at the clock t, then fn(store, done, derived, items, opens) where derived = {gid: the pair the fields give at t}."""
        def go(store):
            with contextlib.redirect_stderr(io.StringIO()), frozen(t): done = stamp_svc._phase_sweep()
            items = SP.load_dir(store); opens = [g for g, it in items.items() if it.get("status") == "open"]
            with frozen(t): derived = {g: stamp_svc._stamp_values(g, items[g]) for g in opens}
            return fn(store, done, derived, items, opens)
        return with_store(src, go)
    def stored_equals_derived(items, derived, opens): return all((items[g]["metadata"].get("phase") or "", items[g]["metadata"].get("waits_on") or "") == derived[g] for g in opens)
    def both(store, t):
        """(the surfaces read from the stored pair, the surfaces read from the fields alone, the unstamped reads the first counted)."""
        u0 = counters(); a = quietly(surfaces, store, t, True); u1 = counters(); b = quietly(surfaces, store, t, False)
        return a, b, u1 - u0
    def at_now(store, done, derived, items, opens):
        a, b, unstamped = both(store, T0)
        return a, b, unstamped, done, stored_equals_derived(items, derived, opens)
    SA, SB, unst, done, ok = swept_at(STORE, T0, at_now)
    check("2 after a sweep at the clock now every open item stores the pair the fields give now (the wrong ones g43 to g50 included)", ok and {"g43", "g44", "g45", "g46", "g47", "g48", "g49", "g50"} <= set(done), done)
    check(f"2 {len(SA)} surfaces over {len([k for k in SA if k.startswith('display ')])} open items: the stored pair and the fields alone are byte-equal on every one", not differ(SA, SB), differ(SA, SB)[:6])
    check("2 …and reading a swept store counts no unstamped read", unst == 0, unst)
    def counts_swept(src, t, on): return swept_at(src, t, lambda store, *_r: counts(store, t, on))
    (cc0, ww0), (cc1, ww1) = counts_swept(STORE, T0, False), counts_swept(STORE, T0, True)
    check("2 …the counts by (phase, kind) and the watched map are equal", cc0 == cc1 and ww0 == ww1 and len(cc1) >= 4, (cc0, cc1))
    H0 = hashes(STORE)
    quietly(surfaces, STORE, T0, True)
    check("2 …reading writes nothing (store bytes equal)", hashes(STORE) == H0, None)


    # ---- 3. the stored pair decides, even where the fields disagree; a missing or half-stored pair is read from the fields and counted; one sweep restamps them all
    def one_read(g, stored, t=T0):
        """(list word, unstamped reads counted, the shown (phase, kind)) for one read of item g at clock t, the decision from the stored pair (stored) or the fields alone."""
        with frozen(t), reading(stored):
            u0 = counters(); it = _service_store._load(g); w = quietly(client_reads_svc._item_list, it); u1 = counters()
            m = _model.view(dict(it, gid=g), _item_read._model_of(dict(it, gid=g)), t, lambda i_: _item_read._after_open(i_.get("metadata") or {}), check=True)
        return w, u1 - u0, _model.shown_pair(m)
    W = {g: (one_read(g, True), one_read(g, False)) for g in ("g43", "g44", "g45", "g46", "g47", "g48", "g49", "g50")}
    for g, what, stored_word, field_word in (("g43", "a plain doing item stored waiting on a time", "waiting", "agents"), ("g44", "a relay wait stored alive", "agents", "waiting"),
                                             ("g48", "a held doing item stored alive", "agents", "waiting"), ("g49", "an item of his stored waiting on a time", "waiting", None),
                                             ("g50", "a doing item stored waiting on an item whose links have closed", "waiting", "agents")):
        (ws, us, ps), (wf, uf, pf) = W[g]
        check(f"3 {what} ({g}): the stored pair decides ({stored_word}), the fields alone give another reading, and nothing is counted", ws == stored_word and (field_word is None or wf == field_word) and us == 0 and ps != pf, W[g])
    (ws, us, ps), (wf, uf, pf) = W["g46"]
    check("3 a relay wait stored with the wrong kind (g46, waits_on time): the stored kind is the one shown", ps == ("waiting", "time") and pf == ("waiting", "relay") and us == 0, W["g46"])
    for g, what in (("g45", "a phase waiting with no waits_on"), ("g47", "values that are not a phase")):
        (ws, us, ps), (wf, uf, pf) = W[g]
        check(f"3 {what} ({g}) is read as the writer would store it and counted as an unstamped read", ws == wf and ps == pf and us == 1, W[g])
    ws, us, ps = one_read("g42", True)
    check("3 an item never stamped (g42, held with a far wake) is read as the writer would store it, waiting on a time, and counted", ps == ("waiting", "time") and us == 1, (ws, us, ps))
    def restamp(store, done, derived, items, opens):
        a, b, unstamped = both(store, T0)
        return done, stored_equals_derived(items, derived, opens), differ(a, b), unstamped
    done3, ok3, bad3, unst3 = swept_at(STORE, T0, restamp)
    check("3 one sweep restamps all of them to the fields' reading: the surfaces equal the fields' and no read is unstamped", ok3 and not bad3 and unst3 == 0 and {"g42", "g43", "g44", "g45", "g46", "g47", "g48", "g49", "g50"} <= set(done3), (done3, bad3[:4], unst3))


    def anchored_pair(store, t):
        with frozen(t):
            ub = ui_render.Board(str(store), now=dt.datetime.fromtimestamp(t, ZONE)); items = SP.load_dir(store); rows = []
            for g, it in sorted(items.items()):
                if it.get("status") != "open" or (it.get("metadata") or {}).get("wait_kind") or (it.get("metadata") or {}).get("state") != "outside": continue
                r = next(r for r in ub.rows if r["gid"] == g)
                rows.append((g, ub.mod_of(r).wait.kind, _item_read._model_of(dict(it, gid=g)).wait.kind, _model.stored_waits_on(it)))
            return rows


    # ---- 4. time travel: the same store at six later clocks
    nxt_mid = midnight(day_of(T0 + 60) + dt.timedelta(days=1)) + 60
    SHIFTS = (("+30 min", T0 + 1800), ("+1 h", T0 + H), ("+6 h", T0 + 6 * H), ("next ZONE midnight", nxt_mid), ("+3 days", T0 + 3 * DAY), ("+40 days", T0 + 40 * DAY))
    def shift_proof(label, src, shifts):
        """Each clock: with a sweep at the clock the stored pair and the fields give the same output on every surface and every pair stored is the one the fields give; without a sweep reading writes nothing."""
        for name, t in shifts:
            def go(store, done, derived, items, opens, t=t):
                a, b, unstamped = both(store, t)
                return done, stored_equals_derived(items, derived, opens), differ(a, b), unstamped
            done_, ok_, bad_, unst_ = swept_at(src, t, go)
            check(f"4 {label} {name}, swept: every open item stores the pair the fields give at that clock, and the stored pair and the fields are byte-equal on every surface ({len(done_)} restamped)", ok_ and not bad_ and unst_ == 0, (ok_, bad_[:5], unst_))
            def nosweep(store, t=t):
                h0 = hashes(store); quietly(surfaces, store, t, True)
                return hashes(store) == h0
            check(f"4 {label} {name}, no sweep: reading the stored pairs writes nothing", with_store(src, nosweep), None)
    shift_proof("fixture", STORE, SHIFTS)
    # a pair the clock has outdated decides until the sweep restamps it (at most a minute): g1 is held with a wake 3 h out, stamped waiting; 6 h on the fields say alive
    w_old, _u, p_old = one_read("g1", True, T0 + 6 * H); w_fld, _u2, p_fld = one_read("g1", False, T0 + 6 * H)
    check("4 a dated wait the clock has outdated (g1, six hours on) lists as waiting on its stored pair until the sweep, and as the fields give it (agents) after it", w_old == "waiting" and p_old == ("waiting", "time") and w_fld == "agents" and p_fld == ("alive", ""), (w_old, p_old, w_fld, p_fld))
    def after_sweep(store, done, derived, items, opens):
        with frozen(T0 + 6 * H): return quietly(client_reads_svc._item_list, _service_store._load("g1")), "g1" in done
    check("4 …and one sweep at that clock stamps it alive", swept_at(STORE, T0 + 6 * H, after_sweep) == ("agents", True), None)
    src = pathlib.Path(os.environ.get("PHASE_REPLAY_STORE") or "/nonexistent").expanduser()
    if src.is_dir() and any(q.is_dir() and len(q.name) == 1 for q in src.iterdir()):
        shift_proof("live copy", src, tuple((n, time.time() + (t - T0)) for n, t in SHIFTS[:3]) + tuple((n, t - T0 + time.time()) for n, t in SHIFTS[3:]))
        live_items = SP.load_dir(src); n_open = sum(1 for it in live_items.values() if it.get("status") == "open")
        print(f"live copy: {n_open} open items read at six later clocks, swept, the stored pair against the fields")
    else:
        print("replay: skipped (PHASE_REPLAY_STORE names no store here)")

    # ---- 5. anchored: the item page's reading and the server's agree, for each outside item with no wait_kind
    rows = anchored_pair(STORE, T0)
    check("5 each outside item with no wait_kind is read as the same kind by the home page, the server and the stored pair (g52 an anchor, the others relays)",
          rows and all(a == b == c for _g, a, b, c in rows) and dict((g, a) for g, a, *_ in rows).get("g52") == "anchor", rows)

    # ---- 6. mutations: the checks above must fail for a reader that is wrong
    real_view = _model.view
    def fields_reader(item, mod, now=None, after_open=None, check=True):
        """A reader that works the decision out from the fields and ignores the stored pair (the old reading)."""
        return _model._shown(item, mod, now, after_open)
    def kindless(item, mod, now=None, after_open=None, check=True):
        """A reader that takes the stored waiting but the fields' kind."""
        out = real_view(item, mod, now, after_open, check)
        if check and out.state == _model.WAITING and out.wait is not None:
            f = _model._shown(item, mod, now, after_open)
            if f.state == _model.WAITING and f.wait is not None:
                return f
        return out
    _model.view = fields_reader
    try:
        wm = {g: one_read(g, True)[0] for g in ("g43", "g44", "g48", "g50")}
    finally:
        _model.view = real_view
    check("6 mutation: a reader that works the decision out from the fields is caught (g43, g44, g48 and g50 list as the fields give them)", wm == {"g43": "agents", "g44": "waiting", "g48": "waiting", "g50": "agents"} and wm != {g: W[g][0][0] for g in wm}, wm)
    _model.view = kindless
    try:
        pk = one_read("g46", True)[2]
    finally:
        _model.view = real_view
    check("6 mutation: a reader that takes the stored waiting but the fields' kind is caught (g46 shows relay, not time)", pk == ("waiting", "relay") and one_read("g46", True)[2] == ("waiting", "time"), pk)
    return ran, fails



PARTS = {"stamp": part_stamp, "phase": part_phase, "phase_sweep": part_phase_sweep, "stored_pair": part_stored_pair}
MARK = "@@stamp part"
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
    print(f"ok: stamp scenario, {total} checks")
