"""A board's kind, its personal home and the rule for its name.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite board_kinds  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_board_kind():
    """Scenario test for the kind of a board: `[board] kind = "personal" | "shared"`. A board with no kind, or any other word, is shared. A capability that reads a person's own accounts
(a mailbox, Drive, a Slack direct message, a repo's notifications) is allowed only on a personal board and only for its owner and the owner's agents (the machine token stands for the owner).
Fixture data in a temp folder, no network, no server socket.

Covered:
  * the reader (core/config.py kind_of, board_kind, personal_owner_ok): missing, a bad word, `personal`, `shared` (any case); the caller check (the owner, another address, an empty caller).
  * the sent-mail watch (service/sent_match.py mode): off on a shared board and with no kind whatever the setting says, as set on a personal board.
  * the anchors tool: the add of `gmail:` and `drive:` (also a Slack direct message and a repo's notifications) is refused on a shared board, for a caller who is not the owner and for no caller,
    each with the rule in one sentence and the key to set; allowed on a personal board for the owner; a GitHub issue anchor and a removal are never refused.
  * the anchor hub (anchorhub/core.py load_board_routes): a route of a Gmail anchor to a shared board (or one with no kind) is dropped and said once with the board's name, a route to a personal
    board is kept, and a GitHub issue route to a shared board is kept; the main board is judged by its own kind.
  * boards.listing carries each board's kind; board-create writes `[board] kind` (shared by default, personal on request, refused for a personal board with two addresses).
  * the tool text: the instructions text, the sessions answer and the brief answer carry the kind.
  * the config notes: a bad kind, a board with [anchor_hub] settings and no kind, a personal board with two members; none for a board that says its kind.

    tests/run-suite board_kinds        -> exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, tomllib, types
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="board-kind-"); T = pathlib.Path(tmp)
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    OWNER = "you@example.com"
    BASE = _instance.apply(_instance.base_toml())
    BASE = BASE.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in BASE


    def toml_of(root: pathlib.Path, kind: str | None, extra: str = "") -> str:
        t = BASE
        for key, val in (("repo", root), ("store", root / "store"), ("markdown", root / "board.md"), ("brain", root / "brain"), ("state", root / "state"), ("secrets", root / "secrets"), ("project_touch", root / "touch")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
        t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
        t, n = re.subn(r'(?m)^kind = "shared"[^\n]*\n', f'kind = "{kind}"\n' if kind else "", t, count=1); assert n == 1      # the example's own line, replaced or taken away
        return t + extra


    page = lambda name, sess: {"title": name, "name": name, "org": "home", "tags": [], "type": "project", "name_line": sess, "agents": {sess + "-main": "talks"}, "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": f"https://example.invalid/{name}"}
    GM, GH = "gmail:q:from:pat", "github:acme/widgets#7"


    def make_board(root: pathlib.Path, kind: str | None, urls: list[str], extra: str = "") -> pathlib.Path:
        for d in ("store/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects", "fleet/a"): (root / d).mkdir(parents=True, exist_ok=True)
        (root / "stackshot.toml").write_text(toml_of(root, kind, extra), encoding="utf-8")
        (root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page("Alpha", "home-beta")}}))
        _stored_roles.backfill(root / "store")
        (root / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
        (root / "store/next-id").write_text("10")
        (root / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": None, "added": 1, "by": "t"} for u in urls]}))
        return root


    main_root = make_board(T / "main", None, [], f'\n[board_create]\nboards_dir = "{T / "boards"}"\n')
    for name, kind in (("pers", "personal"), ("shar", "shared"), ("nokind", None), ("bad", "family")):
        make_board(T / "boards" / name, kind, [GM, GH])
    (T / "fleet/a").mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({}))
    os.environ.update(STACKSHOT_CONFIG=str(main_root / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet")); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("ANCHOR_HUB_ALLOW_SELF", None)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)

    from stackshot.core import config as cfg, boards as _boards, config_notes, members as _members

    # ---- the reader
    check("reader: no key is shared", cfg.kind_of(None) == "shared")
    check("reader: a bad word is shared", cfg.kind_of("family") == "shared" and cfg.kind_of(True) == "shared" and cfg.kind_of("") == "shared" and cfg.kind_of(["personal"]) == "shared")
    check("reader: personal and shared, any case and spaces", cfg.kind_of("personal") == "personal" and cfg.kind_of(" Personal ") == "personal" and cfg.kind_of("SHARED") == "shared")
    check("reader: board_kind of a config dict", cfg.board_kind({"board": {"kind": "personal"}}) == "personal" and cfg.board_kind({"board": {}}) == "shared" and cfg.board_kind({}) == "shared")
    check("reader: the main config of this run has no kind and so is shared", cfg.board_kind() == "shared", cfg.get("board"))


    def set_kind(kind: str | None) -> None:
        b = cfg.CFG.setdefault("board", {})
        if kind is None: b.pop("kind", None)
        else: b["kind"] = kind


    set_kind("personal")
    check("caller: the owner is let in on a personal board", cfg.personal_owner_ok(OWNER))
    check("caller: another address is not", not cfg.personal_owner_ok("other@example.com"))
    check("caller: an empty caller is not", not cfg.personal_owner_ok(""))
    set_kind("shared")
    check("caller: nobody is let in on a shared board, the owner included", not cfg.personal_owner_ok(OWNER))
    set_kind(None)
    check("caller: nobody is let in on a board with no kind", not cfg.personal_owner_ok(OWNER))

    # ---- the sent-mail watch
    from stackshot.service import sent_match
    cfg.CFG.setdefault("anchor_hub", {})["sent_mail_watch"] = "on"
    for kind, want in (("personal", "on"), ("shared", "off"), (None, "off"), ("family", "off")):
        set_kind(kind)
        check(f"sent mail: kind {kind!r} with the watch on reads {want}", sent_match.mode() == want, sent_match.mode())
    cfg.CFG["anchor_hub"]["sent_mail_watch"] = "count"; set_kind("personal")
    check("sent mail: count on a personal board stays count", sent_match.mode() == "count")
    set_kind("shared")
    check("sent mail: count on a shared board is off", sent_match.mode() == "off")
    cfg.CFG["anchor_hub"]["sent_mail_watch"] = "off"; set_kind("personal")
    check("sent mail: off stays off on a personal board", sent_match.mode() == "off")

    # ---- the anchors tool
    (main_root / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page("Alpha", "home-beta")}}))
    _stored_roles.backfill(main_root / "store")
    from stackshot.web import server
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import anchors as _wt_anchors
    _env.no_publish()
    stored = lambda: [e["url"] for e in json.loads((main_root / "store/anchors.json").read_text()).get("projects/alpha", [])]


    def add(who: str, *urls: str) -> str:
        try:
            return "OK " + _wt_anchors._anchors("projects/alpha", add=list(urls), who=who)
        except Exception as e:  # noqa: BLE001
            return f"REFUSED {e}"


    for kind in ("shared", None):
        set_kind(kind)
        for u in ("gmail:q:from:pat", "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD", "github:acme/widgets@notifications"):
            out = add(OWNER, u)
            check(f"tool: {u} is refused on a board of kind {kind!r}, for the owner too, naming the rule and the key",
                  out.startswith("REFUSED") and "shared board: never" in out and 'kind = "personal"' in out and "[board]" in out and u not in stored(), out)
    check("tool: nothing was stored by the refusals", stored() == [], stored())
    out = add(OWNER, "gmail:q:from:pat")
    check("tool: the shared-board refusal ends with the way through: park with a date, or ask the member", all(w in out for w in ("Do not anchor here", "`until`", "`wait_reason`", 'wait_kind="time"', "wait_basis")) and out.endswith("as the item's decision"), out)
    from stackshot.service import wait_gates as _wt_waits
    try:
        _wt_waits._anchor_wait_gate({}, {"wait_kind": "anchor", "wait_anchor": "gmail:q:from:pat", "project": "projects/alpha"}, creating=True); out = ""
    except Exception as e:  # noqa: BLE001
        out = str(e)
    check("wait gate: on a shared board an account anchor wait is refused with the way through, not told to add the anchor", "Do not anchor here" in out and "Add the anchor first" not in out, out)
    out = add(OWNER, "https://github.com/acme/widgets/pull/12")
    check("tool: a GitHub pull request anchor is not an account read and is added on a shared board", out.startswith("OK") and "https://github.com/acme/widgets/pull/12" in stored(), out)
    set_kind("personal")
    for who, why in (("other@example.com", "not this board's person"), ("", "No signed-in caller")):
        out = add(who, GM)
        check(f"tool: on a personal board the caller {who!r} is refused ({why})", out.startswith("REFUSED") and why in out and "personal board: that person" in out.lower() and GM not in stored(), out)
    out = add(OWNER, GM, "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD")
    check("tool: the owner of a personal board adds Gmail, Drive and a Slack direct message", out.startswith("OK") and all(u in stored() for u in (GM, "drive:1AbCdEfGhIjKlMn", "slack:D0123ABCD")), (out[:300], stored()))
    set_kind("shared")
    try:
        _wt_anchors._anchors("projects/alpha", remove=[GM], who=OWNER); removed = GM not in stored()
    except Exception as e:  # noqa: BLE001
        removed = False; print("remove:", e)
    check("tool: a removal is never refused on a shared board (what it holds can be taken off)", removed, stored())
    check("anchors: reads_own_account tells the shapes", all(cfg_ for cfg_ in (
        __import__("stackshot.anchors.anchors", fromlist=["x"]).reads_own_account(a) for a in (GM, "gmail:abcdef0123456789", "drive:xyz", "slack:D01", "github:o/r@notifications")))
        and not any(__import__("stackshot.anchors.anchors", fromlist=["x"]).reads_own_account(a) for a in (GH, "slack:C01", "notion:" + "a" * 32, "github:o/r@releases", "")))

    # ---- the boards' kinds and the hub's route filter
    set_kind(None)
    found, _skipped = _boards.listing()
    kinds = {b.name: b.kind for b in found}
    check("boards: each board carries its kind; none and a bad word are shared", kinds == {"main": "shared", "pers": "personal", "shar": "shared", "nokind": "shared", "bad": "shared"}, kinds)
    from stackshot.anchors.anchorhub import core
    logs: list[str] = []
    class Grab(logging.Handler):
        def emit(self, r): logs.append(r.getMessage())
    core.log.addHandler(Grab()); core.log.setLevel(logging.INFO); logging.disable(logging.NOTSET)
    routes = core.load_board_routes()
    check("hub: every board is read", set(routes) == {"pers", "shar", "nokind", "bad"}, sorted(routes))
    check("hub: the Gmail route to the personal board is kept", GM in routes["pers"] and GH in routes["pers"], sorted(routes["pers"]))
    for n in ("shar", "nokind", "bad"):
        check(f"hub: the Gmail route to {n} is dropped and its GitHub route kept", GM not in routes[n] and GH in routes[n], sorted(routes[n]))
    said = [m for m in logs if "not personal" in m]
    check("hub: each dropped board is named in one line", all(any(f"board {n} is " in m and GM in m for m in said) for n in ("shar", "nokind", "bad")) and not any("board pers " in m for m in said), said)
    before = len(said); core.load_board_routes(); core.load_board_routes()
    check("hub: the same drop is not said again at every pass", len([m for m in logs if "not personal" in m]) == before, logs[-3:])
    bind = core.load_bindings()
    check("hub: the union the receivers watch holds the personal board's Gmail anchor (and the shared boards' GitHub one)", GM in bind and GH in bind, sorted(bind))
    check("hub: a shared board's own binding set never holds the Gmail anchor", all(GM not in core._BOARD_BINDINGS[n] for n in ("shar", "nokind", "bad")) and GM in core._BOARD_BINDINGS["pers"], {k: sorted(v) for k, v in core._BOARD_BINDINGS.items()})
    check("hub: _personal_only judges by the kind it is given", core._personal_only("x", "personal", {GM: []}) == {GM: []} and core._personal_only("x", "shared", {GM: [], GH: []}) == {GH: []})
    core._cfg.CFG["board"]["kind"] = "shared"
    (main_root / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": GM, "items": None, "added": 1, "by": "t"}]}))
    core.load_bindings()
    check("hub: the main board is judged by its own kind (shared drops its Gmail binding)", GM not in core._MAIN_BINDINGS, sorted(core._MAIN_BINDINGS))

    # ---- board-create
    from stackshot import cli
    from stackshot.core import board_create as bc
    owner_cfg = tomllib.loads(BASE)
    for kind, members, want in (("shared", ("a@example.com", "b@example.com"), "shared"), ("personal", ("a@example.com",), "personal")):
        req = bc.Request("lab", members, 8051, "", 0, bc.check_kind(kind, members))
        plan = types.SimpleNamespace(name="lab", home=T / "labhome", admin="", address="postgresql://lab@127.0.0.1/lab")
        text, _rules = cli.board_files(plan, req, owner_cfg, str(T / "members.json"))
        check(f"board-create: a {kind} board's config says kind = {want!r}", tomllib.loads(text)["board"]["kind"] == want and cfg.board_kind(tomllib.loads(text)) == want, tomllib.loads(text).get("board"))
    check("board-create: the default kind of a request is shared", bc.Request("lab", ("a@example.com",), 8051).kind == "shared")
    for bad, members in (("family", ("a@example.com",)), ("personal", ("a@example.com", "b@example.com")), ("personal", ())):
        try: bc.check_kind(bad, members); got = None
        except bc.CreateError as e: got = str(e)
        check(f"board-create: kind {bad!r} with {len(members)} address(es) is refused with a reason", got is not None, got)

    # ---- the tool text
    from stackshot.web.tools import sessions as _wt_sessions
    check("text: the instructions say the board's kind (read when the server starts)", "Board kind: personal (one person)" in server.mcp.instructions, server.mcp.instructions[:300])      # the server was imported while this run held kind personal
    check("text: the kind line of a personal board names its owner's agents", "personal (one person)" in cfg.kind_line({"board": {"kind": "personal"}}) and "shared" in cfg.kind_line({}))
    for kind, want in (("shared", "Board kind: shared"), ("personal", "Board kind: personal")):
        set_kind(kind)
        check(f"text: the sessions answer starts its list with the kind ({kind})", want in _wt_sessions._sessions_listing(""), _wt_sessions._sessions_listing("")[:300])
    # the fleet's sessions: a shared board lists its own agents only, the personal board the whole fleet
    _idx = {"s1": {"name": "home-beta-main", "machine": "a", "url": "https://link.test/n/own", "seen": "x"}, "s2": {"name": "other-board-agent", "machine": "a", "url": "https://link.test/n/other", "seen": "x"}}
    _saved = (_wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names)
    _wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names = (lambda: _idx), (lambda v: True), (lambda: {"a": "live"}), (lambda: {"a": "box-a"})
    try:
        for kind in ("shared", "personal"):
            set_kind(kind); ls = _wt_sessions._sessions_listing("")
            check(f"sessions ({kind}): the board's own agent is listed", "- home-beta-main — " in ls, ls)
            check(f"sessions ({kind}): another board's agent is {'left out' if kind == 'shared' else 'listed, the whole fleet'}", ("- other-board-agent — " in ls) == (kind == "personal"), ls)
            check(f"sessions ({kind}): the list's own line says whose sessions these are", ("this board's agents only" in ls) == (kind == "shared") and ("the whole fleet" in ls) == (kind == "personal"), ls)
            check(f"sessions ({kind}): the count follows the rows", f"Sessions ({2 if kind == 'personal' else 1}):" in ls, ls)
        set_kind("shared"); ls = _wt_sessions._sessions_listing("other")
        check("sessions (shared): the name filter does not bring another board's agent back", "other-board-agent" not in ls and "Sessions (0):" in ls, ls)
    finally:
        _wt_sessions._sessions_index, _wt_sessions._lv.running, _wt_sessions._machine_states, _wt_sessions._fleet_names = _saved
    from stackshot.web.tools import brief as _wt_brief
    set_kind("personal")
    try: bt = _wt_brief._stackshot_brief_body()
    except Exception as e: bt = f"EXC {type(e).__name__}: {e}"
    check("text: the brief answer starts with the kind", bt.startswith("Board kind: personal"), bt[:300])

    # ---- the config notes
    def notes_of(extra: str, kind: str | None, members_extra: str = "") -> list[str]:
        t = toml_of(main_root, kind, extra)
        d = tomllib.loads(t)
        return [n for n in config_notes.notes(d) if "kind" in n]
    check("notes: a bad kind is told", any("neither" in n and "'family'" in n for n in notes_of("", "family")), notes_of("", "family"))
    miss = notes_of("", None)
    check("notes: [anchor_hub] settings and no kind say what is lost and which key to set", len(miss) == 1 and "[board] kind is not set" in miss[0] and 'kind = "personal"' in miss[0] and "sent_mail_watch" in miss[0], miss)
    check("notes: no [anchor_hub] settings and no kind say nothing", not [n for n in config_notes.notes({k: v for k, v in tomllib.loads(toml_of(main_root, None)).items() if k != "anchor_hub"}) if "kind" in n])
    check("notes: a board that says personal or shared is quiet", notes_of("", "personal") == [] and notes_of("", "shared") == [], (notes_of("", "personal"), notes_of("", "shared")))
    two = notes_of('\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n', "personal")
    check("notes: a personal board with two members is told", len(two) == 1 and "more than one member" in two[0], two)

    # ---- a Slack group direct message, either case of the id letter
    from stackshot.anchors import anchors as _ancmod
    check("anchors: a Slack direct message or group direct message (D or G, any case of the letter) reads an account; a channel (C) does not",
          all(_ancmod.reads_own_account(a) for a in ("slack:D01", "slack:G01", "slack:g01", "slack:d01")) and not any(_ancmod.reads_own_account(a) for a in ("slack:C01", "slack:c01")))
    set_kind("personal")
    out = add(OWNER, "slack:G0123ABCD")
    check("tool: the owner of a personal board adds a Slack group direct message", out.startswith("OK") and "slack:G0123ABCD" in stored(), out)
    set_kind("shared")
    (main_root / "store/anchors.json").write_text("{}")
    out = add(OWNER, "slack:G0123ABCD")
    check("tool: a shared board refuses a Slack group direct message", out.startswith("REFUSED") and stored() == [], out)

    # ---- a personal board with more than one member is shared, whatever else reads the kind
    members0 = cfg.CFG.get("members")
    two_members = [{"name": "Oliver", "emails": [OWNER]}, {"name": "Second", "emails": ["second@example.com"]}]
    set_kind("personal")
    check("kind: a personal board with one member is personal", cfg.board_kind() == "personal" and cfg.personal_owner_ok(OWNER))
    cfg.CFG["members"] = two_members
    check("kind: the same board is shared once a second member is there (a members change at run time counts)", cfg.board_kind() == "shared" and not cfg.personal_owner_ok(OWNER), cfg.board_kind())
    check("kind: board_kind of a config dict reads its own members", cfg.board_kind({"board": {"kind": "personal"}, "members": two_members}) == "shared" and cfg.board_kind({"board": {"kind": "personal"}, "members": two_members[:1]}) == "personal")
    cfg.CFG["anchor_hub"]["sent_mail_watch"] = "on"
    check("sent mail: a personal board with two members reads the watch as off", sent_match.mode() == "off", sent_match.mode())
    out = add(OWNER, GM)
    check("tool: a personal board with two members refuses the owner's Gmail anchor", out.startswith("REFUSED") and GM not in stored(), out)
    check("hub: a personal board with two members has its Gmail route dropped", core._personal_only("x", cfg.board_kind({"board": {"kind": "personal"}, "members": two_members}), {GM: [], GH: []}) == {GH: []})
    t2 = tomllib.loads(toml_of(main_root, "personal", '\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n'))
    check("notes: the two-member note says the board is treated as shared", any("treated as shared" in n for n in config_notes.notes(t2) if "more than one member" in n), config_notes.notes(t2))
    if members0 is None: cfg.CFG.pop("members", None)
    else: cfg.CFG["members"] = members0
    check("kind: with the members back to one the board is personal again", cfg.board_kind() == "personal")

    # ---- no account-read anchor is stored off a personal board in any path: the one add function, and the wait-end filing pass
    import time
    (T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": "team-back", "machine": "a"}}))
    (main_root / "store/g").mkdir(parents=True, exist_ok=True)
    from stackshot.service import wait_fixes as _wf
    from stackshot.waits import wait_end as _we
    from stackshot.service import wait_gates as _wg
    from stackshot.service import event_waits as _evw
    _wg._evwait_preread = lambda kind, phrase: None
    _evw.evw_boxes = lambda: {}
    set_kind("shared")
    store_add: dict = {}
    _ancmod.add(store_add, "projects/alpha", [GM, "drive:1AbCdEfGh", "slack:G0123ABCD", "slack:D0123ABCD", "github:acme/widgets@notifications", GH], None, by="x")
    check("add: on a shared board the add itself stores no account-read anchor and keeps the GitHub one", [e["url"] for e in store_add["projects/alpha"]] == [GH], store_add)
    store_add = {}
    set_kind("personal")
    _ancmod.add(store_add, "projects/alpha", [GM], None, by="x")
    check("add: with no owner check done (no account_ok) a personal board stores none either", store_add.get("projects/alpha") == [], store_add)
    _ancmod.add(store_add, "projects/alpha", [GM], None, by="x", account_ok=True)
    check("add: with the owner check done a personal board stores it", [e["url"] for e in store_add["projects/alpha"]] == [GM], store_add)
    set_kind("shared")
    _ancmod.add(store_add, "projects/alpha", ["drive:1AbCdEfGh"], None, by="x", account_ok=True)
    check("add: account_ok never lets a shared board store one", [e["url"] for e in store_add["projects/alpha"]] == [GM], store_add)

    NOW = time.time(); OLD = NOW - 3 * 3600
    def wait_item(i: int, nxt: str) -> str:
        d = {"id": str(i), "subject": f"[home] item {i}", "description": "- A thing, finished when it works", "status": "open", "updated": OLD, "written_at": OLD, "written_by": "team-back",
             "state_updated": OLD, "confirmed": OLD, "metadata": {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/alpha", "state": "doing", "needs": ["team-back"], "next": nxt}}
        (main_root / f"store/g/{i}.json").write_text(json.dumps(d)); return f"g{i}"
    def wait_pass(kind: str | None, url: str, i: int) -> tuple[dict, list[str]]:
        set_kind(kind); (main_root / "store/anchors.json").write_text("{}")
        gid = wait_item(i, f"team-back: wait for the reply in {url}")
        item = json.loads((main_root / f"store/g/{i}.json").read_text())
        gaps = _we.item_gaps(gid, item["metadata"], "team-back", "alive", _wf._wait_end_facts(), lambda ref: "", lambda a, b: a == b, NOW)
        plans = [g for g in gaps if g.plan.get("op") == "anchor"]
        if not plans: return {"nogap": True}, []
        g = plans[0]
        try: res = _wf._wait_end_fix(gid, {**g.plan, "token": g.token, "line": g.line, "pos": g.pos, "kind": g.kind}, NOW)
        except Exception as e: res = {"raised": f"{type(e).__name__}: {e}"}
        return res, stored()
    ACCOUNT = ("https://mail.google.com/mail/u/0/#all/18c3a1b2c3d4e5f6", "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUv/edit", "https://acme.slack.com/archives/D0123ABCD/p1700000000", "https://acme.slack.com/archives/G0123ABCD")
    n = 9100
    for kind in ("shared", "personal"):
        for u in ACCOUNT:
            n += 1
            res, got = wait_pass(kind, u, n)
            check(f"wait end: on a {kind} board the pass stores no anchor for {u.split('/')[2]} and does not raise", "raised" not in res and "nogap" not in res and not res.get("fixed") and got == [], (res, got))
        n += 1
        res, got = wait_pass(kind, "https://github.com/acme/widgets/issues/5", n)
        check(f"wait end: on a {kind} board the pass still files an ordinary GitHub link as an anchor", res.get("fixed") is True and got == ["https://github.com/acme/widgets/issues/5"], (res, got))

    # ---- a child board's kind is judged like the main board's: a personal board with two members is shared
    child = make_board(T / "boards2" / "twin", "personal", [GM], '\n[[members]]\nname = "Oliver"\nemails = ["you@example.com"]\n\n[[members]]\nname = "Second"\nemails = ["second@example.com"]\n')
    one = make_board(T / "boards2" / "solo", "personal", [GM])
    check("boards: a child board that says personal with two members reads as shared", _boards._read(child).kind == "shared", _boards._read(child).kind)
    check("boards: a child board that says personal with one member stays personal", _boards._read(one).kind == "personal", _boards._read(one).kind)

    # ---- migrate: a legacy item's account anchor moves on a personal board and stays on the item (not deleted) off one
    def legacy(i: int, anchors: list[str], status: str = "open") -> pathlib.Path:
        p = main_root / f"store/g/{i}.json"
        p.write_text(json.dumps({"id": str(i), "status": status, "metadata": {"project": "projects/alpha", "anchors": anchors}})); return p
    for kind, want_stored, want_left in (("personal", [GM, GH], []), ("shared", [GH], [GM])):
        set_kind(kind); (main_root / "store/anchors.json").write_text("{}")
        p = legacy(9301, [GM, GH])
        _ancmod.migrate()
        left = json.loads(p.read_text())["metadata"].get("anchors", [])
        check(f"migrate: on a {kind} board the account anchor is {'stored' if kind == 'personal' else 'kept on the item, not stored'} and the other moves", sorted(stored()) == sorted(want_stored) and left == want_left, (stored(), left))
    set_kind("shared"); (main_root / "store/anchors.json").write_text("{}")
    p = legacy(9302, [GM], "completed"); _ancmod.migrate()
    check("migrate: a completed item's anchors are stripped as before", "anchors" not in json.loads(p.read_text())["metadata"] and stored() == [])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_kinds_doc():
    """Scenario test: docs/board-kinds.md says what the code does about a board's kind.

Covers: the page names the kind words the code holds (`BOARD_KINDS` in core/config.py) and the setting (`[board] kind`); the example config's own default is the
word the page names as the default, and `board-create` defaults to it; the page carries one table of four cases (no kind, personal with one member, personal with two,
shared with two), and each row's result is what `board_kind` gives for that board's settings and members, called as the code calls it; the table has exactly those
four rows; the page says plainly that a personal board's agent writing to a shared board is a written rule only; the configuration page links the page and the docs
index lists it, and the page links resolve.

    tests/run-suite board_kinds   -> exit 0 / 1"""
    import contextlib, io, os, pathlib, re, sys, tomllib
    from unittest import mock

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _docs

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.core import config as cfg

    PAGE = _docs.page("board-kinds")
    MEMBERS = {1: [{"name": "Ann", "emails": ["ann@example.com"]}], 2: [{"name": "Ann", "emails": ["ann@example.com"]}, {"name": "Bo", "emails": ["bo@example.com"]}]}


    def table(text):
        """The rows of the page's case table: (kind cell, member count, result) with the backticks taken off."""
        rows = []
        for ln in text.split("\n"):
            cells = [c.strip().strip("`") for c in ln.strip().strip("|").split("|")]
            if ln.startswith("|") and len(cells) == 3 and cells[1].isdigit():
                rows.append((cells[0], int(cells[1]), cells[2]))
        return rows


    def code_result(kind_cell, n, cfgdict=None):
        """What board_kind says for a board with this `[board] kind` cell and n members."""
        board = {} if kind_cell == "none" else {"kind": kind_cell}
        return cfg.board_kind({"board": board, "members": MEMBERS[n]})


    # the words and the setting
    check("the code's kinds are personal and shared", tuple(cfg.BOARD_KINDS) == ("personal", "shared"), cfg.BOARD_KINDS)
    for w in cfg.BOARD_KINDS: check(f"the page names the kind word {w}", f"`{w}`" in PAGE)
    check("the page names the setting [board] kind", "`kind`" in PAGE and "`[board]`" in PAGE and "stackshot.toml" in PAGE)
    check("the page names the function that decides", "`board_kind`" in PAGE and "stackshot/core/config.py" in PAGE and callable(cfg.board_kind))

    # the default
    example = tomllib.loads((pathlib.Path(STACK) / "stackshot.example.toml").read_text(encoding="utf-8"))["board"]["kind"]
    check("the example config's kind is the word the code gives for no kind", example == cfg.kind_of(None) == "shared", example)
    check("the page names that default", re.search(r"default is `%s`" % example, PAGE) is not None)
    from stackshot import cli
    made = []
    with mock.patch.object(cli, "cmd_board_create", lambda a: made.append(a.kind) or 0):
        cli.main(["board-create", "atlas", "pat@example.com", "--port", "1"])
    check("board-create defaults to the same word", made == [example], made)
    usage = io.StringIO()
    with contextlib.redirect_stdout(usage), contextlib.suppress(SystemExit):
        cli.main(["board-create", "--help"])
    offered = re.search(r"--kind \{([^}]*)\}", usage.getvalue())
    check("board-create takes these two kinds and no other", offered is not None and set(offered[1].split(",")) == {"shared", "personal"}, offered and offered[1])
    check("the page says a bad word or no kind counts as shared", "neither word, counts as shared" in PAGE and cfg.kind_of("family") == "shared" and cfg.kind_of(None) == "shared")

    # the four cases
    rows = table(PAGE)
    check("the table has the four cases, in this order", [(k, n) for k, n, _ in rows] == [("none", 1), ("personal", 1), ("personal", 2), ("shared", 2)], rows)
    for k, n, want in rows:
        got = code_result(k, n)
        check(f"table: kind {k}, {n} member(s) counts as {want}, and the code says {got}", got == want, (k, n, want, got))
    check("the table's results are only the code's kind words", all(r in cfg.BOARD_KINDS for _, _, r in rows), rows)

    # what is only written
    check("the page says plainly that a personal board's agent writing to a shared board is a written rule only", "a personal board's agent writing to a shared board is a written rule only" in PAGE)
    check("the page keeps its enforced list and its written-only list", "Enforced by code today:" in PAGE and "Only a written rule, with no check in code:" in PAGE)

    # the links
    check("the configuration page links the page", "(board-kinds.md)" in _docs.page("configuration"))
    check("the docs index lists the page", "(board-kinds.md)" in _docs.page("README"))
    for target in re.findall(r"\]\(([^)#]+\.md)(?:#[^)]*)?\)", PAGE):
        check(f"the page's link to {target} resolves", (_docs.DOCS / target).is_file(), target)
    for target, anchor in re.findall(r"\]\(([^)#]+\.md)#([^)]+)\)", PAGE):
        heads = {re.sub(r"[^a-z0-9 -]", "", h.lower()).replace(" ", "-") for h in re.findall(r"(?m)^#{1,6} (.+)$", _docs.page(target[:-3]))}
        check(f"the page's link {target}#{anchor} names a heading", anchor in heads, anchor)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_personal_home():
    """Scenario test: `stackshot board-personal` counts the home instance (the front door's own board, kind personal) as its one member's personal board (core/personal_boards.py, cli.py cmd_board_personal).
Offline and hermetic: real files in a scratch folder, example addresses, an isolated HOME. The boards folder holds no board: the member's personal board is the home instance.

Covers:
  * the dry run lists only the other member (no second board, no `pat-2`) and the member on the home instance is not due;
  * `missing` with the home pair counts that member as holding a board, a home of kind shared does not, and a home with two members on it does not;
  * a personal home instance that lists another member on it does not count (the config reads it as shared).

    tests/run-suite board_kinds         -> exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, traceback

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch, _instance, _stored_roles

    tmp = _scratch.mkdtemp(prefix="personalhome-"); T = pathlib.Path(tmp)
    for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
    HOME = T / "home"; HOME.mkdir()
    os.environ["HOME"] = str(HOME)
    for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull

    MEMBERS, BOARDS, OWNER_CFG = T / "members.json", T / "boards", T / "owner.toml"
    BASE = 9100
    PAT, QUE = "pat@one.example", "que@one.example"


    def owner_toml(kind="personal"):
        toml = _instance.apply(_instance.base_toml())
        for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                         ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml, n = re.subn(r'(?m)^kind = "shared"', f'kind = "{kind}"', toml, count=1); assert n == 1
        return (toml + f'\n[frontdoor]\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{MEMBERS}"\n'
                f'[behind_frontdoor]\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
                f'[board_create]\nboards_dir = "{BOARDS}"\ngbrain_program = "{sys.executable}"\npersonal_port_base = {BASE}\n')


    def person(address, boards):
        return {"boards": list(boards), "emails": [address], "invited": {"by": "zed", "at": "2027-01-02T10:00:00+09:00", "google_sub": "sub-" + address[:3]}}


    def put(doc, kind="personal"):
        MEMBERS.write_text(json.dumps(doc), encoding="utf-8"); MEMBERS.chmod(0o640)
        OWNER_CFG.write_text(owner_toml(kind), encoding="utf-8")


    os.environ["STACKSHOT_CONFIG"] = str(OWNER_CFG)
    put({})

    from stackshot.core import personal_boards as pb, frontdoor_files, board_create as bc
    from stackshot import cli

    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:300]} ... {str(got)[-700:]}" if got is not None else ""), flush=True)


    class FakeMinter:
        def mint(self, name, url, gbrain_home, env=None): return "gbrain_" + "t" * 30


    def run(*argv):
        out = io.StringIO()
        real = bc.GbrainMinter
        bc.GbrainMinter = lambda program: FakeMinter()
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    code = cli.main(["board-personal", *argv])
                except SystemExit as e:
                    code = e.code
        finally:
            bc.GbrainMinter = real
        return code, out.getvalue()


    def part_dry_run():
        put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["side"])})
        code, out = run()
        check("dry run: only the other member is planned, not a second board for the home instance's member", code == 0 and "1 member(s) are due" in out and "que" in out and "pat-2" not in out and "pat@" not in out
              and "port 9101" in out and not BOARDS.exists(), (code, out))
        code, out = run("--yes")
        check("--yes makes no board for the home instance's member", not (BOARDS / "pat").exists() and not (BOARDS / "pat-2").exists(), (code, out))


    def part_missing():
        put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["side"])})
        pairs = frontdoor_files.member_pairs(str(MEMBERS))
        cfg = {"board": {"kind": "personal"}, "behind_frontdoor": {"members_file": str(MEMBERS), "board_name": "main"}}
        got = pb.missing(pairs, pb.kinds_in(str(BOARDS), cfg))
        check("missing: the member on the personal home instance holds a board", [m for m, _a in got] == [QUE], got)
        check("missing: the home instance is listed with its kind", ("main", "personal") in pb.kinds_in(str(BOARDS), cfg), pb.kinds_in(str(BOARDS), cfg))
        check("missing: with no config given the list is the folder's alone", pb.kinds_in(str(BOARDS)) == [])
        shared = pb.missing(pairs, pb.kinds_in(str(BOARDS), {**cfg, "board": {"kind": "shared"}}))
        check("missing: a shared home instance holds nobody's personal board", [m for m, _a in shared] == [PAT, QUE], shared)
        put({PAT: person(PAT, ["main"]), QUE: person(QUE, ["main"])})
        code, out = run()
        check("two members on a personal home instance: it reads as shared and counts for neither", code == 0 and "2 member(s) are due" in out, (code, out))


    try:
        for part in (part_dry_run, part_missing):
            try:
                part()
            except Exception:      # noqa: BLE001
                check(f"{part.__name__} ran to its end", False, traceback.format_exc()[-1500:])
    finally:
        pass

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_board_name_rule():
    """Scenario test: an agent's name may start with its board's name (`<board>-<role>`), besides the project's own name; the board's name alone is refused, every configured board's, except a name on
`[behind_frontdoor] legacy_board_named`; fixture data (invented boards), no server process, no network.

  1  prefix_refusal        a name is accepted when it starts with the project's name, or with `<board>-` and has a character more; the board's name alone is a 400 that names the board and the forms to use; a name that fits neither is a 400 that names both forms
  5  the board's name alone  refused for each configured board (a board added later through the config alone), case-folded; a name that merely contains the board's name is unchanged; the legacy list lets exactly its names through
  2  name_clash            the board's name is no other project's prefix; a project's longer prefix still claims its names; the board's own name belongs to one project (page map, record list, pending list)
  3  name_verdict          `get agent-name`'s checks (the register's own, and the rename's) give ok for the board forms and `prefix` for a name that fits neither
  6  name_exempt          a name on `[board] name_exempt` passes the prefix rule (case-folded; none for a missing or malformed list); the board's name alone keeps the legacy list rule
  4  board_name            the name is the roster's name of this board (project_registry.own_board_name), "" when it cannot be told: then only the project's names pass

    tests/run-suite board_kinds          → exit 0 / 1"""
    import logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="boardname-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store", "state", "brain", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []
    def check(name, cond, got=None):
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.projects import project_registry as pr
    from stackshot.projects import project_verbs as v

    BOARD = "atlas"
    reg = {"projects/ops": {"agent_prefix": "team", "agents": {"team-ops": {}}},
           "projects/docs": {"agent_prefix": "team-docs", "agents": {}},
           "projects/other": {"agent_prefix": "atlas-other", "agents": {}}}
    PRE = ["team"]
    HERE = "projects/ops"
    def clash(name, key=HERE, pid="prj_a", pre=PRE, entries=None, pending=None, board=BOARD):
        return v.name_clash(name, key, pid, pre, reg, entries or {}, pending or {}, lambda p: {"prj_b": "projects/docs"}.get(p, ""), board)

    # 1 ---------------------------------------------------------------------------------------------
    for name in ("team-ops", "atlas-ops", "atlas-ops-slack", "atlas-2"):
        check(f"1: {name} is accepted for a project named team on board {BOARD}", v.prefix_refusal(name, PRE, HERE, BOARD) is None)
    for name in ("atlas-", "atlasx", "atlas2", "other-name", "docsx", "team", "xatlas", "my-atlas"):
        bad = v.prefix_refusal(name, PRE, HERE, BOARD)
        check(f"1: {name} is refused", bad is not None and bad[0] == 400, bad)
    bad = v.prefix_refusal("other-name", PRE, HERE, BOARD)
    bad = v.prefix_refusal(BOARD, PRE, HERE, BOARD)
    check("1: the board's name alone is a 400 that names the board and both forms to use", bad and bad[0] == 400 and f"board {BOARD}" in bad[1]["error"] and f"{BOARD}-<project>" in bad[1]["error"] and f"{BOARD}-<role>" in bad[1]["error"], bad)
    bad = v.prefix_refusal("other-name", PRE, HERE, BOARD)
    check("1: the refusal names both forms", bad and "project's name or with its board's name" in bad[1]["error"] and "team-<role>" in bad[1]["error"] and f"{BOARD}-<role>" in bad[1]["error"], bad)
    check("1: with no board known, the old rule alone", v.prefix_refusal("atlas-ops", PRE, HERE, "") is not None and v.prefix_refusal("team-x", PRE, HERE, "") is None)
    check("1: the board's own name is no project prefix: `<board>-` + nothing is refused", v.prefix_refusal(BOARD + "-", PRE, HERE, BOARD) is not None)

    # 2 ---------------------------------------------------------------------------------------------
    check("2: a board-form name is free (the board's name is no other project's prefix)", clash("atlas-ops") == "")
    check("2: the board's name as a project's own prefix does not claim the board's names", v.name_clash("atlas-x", "projects/a", "prj_a", ["a"], {"projects/b": {"agent_prefix": BOARD, "agents": {}}}, {}, {}, lambda p: "", BOARD) == "")
    check("2: without the board (old rule) that same prefix still claims them", "projects/b" in v.name_clash("atlas-x", "projects/a", "prj_a", ["a"], {"projects/b": {"agent_prefix": BOARD, "agents": {}}}, {}, {}, lambda p: "", ""))
    check("2: another project's longer prefix still claims its names", "projects/other" in clash("atlas-other-x"), clash("atlas-other-x"))
    check("2: a name another project's page lists is refused", "already an agent of projects/ops" in clash("team-ops", key="projects/docs", pid="prj_b"), clash("team-ops", key="projects/docs", pid="prj_b"))
    check("2: the same name, case-folded", "already an agent" in clash("TEAM-ops", key="projects/docs", pid="prj_b"))
    check("2: the board's own name is free for the first project", clash(BOARD) == "")
    check("2: the board's own name is held by one project (the record's list)", "already an agent of projects/docs" in clash(BOARD, entries={"prj_b": {"agents": {BOARD: {}}}}), clash(BOARD, entries={"prj_b": {"agents": {BOARD: {}}}}))
    check("2: ... case-folded", "already an agent" in clash("Atlas", entries={"prj_b": {"agents": {BOARD: {}}}}))
    check("2: ... the pending list", "already registered for projects/docs" in clash(BOARD, pending={"prj_b": {BOARD: {}}}))
    check("2: ... a page's map", "already an agent of projects/x" in v.name_clash(BOARD, HERE, "prj_a", PRE, {**reg, "projects/x": {"agents": {BOARD: {}}}}, {}, {}, lambda p: "", BOARD))
    check("2: a name a project holds is free for that project itself", clash(BOARD, entries={"prj_a": {"agents": {BOARD: {}}}}) == "")

    # 3 ---------------------------------------------------------------------------------------------
    pr.own_board_name = lambda: BOARD                                  # the board of this record, as the roster names it
    check("4: board_name is the roster's name of this board", v.board_name() == BOARD)
    rec = {"id": "prj_a", "key": HERE, "keeper": "team-ops", "retired": False, "listed": True, "agents": {}, "agent_prefix": "team"}
    def verdict(name, **kw): return v.name_verdict(name, rec, reg[HERE], reg, kw.get("entries", {}), kw.get("pending", {}), lambda p: "")
    for name in ("atlas-ops", "atlas-ops-slack", "atlas-2", "team-new"):
        check(f"3: get agent-name says ok for {name}", verdict(name) == ("ok", ""), verdict(name))
    code, reason = verdict(BOARD)
    check("3: get agent-name says `prefix` for the board's name alone, naming the board", code == "prefix" and f"board {BOARD}" in reason, (code, reason))
    code, reason = verdict("other-x")
    check("3: a name that fits neither is `prefix`, naming both forms", code == "prefix" and "board's name" in reason, (code, reason))
    check("3: a board-form name held by another project is `clash`", verdict("atlas-ops", entries={"prj_b": {"agents": {"atlas-ops": {}}}})[0] == "clash")
    pr.own_board_name = lambda: (_ for _ in ()).throw(RuntimeError("no config"))
    check("4: a board name that cannot be told is \"\", and only the project's names pass", v.board_name() == "" and verdict("atlas-ops")[0] == "prefix" and verdict("team-new")[0] == "ok")

    # 5 ---------------------------------------------------------------------------------------------
    from stackshot.core import config as _cfg
    def legacy_config(names):
        return {"behind_frontdoor": {"legacy_board_named": names}} if names is not None else {}
    real_cfg = _cfg.CFG
    try:
        for board in ("atlas", "beta-dev", "gamma", "delta-2"):                      # every board the config can name, a later one with no code change
            check(f"5: {board} alone is refused on board {board}", (v.prefix_refusal(board, PRE, HERE, board) or (0, {}))[0] == 400)
            check(f"5: {board.upper()} alone is refused (case-folded)", v.prefix_refusal(board.upper(), PRE, HERE, board) is not None)
            check(f"5: {board}-ops and {board}-x-y pass", v.prefix_refusal(f"{board}-ops", PRE, HERE, board) is None and v.prefix_refusal(f"{board}-x-y", PRE, HERE, board) is None)
            check(f"5: a name that merely contains {board} is the old rule's answer", v.prefix_refusal(f"my-{board}", PRE, HERE, board) is not None and v.prefix_refusal(f"team-{board}", PRE, HERE, board) is None)
        check("5: another board's name on this board is refused as before", v.prefix_refusal("gamma", PRE, HERE, "atlas") is not None)
        _cfg.CFG = legacy_config(["atlas", "beta-dev"])
        check("5: a name on the legacy list passes on its own board", v.prefix_refusal("atlas", PRE, HERE, "atlas") is None and v.prefix_refusal("beta-dev", PRE, HERE, "beta-dev") is None)
        check("5: the list is case-folded", v.prefix_refusal("Atlas", PRE, HERE, "atlas") is None)
        check("5: a board not on the list is still refused", v.prefix_refusal("gamma", PRE, HERE, "gamma") is not None)
        check("5: a legacy name passes on its own board only", v.prefix_refusal("atlas", PRE, HERE, "gamma") is not None)
        check("5: the legacy names are read", v.legacy_board_named() == {"atlas", "beta-dev"})
        for bad_val in (None, "atlas", {"a": 1}, [1, None, ""]):
            _cfg.CFG = legacy_config(bad_val)
            check(f"5: a legacy value {bad_val!r} is no exemption", v.legacy_board_named() == set() and v.prefix_refusal("atlas", PRE, HERE, "atlas") is not None)
        _cfg.CFG = real_cfg
        check("5: with no list in the config, the board's name alone is refused", v.legacy_board_named() == set() and v.prefix_refusal("atlas", PRE, HERE, "atlas") is not None)
    finally:
        _cfg.CFG = real_cfg

    # 6 ---------------------------------------------------------------------------------------------
    def exempt_config(val, legacy=None):
        return {"board": {"name_exempt": val}, **({"behind_frontdoor": {"legacy_board_named": legacy}} if legacy is not None else {})}
    try:
        _cfg.CFG = exempt_config(["ops-chief", "Front-Main"])
        check("6: an exempt name passes the prefix rule", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is None)
        check("6: an exempt name passes case-insensitively, in the list and in the name", v.prefix_refusal("OPS-Chief", PRE, HERE, BOARD) is None and v.prefix_refusal("front-main", PRE, HERE, BOARD) is None)
        check("6: an exempt name passes with no board known", v.prefix_refusal("ops-chief", PRE, HERE, "") is None)
        check("6: a name not on the list that breaks the prefix rule is still refused", v.prefix_refusal("ops-chief2", PRE, HERE, BOARD) is not None and v.prefix_refusal("other-name", PRE, HERE, BOARD) is not None)
        pr.own_board_name = lambda: BOARD
        check("6: get agent-name says ok for an exempt name", verdict("ops-chief") == ("ok", ""), verdict("ops-chief"))
        check("6: get agent-name says prefix for a name that is not exempt", verdict("ops-chief2")[0] == "prefix")
        _cfg.CFG = exempt_config([BOARD])
        check("6: the board's name alone on the exempt list is still refused (legacy list rule unchanged)", v.prefix_refusal(BOARD, PRE, HERE, BOARD) is not None and verdict(BOARD)[0] == "prefix")
        _cfg.CFG = exempt_config([BOARD], legacy=[BOARD])
        check("6: ... and passes through the legacy list as before", v.prefix_refusal(BOARD, PRE, HERE, BOARD) is None)
        for bad_val in (None, "ops-chief", {"a": 1}, [1, None, ""], []):
            _cfg.CFG = exempt_config(bad_val)
            check(f"6: a name_exempt value {bad_val!r} is none", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is not None)
        _cfg.CFG = {}
        check("6: with no key, nothing is exempt", v.prefix_refusal("ops-chief", PRE, HERE, BOARD) is not None)
    finally:
        _cfg.CFG = real_cfg

    if fails:
        print(f"{len(fails)} failed"); sys.exit(1)
    print("board_name_rule: ok")


_parts.main(__file__, "board_kinds", [("board_kind", part_board_kind, []), ("board_kinds_doc", part_board_kinds_doc, []), ("board_personal_home", part_board_personal_home, []), ("board_name_rule", part_board_name_rule, [])])
