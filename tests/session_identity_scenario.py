"""A session is found by its id across renames.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite session_identity  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_session_id_taker():
    """Scenario test: a session is told apart by its permanent id, never by the name it goes by. An item's mover, the board's operator and the fallback order's rungs may be stored as an id, an old name or the name now;
a rename and a retirement must not change who is called. Fixture registry, heartbeats and agent-state snapshot; no network, no pane.

  1  a mover stored as a permanent id: when its session is retired the wake falls to the next awake rung (before: the id read as a session that is awake); live and awake, it is woken as ever
  2  a mover stored as the name it had before a rename: followed to the session, so a retirement of the session (marked on its page under the new name) is seen, and a live one is woken
  3  a mover stored as an old name of a retired session is passed over; the rung is named by its present name in the reason
  4  the operator stored as an id (live, renamed, retired): fleet_builder names the session by its present name, a retired one is replaced by the keeper
  5  registry.retired answers for an id, a short id and a transcript id as for a name; False for what it does not know
  6  [client] session_links set empty: no registry reads, and the session-id migration says that is why

    tests/run-suite session_identity         -> exit 0 / 1"""
    import json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="waketaken-"); T = pathlib.Path(tmp)
    sys.path.insert(0, STACK)

    toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
    toml, n = re.subn(r'(?m)^session_links = "[^"]*"', f'session_links = "{tmp}/links"', toml); assert n == 1
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "home/.claude/sessions").mkdir(parents=True)
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "brain/projects", "fleet/a", "links/a", "state", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))

    from stackshot.core import config as _cfg
    from stackshot.fleet import sessions_registry as _sr
    from stackshot.fleet import retired_recipient as rr
    from stackshot.web import server          # installs the hooks the passes read
    from stackshot.service import fleet_events as FE
    from stackshot.service import telling as _telling
    from stackshot.service import wake_route as _wake_route
    from stackshot.service import pane_recovery as PR
    from stackshot.anchors import anchors as _anc
    from stackshot.audit import agent_state as AS
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    NAMES = ("mover", "keeper", "lead", "ops", "front")
    ID = {n: f"0000000{i}-0000-4000-8000-000000000000" for i, n in enumerate(NAMES, 1)}
    ASLEEP_SINCE = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 15 * 3600))
    def fleet(asleep=(), gone=()):
        """Every name has a registered session and a heartbeat; the names in `asleep` carry the sleeping mark, those in `gone` are retired."""
        (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {ID[n]: {"id": ID[n], "name": n, "state": "retired" if n in gone else "live", "aliases": [], "transcripts": []} for n in NAMES}}))
        (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a", **({"sleeping": ASLEEP_SINCE} if n in asleep else {})} for n in NAMES if n not in gone}))
        _sr.reset()
    SNAP: list = [None]
    AS.snapshot = lambda: SNAP[0]
    def snapshot(**agents):
        """agents: name → ("idle"|"busy", pane) for a read entry, or "no pane" for the sender's own line of a session that has no pane."""
        out = {}
        for n, v in agents.items():
            out[n] = ({"state": "unknown", "since": 0, "why": AS.NO_PANE, "pane": "", "read": False, "subagents": []} if v == "no pane"
                      else {"state": v[0], "since": time.time() - 60, "why": "", "pane": v[1], "read": True, "subagents": []})
        SNAP[0] = {"written": time.time(), "agents": out}
    def operator(v): _cfg.CFG.setdefault("fleet", {})["operator_session"] = v
    KEEPER, LEAD, FRONT = {}, {}, [""]
    _telling.page_keeper = lambda p, reg=None: KEEPER.get(p, "")
    _anc.chore_main = lambda p, *a, **k: LEAD.get(p, "")
    _anc.front_only = lambda p, reg=None: False
    _anc.sole_front = lambda reg=None: FRONT[0]
    _anc.front_value = lambda: FRONT[0]
    _telling._hold_project = lambda target, gid="": "projects/x"
    _telling.front_gate = lambda *a, **k: False
    _telling.door_target = lambda *a, **k: ""
    def chain(keeper="", lead="", ops="", front=""):
        KEEPER.clear(); LEAD.clear()
        if keeper: KEEPER["projects/x"] = keeper
        if lead: LEAD["projects/x"] = lead
        operator(ops); FRONT[0] = front



    ROLES = {}
    _anc.session_roles = lambda *a, **k: ROLES
    OLD = "mover-old"
    def registry(retired=(), renamed=False):
        """The fixture of fleet() with `mover` renamed to mover2 (its old name kept as an alias) when `renamed`."""
        rows = {}
        for n in NAMES:
            nm = "mover2" if (renamed and n == "mover") else n
            rows[ID[n]] = {"id": ID[n], "name": nm, "state": "retired" if n in retired else "live", "aliases": [OLD] if n == "mover" and renamed else [], "transcripts": [{"id": "11111111-1111-4111-8111-11111111111%d" % NAMES.index(n), "at": "2026-01-01T00:00:00Z"}]}
        (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": rows}))
        (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": "mover2" if (renamed and n == "mover") else n, "machine": "a"} for n in NAMES if n not in retired}))
        _sr.reset()
    MOVER_ID = ID["mover"]

    # ---- 1. a mover stored as its permanent id
    registry(); snapshot(mover=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper")
    check("1 a live, awake mover stored as an id is woken as ever", FE.wake_taker("projects/x", MOVER_ID)[0] == MOVER_ID, FE.wake_taker("projects/x", MOVER_ID))
    registry(retired=("mover",)); snapshot(keeper=("idle", "idle")); chain(keeper="keeper")
    who, tried = FE.wake_taker("projects/x", MOVER_ID)
    check("1 a mover stored as the id of a retired session is passed over: the keeper has the wake", who == "keeper", (who, tried))
    check("1 the reason names the retired session by its name", tried and tried[0].startswith("session mover:") and "retired" in tried[0], tried)
    check("1 awake() says retired for the id", FE.awake(MOVER_ID)[0] is False, FE.awake(MOVER_ID))

    # ---- 2. the same session renamed: stored by its old name, by its id, by its name now
    registry(renamed=True); snapshot(mover2=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper")
    for ref in (OLD, MOVER_ID, "mover2"):
        check(f"2 a live renamed mover stored as {ref!r} is woken", FE.wake_taker("projects/x", ref)[0] == ref, FE.wake_taker("projects/x", ref))
    ROLES.clear(); ROLES["mover2"] = {"retired": True, "project": "projects/x"}
    for ref in (OLD, MOVER_ID, "mover2"):
        check(f"2 a renamed mover whose page marks it retired, stored as {ref!r}, is passed over", FE.wake_taker("projects/x", ref)[0] == "keeper", FE.wake_taker("projects/x", ref))
    ROLES.clear()

    # ---- 3. an old name of a retired session
    registry(retired=("mover",), renamed=True); snapshot(keeper=("idle", "idle")); chain(keeper="keeper")
    for ref in (OLD, "mover2", MOVER_ID):
        who, tried = FE.wake_taker("projects/x", ref)
        check(f"3 {ref!r} (a retired session) is passed over", who == "keeper" and tried and "mover2" in tried[0], (who, tried))

    # ---- 4. the operator stored as an id
    registry(renamed=True); snapshot(mover2=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper", ops=MOVER_ID)
    check("4 an operator stored as an id is named by its present name", FE.fleet_builder() == "mover2", FE.fleet_builder())
    chain(keeper="keeper", ops=OLD)
    check("4 an operator stored as an old name is named by its present name", FE.fleet_builder() == "mover2", FE.fleet_builder())
    registry(retired=("mover",), renamed=True); chain(keeper="keeper", ops=MOVER_ID); LEAD["projects/x"] = "lead"
    ROLES["mover2"] = {"project": "projects/x"}
    check("4 an operator stored as the id of a retired session is replaced by its project's keeper", FE.fleet_builder() == "keeper", FE.fleet_builder())
    ROLES.clear()

    # ---- 5. registry.retired for every kind of reference
    registry(retired=("mover",), renamed=True)
    check("5 retired(id)", _sr.retired(MOVER_ID) is True)
    check("5 retired(short id)", _sr.retired(MOVER_ID.replace("-", "")[:8]) is True)
    check("5 retired(transcript id)", _sr.retired("11111111-1111-4111-8111-111111111110") is True)
    check("5 retired(old name)", _sr.retired(OLD) is True)
    check("5 a live id, an unknown id and an empty string are not retired", not _sr.retired(ID["keeper"]) and not _sr.retired("00000000-0000-4000-8000-0000000000ff") and not _sr.retired(""))

    # ---- 6. a board whose [client] session_links is set empty reads no registry, and the migration says why
    from stackshot.fleet import session_ids as _sid
    was = _cfg.CFG["client"]["session_links"]
    try:
        _cfg.CFG["client"]["session_links"] = ""; _sr.reset()
        check("6 an empty [client] session_links reads no registry", not _sr.available())
        rep = _sid.scan(T / "store")
        check("6 the migration's error names the empty setting", rep["errors"] and "session_links is empty" in rep["errors"][0][1], rep["errors"])
        _cfg.CFG["client"]["session_links"] = f"{tmp}/nowhere"; _sr.reset()
        check("6 a store with no registry file is told apart", "session-registry.json" in _sid.no_registry_why() and "empty" not in _sid.no_registry_why(), _sid.no_registry_why())
    finally:
        _cfg.CFG["client"]["session_links"] = was; _sr.reset()
    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)


def part_session_link():
    """Scenario test for a session's link in the fleet tool's web view: it is made of the session's permanent id, never of its display name — fixture data, no live store, no network.

Covers: [client] session_view with `{id}`: a renamed session (the old name is an alias) links by its id and is labelled with its new name; a retired session still gets its id link and its label
carries no mark; a name the registry cannot resolve (unknown, or two live sessions carry it) is linked by the name, as before; with no registry readable every link is by the name; a
template with `{name}` only is unchanged; the three places that draw a link (the board's sess_href, the Board mixin's sess_href, the terminal prompt's next line) go through it; the Android
form's prefix is read up to `{id}` too.

    tests/run-suite session_identity        -> exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="sesslink-"); T = pathlib.Path(tmp)
    VIEW = "https://sala.example.org/s/{id}"
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml
    toml = toml.replace('session_view = ""', f'session_view = "{VIEW}"', 1); assert "sala.example.org" in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state", "secrets", "touch", "brain/projects", "sala/a"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    SALA = T / "sala/a/session-registry.json"
    logging.disable(logging.INFO)

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    LIVE, GONE, TWIN1, TWIN2 = uid(1), uid(2), uid(3), uid(4)
    def row(i, name, state="live", aliases=()):
        return {"id": i, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
                "cwd": "work", "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None if state == "live" else "2026-10-22T01:00:00Z", "transcripts": []}
    ROWS = [row(LIVE, "zeta-new", aliases=["zeta-old"]), row(GONE, "gone-one", state="retired"), row(TWIN1, "twin"), row(TWIN2, "twin")]
    SALA.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in ROWS}}), encoding="utf-8")
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    now = time.time(); seen = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 60))
    (T / "fleet/a/sessions.json").write_text(json.dumps({"t-live": {"name": "zeta-new", "machine": "a", "seen": seen, "url": ""}, "t-unk": {"name": "cloud-only", "machine": "a", "seen": seen, "url": ""}}))

    fails = []
    def check(name, cond, got=None):
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

    from stackshot.fleet import sessions_registry as sr
    from stackshot.core import android_link as AL
    from stackshot.service import terminal_prompt as tp
    from stackshot.web import render as _render
    from stackshot.web.ui import render_lookup as _lookup

    sr.reset()
    check("the fixture registry is read", sr.available())
    # ---- the helper
    check("a renamed session (called by its old name) links by its id, labelled with the new name", sr.session_link("zeta-old") == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link("zeta-old"))
    check("... called by its new name, the same link", sr.session_link("zeta-new") == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link("zeta-new"))
    check("... called by its id, the same link", sr.session_link(LIVE) == (f"https://sala.example.org/s/{LIVE}", "zeta-new"), sr.session_link(LIVE))
    check("a retired session still links by its id, its label is its name with no mark", sr.retired("gone-one") and sr.session_link("gone-one") == (f"https://sala.example.org/s/{GONE}", "gone-one"), sr.session_link("gone-one"))
    check("a name the registry does not know is linked by the name", sr.session_link("cloud-only") == ("https://sala.example.org/s/cloud-only", "cloud-only"), sr.session_link("cloud-only"))
    check("a name two live sessions carry is linked by the name (no id is guessed)", sr.session_link("twin") == ("https://sala.example.org/s/twin", "twin"), sr.session_link("twin"))
    check("a name with a space is url-quoted in the fallback", sr.session_link("a b")[0] == "https://sala.example.org/s/a%20b", sr.session_link("a b"))
    check("a template with {name} only is as before (by the name)", sr.session_link("zeta-old", "https://v.example/#s={name}")[0] == "https://v.example/#s=zeta-old")
    check("no template and an empty name give no href", sr.session_link("zeta-new", "")[0] == "" and sr.session_link("")[0] == "")
    # ---- the three places
    b = _render.Board(str(T / "store"))
    check("Board.sess_href links a live pane by its id", b.sess_href("zeta-new") == f"https://sala.example.org/s/{LIVE}", b.sess_href("zeta-new"))
    check("Board.sess_href links a live pane the registry does not know by its name", b.sess_href("cloud-only") == "https://sala.example.org/s/cloud-only", b.sess_href("cloud-only"))
    check("the lookup mixin's sess_href is the same", _lookup.LookupMixin.sess_href(b, "zeta-new") == f"https://sala.example.org/s/{LIVE}", _lookup.LookupMixin.sess_href(b, "zeta-new"))
    check("the page's session name is a link to the id", f'href="https://sala.example.org/s/{LIVE}"' in b.sess_html("zeta-new"), b.sess_html("zeta-new"))
    nxt = tp._terminal_next("zeta-old", "which one?")
    check("the terminal prompt's next line carries the id link", f"https://sala.example.org/s/{LIVE}" in nxt and "zeta-old" not in nxt.split(" open ", 1)[-1].split(" and answer")[0], nxt)
    check("... a retired session's too", f"https://sala.example.org/s/{GONE}" in tp._terminal_next("gone-one", "q?"), tp._terminal_next("gone-one", "q?"))
    check("... an unknown name's by the name", "https://sala.example.org/s/cloud-only" in tp._terminal_next("cloud-only", "q?"), tp._terminal_next("cloud-only", "q?"))
    # ---- [fleet] operator_session as the new name, the old name or the id: one project
    from stackshot.service import stall as _stall
    _cfg_get, _roles = _stall._cfg.get, _stall._anc.session_roles
    _stall._anc.session_roles = lambda *a, **k: {"zeta-new": {"role": "back", "project": "projects/example"}}
    try:
        for who in ("zeta-new", "zeta-old", LIVE):
            _stall._cfg.get = lambda sect, key, *a, _w=who, **k: _w if (sect, key) == ("fleet", "operator_session") else _cfg_get(sect, key, *a, **k)
            got = _stall.stall_pause_log_project()
            check(f"operator_session {who}: its project", got == "projects/example", got)
    finally:
        _stall._cfg.get, _stall._anc.session_roles = _cfg_get, _roles
    # ---- Android
    p = f'<a href="https://sala.example.org/s/{LIVE}" target="_blank" rel="noopener">x</a>'
    check("the Android form reads the prefix up to {id}", AL.plain_session_links(p, VIEW) == f'<a href="https://sala.example.org/s/{LIVE}">x</a>', AL.plain_session_links(p, VIEW))
    check("... and a template that starts with {id} changes nothing", AL.plain_session_links(p, "{id}") == p)
    # ---- no registry readable
    SALA.unlink(); sr.reset()
    os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"
    check("no registry readable: the link is by the name", sr.session_link("zeta-new") == ("https://sala.example.org/s/zeta-new", "zeta-new") and sr.session_link("zeta-old")[0].endswith("/s/zeta-old"), sr.session_link("zeta-new"))
    check("... also in the terminal prompt's line", "https://sala.example.org/s/zeta-new" in tp._terminal_next("zeta-new", "q?"), tp._terminal_next("zeta-new", "q?"))

    print(f"session_link: {'FAIL' if fails else 'ok'} ({len(fails)} failed)")
    sys.exit(1 if fails else 0)


def part_rename_lookups():
    """Scenario test: one session is registered, then renamed, and every place that finds a session by name finds the same session after the rename; fixture data, no live store, no network, no
server process (the real registry code paths, in-process, on a temporary config; the sala registry is a fixture file in a temporary directory, never the host's).

The session keeps its permanent id through the rename, and the name it had is kept as an alias. Each group below asks the same question of one place that looks a session up by a name: is
the session found under the OLD name, under the NEW name and under its id, and is a session that only shares an old name left alone?

  1  notice delivery     push.resolve finds the live pane by the new name and by the old one; the old name another live session holds now finds no pane of the renamed one
  2  the hub             anchors.session_hubs lists the project hub for the new name, the old name and the id, whether the page lists the old or the new name
  3  hold and release    a hold file written under the old name is honoured by push.paused and by inbox.take; a hold made under the old name and released under the new name (or the id) is cleared
  4  the project record  the registry's rename (clients.register, follow_session_rename) and the agent_rename verb move the agent's record entry and its keeper mark to the new name; the page's own lines are left as they are
  5  the message log     an item mover and a message sender written under the old name resolve to the renamed session (retired_recipient._sender_session, gone_why, messaging._idset)

    tests/run-suite session_identity       → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="renametest-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry, never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", PUSH_INBOX_WAIT="0.05", ANCHOR_PUSH_SOURCE="msg")
    for k in ("STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "ANCHOR_PUSH_FORCE"): os.environ.pop(k, None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "sala/a", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
    PERM, PERM_B, PERM_C = uid(101), uid(102), uid(103)          # the session that is renamed, a bystander, a session that takes the old name
    TR, TR_B, TR_C = uid(201), uid(202), uid(203)                # their transcript ids
    OLD, NEW, BYS = "rn-desk-old", "rn-desk-new", "rn-bystander"
    REGF = T / "sala/a/session-registry.json"
    def reg_row(sid, name, aliases=(), tr=(), state="live"):
        return {"id": sid, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name, "cwd": "/work/example",
                "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": t, "machine": "a", "at": "2026-10-21T21:00:00Z"} for t in tr]}
    def put_registry(*rows):
        REGF.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in rows}}))
        os.utime(REGF, ns=(time.time_ns() + put_registry.n * 10**9,) * 2); put_registry.n += 1; sr.reset()
    put_registry.n = 1

    from stackshot.fleet import sessions_registry as sr; sr.TTL = 0          # a look at the directory on every call: the test rewrites the registry at once
    from stackshot.fleet import push, inbox, inbox_holds as ih, clients as CL, retired_recipient as rr
    from stackshot.anchors import anchors as A
    from stackshot.service import messaging as _messaging
    from stackshot.service import projects as psvc
    from stackshot.web import server  # noqa: F401  — installs the server's hooks (the registry's rename callback among them)
    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import project_verbs as pv
    from stackshot.router import page_debt

    # the session as it is registered: named OLD, one pane on this box under that name, and a bystander that is never renamed
    put_registry(reg_row(PERM, OLD, tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
    check("setup: the registry resolves the session by name, id and transcript", all(sr.resolve(x) == PERM for x in (OLD, PERM, TR)) and sr.resolve(BYS) == PERM_B)
    panes = T / "panes"; panes.mkdir(); push.REG = str(panes)
    def put_pane(tag, name, sid):
        (T / f"{tag}.sock").write_text("")
        (panes / f"{tag}.json").write_text(json.dumps({"name": name, "sessionId": sid, "pid": os.getpid(), "messagingSocketPath": str(T / f"{tag}.sock"), "updatedAt": 5}))
        return str(T / f"{tag}.sock")
    SOCK, SOCK_B = put_pane("desk", OLD, TR), put_pane("bys", BYS, TR_B)
    check("before the rename: the pane is found by its name, the bystander's by its own", push.resolve(OLD) == SOCK and push.resolve(BYS) == SOCK_B and push.resolve(NEW) == "")

    # ---- the rename: the pane's name changes, the registry keeps the old name as an alias, and the fleet's client registry sees the new name
    (panes / "desk.json").write_text(json.dumps({"name": NEW, "sessionId": TR, "pid": os.getpid(), "messagingSocketPath": SOCK, "updatedAt": 6}))
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
    check("the rename: the registry keeps the session's id, takes the new name and keeps the old one as an alias", sr.resolve(NEW) == PERM and sr.resolve(OLD) == PERM and sr.display_name(OLD) == NEW and OLD in sr.names_of(NEW))

    # ---- 1. notice delivery
    check("1 push.resolve: the new name finds the pane", push.resolve(NEW) == SOCK, push.resolve(NEW))
    check("1 push.resolve: the old name finds the same pane", push.resolve(OLD) == SOCK, push.resolve(OLD))
    check("1 push.resolve: the session id finds it, and the bystander still finds its own pane", push.resolve(PERM) == SOCK and push.resolve(BYS) == SOCK_B, (push.resolve(PERM), push.resolve(BYS)))
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]), reg_row(PERM_C, OLD, aliases=[], tr=[TR_C]))
    SOCK_C = put_pane("taker", OLD, TR_C)
    check("1 push.resolve: an old name another live session holds now finds that session's pane, and the renamed session is found by its new name",
          push.resolve(OLD) == SOCK_C and push.resolve(NEW) == SOCK, (push.resolve(OLD), push.resolve(NEW)))
    (panes / "taker.json").unlink()
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

    # ---- 2. the hub
    HUB, NM = "projects/rn", {}
    check("2 session_hubs: a page that still lists the agent under its old name gives the hub for the new name, the old name and the id",
          all(A.session_hubs(n, {HUB: {"agents": {OLD: {}}}}, NM) == [HUB] for n in (NEW, OLD, PERM)), [A.session_hubs(n, {HUB: {"agents": {OLD: {}}}}, NM) for n in (NEW, OLD, PERM)])
    check("2 session_hubs: a page that lists the new name gives the hub for the old name and the new one",
          all(A.session_hubs(n, {HUB: {"agents": {NEW: {}}}}, NM) == [HUB] for n in (NEW, OLD)), [A.session_hubs(n, {HUB: {"agents": {NEW: {}}}}, NM) for n in (NEW, OLD)])
    check("2 session_hubs: a page that lists only the bystander gives the renamed session no hub, and a page that lists the renamed one gives the bystander none",
          A.session_hubs(NEW, {HUB: {"agents": {BYS: {}}}}, NM) == [] and A.session_hubs(BYS, {HUB: {"agents": {OLD: {}}}}, NM) == [])
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C]))
    check("2 session_hubs: an old name another live session holds now is that session's, not the renamed one's",
          A.session_hubs(NEW, {HUB: {"agents": {OLD: {}}}}, NM) == [] and A.session_hubs(OLD, {HUB: {"agents": {OLD: {}}}}, NM) == [HUB])
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

    # ---- 3. hold and release
    FLAGS = inbox.FLAGS; held, held_api = FLAGS / "held-msg.txt", FLAGS / "held-api-msg.txt"
    live = {TR: NEW}
    for f in (held, held_api): f.write_text("", encoding="utf-8")
    iid = inbox.put(NEW, "a line for the renamed session", "msg", sender="tester")
    held.write_text(OLD + "\n", encoding="utf-8")
    check("3 push.paused: a hold file written under the old name holds the renamed session, and no other", push.paused(NEW) and push.paused(OLD) and not push.paused(BYS), (push.paused(NEW), push.paused(OLD), push.paused(BYS)))
    check("3 inbox.take: …and holds its queued line", inbox.take(live, only_src="msg", now=time.time()) == [])
    held.write_text("", encoding="utf-8")
    ih.hold([OLD], ["msg"])
    check("3 inbox_holds.hold: a hold made through the API under the old name holds the renamed session", push.paused(NEW) and OLD in held_api.read_text() and not push.paused(BYS), held_api.read_text())
    rel = ih.release([NEW], ["msg"])
    check("3 inbox_holds.release: a release by the new name clears the line that lists only the old name", rel["released"]["msg"] == [OLD] and not push.paused(NEW) and OLD not in held_api.read_text(), (rel, held_api.read_text()))
    ih.hold([OLD], ["msg"]); rel = ih.release([PERM], ["msg"])
    check("3 inbox_holds.release: a release by the id clears it too", rel["released"]["msg"] == [OLD] and not push.paused(NEW), rel)
    ih.hold([OLD], ["msg"]); rel = ih.release([OLD], ["msg"])
    check("3 inbox_holds.release: a release by the old name itself clears it", rel["released"]["msg"] == [OLD] and not push.paused(NEW), rel)
    check("3 inbox.take: with the hold gone the queued line is offered to the pane", [t["session"] for t in inbox.take(live, only_src="msg", now=time.time())] == [TR])
    inbox.ack([iid])
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C])); held.write_text(OLD + "\n", encoding="utf-8")
    check("3 push.paused: an old name another live session holds now holds that session, not the renamed one", not push.paused(NEW) and push.paused(OLD), (push.paused(NEW), push.paused(OLD)))
    held.write_text("", encoding="utf-8")
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

    # ---- 4. the project record: the registry's rename and the agent_rename verb
    REC = T / "store/project-record.json"
    PID, PID_O = "prj_%08x" % 0x2e0000c0, "prj_%08x" % 0x2e0000c1
    FRONT0, FRONT1, BUILD, OTHER = "rn-proj-main", "rn-proj-lead", "rn-proj-hand", "rn-other-main"
    def page(key, front, back):
        q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text("---\n" + "\n".join(["type: project", f"title: {key}", "status: active", "agents:", *[f"  {n}: talks to the member" for n in front], "  background:", *[f"    {n}: builds it" for n in back]]) + "\n---\n\n# x\n", encoding="utf-8")
    def rec(): return json.loads(REC.read_text(encoding="utf-8"))
    def proj_world(front):
        page("projects/rnp", [front], [BUILD]); page("projects/rno", [OTHER], [])
        REC.write_text(json.dumps({"projects_schema": 1, "ids": {PID: "projects/rnp", PID_O: "projects/rno"}, "projects": {
            PID: {"name": "rn-proj", "page": "projects/rnp", "agents": {front: {"role": "front", "mandate_line": "talks to the member", "keeper": True}, BUILD: {"front": False, "mandate_line": "builds it", "role": "builder"}}},
            PID_O: {"name": "rn-other", "page": "projects/rno", "agents": {OTHER: {"role": "front", "mandate_line": "talks"}}}}}), encoding="utf-8")
        p.cmd_registry(quiet=True)
    IOP = page_debt.PlainIO(); psvc.PAGE_IO = IOP
    M, U, UB = "box-rn", "8a000000-0000-4000-8000-0000000000a1", "8b000000-0000-4000-8000-0000000000b1"
    def reg_client(uuid, name): return CL.register(M, {"uuid": uuid, "name": name, "name_source": "user"})
    rd = lambda: (T / "brain/projects/rnp.md").read_text(encoding="utf-8")
    proj_world(FRONT0); reg_client(U, FRONT0); reg_client(UB, BUILD)
    reg_client(U, FRONT1); ag = rec()["projects"][PID]["agents"]
    check("4 registry rename: the agent's record entry, its role, its mandate and its keeper mark move to the new name, and the other agent stays",
          FRONT0 not in ag and ag.get(FRONT1, {}).get("keeper") is True and ag[FRONT1].get("role") == "front" and ag[FRONT1].get("mandate_line", "").startswith("talks to the member") and BUILD in ag, ag)
    check("4 registry rename: the page's own agents lines are not written, and another project's agent is as it was", "  " + FRONT0 + ":" in rd() and FRONT1 + ":" not in rd() and OTHER in rec()["projects"][PID_O]["agents"], rd())
    proj_world(FRONT0); r = pv.agent_rename(PID, FRONT0, FRONT1, io=IOP); ag = rec()["projects"][PID]["agents"]
    check("4 agent_rename verb: the same move through the verb: entry and keeper mark, the page's agents lines as they were, with the keeper reported", r["result"] == "renamed" and r.get("keeper") == {"from": FRONT0, "to": FRONT1} and ag.get(FRONT1, {}).get("keeper") is True and FRONT0 not in ag and "  " + FRONT0 + ":" in rd() and FRONT1 + ":" not in rd(), (r, ag))
    r2 = pv.agent_rename(PID, FRONT0, FRONT1, io=IOP)
    check("4 agent_rename verb: said again it is already renamed and nothing moves", r2["result"] == "already renamed" and rec()["projects"][PID]["agents"] == ag, r2)
    # the hub follows the project record's rename too: the page lists the new name, and the old name and the id still find the hub
    put_registry(reg_row(PERM, FRONT1, aliases=[FRONT0], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
    check("4 session_hubs: after the record followed the rename, the old name and the new name give the same hub", A.session_hubs(FRONT0, {HUB: {"agents": {FRONT1: {}}}}, NM) == A.session_hubs(FRONT1, {HUB: {"agents": {FRONT1: {}}}}, NM) == [HUB])
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

    # ---- 5. an item mover and a message sender written under the old name
    def hb(name, gone=None):
        return {"name": name, "machine": "a", "url": "", "seen": "x", **({"gone": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - gone))} if gone else {})}
    view = ({TR: hb(NEW), uid(230): hb(OLD, 7200)}, {})           # the session runs under its new name; the stale heartbeat row of the old name is long gone
    check("5 retired_recipient._sender_session: a sender label with the old name stands for the running renamed session", rr._sender_session(OLD, view) == NEW, rr._sender_session(OLD, view))
    check("5 retired_recipient._sender_session: the new name stands for itself", rr._sender_session(NEW, view) == NEW)
    check("5 retired_recipient._sender_session: …and a label with a person's script name stands for no session", rr._sender_session("deploy-script", view) == "")
    check("5 retired_recipient.gone_why: a line for the old name is a renamed session's, not a pane gone", rr.gone_why(OLD, view=view) == f"an old name of {NEW}", rr.gone_why(OLD, view=view))
    check("5 messaging._idset: the spellings of the session in the message log hold the new name, the old name and the id, from either",
          {NEW, OLD} <= _messaging._idset(NEW, {}) and {NEW, OLD} <= _messaging._idset(OLD, {}) and PERM.casefold() in _messaging._idset(OLD, {}), (_messaging._idset(NEW, {}), _messaging._idset(OLD, {})))
    check("5 messaging._idset: the bystander's spellings hold none of the renamed session's", not ({NEW, OLD} & _messaging._idset(BYS, {})))
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C]))
    view_c = ({TR: hb(NEW), TR_C: hb(OLD)}, {})
    check("5 an old name another live session holds now is that session's: not in the renamed session's spellings, and not its sender", OLD not in _messaging._idset(NEW, {}) and rr._sender_session(OLD, view_c) == OLD, (_messaging._idset(NEW, {}), rr._sender_session(OLD, view_c)))
    put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" if not fails else f"{len(fails)} check(s) failed")
    sys.exit(1 if fails else 0)


