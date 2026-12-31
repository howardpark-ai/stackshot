"""Scenario tests for the client API's reads of a session's or the owner's items, in three parts that each run in a process of their own (the last two formerly the suites client_involved and client_your_move): `items?key=<session>` (part `items`), `involved?key=<session>` (part `involved`) and `your-move` (part `your_move`). Fixture data, no live store, no network. The parts set up their own fleets and boards and change module state of the code under test (the clock, the read caches), so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails. The config and the item writer the parts share are written once below.

Part `items` - Scenario test for `items?key=<session>` of the client API: every live session asks for its list about once a minute, and one answer used to scan the whole board — fixture data, no live store, no network.

Covers: a board of 150 open items and a closed history in 6 projects and 24 sessions (Korean text; closed, held, parked, after, needs and default-mover items) read for every session through the old per-read path and the
shared view, which return the same text for every key (a name, a transcript id, an alias, a cse_ id, an unknown one); 24 reads do one scan (item files opened, one pass) and 24 more open nothing; readers that arrive together
share one scan (and one stat of the store, also while no view can be kept; one that arrives during a scan is answered by the next look; a scan that fails fails those that waited; two callers of different rights each get their own answer); every kind of write between two reads shows in the next read (an item changed in place at the same size, replaced, held, woken, closed, added, removed; the project registry, a session's name, the session
registry, anchors, the config object), a clock past the view's age rebuilds, a file written in the last 200 ms is never kept (a store, fleet or registry file), the answers kept per view are bounded, and the route runs the read off the event loop.
Also: a registry write inside the registry's own one-second look is read as the per-read path reads it, then at the next look; a store reached through a symlinked item file and a symlinked letter folder is stamped by its target; a write
that lands during a scan is seen at the next read; readers of one view build each row once; a session that is a mover only by an alias; and the answers that move with the clock alone (a wait basis, a hold's wake, a dated wait,
the day's end, a session leaving the fleet's grace, a registry file that stops being stood in for, a mover's second item quiet for an hour) are the per-read path's a few seconds past the moment they change; the first four also half a minute and hours past it.
No ask is held by a slow look: past `VIEW_WAIT_S` the kept view answers, however old and saying when its read began (`taken`), while nothing it stands on has changed but item files this process wrote, which are read over it
(with the items that wait on another), each session its own rows, each caller only what it may see. A change by another process, a write that cannot be told, more writes than are read over, a date that came, a failed
look with a view past `VIEW_FAILED_MAX_AGE_S` or nothing kept make the ask wait for the new read: it gets that one, or is told it cannot be read (503), never the old rows or an empty list, and so is every ask past
the `VIEW_WAITERS_MAX` that wait already. The other checks raise the two waits, so that each read is of the board as it is.
The clock the reads go through stands still until the suite moves it, and the mtime of a file that counts as just written is set against that clock: no answer depends on how fast the run is.

Part `involved` - Scenario test for `involved?key=<session>` of the client API: the open items a session is the contact of or an observer on, which `items?key=` (the items a session moves) does not list for it — fixture data, no live store, no network.

Covers: an item matches when the session is its contact, when it is one of its observers and when it is both (one row); an item that names the session in neither, and a closed item that names it in both, are not in the answer; a held item is
there with held true, and an item waiting on another open item too; the row's `list` is each of your-move, agents and waiting (the same word `items` gives for the item, and the Your move group of the home page's own renderer agrees); the
rows come last write first (an item that stores no `updated` by its `state_updated`) and not in the store's order; a session is found as the board finds one for `items?key=`: by its name, its transcript id, its permanent id, an old name (an
alias), whether the item stores a name or an id, and a name is matched whole and as written (a part of it, a longer name and other letter case name nobody); an item queued behind another of its mover reads waiting, and an item stored
held is listed as held; the session roles are built once for a read, with the queue rule on and off, and again at the next read, with the same answer as without that memo; the contact is the live one (a stored contact that is no front agent, and none stored, read as the project's -main agent); the row's fields are those of the `items` row for the same
item under the same names and in the same format; `until` is the day a held item comes back (a parked item, a time wait, a wait on an open item with a backstop day, a doing item waiting for a stated wake), the day the board's own
Waiting row shows, as stored in the instance's time zone, and null for an item that is not held, whatever date it stores, for a held one with no date and when the reading fails (a closed item with a date is not in the answer); `url` as `your-move` gives it, with and without a board address; `observers` are names, in the stored order and without repeats; no cap (more rows than `open-records` gives); an unknown key is
`{"items": []}`; a blank, over-long or multi-line key is 400; the read writes nothing and changes no other read's answer; over HTTP: no token, a wrong token, the token in the query string, a Basic credential and a live caller's pass are 401, the
machine's token is the read's own answer, no-store, answered in a worker thread, a missing key is 400, a read-only standby serves it and a write to it is refused; the 404 list, `client.py` and the contract name the read.

    tests/run-suite client_items            → exit 0 / 1

Every check runs inside a guard: a call that raises is a FAILed check, never an abort of the suite.

Part `your_move` - Scenario test for `your-move` of the client API: the owner's whole Your move group, which a page that lists it all needs (the brief stops at five lines of it, and `items?key=` is one session's items) — fixture data, no live store, no network.

Covers: the read lists every item of the group, more than five, whichever way the owner is its mover (a decision with its ask, a stored mover, an item no session moves or is named on, an item a session created) and nothing of
the other two lists (an item an agent moves, one that waits on a date or on another item, a held one, a closed one); the answer is the home page's own group: the same items in the same order as the
ui renderer's Your move list, and its first five are the brief's five lines; the order is the page's (the longest-his first, items of one age by due date), not newest first; each row's fields (`shown`, `subject`, `url`, `ask`
empty without an open ask, `updated` in epoch seconds with the file's time for an item that stores none, `scope`), a url without the instance's board address; a decision that leaves the group and an item that joins it show at once;
each row's `scope` is the subsection the home page draws that item in, for every way a page gets its scope (its board row's, a sub-page and a hub page included; the key prefix, org, name prefix, tag, record entry and the mark set on
purpose; no project, a bare slug and an unlisted page), on an instance with no [project_scopes] and with a damaged id file, `[scopes]` not read, the id file read once for a read;
an empty group is {"items": [], "group": {...}}; with the queue rule on (which asks for the session roles about each item an agent moves) the roles are built once for a read, and the answer is byte for byte the one without that memo; the group's name (`group`: {"en", "ko"}) is the string table's own Your move heading, as the home page draws it, with no second-language catalog (the English text for both), with an ASCII test locale, with a catalog that lacks the key or refuses its value; over HTTP: no token, a wrong token, the token in the query string, a Basic credential and a live caller's pass are 401, the machine's token is the read's own answer, no-store, answered in a
worker thread, a read-only standby serves it and a write to it is refused; the 404 list and `client.py` name the read.

    tests/run-suite client_items        -> exit 0 / 1"""
import collections, contextlib, datetime as dt, io, json, logging, os, pathlib, re, subprocess, sys, threading, time
import _stored_roles
import _env
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share
def _boot(prefix, tweak=None):
    """A temporary config and store with the owner set, the session registry beside the fleet store, no transcripts of the host, `tweak(toml)` applied before the config is written. Returns (tmp, T)."""
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    if tweak: toml = tweak(toml)
    toml = _env.write(tmp, toml, prefixes=True, transcripts=("no-such-root",), sessions="links")
    for d in ("store/a", "fleet/a", "links/a", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    return tmp, T


def _queued(toml):
    toml, n = re.subn(r"(?m)^queued_behind = false", "queued_behind = true", toml); assert n == 1      # the live instance reads the queue: a mover busy on another item
    return toml


def _reads_kit(T, now0, DAY):
    """The item writer of the reads of one session's or the owner's items: put (an open item aged in days), drop, and D (the date n days on). Returns (put, drop, D)."""
    def put(i, status="open", subject=None, age=3.0, state_age=None, updated=True, **meta):
        rec = {"id": str(i), "subject": subject or f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status,
               "state_updated": now0 - (age if state_age is None else state_age) * DAY, "confirmed": now0 - age * DAY,
               "metadata": {"project": meta.pop("project", "projects/alpha"), **meta}}
        if updated: rec["updated"] = now0 - age * DAY
        (T / f"store/a/{i}.json").write_text(json.dumps(rec, ensure_ascii=False))
    def drop(i): (T / f"store/a/{i}.json").unlink()
    def D(n): return time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY))
    return put, drop, D