def part_roles_conversation_id():
    """Scenario test: roles.json carries each session's conversation id beside its name.

sala's session list gives every session an `id`; a reader that has a conversation id (not a name) can then look the session up in roles.json. The id is an additive field of the
entry (`"id"`), left out whenever sala is not read, and never invented. Covered:

  1  ids_of: every name and alias of a row maps to the row's id; a row with no id, or no name, adds nothing; a name two rows hold keeps the row that is not retired; no rows (sala
     unreadable) give None, and junk rows never raise
  2  file_roles with ids: a listed name carries its id, an alias of a live session too, a name with no id carries none; no ids (None) is exactly the output without the argument
  3  a session renamed by hand: the new name's copy of the old entry carries the new name's own id, never the old name's
  4  one roles build writes the ids into roles.json from the one `sala sessions` read, and with sala unreadable no entry carries an id

A fake `sala` script stands in for the real one (STACKSHOT_SALA); fixture pages, no network.    tests/run-suite session_identity        → exit 0 / 1"""
    import importlib.util, json, os, re, sys, pathlib, logging, stat
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rolesconvid-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets", "bin", "links"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    # the fake sala: mode and the rows come from files beside it; every call is counted
    FAKE = T / "bin/sala"
    FAKE.write_text(f"""#!/usr/bin/env python3
import json, sys
d = {str(T / "bin")!r}
open(d + "/calls", "a").write("x")
if open(d + "/mode").read().strip() == "fail": sys.exit(3)
print(json.dumps({{"schema": 1, "sessions": json.load(open(d + "/rows.json"))}}))
""", encoding="utf-8")
    FAKE.chmod(FAKE.stat().st_mode | stat.S_IXUSR)
    def sala(rows, mode="ok"):
        (T / "bin/mode").write_text(mode); (T / "bin/rows.json").write_text(json.dumps(rows)); (T / "bin/calls").write_text("")
    calls = lambda: len((T / "bin/calls").read_text())
    os.environ["STACKSHOT_SALA"] = str(FAKE)
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    page("projects/one.md", "type: project\ntitle: One\ndisplay-name: home-one\nagents:\n  home-one-main: talks to the owner\n  home-one-old: the line nobody edited\nstatus: active")
    page("projects/two.md", "type: project\ntitle: Two\ndisplay-name: home-two\nagents:\n  home-two-main: talks to the owner\n  home-two-noid: has no id\nstatus: active")
    page("projects/hand.md", "type: project\ntitle: Hand\ndisplay-name: home-hand-page\nagents:\n  home-hand-main: talks to the owner\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    from stackshot.projects import pages as p; from stackshot.anchors import anchors as A; from stackshot.fleet import renamed_agents as RA
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.fleet import clients as C
    C._links_dir = lambda: T / "links"
    from stackshot.projects import project_registry as PR
    p.cmd_registry(quiet=True)

    ROWS = [{"name": "home-one-main", "id": "id-one", "state": "live", "aliases": ["home-one-old"]},
            {"name": "home-two-main", "id": "id-two", "state": "live", "aliases": []},
            {"name": "home-two-noid", "state": "live", "aliases": []},
            {"name": "home-dup", "id": "id-dup-gone", "state": "retired", "aliases": []},
            {"name": "home-dup", "id": "id-dup-live", "state": "live", "aliases": []},
            {"name": "home-hand", "id": "id-hand", "state": "live", "aliases": []},
            {"name": "home-hand-main", "id": "id-hand-main", "state": "live", "aliases": []}]

    # ---- 1. ids_of
    got = A.ids_of(ROWS)
    check("1: a name and every alias of a row map to the row's id", got.get("home-one-main") == "id-one" and got.get("home-one-old") == "id-one" and got.get("home-two-main") == "id-two", got)
    check("1: a row with no id adds nothing", "home-two-noid" not in got, got)
    check("1: a name two rows hold keeps the row that is not retired, whichever comes first", got.get("home-dup") == "id-dup-live" and A.ids_of(ROWS[3:5][::-1]).get("home-dup") == "id-dup-live", got)
    check("1: no rows (sala unreadable) give None, no rows at all give {}", A.ids_of(None) is None and A.ids_of([]) == {})
    check("1: junk rows never raise and add nothing", A.ids_of(["junk", None, {"name": ""}, {"name": "x", "id": 5}, {"name": "y", "id": "id-y", "aliases": "z"}]) == {"y": "id-y"})

    A_ROW = {"name": "home-a", "id": "id-a", "state": "live", "aliases": ["home-reused"]}
    B_ROW = {"name": "home-reused", "id": "id-b", "state": "live", "aliases": []}
    check("1: a name keeps its own row's id when another row lists it as an alias (alias row first)", A.ids_of([A_ROW, B_ROW]).get("home-reused") == "id-b", A.ids_of([A_ROW, B_ROW]))
    check("1: …and with the name's row first", A.ids_of([B_ROW, A_ROW]).get("home-reused") == "id-b", A.ids_of([B_ROW, A_ROW]))
    check("1: …the alias holder keeps its own name", A.ids_of([A_ROW, B_ROW]).get("home-a") == "id-a" and A.ids_of([B_ROW, A_ROW]).get("home-a") == "id-a")
    check("1: an alias no row holds as a name still maps to its row", A.ids_of([A_ROW]).get("home-reused") == "id-a", A.ids_of([A_ROW]))
    check("1: a retired name holder still beats a live alias holder", A.ids_of([A_ROW, {**B_ROW, "state": "retired"}]).get("home-reused") == "id-b")
    AL_GONE = {"name": "home-p", "id": "id-p-gone", "state": "retired", "aliases": ["home-old"]}
    AL_LIVE = {"name": "home-q", "id": "id-q-live", "state": "live", "aliases": ["home-old"]}
    check("1: two rows aliasing one old name: the row not retired wins, whichever comes first", A.ids_of([AL_GONE, AL_LIVE]).get("home-old") == "id-q-live" and A.ids_of([AL_LIVE, AL_GONE]).get("home-old") == "id-q-live")
    check("1: two live rows aliasing one old name: the first wins", A.ids_of([AL_LIVE, {**AL_LIVE, "name": "home-r", "id": "id-r"}]).get("home-old") == "id-q-live")

    # ---- 2. file_roles with ids
    reg = A.registry(); live = {n for r in ROWS for n in [r["name"], *r["aliases"]]}
    plain = A.file_roles(reg, live, {})
    withid = A.file_roles(reg, live, {}, None, got)
    check("2: a listed name carries its id", withid["home-one-main"].get("id") == "id-one" and withid["home-two-main"].get("id") == "id-two", withid.get("home-one-main"))
    check("2: an alias of a live session carries the session's id", withid["home-one-old"].get("id") == "id-one", withid.get("home-one-old"))
    check("2: a name with no id carries none", "id" not in withid["home-two-noid"], withid["home-two-noid"])
    check("2: nothing else changes: with the id taken out every entry is the entry without ids", {n: {k: v for k, v in e.items() if k != "id"} for n, e in withid.items()} == plain)
    check("2: no ids (None) is exactly the output without the argument, with and without the roster path", A.file_roles(reg, live, {}, None, None) == plain and not any("id" in e for e in plain.values()))
    check("2: ids {} adds nothing", A.file_roles(reg, live, {}, None, {}) == plain)
    sr = A.session_roles(reg, live, {}, got)
    check("2: session_roles takes the ids too", sr["home-one-main"].get("id") == "id-one" and "id" not in sr["home-two-noid"], sr.get("home-one-main"))

    # ---- 3. a session renamed by hand
    ren = A.file_roles(reg, live | {"home-hand"}, {"home-hand-main": "home-hand"}, None, got)
    check("3: with the rename given, the copy under the new name carries the new name's id", ren["home-hand"].get("id") == "id-hand" and ren["home-hand-main"].get("renamed_to") == "home-hand" and ren["home-hand-main"].get("id") == "id-hand-main", (ren.get("home-hand"), ren.get("home-hand-main")))
    only_old = A.file_roles(reg, live | {"home-hand"}, {"home-hand-main": "home-hand"}, None, {"home-hand-main": "id-hand-main"})
    check("3: a new name with no id of its own gets none (the old name's id is never copied over)", "id" not in only_old["home-hand"] and only_old["home-hand-main"].get("id") == "id-hand-main", only_old.get("home-hand"))

    # ---- 4. a roles build
    RJ = T / "state/roles.json"
    sala(ROWS)
    check("4: a roles build writes the file", PR._roles_sync(now=1_800_000_000.0) is True and RJ.exists())
    S = json.loads(RJ.read_text())["sessions"]
    check("4: the entries carry the ids of the rows the build read", S["home-one-main"].get("id") == "id-one" and S["home-one-old"].get("id") == "id-one" and S["home-two-main"].get("id") == "id-two", S.get("home-one-main"))
    check("4: a name with no id carries none", "id" not in S["home-two-noid"], S.get("home-two-noid"))
    check("4: sala is read once per build", calls() == 1, calls())
    sala(ROWS, mode="fail")
    check("4: sala unreadable: the file is rewritten with no id and no live flag on any entry", PR._roles_sync(now=1_800_000_100.0) is True, None)
    S = json.loads(RJ.read_text())["sessions"]
    check("4: …no entry carries an id", S and not any("id" in e for e in S.values()), [n for n, e in S.items() if "id" in e])

    print(("ok" if not fails else "FAILED") + f": roles conversation id scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "session_identity", [("session_id_taker", part_session_id_taker, []), ("session_link", part_session_link, []), ("rename_lookups", part_rename_lookups, []), ("roles_conversation_id", part_roles_conversation_id, [])])