# ================================================================ part items
def part_items():
    import json, os, re, sys, pathlib, logging, time, threading, datetime as dt, collections
    tmp, T = _boot("clientitems-", _queued)
    PROJECTS = ("alpha", "beta", "gamma", "delta", "epsilon", "zeta")
    SESS = {}                                                   # name -> transcript id: per project a main, a builder and two more agents
    for pi, pn in enumerate(PROJECTS):
        for ri, role in enumerate(("main", "builder", "front", "other")):
            SESS[f"{pn}-{role}"] = f"{pi:04d}0000-{ri:04d}-4000-8000-000000000001"
    NAMES = list(SESS)
    def write_sessions(newbie=False):
        rows = {u: {"name": n, "machine": "a"} for n, u in SESS.items()}
        if newbie: rows["77770000-0000-4000-8000-000000000001"] = {"name": "newbie-1", "machine": "a"}
        for n in range(40): rows[f"9999{n:04d}-0000-4000-8000-000000000001"] = {"name": f"gone-{n}", "machine": "a", "gone": "2026-01-01T00:00:00Z"}
        (T / "fleet/a/sessions.json").write_text(json.dumps(rows))
    def write_registry(alias=None):
        (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-11-20T00:00:00Z", "sessions": {u: {
            "id": u, "name": n, "aliases": ([alias[1]] if alias and alias[0] == n else []), "project": "", "state": "live", "created": "2026-11-01T00:00:00Z",
            "transcripts": [{"id": u, "machine": "a", "at": "2026-11-01T00:00:00Z", "why": "start"}]} for n, u in SESS.items()}}))
    def page(pn, **over):
        return {"title": pn.title(), "name": pn.title(), "org": "home", "tags": [], "type": "project", "session": f"{pn}-main", "status": "active", "board": [], "board_open": 0,
                "agents": {f"{pn}-main": "the main", f"{pn}-builder": "the builder", f"{pn}-front": "a front", f"{pn}-other": "another"}, "back_agents": {f"{pn}-builder": "the builder"}, **over}
    def write_pages(**over):
        pages = {f"projects/{pn}": page(pn, **over.get(pn, {})) for pn in PROJECTS}
        for n in range(40): pages[f"projects/extra{n}"] = page(f"extra{n}", summary="s" * 400)
        (T / "store/projects.json").write_text(json.dumps({"pages": pages}))
        _stored_roles.backfill((T / "store/projects.json").parent)
    write_sessions(); write_registry(); write_pages()
    for pn in PROJECTS: (T / f"brain/projects/{pn}.md").write_text(f"---\ntitle: {pn.title()}\ndisplay-name: {pn}-main\nagents:\n  {pn}-main: the main\n  {pn}-front: a front\n  {pn}-other: another\n  background:\n    {pn}-builder: the builder\n---\n\n# {pn.title()}\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    now0 = time.time(); DAY = 86400.0
    def D(n): return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=n)).strftime("%Y-%m-%d")
    def put(i, status="open", subject=None, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status,
            "updated": now0 - 3 * DAY, "state_updated": now0 - 3 * DAY, "confirmed": now0 - 3 * DAY, "metadata": {"project": meta.pop("project", "projects/alpha"), **meta}}, ensure_ascii=False))
    KO = ("\ud55c\uae00 \uc81c\ubaa9 \ud56d\ubaa9", "\uc774\uc5b4\uc11c \uc791\uc5c5: \ub2e4\uc74c \ub2e8\uacc4\ub294 \uac80\ud1a0", "\ubcf4\ub958\ub41c \uc77c\uc815", "\uacb0\uc815\uc774 \ud544\uc694\ud55c \uc548\uac74")
    N_OPEN = 150
    for i in range(1, N_OPEN + 1):
        pn = PROJECTS[i % len(PROJECTS)]; prj = f"projects/{pn}"
        a, b = NAMES[(i * 7) % len(NAMES)], NAMES[(i * 11 + 3) % len(NAMES)]
        owner = [SESS[a], a, "cse_e1"][i % 3]; ko = KO[i % len(KO)]; kind = i % 12
        base = dict(project=prj, owner=owner, owner_name=a, next=f"{a}: {ko} {i}")
        if kind == 0: put(i, subject=f"[home] {ko} {i}", project=prj, owner=owner, owner_name=a)                           # no stored mover: the project's default
        elif kind == 1: put(i, subject=f"[home] {ko} {i}", **base, needs=["decision"], then=a)                              # the decision is the person's, and a session takes it after the answer
        elif kind == 2: put(i, subject=f"[home] {ko} {i}", **base, hold=True, mover=a)                                      # held
        elif kind == 3: put(i, subject=f"[home] {ko} {i}", **base, wait_kind="time", wake=D(2 + i % 5), then=b, mover=b)       # parked to a date
        elif kind == 4: put(i, **base, mover=a, after=[f"a{i - 1}"])                                                        # after an open item
        elif kind == 5: put(i, **base, mover=a, after=[f"a{i - 5}"])                                                        # after an item that is open too
        elif kind == 6: put(i, status="completed", **base, mover=a)                                                         # closed
        elif kind == 7: put(i, **base, hold=True, mover=a)                                                                  # held, with no subject of its own
        elif kind == 8: put(i, subject=f"[home] {ko} {i}", project=prj, owner=owner, owner_name=a)
        elif kind == 9: put(i, **base, needs=[a, b], mover=a)                                                               # two sessions in its needs
        elif kind == 10: put(i, **base, mover=b, then=a)
        else: put(i, **base, needs=["external"], mover=a)
    N_FILES = N_OPEN
    for j in range(80):                                                                                                      # the closed history
        N_FILES += 1; put(N_OPEN + 1 + j, status="completed", subject=f"[home] \uc885\ub8cc\ub41c \ud56d\ubaa9 {j}", project=f"projects/{PROJECTS[j % 6]}", owner=NAMES[j % 24], next="x" * 200)
    (T / "store/next-id").write_text("1000")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    _ticks = [0]
    def age(path):
        """A file as an old one: its mtime some seconds back (a distinct time each call), so the view built from it is one that may be kept."""
        _ticks[0] += 1; t = time.time_ns() - 8_000_000_000 - _ticks[0] * 1_000_000
        os.utime(path, ns=(t, t))
    def age_all():
        for root in (T / "store", T / "fleet", T / "links"):
            for p in root.rglob("*.json"): age(p)
    age_all()

    from stackshot.core import members as _members
    from stackshot.web import server
    from stackshot.service import client_reads as cr
    from stackshot.service import update as _update_svc
    from stackshot.service import wakes as wakes_svc
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.core import config as _cfg
    from stackshot.core import store as _store
    from stackshot.fleet import client
    from stackshot.fleet import sessions_registry as _sr
    from stackshot.fleet import liveness as _lvt
    from stackshot.service import audit_ticks as _aud
    from stackshot.web.routes import client_api as _rt_client
    _env.no_publish()

    # the per-read path as it was: one scan of the whole board for each asking session (the text of the function before the shared view)
    OLD_SRC = '''
def old_items(key):
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\\r\\n\\t"):
        return 400, "text/plain", "key = the asking session: its transcript uuid, cse_ id or pane name"
    nm = _anc.names()
    me = {k, _anc.canonical(k, nm)}
    me |= {nm.get(x, "") for x in list(me)}
    me.discard("")
    out = []
    now = time.time()
    ctx = _agents._WaitCtx(now)
    for gid, p in _item_files():
        try:
            with open(p, encoding="utf-8") as f:
                it = json.load(f)
        except Exception:
            continue
        if not isinstance(it, dict):
            continue
        _legacy_needs(it); _ip.read_through(it)
        if it.get("status") != "open":
            continue
        m = it.get("metadata") or {}
        linked = any({ag, _anc.canonical(ag, nm)} & me for ag in _needs_sessions(m))
        mv_, alive_ = _item_read._item_mover_model(dict(it, gid=gid))
        is_mover = bool(alive_ and mv_ and not _members.is_member(mv_) and ({mv_, _anc.canonical(mv_, nm)} & me))
        th_ = _then_label_raw(dict(it, gid=gid))
        is_then = bool(th_ and ({th_, _anc.canonical(th_, nm)} & me))
        if not (is_mover or is_then or linked):
            continue
        try:
            su = float(it.get("state_updated") or 0) or None
        except (TypeError, ValueError):
            su = None
        try:
            up = float(it.get("updated") or 0) or None
        except (TypeError, ValueError):
            up = None
        st_, st_derived = _states.of(it, lambda i_: _item_read._after_open(i_.get("metadata") or {}))
        roles = ([_ROLE_MOVER] if is_mover else []) + ([_ROLE_THEN] if is_then else []) + ([_ROLE_NEEDS] if linked else [])
        out.append({"gid": gid, "shown": _gh.shown(gid), "subject": _tl.bare(it.get("subject")), "needs": _hooks().shown_needs(_needs_of(m)),
                    **({"state": st_, "state_fields": _states.carry_of(it)} if not st_derived else {}),
                    "contact": _contacts._contact_label(dict(it, gid=gid)),
                    "next": str(m.get("next") or ""), "state_updated": su, "confirmed": _hooks().rmod_confirmed_at(it, p),
                    "updated": up, "held": _item_read._is_parked(it) or bool(_item_read._after_open(m)) or _basis_wait_of(dict(it, gid=gid)), "list": _item_list(dict(it, gid=gid)), **_wait_fields(gid, it, ctx),
                    "scope": _anc.item_scope(m),
                    "roles": roles, **({"role": "agent"} if linked else {})})
    return 200, "application/json", json.dumps({"items": out}, ensure_ascii=False)
'''
    from stackshot.core.store import _item_files
    from stackshot.model import item_project as _ip
    from stackshot.service.store import _legacy_needs
    _ns = {**vars(cr), "_item_files": _item_files, "_ip": _ip, "_legacy_needs": _legacy_needs}      # what the per-read path read with
    exec(compile(OLD_SRC, "<the per-read path>", "exec"), _ns); old_items = _ns["old_items"]
    wait_s = cr.VIEW_WAIT_S
    cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0      # the checks up to 7c are of what a view holds: each read waits for the look made after it arrived, however slow the run is
    def reset(): cr._VIEW["v"] = None
    def sans(got):         # an `items` answer without `taken`, which a kept view's answer carries: the rest is the bytes a look's answer would be
        doc = json.loads(got[2]); doc.pop("taken", None)
        return got[0], got[1], json.dumps(doc, ensure_ascii=False)
    def looks_done():      # the thread that looks has nothing left to do
        t = cr._LOOKER["v"]
        if t is not None: t.join(60)
    def get_all(keys): return {k: cr._client_items(k) for k in keys}
    def old_all(keys): return {k: old_items(k) for k in keys}
    NEWBIE = "newbie-1"; NEWBIE_ID = "77770000-0000-4000-8000-000000000001"            # a session the heartbeat will know and the registry never does
    put(903, subject="[home] \uc0c8 \uc138\uc158\uc758 \ud56d\ubaa9", project="projects/alpha", owner=NEWBIE, owner_name=NEWBIE, mover=NEWBIE, next=f"{NEWBIE}: go"); age(T / "store/a/903.json")
    for i, pn in ((904, "alpha"), (905, "beta"), (906, "gamma"), (907, "delta")): put(i, subject=f"[home] \ud3c9\ubc94\ud55c \ud56d\ubaa9 {i}", project=f"projects/{pn}", owner=f"{pn}-main", owner_name=f"{pn}-main", mover=f"{pn}-front", next=f"{pn}-front: go"); age(T / f"store/a/{i}.json")
    put(908, subject="[home] \ubcc4\uba85\uc73c\ub85c \ubd88\ub9ac\ub294 \uc138\uc158\uc758 \ud56d\ubaa9", project="projects/alpha", owner="alpha-main", owner_name="alpha-main", mover="alpha-old", next="alpha-old: go"); age(T / "store/a/908.json")      # its mover is a name that is an alias of alpha-main only once the registry says so
    KEYS = NAMES + [SESS[n] for n in NAMES[::5]] + ["cse_e1", "nobody-at-all", "alpha-old", NEWBIE, NEWBIE_ID]

    opens = []; counting = [False]
    def _hook(ev, args):
        if counting[0] and ev == "open" and isinstance(args[0], (str, bytes)):
            p = os.fsdecode(args[0])
            if re.search(r"/store/[a-z]/\d+\.json$", p): opens.append(p)
    sys.addaudithook(_hook)
    def count(fn):
        opens.clear(); counting[0] = True
        try: r = fn()
        finally: counting[0] = False
        return r, len(opens)

    # ---- the clock: from here to the route's checks `time.time`, `time.time_ns` and `time.monotonic` stand still until the suite moves them, so a view's age, a file's age and the moments a date comes are what a check
    # says they are, however long the reads take (a traced run is several times slower than a plain one)
    _real_clocks = time.time, time.time_ns, time.monotonic
    CLOCK = {"wall_ns": time.time_ns(), "mono": time.monotonic()}
    def at_clock(t): CLOCK["wall_ns"] = int(t * 1e9)                                  # the wall clock alone jumps to `t`
    def pass_time(s): CLOCK["wall_ns"] += int(s * 1e9); CLOCK["mono"] += s            # `s` seconds pass on both clocks
    time.time, time.time_ns, time.monotonic = (lambda: CLOCK["wall_ns"] / 1e9), (lambda: CLOCK["wall_ns"]), (lambda: CLOCK["mono"])
    JUST_NOW_NS = 199_000_000                                                         # the age of a file "just written": inside the 200 ms in which a view built from it is not kept
    def just_written(path):
        """Give a file the mtime of a write `JUST_NOW_NS` before the clock; returns that mtime."""
        t = time.time_ns() - JUST_NOW_NS; os.utime(path, ns=(t, t)); return t
    def newest(): return cr._board_stamp()[1]                                          # the newest mtime of what the view stands on
    age_all(); _sr.reset(); _aud._QUEUE_CACHE.update(at=0.0, map={})                   # nothing the start wrote, or read by the real clock, counts as fresh

    # ---- 1. the same answers as the per-read path, for every key
    reset()
    new1, n_cold = count(lambda: get_all(KEYS)); old1 = old_all(KEYS)
    check("the shared view returns the per-read path's text for every key: 24 session names, 5 transcript ids, a cse_ id, an unknown name and an alias that is not one yet", new1 == old1, [k for k in KEYS if new1[k] != old1[k]])
    rows = {k: json.loads(v[2])["items"] for k, v in new1.items()}
    allrows = [r for v in rows.values() for r in v]
    check("the board is a varied one: most sessions list something, Korean subjects, held and not held", sum(bool(rows[n]) for n in NAMES) >= 18 and any("\ud55c\uae00" in r["subject"] for r in allrows) and {r["held"] for r in allrows} == {True, False},
          (sum(bool(rows[n]) for n in NAMES), {r["held"] for r in allrows}))
    check("…the three lists, each role, an item named in needs and one a person moves", {r["list"] for r in allrows} == {"your-move", "agents", "waiting"} and {x for r in allrows for x in r["roles"]} == {"mover", "then", "needs"}
          and any(r.get("role") == "agent" for r in allrows) and any(r["mover"]["kind"] != "session" for r in allrows), (collections.Counter(r["list"] for r in allrows), collections.Counter(x for r in allrows for x in r["roles"]), {r["mover"]["kind"] for r in allrows}))
    check("the rows are the items of one board: a closed item and a held-by-status item are never a key's row except as held, and the closed one not at all", not any(r["gid"] in ("a6", "a18") for r in allrows) and not any(r["subject"].startswith("[home] \uc885\ub8cc") for r in allrows))
    check("an unknown key and a bad key: the empty list, 400", json.loads(new1["nobody-at-all"][2]) == {"items": []} and cr._client_items("")[0] == 400 and cr._client_items("a\nb")[0] == 400 and cr._client_items("x" * 201)[0] == 400)

    # ---- 2. one scan for the reads of a minute
    reset()
    _, n_a = count(lambda: get_all(NAMES))
    check(f"24 reads of one board open each item file about once, not once per read: {n_a} opens for {N_FILES} files", n_a <= 3 * N_FILES, n_a)
    pass_time(20)                                  # 20 s of the view's 30 pass: it is served at that age, not at the age it was built
    _, n_b = count(lambda: get_all(NAMES))
    check("…and 24 more reads of the unchanged board open no item file", n_b == 0, n_b)
    check("…the answers of the second round are the first round's", get_all(NAMES) == {k: new1[k] for k in NAMES})
    reset()
    _, n_old = count(lambda: old_all(NAMES))
    check("the per-read path opens every item file at each read (what the view saves)", n_old >= 24 * N_FILES, n_old)

    # ---- 3. readers that arrive together share one scan
    reset(); res = {}; errs = []
    def reader(k):
        try: res[k] = cr._client_items(k)
        except Exception as e: errs.append(repr(e))
    ths = [threading.Thread(target=reader, args=(k,)) for k in NAMES]
    def burst():
        for t in ths: t.start()
        for t in ths: t.join()
    _, n_c = count(burst)
    check(f"24 readers at once against a cold view: one scan ({n_c} opens), no error, each the answer the sequential read gave", n_c <= 3 * N_FILES and not errs and res == {k: new1[k] for k in NAMES}, (n_c, errs[:2]))

    # ---- 4. every kind of write between two reads shows in the next read
    def settle():
        age_all(); _sr.reset(); reset(); get_all(NAMES)           # the board as a view that may be kept, and kept (the registry looks at its directory again: the files above have new times)
    def item_path(i): return T / f"store/a/{i}.json"
    def jload(i): return json.loads(item_path(i).read_text(encoding="utf-8"))
    def stale_case(name, write, *, same=False, expect_change=True):
        settle()
        before = get_all(KEYS)
        _, n_hit = count(lambda: get_all(KEYS))
        write()
        after, n_after = count(lambda: get_all(KEYS))
        oracle = old_all(KEYS)
        check(f"after {name}: the next read is the per-read path's, for every key", after == oracle, [k for k in KEYS if after[k] != oracle[k]][:3])
        if expect_change:
            check(f"after {name}: it is not the answer before (the write was seen)", after != before, None)
        check(f"before {name}: the reads were served from the kept view (no file opened)", n_hit == 0, n_hit)
        return before, after
    i_front = 904
    def w_same_size():
        d = jload(i_front); d["metadata"]["mover"] = d["metadata"]["mover"].replace("-front", "-other"); item_path(i_front).write_text(json.dumps(d, ensure_ascii=False)); age(item_path(i_front))
    _sz = item_path(i_front).stat().st_size
    b_, a_ = stale_case("an item changed in place to another mover, same size (only its mtime moved)", w_same_size)
    check("…the file's size is what it was: the stamp tells by the mtime", item_path(i_front).stat().st_size == _sz, (_sz, item_path(i_front).stat().st_size))
    def w_size_only():            # another size, the mtime put back to what it was: only the size tells
        m = item_path(906).stat().st_mtime_ns; sz = item_path(906).stat().st_size; d = jload(906); d["metadata"]["mover"] = "gamma-builder"; item_path(906).write_text(json.dumps(d, ensure_ascii=False)); os.utime(item_path(906), ns=(m, m))
        st = item_path(906).stat(); assert st.st_mtime_ns == m and st.st_size != sz, (st.st_mtime_ns == m, st.st_size, sz)
    stale_case("an item rewritten at another size with its mtime put back (only the size moved)", w_size_only)
    def w_inode_only():           # the same size and the same mtime in a new file moved over the old one: only the inode tells
        m = item_path(907).stat().st_mtime_ns; sz = item_path(907).stat().st_size; ino = item_path(907).stat().st_ino
        d = jload(907); d["metadata"]["mover"] = "delta-other"; tmp = T / "store/a/.swap"; tmp.write_text(json.dumps(d, ensure_ascii=False)); os.utime(tmp, ns=(m, m)); os.replace(tmp, item_path(907))
        st = item_path(907).stat(); assert st.st_mtime_ns == m and st.st_size == sz and st.st_ino != ino, (st.st_mtime_ns == m, st.st_size == sz, st.st_ino != ino)
    stale_case("an item replaced by a new file of the same size and mtime (only the inode moved)", w_inode_only)
    def w_replace():
        d = jload(i_front); d["metadata"]["mover"] = "beta-main"; d["metadata"]["next"] = "beta-main: \uc0c8\ub85c\uc6b4 \ub2e8\uacc4 " * 3; _store._write_item(item_path(i_front), d); age(item_path(i_front))
    stale_case("an item replaced by a new file (another mover, a longer next)", w_replace)
    held_i = next(i for i in range(1, N_OPEN + 1) if i % 12 == 10)
    def w_hold():
        mover = jload(held_i)["metadata"]["mover"]
        _update_svc._update(f"a{held_i}", hold=True, recycle=True, sender=mover); age(item_path(held_i))
    stale_case("a hold set through the update", w_hold)
    wake_i = 901
    def put_wake(): put(wake_i, subject="[home] \uae68\uc6b8 \ud56d\ubaa9", project="projects/alpha", owner="alpha-main", owner_name="alpha-main", mover="alpha-main", hold=True, wake=(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).strftime("%Y-%m-%d"), next="alpha-main: wake"); age(item_path(wake_i))
    put_wake()
    def w_wake(): wakes_svc.wake_pass(); age(item_path(wake_i))
    held_before = {r["gid"]: r["held"] for r in json.loads(cr._client_items("alpha-main")[2])["items"]}
    b_, a_ = stale_case("the wake pass released a hold whose date had come", w_wake)
    held_after = {r["gid"]: r["held"] for r in json.loads(a_["alpha-main"][2])["items"]}
    check("…the woken item was held before and is not now", held_before.get(f"a{wake_i}") is True and held_after.get(f"a{wake_i}") is False, (held_before.get(f"a{wake_i}"), held_after.get(f"a{wake_i}")))
    close_i = next(i for i in range(1, N_OPEN + 1) if i % 12 == 10 and i != held_i)
    def w_close():
        d = jload(close_i); d["status"] = "completed"; _store._write_item(item_path(close_i), d); age(item_path(close_i))
    stale_case("an item closed", w_close)
    def w_new():
        put(902, subject="[home] \uc0c8 \ud56d\ubaa9", project="projects/beta", owner="beta-main", owner_name="beta-main", mover="beta-main", next="beta-main: new"); age(item_path(902))
    stale_case("an item added", w_new)
    def w_remove():
        item_path(902).unlink()
    stale_case("an item file removed", w_remove)
    def w_page():
        write_pages(alpha={"back_agents": {"alpha-other": "the other"}}); age(T / "store/projects.json")
    stale_case("the project registry changed (the builder of a project is another session, so the default mover of its items)", w_page)
    def w_names():
        write_sessions(newbie=True); age(T / "fleet/a/sessions.json")
    b_, a_ = stale_case("a session came up in the fleet's sessions file (its name now resolves)", w_names)
    check("…the session asks for the item that names it", json.loads(b_[NEWBIE_ID][2])["items"] == [] and [r["gid"] for r in json.loads(a_[NEWBIE_ID][2])["items"]] == ["a903"], (b_[NEWBIE_ID][2][:100], a_[NEWBIE_ID][2][:100]))
    write_sessions(); age(T / "fleet/a/sessions.json")
    def w_registry():
        write_registry(alias=("alpha-main", "alpha-old")); age(T / "links/a/session-registry.json"); _sr.reset()      # the registry's own look at its directory is trusted for a second
    b_, a_ = stale_case("the session registry gave a session an alias", w_registry)
    check("…the alias asks for the session's list", json.loads(a_["alpha-old"][2])["items"] == json.loads(a_["alpha-main"][2])["items"] and json.loads(a_["alpha-old"][2])["items"] != [], a_["alpha-old"][2][:200])
    def gids(r, k): return [x["gid"] for x in json.loads(r[k][2])["items"]]
    check("…and an item whose mover is stored under the alias is the session's own from then on (the mover's identity is the registry's, not the raw name)", "a908" in gids(a_, "alpha-main") and "a908" not in gids(b_, "alpha-main"), (gids(b_, "alpha-main")[-3:], gids(a_, "alpha-main")[-3:]))
    write_registry(); age(T / "links/a/session-registry.json"); _sr.reset()
    def w_anchor():
        (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://github.com/example-org/stackshot/pull/9", "items": ["a12", "a24", "a36"], "added": time.time(), "by": "alpha-main"}]})); age(T / "store/anchors.json")
    stale_case("the anchors changed (an item now waits on one)", w_anchor, expect_change=False)
    (T / "store/anchors.json").write_text("{}"); age(T / "store/anchors.json")
    def w_cfg():
        c = dict(_cfg.CFG); c["items_api"] = {**(c.get("items_api") or {}), "owner_mover_kind": "owner"}; _cfg.CFG = c
    _cfg_was = _cfg.CFG
    stale_case("the config was reloaded (the word a person's move carries)", w_cfg)
    _cfg.CFG = _cfg_was
    settle()
    v0 = cr._VIEW["v"]; v0.at -= cr._VIEW_TTL + 1
    _, n_ttl = count(lambda: get_all(NAMES))
    check("a view older than its age bound is built again, though no file moved", v0 is not None and n_ttl > 0, n_ttl)
    settle(); cr._VIEW["v"].at += 3600
    _, n_fut = count(lambda: get_all(NAMES))
    check("…and a view stamped in the future (a clock that went back) is built again", n_fut > 0, n_fut)

    # ---- 5. a file written a moment ago is never kept
    reset()
    i5 = 905; d = jload(i5); mv = d["metadata"]["mover"]
    swap = lambda m: m.replace("-front", "-other") if m.endswith("-front") else m.replace("-other", "-front")
    item_path(i5).write_text(json.dumps(d, ensure_ascii=False)); t0 = just_written(item_path(i5)); ino0 = item_path(i5).stat().st_ino
    fresh5 = newest() == t0
    r1 = get_all(KEYS[:1] + ["beta-front", "beta-other"])      # inside the window
    d["metadata"]["mover"] = swap(mv); item_path(i5).write_text(json.dumps(d, ensure_ascii=False)); os.utime(item_path(i5), ns=(t0, t0))      # the same size, the same inode and the same mtime as at the read before
    st5 = item_path(i5).stat()
    r2 = get_all(KEYS[:1] + ["beta-front", "beta-other"])
    check("a file read within 200 ms of its write is rewritten at the same size, inode and mtime: the next read sees it (a view built from a fresh file is not kept)",
          fresh5 and st5.st_mtime_ns == t0 and st5.st_ino == ino0 and r2 == old_all(KEYS[:1] + ["beta-front", "beta-other"]) and r1 != r2, (fresh5, st5.st_mtime_ns == t0, r1 != r2, mv, swap(mv)))
    check("…while a view of files older than that is kept", (settle(), pass_time(1), count(lambda: get_all(NAMES))[1])[2] == 0)

    # ---- 5b. a registry write inside the registry's own look at its directory
    reg_f = T / "links/a/session-registry.json"
    TRIO = ["alpha-main", "alpha-old", "beta-main"]
    def write_inside_window():
        """The alias written while the session registry still trusts its last look at its directory (a second), and read 0.35 s later without a reset: (that read, the per-read path's, whether both were inside the second, when the registry last looked)."""
        settle(); _sr.reset(); _sr.load(); t0 = time.monotonic()
        write_registry(alias=("alpha-main", "alpha-old")); age(reg_f)
        pass_time(0.35)
        got = get_all(TRIO); orc = old_all(TRIO)
        return got, orc, t0, time.monotonic() - t0 < 0.9
    got_in, orc_in, t_look, inside = write_inside_window()
    check("a registry write inside the registry's own one-second look: the read 0.35 s later is the per-read path's (the alias not seen yet, by either), not the view of a registry newer than the lookups read", inside and got_in == orc_in and "a908" not in gids(got_in, "alpha-main"), (inside, [k for k in TRIO if got_in[k] != orc_in[k]][:3]))
    pass_time(1.1 - (time.monotonic() - t_look))
    got_out = get_all(KEYS); orc_out = old_all(KEYS)
    check("…and at the registry's next look the next read is the per-read path's with the write seen (the alias is the session's, its item is listed), not the view of the old registry kept to its age bound", got_out == orc_out and got_out[TRIO[0]] != got_in[TRIO[0]] and "a908" in gids(got_out, "alpha-main") and gids(got_out, "alpha-old") == gids(got_out, "alpha-main"), ([k for k in KEYS if got_out[k] != orc_out[k]][:3], got_out[TRIO[0]] == got_in[TRIO[0]]))
    write_registry(); age(reg_f); _sr.reset(); settle()

    # ---- 5c. a fleet file or a registry file written a moment ago is never kept either
    settle(); _sr.reset(); t_ = just_written(reg_f); cr._client_items("alpha-main")      # one read, inside the window
    check("a view built while a session registry file is a moment old is not taken to hold", newest() == t_ and not cr._VIEW["v"].settled, (newest(), t_, cr._VIEW["v"].settled))
    settle(); t_ = just_written(T / "fleet/a/machine.json"); cr._client_items("alpha-main")
    check("…nor while a fleet file is", newest() == t_ and not cr._VIEW["v"].settled, (newest(), t_, cr._VIEW["v"].settled))
    settle(); fl = T / "fleet/a/sessions.json"
    write_sessions(newbie=True); just_written(fl); st_a = fl.stat(); reset()
    fresh_fl = newest() == st_a.st_mtime_ns
    r_a = get_all([NEWBIE_ID, "alpha-main"])      # inside the window of the fleet file's write
    d_ = json.loads(fl.read_text()); d_[NEWBIE_ID]["name"] = "newbie-2"; fl.write_text(json.dumps(d_)); os.utime(fl, ns=(st_a.st_mtime_ns, st_a.st_mtime_ns))      # a session renamed in place: the same size, inode and mtime
    st_b = fl.stat()
    r_b = get_all([NEWBIE_ID, "alpha-main"])
    check("a fleet file rewritten in place at the same size, inode and mtime within 200 ms of the read before: the next read sees it", fresh_fl and (st_b.st_mtime_ns, st_b.st_ino, st_b.st_size) == (st_a.st_mtime_ns, st_a.st_ino, st_a.st_size) and r_b == old_all([NEWBIE_ID, "alpha-main"]) and r_a != r_b, (r_a[NEWBIE_ID][2][:80], r_b[NEWBIE_ID][2][:80]))
    write_sessions(); age(fl)

    # ---- 5d. a store reached through links: an item file that is a symlink, and a letter folder that is
    import shutil
    (T / "real").mkdir(); (T / "realb").mkdir()
    def put_to(path, i, **meta):
        put(i, **meta); src = T / f"store/a/{i}.json"; path.write_text(src.read_text(encoding="utf-8"), encoding="utf-8"); src.unlink(); age(path)
    put_to(T / "real/950.json", 950, project="projects/alpha", owner="alpha-main", owner_name="alpha-main", mover="alpha-front", next="alpha-front: go")
    os.symlink("../../real/950.json", T / "store/a/950.json")
    put_to(T / "realb/960.json", 960, project="projects/beta", owner="beta-main", owner_name="beta-main", mover="beta-front", next="beta-front: go")
    os.symlink("../realb", T / "store/b")
    def rewrite_to(path, mover):
        d = json.loads(path.read_text(encoding="utf-8")); d["metadata"]["mover"] = mover; _store._write_item(path, d); age(path)
    try:
        settle(); lnk0 = get_all(KEYS)
        check("a store with a symlinked item file and a symlinked letter folder: both items are read, as the per-read path reads them", gids(lnk0, "alpha-front").count("a950") == 1 and gids(lnk0, "beta-front").count("b960") == 1 and lnk0 == old_all(KEYS), (gids(lnk0, "alpha-front")[-2:], gids(lnk0, "beta-front")[-2:]))
        rewrite_to(T / "real/950.json", "alpha-other"); lnk1 = get_all(KEYS)
        check("…a symlinked item file whose target is rewritten reads as the target: the next read is the per-read path's with the change seen", lnk1 == old_all(KEYS) and lnk1 != lnk0 and "a950" in gids(lnk1, "alpha-other"), (gids(lnk1, "alpha-other")[-2:]))
        settle(); lnk2 = get_all(KEYS)
        rewrite_to(T / "realb/960.json", "beta-other"); lnk3 = get_all(KEYS)
        check("…and an item file inside a symlinked letter folder rewritten: the next read is the per-read path's with the change seen", lnk3 == old_all(KEYS) and lnk3 != lnk2 and "b960" in gids(lnk3, "beta-other"), (gids(lnk3, "beta-other")[-2:]))
    finally:
        os.unlink(T / "store/a/950.json"); os.unlink(T / "store/b"); shutil.rmtree(T / "real"); shutil.rmtree(T / "realb")
    settle()

    # ---- 5e. a view has every row when it is kept: its readers build none
    reset(); built = []; _real_row = cr._item_row
    def counted_row(*a, **k):
        built.append(a[0]); return _real_row(*a, **k)
    res2 = {}; errs2 = []
    def reader2(k):
        try: res2[k] = cr._client_items(k)
        except Exception as e: errs2.append(repr(e))
    age_all(); _sr.reset()
    cr._item_row = counted_row
    try:
        cr._client_items("alpha-main")      # the one read that makes the view
        n_first = len(built)
        ths2 = [threading.Thread(target=reader2, args=(k,)) for k in NAMES for _ in range(2)]
        for t in ths2: t.start()
        for t in ths2: t.join()
    finally: cr._item_row = _real_row
    check("the look builds each item's row once, and 48 readers of the view it kept build none, each answered as the per-read path answers", not errs2 and n_first and len(built) == n_first == len(set(built)) and res2 == old_all(NAMES), (n_first, len(built), len(set(built)), errs2[:2]))

    # ---- 5f. a write that lands during a scan is seen at the next read
    settle(); reset()
    _real_tl = cr._then_label_raw; injected = []
    def tl_inject(item):
        if item.get("gid") == "a907" and not injected:      # an item late in the scan: an earlier item's file is rewritten after the scan has read it
            injected.append(1); d = jload(904); d["metadata"]["mover"] = "gamma-other"; _store._write_item(item_path(904), d); age(item_path(904))
        return _real_tl(item)
    cr._then_label_raw = tl_inject
    try: r_during = {k: cr._client_items(k) for k in ("beta-main",)}      # the one read that builds the view
    finally: cr._then_label_raw = _real_tl
    r_next = get_all(KEYS)
    check("a file rewritten after the scan read it (an old mtime, a new inode): the view built from that scan is not the board of after the write; the next read is the per-read path's, with the write seen", injected and r_next == old_all(KEYS) and "a904" in gids(r_during, "beta-main") and "a904" in gids(r_next, "gamma-other") and "a904" not in gids(r_next, "beta-main"), (bool(injected), gids(r_during, "beta-main")[-3:], gids(r_next, "gamma-other")[-3:]))
    settle()

    # ---- 6. the views are bounded in what they keep
    settle()
    big = {f"key-{n}": cr._client_items(f"key-{n}") for n in range(cr._VIEW_KEYS_MAX + 100)}
    check("the answers one view keeps are bounded; a key beyond the bound is answered, not kept", len(cr._VIEW["v"].bodies) <= cr._VIEW_KEYS_MAX and all(v == (200, "application/json", '{"items": []}') for v in big.values()), len(cr._VIEW["v"].bodies))
    check("one view is kept, not one per stamp", cr._VIEW["v"] is not None and len(cr._VIEW) == 1)

    # ---- 6b. the answers that move with the clock alone: a wait whose end passes, a hold's or a dated wait's wake coming within the hour, a dated step read against today, a session leaving the fleet's grace, a mover's quiet hour
    BASE = time.time()
    tz_ = _cfg.tz()
    def Wm(ep): return dt.datetime.fromtimestamp(ep, tz_).strftime("%Y-%m-%dT%H:%M")
    def day_of(ep): return dt.datetime.fromtimestamp(ep, tz_).date()
    def midnight_after(ep): return dt.datetime.combine(day_of(ep) + dt.timedelta(days=1), dt.time(), tz_).timestamp()
    B = (int(BASE) // 60 + 11) * 60                         # a minute about ten minutes ahead: the end of a wait below (the clock moves there), on a day with hours to spare before its midnight
    while not 1 <= dt.datetime.fromtimestamp(B, tz_).hour < 20: B += 3600
    C, G, M = B + 1200, B + 2400, midnight_after(B)         # the moments a hold's wake comes within the hour, a session leaves the grace, and the day ends
    GHOST_ID = "88880000-0000-4000-8000-000000000001"
    def dep(i, **kw): put(i, project=kw.pop("project", "projects/zeta"), owner="zeta-main", owner_name="zeta-main", **kw); age(item_path(i))
    dep(930, subject="[home] clock one", mover="zeta-main", wake=Wm(B), wait_basis={"text": "a vendor's reply", "by": "zeta-main", "at": 0, "wake": Wm(B)}, next="zeta-main: carry on")        # a doing item whose wake states its reason: a wait until the wake
    dep(931, subject="[home] clock two", mover="zeta-front", hold=True, state="doing", wake=Wm(C + 3600), next="zeta-front: carry on")                                                      # on hold with a wake an hour past C: a wait until it is within the hour of it
    dep(932, subject="[home] clock three", mover="zeta-builder", until=Wm(B), next="zeta-builder: later")                                                                                    # a stored until: a wait on its own, no row says its date
    dep(933, subject="[home] clock four", mover="zeta-other", wake=Wm(C + 3600), next=f"zeta-other: after {day_of(B) + dt.timedelta(days=2)}")                                              # every open step dated for a later day, the wake an hour past C
    dep(934, subject="[home] clock five", mover="beta-front", wait_kind="relay", ask_by=str(day_of(B)), next="beta-front: ask")                                                              # a relay with its ask-by day
    dep(935, subject="[home] clock six", mover="epsilon-other", wake=Wm(M + 12 * 3600), next=f"epsilon-other: after {day_of(B) + dt.timedelta(days=1)}")                                     # dated for the next day: a wait until that day starts
    dep(936, subject="[home] clock seven", mover=GHOST_ID, next="ghost-1: go")                                                                                                                # a mover stored as the id of a session that is gone and leaves the grace at G
    d_ = json.loads((T / "fleet/a/sessions.json").read_text()); d_[GHOST_ID] = {"name": "ghost-1", "machine": "a", "gone": dt.datetime.fromtimestamp(G - _lvt.grace(), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    (T / "fleet/a/sessions.json").write_text(json.dumps(d_)); age(T / "fleet/a/sessions.json")
    X = B + 600                                                              # the moment the queue map is read, below
    def dep_q(i, at): dep(i, project="projects/beta", subject=f"[home] clock queue {i}", mover="qbot-1", next="qbot-1: carry on", last_activity={"at": at, "kind": "step_done", "what": "step 1 done"})
    dep_q(940, X + 25 - 3600); dep_q(941, X - 600)                           # one mover, two items: the first has been quiet for an hour 25 s after X (then it is queued behind the second), the second was active ten minutes before X
    DK = KEYS + ["ghost-1", GHOST_ID, "qbot-1", "zeta-main", "zeta-front", "zeta-other", "zeta-builder", "beta-front", "epsilon-other"]
    def clock_case(name, edge, pasts=(16, 31, 7200), lead=5):
        for past in pasts:
            at_clock(edge - lead); settle(); get_all(DK); before = old_all(DK)       # the view is built a few seconds before the moment
            at_clock(edge + past)
            got = get_all(DK); orc = old_all(DK)
            check(f"{name}: the clock {past} s past the moment, the read is the per-read path's for every key", got == orc, [k for k in DK if got[k] != orc[k]][:4])
            if past == pasts[0]: check(f"…and the moment is a real one ({name}): some answer is not what it was before it", orc != before, None)
    try:
        clock_case("a wait whose reason is stated, at the wake", B)
        clock_case("a hold's and a dated wait's wake coming within the hour", C)
        clock_case("a session leaving the fleet's grace", G)
        for i in range(930, 935): item_path(i).unlink()      # every date of today ends at this moment too (the end of the day is the due instant of each): the day's end is checked on the dated step of the next day alone
        was = {i: item_path(i).read_text(encoding="utf-8") for i in (15, 75, 135)}      # so are the fixture's items that wake tomorrow: moved out for this case, put back after
        for i, t_ in was.items():
            d_ = json.loads(t_); d_["metadata"]["wake"] = str(day_of(B) + dt.timedelta(days=40)); _store._write_item(item_path(i), d_); age(item_path(i))
        try: clock_case("the end of the day", M)
        finally:
            for i, t_ in was.items(): item_path(i).write_text(t_, encoding="utf-8"); age(item_path(i))
        at_clock(X); _aud._QUEUE_CACHE.update(at=0.0, map={}); _aud._queue_map()      # the queue map as it is read at X: nothing queued, kept by its own cache for 30 s
        at_clock(X + 20); settle(); get_all(DK); before_q = old_all(DK)                       # the view is built from that map
        at_clock(X + 35)                                                                       # the map's cache is 35 s old and read again, the view 15 s old: the mover's first item has been quiet for an hour
        got_q = get_all(DK); orc_q = old_all(DK)
        check("a mover's second item quiet for an hour while the view is young: the read is the per-read path's for every key (the queue map the rows read is the map now)", got_q == orc_q, [k for k in DK if got_q[k] != orc_q[k]][:4])
        check("…and the moment is a real one: the item is listed as waiting now, as it was on agent before", orc_q != before_q and any(r["list"] == "waiting" for r in json.loads(orc_q["qbot-1"][2])["items"]), None)
    finally:
        at_clock(BASE); _aud._QUEUE_CACHE.update(at=0.0, map={})
    for i in (935, 936, 940, 941): item_path(i).unlink()
    write_sessions(); age(T / "fleet/a/sessions.json"); settle()

    # a registry file that stops reading (torn, mid-rewrite) is stood in for from its last good read for half an hour from its first failed read, then dropped: the view's own bound is that moment
    write_registry(alias=("alpha-main", "alpha-old")); age(reg_f); settle()
    reg_f.write_text("{torn"); age(reg_f); settle()                  # the first failed read: the alias is still the registry's
    stood_in = "a908" in gids(get_all(["alpha-main"]), "alpha-main")
    pass_time(1780); settle(); get_all(DK); before_t = old_all(DK)       # the view is built 20 s before the registry stops standing in for the file
    pass_time(23)
    got_t = get_all(DK); orc_t = old_all(DK)
    check("a registry file that does not read: 23 s after a view was built, the registry has stopped standing in for its last good read, and the read is the per-read path's for every key", stood_in and got_t == orc_t, (stood_in, [k for k in DK if got_t[k] != orc_t[k]][:4]))
    check("…and the moment is a real one: the alias is the session's before it, not after", "a908" in gids(before_t, "alpha-main") and "a908" not in gids(orc_t, "alpha-main"), (gids(before_t, "alpha-main")[-2:], gids(orc_t, "alpha-main")[-2:]))
    write_registry(); age(reg_f); _sr.reset(); settle()
    time.time, time.time_ns, time.monotonic = _real_clocks      # the event loop below needs clocks that run

    # ---- 7. the route runs the read off the event loop
    from starlette.testclient import TestClient
    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    seen_threads = []; _real = _rt_client._client_get
    def spy(what, params):
        seen_threads.append((what, threading.current_thread().name)); return _real(what, params)
    _rt_client._client_get = spy
    app = server.mcp.http_app()
    try:
        settle()
        with TestClient(app) as c:
            r = c.get("/client/items", params={"key": "alpha-main"}, headers=H)
            r2 = c.get("/client/registry", headers=H)
    finally: _rt_client._client_get = _real
    check("the route answers items with the same text as the read", r.status_code == 200 and r.text == cr._client_items("alpha-main")[2] and r.headers["cache-control"] == "no-store", r.text[:200])
    check("…and runs it in a worker thread, so the pages keep answering during a scan", ("items", ) == tuple(w for w, t in seen_threads if "worker" in t.lower() and w == "items") and r2.status_code == 200, seen_threads)

    # ---- 7a. a slow ask leaves the two slow lines, with the read as a step of its own
    from stackshot.core import timing as _timing
    limit, said = _timing.SLOW_MS, io.StringIO()
    try:
        _timing.SLOW_MS = 0.0
        with contextlib.redirect_stderr(said), TestClient(server.mcp.http_app()) as c:
            c.get("/client/items", params={"key": "alpha-main"}, headers=H); c.get("/client/registry", headers=H)
    finally: _timing.SLOW_MS = limit
    lines = [x for x in said.getvalue().splitlines() if x.startswith(("slow page: ", "slow draw: "))]
    check("a slow /client/items leaves a `slow page` and a `slow draw` line naming it, with the wait for a thread and the read as wall/CPU; another read leaves none",
          len(lines) == 2 and all("page=client_items " in x for x in lines) and re.search(r" client=\d+/\d+ms ", lines[1]) is not None and " queue=" in lines[1], said.getvalue())

    # ---- 7b. asks that arrive together share one look at the store (its stat and, when it changed, one scan), and each caller still gets its own answer
    looks = {"stamps": 0, "scans": 0}; _stamp_real, _pass_real = cr._board_stamp, cr._items_pass
    def counted_stamp(): looks["stamps"] += 1; return _stamp_real()
    gate, inside = threading.Event(), threading.Event(); gate.set()
    def counted_pass(*a):
        looks["scans"] += 1; got = _pass_real(*a); inside.set(); gate.wait(20); return got
    def together(calls, hold=None):
        """The calls, all of them arrived while `hold` (the build lock by default) keeps a look from starting -> their answers in order."""
        out = [None] * len(calls)
        def run(i): out[i] = calls[i]()
        ths_ = [threading.Thread(target=run, args=(i,)) for i in range(len(calls))]
        with cr._VIEW_BUILD:
            for t in ths_: t.start()
            time.sleep(1.0)
        for t in ths_: t.join(30)
        return out
    asks = [lambda k=k: cr._client_items(k) for k in NAMES]
    cr._board_stamp, cr._items_pass = counted_stamp, counted_pass
    try:
        settle(); d = jload(i_front); d["subject"] += " fresh"; item_path(i_front).write_text(json.dumps(d, ensure_ascii=False))
        os.utime(item_path(i_front), ns=(time.time_ns() + 60_000_000_000,) * 2)          # as just written however slow the run is: the view built from it is not kept
        looks.update(stamps=0, scans=0); got = together(asks); n_look = dict(looks)
        check(f"24 asks at once on a board written a moment ago (no view of it holds): one scan and one stat of the store for all, never one each ({n_look})", n_look == {"stamps": 1, "scans": 1}, n_look)
        check("…each answered as the per-read path answers it", got == [old_items(k) for k in NAMES])
        age(item_path(i_front)); settle(); cr._VIEW["v"] = None
        looks.update(stamps=0, scans=0); gate.clear(); inside.clear(); first = []
        t0_ = threading.Thread(target=lambda: first.append(cr._client_items("alpha-main"))); t0_.start(); inside.wait(20)
        d = jload(i_front); d["metadata"]["next"] = "alpha-front: written during the scan"; _store._write_item(item_path(i_front), d); age(item_path(i_front))
        out = [None] * len(NAMES)
        def late(i): out[i] = cr._client_items(NAMES[i])
        ths_ = [threading.Thread(target=late, args=(i,)) for i in range(len(NAMES))]
        for t in ths_: t.start()
        time.sleep(1.0); gate.set(); t0_.join(30)
        for t in ths_: t.join(30)
        n_look = dict(looks)
        mv_ = d["metadata"]["mover"]
        check(f"24 asks that arrive during a scan, after a write: they wait for it, then one look between them all sees the write ({n_look})", n_look == {"stamps": 2, "scans": 2}, n_look)
        check("…and none of them is answered from the scan that began before they asked", out == [old_items(k) for k in NAMES] and mv_ in NAMES and "written during the scan" in out[NAMES.index(mv_)][2], (mv_,))
        def boom(*a): raise OSError("no store")
        settle(); cr._VIEW["v"] = None; cr._items_pass = boom
        unread_ = (503, "text/plain", "the items cannot be read right now")
        check("a scan that fails fails every ask that waited for it, none hangs and none gets an empty board", together([lambda: cr._client_items("alpha-main")] * 6) == [unread_] * 6)
        cr._items_pass = counted_pass
        check("…and the next ask scans again", cr._client_items("alpha-main") == old_items("alpha-main"))
        # two callers of different rights on one look: the board's own machine (board-held) is answered the narrowed rows, another the whole ones
        _cfg_was = _cfg.CFG; c_ = dict(_cfg.CFG)
        c_["vm_github"] = {**(c_.get("vm_github") or {}), "machine": "box-vm"}; c_["web"] = {**(c_.get("web") or {}), "client_api_under_name": True}
        _cfg.CFG = c_
        try:
            HV = {"Authorization": "Bearer " + open(client.mint("box-vm")).read().strip()}
            put(909, subject="[home] write to someone@example.com", project="projects/alpha", owner="alpha-main", owner_name="alpha-main", mover="alpha-main", next="alpha-main: write")
            settle(); app = server.mcp.http_app()
            with TestClient(app) as c:
                def get(h, k): r_ = c.get("/client/items", params={"key": k}, headers=h); return r_.status_code, r_.text
                def alone(h, k): cr._VIEW["v"] = None; return get(h, k)
                keys_ = NAMES[:6]; want = [alone(h, k) for h in (H, HV) for k in keys_]
                check("the two callers are answered differently alone (the narrowing is real)", "someone@example.com" in want[0][1] and "someone@example.com" not in want[6][1] and keys_[0] == "alpha-main", (want[0][1][:200], want[6][1][:200]))
                calls = [lambda h=h, k=k: get(h, k) for h in (H, HV) for k in keys_]
                cr._VIEW["v"] = None; looks.update(scans=0)
                check("asked together, sharing one scan, each caller gets byte for byte what it gets alone", together(calls) == want and looks["scans"] == 1, looks["scans"])
                cr._VIEW["v"] = None
                check("…the board-held caller's scan serving the other too", [get(HV, k) for k in keys_] + [get(H, k) for k in keys_] == want[6:] + want[:6])
            looks_done(); settle(); looks_done(); gate.clear(); age(item_path(909)); _store.wrote(item_path(909)); cr.VIEW_WAIT_S = wait_s      # a write by this process: the view no longer holds, the look for the next one is stuck
            check("answered from the kept view while a look is stuck, each caller still gets only what it may see", [(st_, {n: v for n, v in json.loads(b_).items() if n != "taken"}) for st_, b_ in (get(h, k) for h in (H, HV) for k in keys_)] == [(st_, json.loads(b_)) for st_, b_ in want] and not gate.is_set())
            gate.set(); looks_done(); cr.VIEW_WAIT_S = 60.0
        finally:
            _cfg.CFG = _cfg_was; drop_ = item_path(909); drop_.unlink(missing_ok=True)
    finally:
        gate.set(); cr._board_stamp, cr._items_pass = _stamp_real, _pass_real; cr._VIEW["v"] = None

    # ---- 7c. a slow look holds no ask: the kept view answers while only this process's item writes changed what it stands on; after anything else an ask gets the new read or is told it cannot be read
    gate, inside = threading.Event(), threading.Event(); _pass_real = cr._items_pass; overlay_real = cr._OVERLAY_MAX
    unread_ = (503, "text/plain", "the items cannot be read right now")
    def stuck_pass(*a):
        got = _pass_real(*a); inside.set(); gate.wait(60); return got
    def boom(*a): raise OSError("no store")
    def rename(i, text):
        d = jload(i); d["metadata"]["next"] = text; _store._write_item(item_path(i), d); age(item_path(i))
    def elsewhere(i, text):         # a write by another process: the file alone, nothing tells this process of it
        d = jload(i); d["metadata"]["next"] = text; item_path(i).write_text(json.dumps(d, ensure_ascii=False)); age(item_path(i))
    def timed(k):
        began = time.monotonic(); got = cr._client_items(k)
        return got, time.monotonic() - began
    def move(i, to):
        d = jload(i); d["metadata"]["mover"] = to; _store._write_item(item_path(i), d); age(item_path(i))
    def refused(k):
        got, took = timed(k)
        return got == unread_ and took < 10
    def stuck():
        """A view of the board as it is kept, the next scan stuck until `gate` is set -> (the answers of that board, the view)."""
        gate.set(); looks_done(); cr._items_pass = _pass_real; cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0
        settle(); got = get_all(KEYS); looks_done()
        cr.VIEW_WAIT_S, cr.VIEW_COLD_WAIT_S = wait_s, 0.5
        gate.clear(); inside.clear(); cr._items_pass = stuck_pass
        return got, cr._VIEW["v"]
    def held_in(got, gid): return [x["held"] for x in json.loads(got[2])["items"] if x["gid"] == gid]
    def waiters_reach(free):
        for _ in range(600):
            if cr._WAITERS._value <= free: return True
            time.sleep(0.05)
        return False
    try:
        for i, pn in ((904, "alpha"), (905, "beta"), (906, "gamma"), (907, "delta")): move(i, f"{pn}-front")      # the checks above moved them about
        put(911, subject="[home] waits on another", project="projects/delta", owner="delta-main", owner_name="delta-main", mover="delta-front", after=["a907"], next="delta-front: after it")

        kept, kept_view = stuck(); kept_view.at -= 3600      # past the age a look takes a view to hold: the look scans, though nothing changed
        first, t_first = timed("alpha-main")
        check("nothing changed since the kept view was read: however old, it answers without waiting for the slow look, saying when it was read", inside.wait(20) and sans(first) == kept["alpha-main"] and json.loads(first[2])["taken"] == kept_view.at and t_first < 10, (t_first, first[:2]))
        second, t_second = timed("alpha-main")
        check("…and a second ask while it runs is answered the same way, the look still the only one", sans(second) == kept["alpha-main"] and t_second < 10 and not gate.is_set() and cr._VIEW["v"] is kept_view, t_second)
        check("…each session is answered its own rows from the one kept view", all(sans(timed(k)[0]) == kept[k] for k in NAMES[:6]) and len({kept[k][2] for k in NAMES[:6]}) > 1)
        check("the item that waits on an open one is held in the kept view", held_in(kept["delta-front"], "a911") == [True], held_in(kept["delta-front"], "a911"))
        rename(905, "written by this process during the look")
        over, _t = timed("beta-front")
        check("an item this process wrote after the kept view was read is answered as it is now", sans(over) == old_items("beta-front") and "written by this process during the look" in over[2], over[2][:200])
        move(906, "gamma-other")
        lost, gained = timed("gamma-front")[0], timed("gamma-other")[0]
        check("…one handed to another session leaves the first's list and is in the second's", "a906" not in gids({"k": lost}, "k") and "a906" in gids({"k": gained}, "k") and sans(lost) == old_items("gamma-front") and sans(gained) == old_items("gamma-other"), (gids({"k": lost}, "k")[-3:], gids({"k": gained}, "k")[-3:]))
        d = jload(907); d["status"] = "completed"; _store._write_item(item_path(907), d); age(item_path(907))
        closed = timed("delta-front")[0]
        check("…a closed one is in no list, and the item that waited on it is no longer held", "a907" not in gids({"k": closed}, "k") and held_in(closed, "a911") == [False] and sans(closed) == old_items("delta-front"), (gids({"k": closed}, "k")[-3:], held_in(closed, "a911")))
        cr._OVERLAY_MAX = 2
        check("more writes than are read over the kept view: the ask waits for the look and is told it cannot be read, never the old rows", refused("delta-front"))
        cr._OVERLAY_MAX = overlay_real
        _store.wrote()      # a write that named no file: what to read over the kept view cannot be told
        check("a write that cannot be told: the same", refused("alpha-main"))

        kept, kept_view = stuck(); kept_view.valid_until = time.time() - 1
        check("a date the kept view read has come: it does not answer", refused("alpha-main"))

        kept, kept_view = stuck(); elsewhere(i_front, "written by another process")
        check("another process wrote an item: the kept view, young as it is, does not answer; with the new read stuck the ask is told it cannot be read", refused("alpha-front") and inside.wait(20))
        gate.set(); looks_done(); gate.clear()      # the read the refused ask started goes on behind and ends
        read_behind = cr._VIEW["v"]; read_behind.at -= 3600
        later = timed("alpha-front")[0]
        check("…a later ask, however much later, is answered from that read at once", later[0] == 200 and "written by another process" in later[2] and json.loads(later[2])["taken"] == read_behind.at and not gate.is_set(), later[:2])
        gate.set(); looks_done(); cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0
        check("once the look is done the next read is the per-read path's", get_all(KEYS) == old_all(KEYS))

        kept, kept_view = stuck(); elsewhere(i_front, "written while the ask waits"); cr.VIEW_COLD_WAIT_S = 60.0
        got_ = []
        t_ = threading.Thread(target=lambda: got_.append(cr._client_items("alpha-front"))); t_.start()
        began_ = waiters_reach(cr.VIEW_WAITERS_MAX - 1); gate.set(); t_.join(30)
        check("an ask that waits gets the new read when it ends in time", began_ and got_ == [old_items("alpha-front")] and "written while the ask waits" in got_[0][2], got_[:1])

        kept, kept_view = stuck(); cr._items_pass = boom; cr.VIEW_WAIT_S = 60.0
        kept_view.at -= cr._VIEW_TTL + 1
        young = timed("alpha-main")[0]
        check("a failed look with nothing changed: a view not yet past its greatest age still answers", sans(young) == kept["alpha-main"] and json.loads(young[2])["taken"] == kept_view.at, young[:2])
        kept_view.at -= cr.VIEW_FAILED_MAX_AGE_S
        check("…past it the ask is told it cannot be read: a read that keeps failing does not serve the view for ever", refused("alpha-main"))
        kept_view.at += cr.VIEW_FAILED_MAX_AGE_S
        elsewhere(i_front, "written while the reads fail")
        check("…and after a change by another process even a young view does not answer", refused("alpha-front"))

        gate.set(); looks_done(); cr._VIEW["v"] = None; gate.clear(); cr._items_pass = stuck_pass
        cr.VIEW_WAIT_S, cr.VIEW_COLD_WAIT_S = 0.05, 60.0
        got_ = []
        ths_ = [threading.Thread(target=lambda: got_.append(cr._client_items("alpha-main")[0])) for _ in range(cr.VIEW_WAITERS_MAX)]
        for t_ in ths_: t_.start()
        full_ = waiters_reach(0)
        check("with as many asks waiting as may wait, the next one is told at once that it cannot be read", full_ and refused("alpha-main") and not got_, (full_, got_))
        gate.set()
        for t_ in ths_: t_.join(30)
        check("…and those that waited are all answered", got_ == [200] * cr.VIEW_WAITERS_MAX, got_)

        looks_done(); gate.clear(); cr._VIEW["v"] = None
        cr.VIEW_WAIT_S, cr.VIEW_COLD_WAIT_S = 0.05, 0.1
        check("with nothing kept and a slow look, the ask waits only the cold wait and is told it cannot be read, never answered an empty list", refused("alpha-main"))
        gate.set(); looks_done()
    finally:
        gate.set(); looks_done(); cr._items_pass = _pass_real; cr._OVERLAY_MAX = overlay_real; cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0; cr._VIEW["v"] = None
        item_path(911).unlink(missing_ok=True)

    # ---- 7d. the end-of-turn check tells a server that cannot read the items from one that lists none
    from stackshot.projects import pages as pg
    get_real, local_real = client.get, pg.LOCAL_ONLY
    try:
        pg.LOCAL_ONLY = False
        for status, body, unread in ((503, "the items cannot be read right now", True), (200, '{"items": []}', False)):
            pg.BUSY.clear(); client.get = lambda *a, said=(status, body), **k: said
            due, act = pg.board_due("s", "alpha-main", {}, lambda: {"writes": True, "start": 1})
            check(f"a turn that wrote, items answered {status}: nothing is listed, and it is marked unread only when the server could not read", due == [] and bool(act.get("unread")) is unread, (due, act))
    finally:
        client.get, pg.LOCAL_ONLY = get_real, local_real; pg.BUSY.clear()

    # ---- 8. a store folder that cannot be listed is a failure of the read, never an empty board
    def answer(fn):
        cr._VIEW["v"] = None
        try: return fn()[2][:200]
        except OSError: return "raised"
    real_store = _store.STORE
    try:
        for name, broken in (("missing", T / "no-such-store"), ("a file", T / "store/next-id")):
            _store.STORE = broken
            got = {"items": answer(lambda: cr._client_items("alpha-main")), "involved": answer(lambda: cr._client_involved("alpha-main")), "test-items": answer(cr._client_test_items)}
            check(f"a store that is {name}: items is told it cannot be read, involved and test-items raise, none answers an empty list", got == {"items": "the items cannot be read right now", "involved": "raised", "test-items": "raised"}, got)
    finally:
        _store.STORE = real_store; cr._VIEW["v"] = None
    return ran, fails



# ================================================================ part involved
def part_involved():
    import contextlib, io, json, os, re, sys, pathlib, logging, time, threading
    tmp, T = _boot("clientinvolved-")
    M, A, B, S = "alpha-main", "work-a", "work-b", "swift-jaunty-charm"          # the project's -main agent, two more front agents, a background agent
    SESS = {M: "00000000-0000-4000-8000-000000000001", S: "00000000-0000-4000-8000-000000000002", A: "00000000-0000-4000-8000-000000000003", B: "00000000-0000-4000-8000-000000000004"}
    ALIAS = {B: ["work-b-old"]}                                                                                       # a session that was renamed: its old name is an alias in the registry
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in SESS.items()}))
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-11-20T00:00:00Z", "sessions": {u: {
        "id": u, "name": n, "aliases": ALIAS.get(n, []), "project": "", "state": "live", "created": "2026-11-01T00:00:00Z",
        "transcripts": [{"id": u, "machine": "a", "at": "2026-11-01T00:00:00Z", "why": "start"}]} for n, u in SESS.items()}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": M, "status": "active", "board": [], "board_open": 0,
        "agents": {M: "the main", A: "a front agent", B: "another front agent", S: "the builder"}, "back_agents": {S: "the builder"}}}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    (T / "brain/projects/alpha.md").write_text(f"---\ntitle: Alpha\ndisplay-name: {M}\nagents:\n  {M}: the main\n  {A}: a front agent\n  {B}: another front agent\n  background:\n    {S}: the builder\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("9000"); (T / "store/anchors.json").write_text("{}")
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        """`cond` is a value or a function of no argument: a function that raises is a failed check (a mutant that breaks the read fails here by name, it does not end the suite)."""
        ran.append(name)
        try: ok = bool(cond() if callable(cond) else cond)
        except Exception as e: ok, got = False, f"{type(e).__name__}: {e}"
        if not ok: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)

    from stackshot.anchors import anchors as _anc
    from stackshot.core import config as _cfg
    from stackshot.core import instance as _inst
    from stackshot.core import members as _own_members
    from stackshot.core import passmemo as _passmemo
    from stackshot.core import readonly as _ro
    from stackshot.core import store as _store
    from stackshot.fleet import client
    from stackshot.github import ghsync as _gh
    from stackshot.model import last_activity as _la
    from stackshot.model import model as _model
    from stackshot.projects import projects as _prj
    from stackshot.service import audit_ticks as _audit_ticks
    from stackshot.service import caller_pass as _cp
    from stackshot.service import client_reads as cr
    cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0      # each read of items here is of the board as it is: it waits for the look made after it arrived
    from stackshot.service import item_read as _item_read
    from stackshot.web import home as _home
    from stackshot.web import render as _rmod
    from stackshot.web import server
    from stackshot.web.routes import client_api as _rt_client

    OWNER = _own_members.first_name()
    put, drop, D = _reads_kit(T, now0, DAY)
    shown = lambda n: _gh.shown(f"a{n}")

    put(11, subject="[home] contact only, the owner moves it", age=5, contact=A, mover=OWNER)
    put(12, subject="[home] observer only, a session moves it", age=1, contact=B, observers=[A], mover=S)
    put(13, subject="[home] contact and observer", age=3, contact=A, observers=[A, B], mover=S)
    put(14, subject="[home] names neither of work-a", age=2, contact=B, observers=[B, M], mover=S)
    put(15, subject="[home] closed, names it twice", status="completed", age=2, contact=A, observers=[A], mover=S, outcome="done")
    put(16, subject="[home] held", age=4, contact=A, hold=True, mover=S)
    put(17, subject="[home] waits on a date", age=6, contact=B, observers=[A], wait_kind="time", wake=D(6), mover=S)
    put(18, subject="[home] observer stored as the permanent id, the newest", age=0.5, contact=B, observers=[SESS[A]], mover=S)
    put(19, subject="[home] a stored contact that is no front agent", age=7, contact="ghost-one", mover=S)
    put(20, subject="[home] no contact stored", age=8, mover=OWNER)
    put(21, subject="[home] contact and observer under two names of one session", age=9, contact=B, observers=["work-b-old", B], mover=S)
    put(22, subject="[home] observer under an old name", age=10, contact=M, observers=["work-b-old"], mover=S)
    put(23, subject="[home] a file that stores no update time", age=3, state_age=2.5, updated=False, contact=A, mover=S)
    put(24, subject="[home] waits on an open item", age=4.5, contact=A, mover=S, after=["a11"])
    FOR_A = [18, 12, 23, 13, 16, 24, 11, 17]; FOR_B = {12, 13, 14, 17, 18, 21, 22}; FOR_M = {14, 19, 20, 22}
    FIELDS = ["shown", "subject", "url", "mover", "contact", "observers", "list", "held", "until", "state_updated", "updated", "scope"]

    def inv(key):
        """(status, parsed body) of the read, a raise as (599, its text)."""
        try:
            st, ct, b = cr._client_get("involved", {"key": key})
            return st, (json.loads(b) if ct == "application/json" else b)
        except Exception as e: return 599, f"{type(e).__name__}: {e}"
    class Rows(dict):
        """A row or a field a broken read lacks reads as an empty Rows, so the words a check prints when it fails (built before the check runs) never raise."""
        def __missing__(self, key): return Rows()
    def rows(key): st, j = inv(key); return Rows({x["shown"]: Rows(x) for x in j["items"]}) if st == 200 else Rows()
    def order(key): st, j = inv(key); return [x["shown"] for x in j["items"]] if st == 200 else None
    shown_set = lambda ns: {shown(n) for n in ns}

    # which items
    check("the answer is 200 {items: [...]} and nothing else", lambda: inv(A)[0] == 200 and list(inv(A)[1]) == ["items"] and isinstance(inv(A)[1]["items"], list), inv(A))
    check("a contact match, an observer match and an item that is both are in the answer, the both once", lambda: set(order(A)) == shown_set(FOR_A) and len(order(A)) == len(FOR_A), order(A))
    check("an item that names the session in neither role is not in it", lambda: not (shown_set((14, 19, 20, 21, 22)) & set(order(A))), order(A))
    check("a closed item that names the session as contact and observer is not in it, whichever key asks", lambda: shown(15) not in order(A) and shown(15) not in rows(B) and shown(15) not in rows(M), order(A))
    check("work-b: its contact items, its observer items (by its name and its old name) and the item that names it under both names once", lambda: set(order(B)) == shown_set(FOR_B) and len(order(B)) == len(FOR_B), (order(B), shown_set(FOR_B)))
    check("the project's -main agent: the items with a stored contact that is no front agent and with none (the live contact), a stored contact and an observer", lambda: set(order(M)) == shown_set(FOR_M), (order(M), shown_set(FOR_M)))
    check("…the row of such an item shows the live contact, and the stored one that is no front agent is not matched", lambda: rows(M)[shown(19)]["contact"] == M and rows(M)[shown(20)]["contact"] == M and shown(19) not in rows("ghost-one"), rows(M).get(shown(19)))
    check("a session is found by its transcript id (= its permanent id) as by its name, whether the item stores a name or an id", lambda: order(SESS[A]) == order(A) and shown(18) in order(A) and order(SESS[B]) == order(B), (order(SESS[A]), order(A)))
    check("a renamed session is found under its old name as well (an alias of the registry): the same rows", lambda: order("work-b-old") == order(B), (order("work-b-old"), order(B)))
    check("a key with blanks around it is the key", lambda: order("  " + A + " ") == order(A))

    # order
    check("the rows come last write first: `updated` newest first, an item that stores no `updated` by its `state_updated`", lambda: order(A) == [shown(n) for n in FOR_A], (order(A), [shown(n) for n in FOR_A]))
    check("…which is not the store's order (the ids ascending) and not its reverse", lambda: order(A) != sorted(order(A), key=lambda s: int(re.findall(r"\d+", s)[-1])) and order(A) != sorted(order(A), key=lambda s: -int(re.findall(r"\d+", s)[-1])), order(A))
    check("…the times of the rows are non-increasing", lambda: (lambda ts: ts == sorted(ts, reverse=True))([x["updated"] or x["state_updated"] for x in inv(A)[1]["items"]]))

    # the row
    r = rows(A)
    check("a row has exactly the twelve fields, in this order", lambda: all(list(x) == FIELDS for x in r.values()) and len(r) == len(FOR_A), [list(x) for x in r.values()][:1])
    check("scope is the item's group, from its project (the page is in org home)", lambda: all(x["scope"] == "home" for x in r.values()) and len(r) == len(FOR_A), [x["scope"] for x in r.values()])
    check("shown is the id as a person reads it, subject the item's, its tag hidden", lambda: r[shown(11)]["subject"] == "contact only, the owner moves it" and all(k == x["shown"] for k, x in r.items()), r.get(shown(11)))
    check("contact is the contact's name now, observers the names of the observers: a stored name, a permanent id (as the name in use), an old name (as the current one), once each, in the stored order",
          lambda: r[shown(11)]["contact"] == A and r[shown(11)]["observers"] == [] and r[shown(13)]["observers"] == [A, B] and r[shown(18)]["observers"] == [A] and rows(B)[shown(21)]["observers"] == [B] and rows(B)[shown(22)]["observers"] == [B],
          (r[shown(13)], r[shown(18)], rows(B).get(shown(21))))
    check("held: a parked item and an item that waits on an open item are held; the others are not", lambda: r[shown(16)]["held"] is True and r[shown(24)]["held"] is True and all(r[shown(n)]["held"] is False for n in (11, 12, 13, 18, 23)), {k: x["held"] for k, x in r.items()})
    check("list: the owner's move is your-move, a session's is agents, a wait on a date is waiting", lambda: r[shown(11)]["list"] == "your-move" and r[shown(12)]["list"] == "agents" and r[shown(17)]["list"] == "waiting", {k: x["list"] for k, x in r.items()})
    check("list is never empty and is one of the three words", lambda: all(x["list"] in ("your-move", "agents", "waiting") for x in r.values()) and all(x["list"] in ("your-move", "agents", "waiting") for x in rows(M).values()), {k: x["list"] for k, x in r.items()})
    ym = lambda: {x["shown"] for x in _rmod.your_move(str(_store.STORE))}
    check("the your-move rows are exactly the items of the home page's own Your move group", lambda: {k for k, x in r.items() if x["list"] == "your-move"} == ym() & set(r), (ym(), {k: x["list"] for k, x in r.items()}))
    def items_row(n, key):
        st, ct, b = cr._client_get("items", {"key": key}); return {x["shown"]: x for x in json.loads(b)["items"]}.get(shown(n))
    def same_as_items(n):
        x, y = r.get(shown(n)), items_row(n, S)
        return x is not None and y is not None and all(x[f] == y[f] for f in ("shown", "subject", "contact", "list", "held", "state_updated", "updated"))
    check("an item a session moves reads as `items?key=` gives it, in every field the two share: the same values in the same format", lambda: all(same_as_items(n) for n in (12, 13, 16, 23, 24, 18)), [(n, r.get(shown(n)), items_row(n, S)) for n in (12, 16)])
    facts = lambda ids: json.loads(cr._client_get("item-facts", {"key": S, "ids": ",".join(f"a{n}" for n in ids)})[2])["items"]
    check("mover is a string, the name of whoever moves it now: a session by the name it has now, the owner as the item model names him", lambda: r[shown(12)]["mover"] == S and r[shown(13)]["mover"] == S and r[shown(11)]["mover"] == facts([11])["a11"]["mover"] and r[shown(11)]["mover"] not in ("", S) and all(isinstance(x["mover"], str) for x in r.values()), {k: x["mover"] for k, x in r.items()})
    check("…and is the mover `item-facts` gives for the same item, for every row", lambda: all(r[shown(n)]["mover"] == facts([n])[f"a{n}"]["mover"] for n in FOR_A) and all(rows(M)[shown(n)]["mover"] == facts([n])[f"a{n}"]["mover"] for n in FOR_M), {k: x["mover"] for k, x in r.items()})
    check("times are epoch seconds: updated is the item's last write, state_updated the last change of state, updated null for a file that stores none",
          lambda: abs(r[shown(12)]["updated"] - (now0 - 1 * DAY)) < 1 and abs(r[shown(12)]["state_updated"] - (now0 - 1 * DAY)) < 1 and r[shown(23)]["updated"] is None and abs(r[shown(23)]["state_updated"] - (now0 - 2.5 * DAY)) < 1, r[shown(23)])
    _was = _inst.BOARD_URL
    try:
        _inst.BOARD_URL = "https://board.example.invalid/"
        check("url is the item's page under the board address", lambda: all(rows(A)[shown(n)]["url"] == f"https://board.example.invalid/items/{_gh.href_id(f'a{n}')}" for n in FOR_A), rows(A)[shown(11)])
        check("…the same url your-move gives the same item", lambda: next(x["url"] for x in json.loads(cr._client_get("your-move", {})[2])["items"] if x["shown"] == shown(11)) == rows(A)[shown(11)]["url"])
        _inst.BOARD_URL = ""
        check("…and the path alone while the instance has no board address", lambda: all(rows(A)[shown(n)]["url"] == f"/items/{_gh.href_id(f'a{n}')}" for n in FOR_A), rows(A)[shown(11)])
    finally: _inst.BOARD_URL = _was

    # the day it comes back
    check("until is null for an item with no date to come back on: held with none (parked, waiting on an open item) and not held",
          lambda: all(r[shown(n)]["until"] is None for n in (11, 12, 13, 16, 18, 23, 24)), {k: x["until"] for k, x in r.items()})
    check("…and for a wait stored as a wake alone, which the board lists as waiting but does not hold", lambda: r[shown(17)]["list"] == "waiting" and r[shown(17)]["held"] is False and r[shown(17)]["until"] is None, r.get(shown(17)))
    dated = {30: dict(subject="[home] parked to a day", mover=S, hold=True, wake=D(3)),
             31: dict(subject="[home] a time wait", mover=S, wait_kind="time", until=D(4)),
             32: dict(subject="[home] a day and an early hour", mover=S, until=D(5) + "T00:30"),
             33: dict(subject="[home] a day and a late hour", mover=S, until=D(6) + "T23:30"),
             34: dict(subject="[home] waits on an open item, back by a day", mover=S, after=["a11"], wait_kind="item", until=D(7)),
             35: dict(subject="[home] doing, waiting for a stated wake", mover=S, state="doing", wake=D(8), wait_basis={"text": "the vendor answers " + D(8), "wake": D(8), "by": S}),
             36: dict(subject="[home] news relayed, with a day", mover=S, wait_kind="relay", wait_event="their answer", until=D(9)),
             37: dict(subject="[home] an anchor, with a backstop day", mover=S, wait_kind="anchor", wait_anchor="https://repo.example.invalid/pull/1", until=D(10)),
             38: dict(subject="[home] a day beside a decision he owes", mover=OWNER, needs="decision", ask="which one?", hold=True, wake=D(11)),
             39: dict(subject="[home] doing, with a backstop wake and no reason", mover=S, state="doing", wake=D(12), steps=[{"text": "work-a: write it", "status": "open"}])}
    for n, meta in dated.items(): put(n, age=30 + n / 100, contact=A, **meta)
    put(40, subject="[home] closed with a day", status="completed", age=2, contact=A, mover=S, hold=True, wake=D(13), until=D(13), outcome="done")
    try:
        u = rows(A); got = lambda n: (u[shown(n)]["held"], u[shown(n)]["until"])
        say = lambda ns: {n: (u.get(shown(n), Rows())["list"], got(n)) for n in ns}
        check("until: a parked item gives the day of its wake", lambda: got(30) == (True, D(3)), say((30,)))
        check("until: a time wait gives the day it ends on", lambda: got(31) == (True, D(4)) and u[shown(31)]["list"] == "waiting", say((31,)))
        check("until: a stored time of day is left off and no time zone moves the day (the instance's zone is not UTC)", lambda: got(32) == (True, D(5)) and got(33) == (True, D(6)), say((32, 33)))
        check("until: a wait on an open item gives the day it comes back anyway, a doing item that waits for a stated wake that day", lambda: got(34) == (True, D(7)) and got(35) == (True, D(8)), say((34, 35)))
        check("until: a waiting item that is not held (relayed news, an anchor) is null, though the board shows its day", lambda: all(u[shown(n)]["list"] == "waiting" and got(n) == (False, None) for n in (36, 37)), say((36, 37)))
        check("until: an item that stores a day and is not held (a decision he owes, a doing item's backstop) is null", lambda: all(got(n) == (False, None) for n in (38, 39)), say((38, 39)))
        check("until: a closed item that stores a day is not in the answer", lambda: shown(40) not in u and len(u) == len(FOR_A) + len(dated), sorted(u))
        def board_days():
            out = {}
            for n in (30, 31, 32, 33, 34, 35, 36, 37):
                it = {**json.loads((T / f"store/a/{n}.json").read_text()), "gid": f"a{n}"}
                end = _home.end_of(_model.view(it, _item_read._model_of(it), after_open=lambda i_: _item_read._after_open(i_.get("metadata") or {})))
                out[n] = end[:10] if end else None
            return out
        check("until is the day the home page's own reader gives for the item, and that reader gives the two waits that are not held a day", lambda: (lambda d: all(u[shown(n)]["until"] == d[n] for n in range(30, 36)) and d[36] == D(9) and d[37] == D(10))(board_days()), {k: x["until"] for k, x in u.items()})
        check("until is a string \"YYYY-MM-DD\" or null in every row", lambda: all(x["until"] is None or (isinstance(x["until"], str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", x["until"])) for x in u.values()), {k: x["until"] for k, x in u.items()})
        _end = _home.end_of
        def _boom(mod): raise ValueError("no reading")
        _home.end_of = _boom
        try:
            check("until: a reading that fails gives null for the row and the rest of the answer stands", lambda: inv(A)[0] == 200 and len(inv(A)[1]["items"]) == len(FOR_A) + len(dated) and all(x["until"] is None for x in inv(A)[1]["items"]))
        finally: _home.end_of = _end
    finally:
        for n in list(dated) + [40]: drop(n)

    # unknown and bad keys
    check("a key that names nobody, and a session that is neither contact nor observer of an open item, is 200 {items: []}", lambda: inv("nobody-at-all") == (200, {"items": []}) and inv(S) == (200, {"items": []}) and inv("00000000-0000-4000-8000-0000000000ff") == (200, {"items": []}), (inv("nobody-at-all"), inv(S)))
    check("a blank key, a missing key, a key with a line break or a tab and a key over 200 characters are 400", lambda: all(cr._client_get("involved", p)[0] == 400 for p in ({"key": ""}, {"key": "   "}, {}, {"key": "a\nb"}, {"key": "a\tb"}, {"key": "x" * 201})), [cr._client_get("involved", p)[0] for p in ({"key": ""}, {}, {"key": "x" * 201})])
    check("the 400 is a plain line naming the key, as items gives it", lambda: cr._client_get("involved", {})[1] == "text/plain" and "key" in cr._client_get("involved", {})[2], cr._client_get("involved", {}))
    check("a key of 200 characters is a key: 200 {items: []}", lambda: inv("x" * 200) == (200, {"items": []}))

    # a name is matched whole, and as written
    check(f"a key that is only the start of stored names names nobody (`work` against `{A}` and `{B}`)", lambda: inv("work") == (200, {"items": []}), inv("work"))
    check(f"a key that a stored name is only the start of names nobody (`{A}-2`)", lambda: inv(A + "-2") == (200, {"items": []}), inv(A + "-2"))
    check(f"a key that is a stored name in other letter case names nobody (`{A.upper()}`)", lambda: inv(A.upper()) == (200, {"items": []}), inv(A.upper()))

    # the two readings a row's list also rests on: the queue rule and a hold
    def queue_rule(on):
        if on: _cfg.CFG.setdefault("model", {})["queued_behind"] = True
        else: _cfg.CFG.get("model", {}).pop("queued_behind", None)
        forget_queue()
    def forget_queue(): _audit_ticks._QUEUE_CACHE.update(at=0.0, map={})          # the queue map is kept for some seconds: the next read works it out again
    def roles_builds(call):
        """How many times the session roles were built while `call` ran (anchors.session_roles reads the projects waiting for their page once per build, through _pending_registry's with_pending(made=True) —
    a pass memo (core/passmemo.py) makes that one call stand for the whole pass, however many callers inside it ask for the registry, so this counts calls to with_pending itself, not frames named "session_roles":
    with the memo, session_roles is no longer with_pending's direct caller, _pending_registry's own build is)."""
        n = [0]; real = _prj.with_pending
        def counted(*a, **k):
            n[0] += 1
            return real(*a, **k)
        _prj.with_pending = counted
        try: call()
        finally: _prj.with_pending = real
        return n[0]
    put(50, subject="[home] the item a session has in hand", age=0.01, contact=A, mover=S, last_activity={"at": now0, "kind": _la.STATE_CHANGE, "what": "moved"})
    put(51, subject="[home] an idle item of the same session", age=2.1, contact=A, mover=S)
    put(52, hold=True, subject="[home] held", age=2.2, contact=A, mover=S)
    try:
        queue_rule(False)
        check("with the queue rule off the idle item of a busy session is an agent's", lambda: rows(A)[shown(51)]["list"] == "agents", rows(A).get(shown(51)))
        queue_rule(True)
        check("an item queued behind another of its mover is listed waiting, as `items?key=` lists it; it is not held and has no day, and the item in hand is the agents'",
              lambda: (lambda u: u[shown(51)]["list"] == "waiting" == items_row(51, S)["list"] and u[shown(51)]["held"] is False and u[shown(51)]["until"] is None and u[shown(50)]["list"] == "agents")(rows(A)),
              {n: rows(A).get(shown(n)) for n in (50, 51)})
        queue_rule(False)
        check("a held item is in the answer as held, listed as `items?key=` lists it, with no day",
              lambda: (lambda x, y: x["held"] is True and y["held"] is True and x["list"] == y["list"] == "waiting" and x["until"] is None)(rows(A)[shown(52)], items_row(52, S)), (rows(A).get(shown(52)), items_row(52, S)))

        # the session roles are worked out once for a read, not once for each item it looks at
        check("the counter of role builds counts one build for each call outside a pass memo", lambda: not _passmemo.active() and roles_builds(lambda: [_anc.session_roles() for _ in range(3)]) == 3)
        for on in (False, True):
            queue_rule(on); word = "on" if on else "off"
            def one(): forget_queue(); inv(A)
            def two(): one(); one()
            check(f"the session roles are built once for a read, however many open items it looks at (queue rule {word})", lambda: roles_builds(one) == 1, roles_builds(one))
            check(f"…and once more for the next read: the memo ends with its request (queue rule {word})", lambda: roles_builds(two) == 2 and not _passmemo.active(), roles_builds(two))
            def same():
                forget_queue(); with_memo = cr._client_get("involved", {"key": A})
                forget_queue(); without = cr._client_involved(A)
                return with_memo == without and with_memo[0] == 200 and len(json.loads(with_memo[2])["items"]) == len(FOR_A) + 3
            check(f"…and the answer is byte for byte the answer without the memo (queue rule {word})", same)
    finally:
        queue_rule(False)
        for n in (50, 51, 52): drop(n)

    # the read writes nothing and changes no other read
    def snap(): return {str(p): (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted((T / "store").rglob("*")) if p.is_file()}
    others = lambda: [cr._client_get("items", {"key": k})[2] for k in (A, B, M, S, SESS[A])] + [cr._client_get("your-move", {})[2], cr._client_get("item-facts", {"key": S, "ids": "a12,a13"})[2], cr._client_get("open-records", {"key": S})[2]]
    before_o, before_s = others(), snap()
    for k in (A, B, M, "nobody", ""): inv(k)
    check("the read writes no file of the store, and every other read answers as it did", lambda: snap() == before_s and others() == before_o, None)
    def fresh():
        put(25, subject="[home] new, work-a is contact", age=0.1, contact=A, mover=S)
        try: first = order(A)[0] == shown(25)
        finally: drop(25)
        return first and order(A)[0] == shown(18)
    check("the read is not kept between calls: an item added since is read at the next call and gone when removed", fresh, order(A))
    def reopen():
        p = T / "store/a/11.json"; t = p.read_text()
        try:
            p.write_text(json.dumps({**json.loads(t), "status": "completed"})); gone = shown(11) not in order(A)
        finally: p.write_text(t)
        return gone and shown(11) in order(A)
    check("an item closed since leaves the answer at the next call, and comes back when reopened", reopen)
    def damaged():
        (T / "store/a/26.json").write_text("{not json"); (T / "store/a/27.json").write_text("[1, 2]")
        try: return order(A) == [shown(n) for n in FOR_A]
        finally: drop(26); drop(27)
    check("a damaged item file and a file that is no item are skipped, the rest is the answer", damaged, order(A))

    # no cap
    many = 330
    for n in range(100, 100 + many): put(n, subject=f"[home] bulk {n}", age=20 + n / 100, contact=A, observers=[B], mover=S)
    check("no cap: more rows than open-records gives are all in the answer, in order", lambda: len(order(A)) == len(FOR_A) + many and order(A)[: len(FOR_A)] == [shown(n) for n in FOR_A] and order(A)[len(FOR_A):] == [shown(n) for n in range(100, 100 + many)], len(order(A) or []))
    for n in range(100, 100 + many): drop(n)

    # the surface
    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    from starlette.testclient import TestClient
    seen_threads = []; _real = _rt_client._client_get
    def spy(what, params):
        seen_threads.append((what, threading.current_thread().name)); return _real(what, params)
    _rt_client._client_get = spy
    app = server.mcp.http_app()
    try:
        with TestClient(app) as c:
            Q = f"/client/involved?key={A}"
            r0 = c.get(Q)
            r1 = c.get(Q, headers={"Authorization": "Bearer " + "x" * 43})
            r2 = c.get("/client/involved", params={"key": A, "token": tok})
            r3 = c.get(Q, headers={"Authorization": "Basic " + tok})
            r4 = c.get(Q, headers={"Authorization": tok})
            ok = c.get(Q, headers=H)
            miss = c.get("/client/involved", headers=H)
            blank = c.get("/client/involved?key=", headers=H)
            nobody = c.get("/client/involved?key=nobody-at-all", headers=H)
            wh = c.get("/client/whoami", headers=H)
            # a live pass of an approved key: it opens the New session form's calls and nothing else of /client
            PASS = _cp.PASS_PREFIX + "p" * 43
            import hashlib
            _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
            _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
            try:
                live = _cp.pass_machine("Bearer " + PASS)
                rp = c.get(Q, headers={"Authorization": "Bearer " + PASS})
            finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
            nf = c.get("/client/nothing-here", headers=H)
            # a read-only standby serves it, and refuses a write
            _ro._reload_for_test(True)
            try:
                sb = c.get(Q, headers=H)
                wr = c.post("/client/for-you/seen", json={"id": "all", "sender": "x"}, headers=H)
            finally: _ro._reload_for_test(False)
    finally: _rt_client._client_get = _real
    check("http: no token → 401, a wrong token → 401, the token in the query string → 401, a Basic credential → 401, a bare Authorization value → 401",
          lambda: [x.status_code for x in (r0, r1, r2, r3, r4)] == [401] * 5 and not any("subject" in x.text for x in (r0, r1, r2, r3, r4)), [x.status_code for x in (r0, r1, r2, r3, r4)])
    check("http: a live pass of an approved key is 401 (it opens the form's calls only)", lambda: live.startswith(_cp.MACHINE_PREFIX) and rp.status_code == 401 and "subject" not in rp.text, (live, rp.status_code, rp.text[:100]))
    check("http: the machine's token gets the read's own answer, no-store, JSON", lambda: ok.status_code == 200 and ok.json() == inv(A)[1] and len(ok.json()["items"]) == len(FOR_A) and ok.headers["cache-control"] == "no-store" and ok.headers["content-type"].startswith("application/json"), (ok.status_code, ok.text[:150]))
    check("http: a missing key and a blank key are 400, an unknown key 200 with no item", lambda: miss.status_code == 400 and blank.status_code == 400 and nobody.status_code == 200 and nobody.json() == {"items": []}, (miss.status_code, blank.status_code, nobody.status_code))
    check("http: it is answered in a worker thread, not on the event loop (it scans the board)", lambda: [w for w, t in seen_threads if w == "involved"] and all("worker" in t.lower() or "anyio" in t.lower() for w, t in seen_threads if w == "involved") and wh.status_code == 200, seen_threads)
    check("http: the 404 list of reads names it", lambda: nf.status_code == 404 and "involved?key=<session>" in nf.text, nf.text[:200])
    check("a read-only standby copy serves it, as it serves the other reads, and a write is still refused", lambda: sb.status_code == 200 and sb.json() == inv(A)[1] and wr.status_code == 503 and "read-only standby" in wr.text, (sb.status_code, wr.status_code, wr.text[:120]))
    usage = open(client.__file__, encoding="utf-8").read().split('"""', 2)[1]
    part = usage.split("client.py get involved", 1)[1].split("client.py get your-move", 1)[0] if "client.py get involved" in usage else ""
    check("client.py knows the read, and its usage text names the form and each field", lambda: "involved" in client.READS and "involved <session>" in usage and all(w in part for w in ("shown", "subject", "url", "mover", "contact", "observers", "list", "held", "until (the day a held item comes back", "YYYY-MM-DD", "null for an item that is not held", "state_updated", "updated", "newest write first", "400")), part[:200])
    _get = client.get; got_args = []
    def fake_get(what, key="", timeout=10.0, **k): got_args.append((what, key)); return 200, json.dumps({"items": []})
    client.get = fake_get
    try:
        out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = client.main(["client.py", "get", "involved", A])
    finally: client.get = _get
    check("client.py get involved <session> asks for the read with the key, prints the server's JSON and exits 0", lambda: rc == 0 and got_args == [("involved", A)] and json.loads(out.getvalue()) == {"items": []}, (rc, got_args, out.getvalue()))
    doc = open(os.path.join(STACK, "docs", "client-contract.md"), encoding="utf-8").read()
    HEAD = "## The open items a session is the contact of or an observer on"
    sec = doc.split(HEAD, 1)[1].split("\n## ", 1)[0] if HEAD in doc else ""
    SHAPE = '{"items": [{' + ", ".join(f'"{f}"' for f in FIELDS) + '}]}'
    example = lambda: json.loads(sec.split("```json", 1)[1].split("```", 1)[0])["items"]
    check("the contract's shape line lists exactly the row's fields, in order", lambda: SHAPE in sec, sec[:200])
    check("the contract's example rows carry exactly those fields, a day on the held row and null on the others", lambda: all(list(x) == FIELDS for x in example()) and all((x["until"] is not None) == x["held"] for x in example()) and any(x["held"] for x in example()), sec[-600:])
    check("the contract describes the read: the route, the auth, each field, the order and the client's form", lambda: "GET /client/involved?key=<session>" in sec and "Bearer <machine token>" in sec and all(f"\"{f}\"" in sec for f in FIELDS) and "last write first" in sec and "get involved <session>" in sec and "`until` is `\"YYYY-MM-DD\"`" in sec and "that is not held" in sec and "instance's own time zone" in sec, sec[:200])
    return ran, fails



# ================================================================ part your_move
def part_your_move():
    import contextlib, io, json, os, re, sys, pathlib, logging, time, threading
    tmp, T = _boot("clientyourmove-")
    SESS = {"alpha-main": "00000000-0000-4000-8000-000000000001", "alpha-builder": "00000000-0000-4000-8000-000000000002"}
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in SESS.items()}))
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-11-20T00:00:00Z", "sessions": {u: {
        "id": u, "name": n, "aliases": [], "project": "", "state": "live", "created": "2026-11-01T00:00:00Z",
        "transcripts": [{"id": u, "machine": "a", "at": "2026-11-01T00:00:00Z", "why": "start"}]} for n, u in SESS.items()}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "alpha-main", "status": "active", "board": [], "board_open": 0,
        "agents": {"alpha-main": "the main", "alpha-builder": "the builder"}, "back_agents": {"alpha-builder": "the builder"}}}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: alpha-main\nagents:\n  alpha-main: the main\n  background:\n    alpha-builder: the builder\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)

    from stackshot.core import config as _cfg
    from stackshot.core import instance as _inst
    from stackshot.core import members as _own_members
    from stackshot.core import passmemo as _passmemo
    from stackshot.core import readonly as _ro
    from stackshot.core import store as _store
    from stackshot.fleet import client
    from stackshot.github import ghsync as _gh
    from stackshot.projects import projects as _prj
    from stackshot.service import caller_pass as _cp
    from stackshot.service import client_reads as cr
    cr.VIEW_WAIT_S = cr.VIEW_COLD_WAIT_S = 60.0      # each read of items here is of the board as it is: it waits for the look made after it arrived
    from stackshot.web import render as _rmod
    from stackshot.web import server
    from stackshot.web.routes import client_api as _rt_client
    from stackshot.web.ui import kit as _kit
    from stackshot.web.ui import render as _ui

    OWNER = _own_members.first_name()
    ASK = "Decide: take the cheaper plan? · Recommend: yes · Stakes: low · By: Mon"
    put, drop, D = _reads_kit(T, now0, DAY)

    # the owner's move, nine items (more than the brief's five), each his in another way; the age is how long the item has been his
    put(1, subject="[home] a decision with its ask", age=9, needs=["decision"], ask=ASK, then="alpha-builder", owner="alpha-main", options=[{"label": "Approve", "line": "Take it.", "recommended": True}, {"label": "Decline", "line": "Leave it.", "recommended": False}])
    put(2, subject="[home] stored mover, no session at all", age=8, mover=OWNER)                                  # nothing names a session: no `items?key=` lists it for anyone
    put(3, subject="[home] a decision with no ask line", age=7, needs=["decision"], then="alpha-main")
    put(4, subject="[home] stored mover, a session created it", age=6, mover=OWNER, owner="alpha-main", owner_name="alpha-main")
    put(5, subject="[home] stored mover, one more", age=5, mover=OWNER)
    put(6, subject="[home] stored mover, the same age and a due date", age=4, mover=OWNER, due=D(5))
    put(7, subject="[home] stored mover, the same age, undated", age=4, mover=OWNER)
    put(8, subject="[home] stored mover, a file that stores no update time", mover=OWNER, updated=False, state_age=1.5)
    put(9, subject="[home] the newest of his", age=0.5, mover=OWNER)
    put(10, subject="[home] a step of his with a stale ask", age=2, mover=OWNER, ask=ASK)                         # an ask that is no open question (no decision in its needs): the row carries none
    # not his
    put(20, subject="[home] a session moves it", age=3, mover="alpha-builder")
    put(21, subject="[home] waits on a date", age=3, wait_kind="time", wake=D(6), mover="alpha-builder")
    put(22, subject="[home] waits on an open item", age=3, mover=OWNER, after=["a9"])
    put(23, subject="[home] held", age=3, hold=True, mover="alpha-builder")
    put(24, subject="[home] closed", status="completed", age=2, mover=OWNER, outcome="done")
    put(25, subject="[home] held, another", hold=True, age=2, mover="alpha-builder")
    put(26, subject="[home] a decision a session is named in", age=2, needs=["alpha-builder"], mover="alpha-builder")

    def body(): st, ct, b = cr._client_get("your-move", {}); assert st == 200 and ct == "application/json", (st, ct, b[:200]); return json.loads(b)
    shown = lambda n: _gh.shown(f"a{n}")
    ui_group = lambda: [_gh.shown(r["gid"]) for r, _m in _ui.Board(str(_store.STORE)).home_lists()["your-move"]]
    rows = lambda: {x["shown"]: x for x in body()["items"]}

    # the group's name: the string table's own words, read through the page's lookup. The repository holds no second-language text, so the second language here is an ASCII test locale in a temporary folder
    # (the English text in a marker), written and removed by this suite; with none configured the table's fallback is the English text.
    from stackshot.web import i18n as _i18n
    LOC = T / "locales"; LOC.mkdir()
    MARK = lambda v: f"[x:{v}]"
    NAMES_EN = {"en": _i18n.EN["state.you"], "ko": _i18n.EN["state.you"]}
    def set_dir(v):
        if v is None: _cfg.CFG.get("ui", {}).pop("locale_dir", None)
        else: _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(v)
    def write_ko(d): (LOC / "ko.json").write_text(json.dumps(d), encoding="utf-8")
    def drop_ko(): (LOC / "ko.json").unlink(missing_ok=True)
    def settle(): _i18n._LOADED.clear(); _i18n._WARNED.clear()
    def home_heading(lang):
        """The words the home page draws over its Your move list, in `lang`."""
        with _i18n.use(lang): page = _ui.Board(str(_store.STORE)).html()
        return re.search(r'<section id="your-move">.*?<h2>(.*?) <span class="count">', page, re.S).group(1)

    j = body(); got = [x["shown"] for x in j["items"]]
    mine = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
    check("the answer is {items: [...], group: {...}}, nothing else", set(j) == {"items", "group"} and isinstance(j["items"], list) and isinstance(j["group"], dict), j.keys())
    set_dir(None); settle()
    check("group, no second-language catalog: both languages are named, in the table's order, and the second is the table's fallback, the English text (present, never absent)",
          _i18n.available() == ["en"] and list(j["group"]) == list(_i18n.LANGS) == ["en", "ko"] and j["group"] == NAMES_EN and j["group"]["en"] == "Your move", (_i18n.available(), j["group"]))
    check("group, the English name is the catalog's state.you and the heading the home page draws, word for word", j["group"]["en"] == _i18n.EN["state.you"] == _kit.title(_kit.YOUR_MOVE, "en") == home_heading("en"), (j["group"], home_heading("en")))
    set_dir(LOC); settle(); write_ko({"state.you": MARK(_i18n.EN["state.you"]), "state.agent": MARK(_i18n.EN["state.agent"])})
    with contextlib.redirect_stderr(io.StringIO()): jk = body()
    check("group, a second language configured: the name in each language, the English one unchanged, the second the catalog's own word",
          _i18n.available() == ["en", "ko"] and jk["group"] == {"en": "Your move", "ko": MARK("Your move")}, (_i18n.available(), jk["group"]))
    with contextlib.redirect_stderr(io.StringIO()): hk, he = home_heading("ko"), home_heading("en")
    check("group, each name is what the home page draws over the list in that language", (jk["group"]["ko"], jk["group"]["en"]) == (hk, he), (jk["group"], hk, he))
    check("group, a second language configured changes nothing else: every other key, each row and the order are as without it", set(jk) == {"items", "group"} and jk["items"] == j["items"] and [list(x) for x in jk["items"]] == [list(x) for x in j["items"]], (jk.keys(),))
    check("group, the rows are exactly what the renderer's your_move gives and nothing was added to a row", j["items"] == json.loads(json.dumps(_rmod.your_move(str(_store.STORE)))) and all(list(x) == ["shown", "subject", "url", "ask", "updated", "scope"] for x in j["items"]), (j["items"][:1],))
    write_ko({"state.agent": MARK(_i18n.EN["state.agent"])})                                                 # a catalog that lacks the key: the table's fallback for that key, English
    settle()
    with contextlib.redirect_stderr(io.StringIO()): jm = body()
    check("group, a second-language catalog without the key gives the English text for it", _i18n.available() == ["en", "ko"] and jm["group"] == NAMES_EN, (jm["group"],))
    write_ko({"state.you": "{nothing}"})                                                                       # a value naming a field the English text lacks is refused: English again
    settle()
    with contextlib.redirect_stderr(io.StringIO()): jr = body()
    check("group, a catalog value the table refuses gives the English text for it", jr["group"] == NAMES_EN, (jr["group"],))
    drop_ko(); set_dir(None); settle()
    check("group, the catalog gone again: back to the fallback", body()["group"] == NAMES_EN, body()["group"])
    check("every item of the group is in it, more than five, and nothing of the other lists", len(got) == 10 and set(got) == {shown(n) for n in mine}, got)
    check("an item no session moves or is named on, and one a session only created, are in it", shown(2) in got and shown(5) in got and shown(4) in got
          and not any(cr._client_get("items", {"key": k})[2].count(f'"shown": "{shown(2)}"') for k in ("alpha-main", "alpha-builder", SESS["alpha-main"])), got)
    check("an agent's item, a wait on a date, a wait on an item, a held item, a closed item and the retired status are not in it", not ({shown(n) for n in (20, 21, 22, 23, 24, 25, 26)} & set(got)), got)
    check("the group is the ui renderer's Your move list: the same items in the same order", got == ui_group(), (got, ui_group()))
    brief_lines = [l for l in _rmod.render(str(_store.STORE), "brief").splitlines() if l.startswith("  your move: ")]
    check("the brief's five lines are the head of the same list", len(brief_lines) == 5 and [l.split()[2] for l in brief_lines] == got[:5] and all(l.startswith(f"  your move: {s} ") for l, s in zip(brief_lines, got)), (brief_lines, got[:5]))
    check("the order is the page's, the longest his first, items of one age by due date then id: not newest first", got == [shown(n) for n in (1, 2, 3, 4, 5, 6, 7, 10, 8, 9)], got)
    check("…and the two of one age: the dated one before the undated one", got.index(shown(6)) < got.index(shown(7)), got)
    check("…so the newest is last", got[-1] == shown(9) and got[0] == shown(1), got)

    r = rows()
    check("a row has exactly the six fields", all(set(x) == {"shown", "subject", "url", "ask", "updated", "scope"} for x in r.values()), [set(x) for x in r.values()][:2])
    check("shown is the id as a person reads it, subject the item's, its tag hidden", r[shown(1)]["subject"] == "a decision with its ask" and all(x["shown"] == s for s, x in r.items()), r[shown(1)])
    check("ask is the open ask line of a decision, and empty for an item with none or with an ask that is no open question", r[shown(1)]["ask"] == ASK and r[shown(3)]["ask"] == "" and r[shown(2)]["ask"] == "" and r[shown(10)]["ask"] == "", [(k, x["ask"]) for k, x in r.items()])
    check("updated is the item's last write in epoch seconds", isinstance(r[shown(1)]["updated"], float) and abs(r[shown(1)]["updated"] - (now0 - 9 * DAY)) < 1, r[shown(1)]["updated"])
    check("…and for an old file that stores none, the file's time", isinstance(r[shown(8)]["updated"], float) and abs(r[shown(8)]["updated"] - now0) < 120, r[shown(8)]["updated"])
    _was = _inst.BOARD_URL
    try:
        _inst.BOARD_URL = "https://board.example.test/"
        check("url is the item's page under the board address", all(rows()[shown(n)]["url"] == f"https://board.example.test/items/{_gh.href_id(f'a{n}')}" for n in mine), [x["url"] for x in rows().values()][:3])
        _inst.BOARD_URL = ""
        check("…and the path alone while the instance has no board address", all(rows()[shown(n)]["url"] == f"/items/{_gh.href_id(f'a{n}')}" for n in mine), [x["url"] for x in rows().values()][:3])
    finally: _inst.BOARD_URL = _was

    # the group follows the board at each read
    put(5, subject="[home] stored mover, one more", age=5, mover="alpha-builder")                                  # handed to a session
    put(30, subject="[home] a new decision", age=0.2, needs=["decision"], ask=ASK)
    got2 = [x["shown"] for x in body()["items"]]
    check("an item handed to a session leaves the group and a new decision joins it, at the next read", shown(5) not in got2 and got2[-1] == shown(30) and len(got2) == 10 and got2 == ui_group(), got2)
    for n in (30,): drop(n)
    put(5, subject="[home] stored mover, one more", age=5, mover=OWNER)
    many = 40
    for n in range(100, 100 + many): put(n, subject=f"[home] bulk {n}", age=10 + n / 100, mover=OWNER)
    got3 = [x["shown"] for x in body()["items"]]
    check("no cap: fifty items are fifty rows, in the page's order", len(got3) == 10 + many and got3 == ui_group(), (len(got3), len(ui_group())))
    for n in range(100, 100 + many): drop(n)

    # empty
    gone = sorted(mine | {22})                                                                                       # item 22 waits on item 9: with 9 closed it is his
    saved = {n: (T / f"store/a/{n}.json").read_text() for n in gone}
    for n in gone: drop(n)
    st, ct, b = cr._client_get("your-move", {})
    check("an empty group is 200 {items: [], group: {...}}: the group's name is there with no item", st == 200 and json.loads(b) == {"items": [], "group": NAMES_EN} and ui_group() == [], (st, b))
    for n, t in saved.items(): (T / f"store/a/{n}.json").write_text(t)

    # each row's `scope`: the name on the subsection the home page draws that item in. The instance lists the scopes work, home (the default) and ops, and maps the key prefix "ops/" and the tags ops and work.
    def drawn():
        """{item: scope} as the home page's HTML draws its Your move list: the subsection each item's link sits in."""
        sec = _ui.Board(str(_store.STORE)).html().split('<section id="your-move">', 1)[1].split('<section id=', 1)[0]
        parts = re.split(r'data-fold="home\.your-move\.([^"]+)"', sec)
        return {s: sc for sc, chunk in zip(parts[1::2], parts[2::2]) for s in (shown(n) for n in (*mine, *CASES, 250)) if f'href="/items/{_gh.href_id(s)}"' in chunk}
    def answered(): return {x["shown"]: x["scope"] for x in body()["items"]}
    def page(**e): return {"title": "P", "name": "P", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], **e}
    reg0 = (T / "store/projects.json").read_text()
    reg = json.loads(reg0)
    reg["pages"].update({"projects/w": page(org="work"), "projects/w/sub": page(), "projects/w/own": page(board_row=True, org="", tags=["ops"]), "ops/box": page(org="work"), "ops/hubbed": page(hub="projects/w"),
                         "projects/named": page(name_line="ops-keeper"), "projects/tagged": page(org="", tags=["ops"]), "projects/recorded": page(org="work", scope="ops"), "projects/marked": page(org="work")})
    CASES = {200: ("projects/w", "work", "a page's org"), 201: ("projects/w/sub", "work", "a sub-page with no row of its own follows the row above it, not its own org"),
             202: ("projects/w/own", "ops", "a sub-page that is a row keeps its own: its tag"), 203: ("ops/box", "ops", "the key prefix beats the page's org"),
             204: ("ops/hubbed", "work", "a hub: page follows its hub's row, not its own key prefix"), 205: ("projects/named", "ops", "the prefix of the page's name line"),
             206: ("projects/tagged", "ops", "a tag"), 207: ("projects/recorded", "ops", "the scope the record's entry names"), 208: ("projects/marked", "home", "the mark set on purpose beats the page's org"),
             209: ("", "home", "no project: the default scope"), 210: ("projects/ghost", "home", "a page the registry does not list: the default scope"),
             211: ("ops/ghost", "ops", "an unlisted page, by its key prefix"), 212: ("w", "work", "a bare slug is read as its page")}
    (T / "store/projects.json").write_text(json.dumps(reg))
    _stored_roles.backfill((T / "store/projects.json").parent)
    pid = _prj.ensure_ids(["projects/marked"])["projects/marked"]
    _prj.set_mark(pid, scope="home")
    for n, (key, _sc, _why) in CASES.items(): put(n, subject=f"[home] scope case {n}", age=3, mover=OWNER, project=key)
    try:
        got_sc, page_sc = answered(), drawn()
        for n, (key, sc, why) in CASES.items():
            check(f"scope, {why} ({key or 'no project'}): {sc}", got_sc.get(shown(n)) == sc, got_sc.get(shown(n)))
        check("scope, the items of a project with a plain org", {got_sc[shown(n)] for n in mine} == {"home"}, got_sc)
        check("scope, every row's is the subsection the home page draws that item in", got_sc == page_sc and len(page_sc) == len(mine) + len(CASES) and set(page_sc.values()) == {"work", "home", "ops"}, (got_sc, page_sc))
        check("scope, the list's own name stays in the top-level group, unchanged by it", body()["group"] == NAMES_EN, body()["group"])
        # the same group on the other reads that list items: a copy of each case moved by a session and observed by another, read through items, involved and item-facts
        for n, (key, _sc, _why) in CASES.items(): put(n + 100, subject=f"[home] scope copy {n}", age=3, mover="alpha-builder", observers=["alpha-main"], project=key)
        try:
            def by_shown(rows_): return {x["shown"]: x["scope"] for x in rows_}
            it_sc = by_shown(json.loads(cr._client_get("items", {"key": "alpha-builder"})[2])["items"])
            inv_sc = by_shown(json.loads(cr._client_get("involved", {"key": "alpha-main"})[2])["items"])
            fa = json.loads(cr._client_get("item-facts", {"key": "alpha-builder", "ids": ",".join(f"a{n + 100}" for n in CASES)})[2])["items"]
            fa_sc = {x["shown"]: x["scope"] for x in fa.values()}
            for name, got_ in (("items", it_sc), ("involved", inv_sc), ("item-facts", fa_sc)):
                for n, (key, sc, why) in CASES.items():
                    check(f"scope on {name}, {why} ({key or 'no project'}): {sc}", got_.get(shown(n + 100)) == sc, got_.get(shown(n + 100)))
                check(f"scope on {name}, each case is the group its twin is listed in under Your move", all(got_.get(shown(n + 100)) == got_sc[shown(n)] for n in CASES), got_)
        finally:
            for n in CASES: drop(n + 100)
        was = _cfg.CFG.get("scopes")
        try:
            _cfg.CFG["scopes"] = {"order": ["desk"], "default": "desk", "by_org": {"work": "desk"}, "by_prefix": {"ops/": "desk"}}
            board_md = _rmod.Board(str(_store.STORE))
            check("scope, [scopes] (board.md's own grouping) is not read", answered() == got_sc and {board_md.proj_scope(k) for k in reg["pages"]} == {"desk"}, answered())
        finally: _cfg.CFG["scopes"] = was
        # the id file is read once for a read, not once per item
        reads = []; real_ids = _prj.ids_by_key; real_marks = _prj.marks
        def spy_of(name, real):
            def spy():
                if sys._getframe(1).f_code.co_name in ("scope_ids", "scope_of"): reads.append(name)
                return real()
            return spy
        _prj.ids_by_key, _prj.marks = spy_of("ids", real_ids), spy_of("marks", real_marks)
        try: _rmod.your_move(str(_store.STORE))
        finally: _prj.ids_by_key, _prj.marks = real_ids, real_marks
        check("scope, the id file is read once for a read of the whole group", sorted(reads) == ["ids", "marks"], reads)
        ids_file = pathlib.Path(_prj.record_path()); kept = ids_file.read_text()
        # an agent only the project record holds (made through the form, its page line still owed) moves the page's scope by its name prefix, on the home page, your-move and the other reads alike
        reg_p = json.loads((T / "store/projects.json").read_text()); reg_p["pages"]["projects/pend"] = page(org=""); (T / "store/projects.json").write_text(json.dumps(reg_p))
        _stored_roles.backfill((T / "store/projects.json").parent)
        try:
            pend_id = _prj.ensure_ids(["projects/pend"])["projects/pend"]
            _prj.add_pending(pend_id, "work-x", {"front": True, "role": "x", "mandate_line": "a thing"})
            put(250, subject="[home] pending case", age=3, mover=OWNER, project="projects/pend"); put(350, subject="[home] pending copy", age=3, mover="alpha-builder", observers=["alpha-main"], project="projects/pend")
            cr._VIEW["v"] = None
            yp = answered()[shown(250)]
            ip = by_shown(json.loads(cr._client_get("items", {"key": "alpha-builder"})[2])["items"])[shown(350)]
            vp = by_shown(json.loads(cr._client_get("involved", {"key": "alpha-main"})[2])["items"])[shown(350)]
            fp = json.loads(cr._client_get("item-facts", {"key": "alpha-builder", "ids": "a350"})[2])["items"]["a350"]["scope"]
            check("scope, a page that only a pending agent places (work-x): your-move says work", yp == "work", yp)
            check("scope, …and items, involved and item-facts say the same as your-move", ip == vp == fp == yp, (yp, ip, vp, fp))
            check("scope, …and the home page draws it in the same subsection", drawn().get(shown(250)) == yp, drawn().get(shown(250)))
        finally:
            for n in (250, 350): drop(n)
            ids_file.write_text(kept); (T / "store/projects.json").write_text(json.dumps(reg))
            _stored_roles.backfill((T / "store/projects.json").parent)
        # the registry, the id file and the marks are read once per read of items, involved and item-facts, not once per row
        spy = {"ids": 0, "marks": 0, "pending": 0}; real_i, real_m, real_p = _prj.ids_by_key, _prj.marks, _prj.with_pending
        def s_ids(*a, **k): spy["ids"] += 1; return real_i(*a, **k)
        def s_marks(*a, **k): spy["marks"] += 1; return real_m(*a, **k)
        def s_pend(*a, **k): spy["pending"] += 1; return real_p(*a, **k)
        for n, (key, _sc, _why) in CASES.items(): put(n + 100, subject=f"[home] scope copy {n}", age=3, mover="alpha-builder", observers=["alpha-main"], project=key)
        _prj.ids_by_key, _prj.marks, _prj.with_pending = s_ids, s_marks, s_pend
        try:
            def read_items():
                cr._VIEW["v"] = None
                return cr._client_get("items", {"key": "alpha-builder"})
            for what, call in (("items", read_items), ("involved", lambda: cr._client_get("involved", {"key": "alpha-main"})),
                               ("item-facts", lambda: cr._client_get("item-facts", {"key": "alpha-builder", "ids": ",".join(f"a{n + 100}" for n in CASES)}))):
                for k_ in spy: spy[k_] = 0
                st_, _ct, b_ = call()
                check(f"scope, {what}: the id file, the marks and the pending agents are read for the whole read, never once per row (the marks twice: a stored builder's front test reads the roles)", st_ == 200 and len(json.loads(b_)["items"]) >= len(CASES) and spy["ids"] == 1 and spy["pending"] == 1 and 1 <= spy["marks"] <= 2, spy)
        finally:
            _prj.ids_by_key, _prj.marks, _prj.with_pending = real_i, real_m, real_p
            for n in CASES: drop(n + 100)
        try:
            ids_file.write_text("{ torn")
            bad_sc, bad_page = answered(), drawn()
            check("scope, a damaged id file: the read still answers, the marked page by its own lines, as the home page draws it", bad_sc == {**got_sc, shown(208): "work"} and bad_sc == bad_page, (bad_sc, bad_page))
        finally: ids_file.write_text(kept)
        was = _cfg.CFG.pop("project_scopes")
        try:
            one_sc, one_page = answered(), drawn()
            check("scope, an instance with no [project_scopes]: every row is in the one default scope, general, as the home page draws it", set(one_sc.values()) == {"general"} and one_sc == one_page, (one_sc, one_page))
        finally: _cfg.CFG["project_scopes"] = was
    finally:
        for n in CASES: drop(n)
        (T / "store/projects.json").write_text(reg0)
        _stored_roles.backfill((T / "store/projects.json").parent)

    # the session roles are worked out once for a read: with the queue rule on, the group asks who is a front agent about each item an agent moves
    def roles_builds(call):
        """How many times the session roles were built while `call` ran (anchors.session_roles reads the projects waiting for their page once per build, through _pending_registry's with_pending(made=True),
    not the unrelated with_pending call Board.__init__ makes for its own project table (web/render.py), which this does not count. A pass memo (core/passmemo.py) makes the anchors.py one call stand for
    the whole pass, however many callers inside it ask for the registry; with the memo, with_pending's direct caller is no longer a frame named "session_roles" but _pending_registry's own build lambda,
    so this counts a call whose caller frame is in anchors.py, by file, not by function name."""
        count = [0]; real = _prj.with_pending
        def counted(*a, **k):
            if sys._getframe(1).f_code.co_filename.endswith("anchors.py"): count[0] += 1
            return real(*a, **k)
        _prj.with_pending = counted
        try: call()
        finally: _prj.with_pending = real
        return count[0]
    extra = (40, 41, 42)
    for n in extra: put(n, subject=f"[home] one more a session moves, {n}", age=2, mover="alpha-builder")
    try:
        _cfg.CFG.setdefault("model", {})["queued_behind"] = True
        outside = roles_builds(cr._client_your_move)
        check("roles: the fixture is live: with the queue rule on, the group outside a pass memo asks for the session roles for each item an agent moves", outside >= len(extra) and not _passmemo.active(), outside)
        once = roles_builds(body)
        check("roles: the session roles are built once for a read", once == 1, once)
        twice = roles_builds(lambda: (body(), body()))
        check("roles: …and once more for the next read: the memo ends with its request", twice == 2 and not _passmemo.active(), twice)
        with_memo, without = cr._client_get("your-move", {}), cr._client_your_move()
        check("roles: …and the answer is byte for byte the answer without the memo", with_memo == without and with_memo[0] == 200 and len(json.loads(with_memo[2])["items"]) == len(mine), (with_memo[2][:200], without[2][:200]))
    finally:
        _cfg.CFG.get("model", {}).pop("queued_behind", None)
        for n in extra: drop(n)

    # the surface
    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    from starlette.testclient import TestClient
    seen_threads = []; _real = _rt_client._client_get
    def spy(what, params):
        seen_threads.append((what, threading.current_thread().name)); return _real(what, params)
    _rt_client._client_get = spy
    app = server.mcp.http_app()
    try:
        with TestClient(app) as c:
            r0 = c.get("/client/your-move")
            r1 = c.get("/client/your-move", headers={"Authorization": "Bearer " + "x" * 43})
            r2 = c.get("/client/your-move", params={"token": tok})
            r3 = c.get("/client/your-move", headers={"Authorization": "Basic " + tok})
            r4 = c.get("/client/your-move", headers={"Authorization": tok})
            ok = c.get("/client/your-move", headers=H)
            wh = c.get("/client/whoami", headers=H)
            # a live pass of an approved key: it opens the New session form's calls and nothing else of /client
            PASS = _cp.PASS_PREFIX + "p" * 43
            import hashlib
            _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
            _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
            try:
                live = _cp.pass_machine("Bearer " + PASS)
                rp = c.get("/client/your-move", headers={"Authorization": "Bearer " + PASS})
            finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
            # the 404 list
            nf = c.get("/client/nothing-here", headers=H)
            # a read-only standby serves it, and refuses a write
            _ro._reload_for_test(True)
            try:
                sb = c.get("/client/your-move", headers=H)
                wr = c.post("/client/for-you/seen", json={"id": "all", "sender": "x"}, headers=H)
            finally: _ro._reload_for_test(False)
    finally: _rt_client._client_get = _real
    check("http: no token → 401, a wrong token → 401, the token in the query string → 401, a Basic credential → 401, a bare Authorization value → 401",
          [x.status_code for x in (r0, r1, r2, r3, r4)] == [401] * 5 and not any("subject" in x.text for x in (r0, r1, r2, r3, r4)), [x.status_code for x in (r0, r1, r2, r3, r4)])
    check("http: a live pass of an approved key is 401 (it opens the form's calls only)", live.startswith(_cp.MACHINE_PREFIX) and rp.status_code == 401 and "subject" not in rp.text, (live, rp.status_code, rp.text[:100]))
    check("http: the machine's token gets the read's own answer, no-store, JSON", ok.status_code == 200 and ok.json() == body() and ok.json()["group"] == NAMES_EN and ok.headers["cache-control"] == "no-store" and ok.headers["content-type"].startswith("application/json"), (ok.status_code, ok.text[:150]))
    check("http: it is answered in a worker thread, not on the event loop (it renders the board)", [w for w, t in seen_threads if w == "your-move"] and all("worker" in t.lower() or "anyio" in t.lower() for w, t in seen_threads if w == "your-move") and wh.status_code == 200, seen_threads)
    check("http: the 404 list of reads names it", nf.status_code == 404 and "your-move" in nf.text, nf.text[:200])
    check("a read-only standby copy serves it, as it serves the other reads, and a write is still refused", sb.status_code == 200 and sb.json() == body() and wr.status_code == 503 and "read-only standby" in wr.text, (sb.status_code, wr.status_code, wr.text[:120]))
    usage = open(client.__file__, encoding="utf-8").read().split('"""', 2)[1]
    check("client.py knows the read and its usage text names it and its fields", "your-move" in client.READS and "client.py get your-move" in usage and all(w in usage.split("client.py get your-move", 1)[1].split("client.py post project-agent", 1)[0] for w in ("shown", "subject", "url", "ask", "updated", "scope", "[project_scopes] order", "no cap",'"group": {"en"', "heading the home page draws over the list in each language", "no catalog on the install has the English text")), usage[:100])
    _get = client.get
    client.get = lambda what, key="", timeout=10.0, **k: (200, json.dumps({"items": []}) if what == "your-move" else "x")
    try:
        import io, contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out): rc = client.main(["client.py", "get", "your-move"])
    finally: client.get = _get
    check("client.py get your-move prints the server's JSON and exits 0", rc == 0 and json.loads(out.getvalue()) =={"items": []}, (rc, out.getvalue()))
    return ran, fails



PARTS = {"items": part_items, "involved": part_involved, "your_move": part_your_move}
MARK = "@@client_items part"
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
    print(f"ok: client items scenario, {total} checks")
