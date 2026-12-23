"""The front agent of a project: how a lookup finds it, how the filing paths read it from the roster and why a step that opens with one is refused on another session's item.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite front_agents  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts
import _stored_roles


def part_front_pick():
    """Scenario test: every lookup of "the front agent of a project" answers the record's front agent, whatever it is called; fixture data, no sala, no network, no server process.

  1  not named -main  a project whose one front agent is not `<project>-main`: the notice fallback, the item contact, has_front, the contact choices, the item keepers, the router's fallback agent, the
                      page-list reader and the keeper's successor all answer that agent, with no fallback line
  2  several fronts   no front is named -main: the one the page's `agents` list names first; one is named -main: it goes first, as before; the render order (front_sorted) agrees
  3  a rename         the agent is renamed (the roster's alias): each lookup answers the new name, and the old name resolves to the same agent
  4  no front named   the record names no front agent: the lookup answers nobody, whatever the page lists, with no line
  5  duplicate name   the page's list names an agent twice: a name the list does not hold never goes before a listed one, and the listed ones keep the list's order

    tests/run-suite front_agents            → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontpick-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    def page(key, front=(), back=()):
        q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
        lines = ["type: project", f"title: {key}", "status: active", "agents:"] + [f"  {n}: talks to the member" for n in front]
        if back:
            lines += ["  background:"] + [f"    {n}: {m}" for n, m in back]
        q.write_text("---\n" + "\n".join(lines) + "\n---\n\n# x\n", encoding="utf-8")

    page("projects/quartz", front=["lab-quartz-desk"], back=[("lab-quartz-hand", "builds it")])
    page("projects/ridge", front=["lab-ridge-desk", "lab-ridge-aaa"])
    page("projects/slate", front=["lab-slate-zed", "lab-slate-main"])
    page("projects/tern", front=["lab-tern-desk", "lab-tern-main"])

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    p.cmd_registry(quiet=True)
    from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
    from stackshot.anchors import anchors as A
    from stackshot.core import front_pick as FP, roster as R
    from stackshot.model import contact as C
    from stackshot.projects import keeper as KP
    from stackshot.projects import roster_read as RD
    from stackshot.router import router as RT
    from stackshot.service import item_read as IR

    KEYS = ("projects/quartz", "projects/ridge", "projects/slate", "projects/tern")
    def front(): return {"mandate_line": "talks to the member", "role": "front"}
    def back(role="builder"): return {"front": False, "mandate_line": "builds it", "role": role}
    def entry(n, key, agents): return ("prj_%08x" % (0x2d000000 + n), {"name": key.split("/")[-1], "page": key, "agents": agents})
    def record(quartz_front):
        return dict([entry(1, "projects/quartz", {quartz_front: front(), "lab-quartz-hand": back()}),
                     entry(2, "projects/ridge", {"lab-ridge-desk": front(), "lab-ridge-aaa": front()}),
                     entry(3, "projects/slate", {"lab-slate-zed": front(), "lab-slate-main": front()}),
                     entry(4, "projects/tern", {"lab-tern-hand": back()})])        # tern: the record names no front agent; its page lists one
    def build(quartz_front, renames=None):
        return R.build_roster("lab-home", record(quartz_front), {k: {"agents": {}, "back_agents": {}} for k in KEYS}, {}, renames=renames)
    lines = []
    RD.emit = lines.append
    def with_roster(ros): RD.load_roster = lambda: ros
    def take(): got = list(lines); del lines[:]; return got

    def lookups(key):
        """Every lookup of the front agent of a project that reads the roster, as {name of the lookup: its answer}."""
        cx = RT.Context()
        return {"fallback_main": A.fallback_main(key), "contact_main": A.contact_main(key), "has_front": A.has_front(key), "item keepers": next(iter(IR._front_keepers(key)), ""), "router main_agent": cx.main_agent(key)}

    # ---- 1. a front agent that is not named -main
    OLD, NEW = "lab-quartz-desk", "lab-quartz-lead"
    with_roster(build(OLD)); take()
    got = lookups("projects/quartz"); ln = take()
    check("1: every roster lookup answers the project's one front agent, named nothing like -main", all(v == OLD for k, v in got.items() if k != "has_front") and got["has_front"] is True, got)
    check("1: …and none of them wrote a fallback line", ln == [], ln)
    entry_q = A.registry()["projects/quartz"]
    check("1: the contact choices are that agent alone", list(C.fronts("projects/quartz")) == [OLD], list(C.fronts("projects/quartz")))
    check("1: the page-list reader (anchors.main_of) answers the same agent", A.main_of(entry_q) == OLD, A.main_of(entry_q))
    check("1: the keeper's successor, for a record whose only agents are front, is that agent", KP.successor({OLD: front()}) == OLD, KP.successor({OLD: front()}))
    check("1: the shared pick is that agent", FP.pick_front([OLD]) == OLD and FP.pick_front([]) == "")

    # ---- 2. several front agents
    got = lookups("projects/ridge")
    check("2: no front is named -main: every lookup picks the one the page's `agents` list names first (the roster's own order is by name, and does not decide)", all(v == "lab-ridge-desk" for k, v in got.items() if k != "has_front"), got)
    check("2: …the page-list reader picks the first the page lists", A.main_of(A.registry()["projects/ridge"]) == "lab-ridge-desk", A.main_of(A.registry()["projects/ridge"]))
    got = lookups("projects/slate")
    check("2: one front is named -main: it goes first whatever the order", all(v == "lab-slate-main" for k, v in got.items() if k != "has_front"), got)
    check("2: the render order puts the -main one first and keeps the rest in order", FP.front_sorted(["x", "lab-a-main", "y"]) == ["lab-a-main", "x", "y"]
          and FP.front_sorted([("x", 1), ("y", 2)], name=lambda t: t[0]) == [("x", 1), ("y", 2)])
    check("2: …and a listed order breaks a tie", FP.pick_front(["b", "a"], order=["a", "b"]) == "a" and FP.pick_front(["b", "a"]) == "b")

    # ---- 3. the agent is renamed: the roster's alias
    ros_old = build(OLD)
    ros_new = build(NEW, renames={OLD: NEW})
    check("3: the old name is an alias of the renamed agent", ros_new.entries[NEW].aliases == (OLD,) and ros_new.board_of(OLD) == ros_new.board_of(NEW) == "lab-home", ros_new.entries[NEW].aliases)
    with_roster(ros_old); take(); before = lookups("projects/quartz")
    with_roster(ros_new); take(); after = lookups("projects/quartz"); ln = take()
    check("3: under the old name every lookup answers the old name", all(v == OLD for k, v in before.items() if k != "has_front"), before)
    check("3: after the rename every lookup answers the new name, the same answer in every lookup, with no line", all(v == NEW for k, v in after.items() if k != "has_front") and after["has_front"] is True and ln == [], (after, ln))
    check("3: the lookups answer the same under both names but the name", {k: (v == NEW if isinstance(v, str) else v) for k, v in after.items()} == {k: (v == OLD if isinstance(v, str) else v) for k, v in before.items()})

    # ---- 4. the record names no front agent: nobody, whatever the page lists
    with_roster(build(OLD)); take()
    got, ln = A.fallback_main("projects/tern"), take()
    check("4: with no front in the record the lookup answers nobody, not the page's agents, and writes no line", got == "" and ln == [], (got, ln))
    check("4: …a page that lists no -main agent answers its first", KP.successor({"lab-x-desk": front(), "lab-x-aaa": front()}) == "lab-x-desk")

    # ---- 5. the page's list names the same agent twice: only the order of the list ranks, an unlisted name comes after every listed one
    check("5: front_sorted ranks a name the list holds twice once: an unlisted name still comes after the listed ones", FP.front_sorted(["aa", "b"], order=["x", "x", "b"]) == ["b", "aa"] and FP.pick_front(["aa", "b"], order=["x", "x", "b"]) == "b")
    check("5: …and the listed names keep the list's order", FP.front_sorted(["c", "b", "a"], order=["b", "b", "a", "c"]) == ["b", "a", "c"])
    _real = (A.front_pages, A.front_agents, A.roster_fronts)
    A.front_pages = lambda project, reg, roots=None: ["k1", "k1", "k2"]          # the same page twice, then another: the list reads [desk, desk, zed]
    A.front_agents = lambda e: list(e.get("_f", []))
    A.roster_fronts = lambda project, reg, pages, reader, without="": ["lab-q-aaa", "lab-q-zed"]      # aaa is no name the list holds
    try:
        got = A._front_main("lab-q", {"k1": {"_f": ["lab-q-desk"]}, "k2": {"_f": ["lab-q-zed"]}}, "reader", without="lab-q-gone")
    finally:
        A.front_pages, A.front_agents, A.roster_fronts = _real
    check("5: _front_main with a duplicate in the page's list picks the listed name, not an unlisted one that sorts first", got == "lab-q-zed", got)

    print(f"front_pick: {len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_front_roster():
    """Scenario test: the filing paths read the front agent of a project from the board roster (S2b of the board-boundaries migration), fixture data, no sala, no network, no server process.

  1  roster answers   the roster lists a front agent that the page lists do not: _front_keepers and _front_agents answer the roster's, a -main one first, no stderr line; a question is filed under it
  2  roster silent    the roster lists no front agent for the project: the page lists answer, with one `roster fallback: <reader> <key>` line (the reader's name)
  3  other board      the roster places the project on another board: never answered from the roster at hand; the page lists answer, the line ends `: other-board`
  4  surface agent    a project whose only roster front agent is a surface (slack) agent: no keeper from the roster (it is nobody's keeper of an item), fallback
  5  hub              a sub-page whose chain has a hub or a top-level page of its own: the roster is asked for the page's key, then the hub's; the page lists answer only when both are empty, the line names the page
  6  roster fault     the roster path raises: the page lists answer, the line ends with the exception class
  7  409 texts        a question on a project the roster and the page lists give no front agent and no lead: 409, the roster named, the fix `client.py post project-agent ... --front`, the old `under agents:` wording gone
  8  item-sync        item_sync's front (and its owner) is the roster's

    tests/run-suite front_agents   → exit 0 / 1"""
    import json, logging, os, pathlib, re, socket, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontroster-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    NAMES = ("lab-alpha-main", "lab-alpha-docs", "lab-alpha-engineer", "lab-delta-docs", "lab-delta-main", "lab-solo-builder", "lab-alpha-chat")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: lab-alpha\nagents:\n  lab-alpha-main: talks to the member\n  lab-alpha-docs: keeps the docs\n  background:\n    lab-alpha-engineer: builds and merges\nstatus: active")
    page("projects/alpha/sub.md", "type: project\ntitle: Sub")
    page("projects/delta.md", "type: project\ntitle: Delta\ndisplay-name: lab-delta\nagents:\n  lab-delta-docs: keeps the docs\nstatus: active")
    page("projects/zeta.md", "type: project\ntitle: Zeta\ndisplay-name: lab-zeta\nagents:\n  lab-zeta-docs: keeps the docs\n  lab-zeta-aaa: talks to the member\nstatus: active")       # the page lists docs before aaa (by name, aaa is first)
    page("projects/eta.md", "type: project\ntitle: Eta\ndisplay-name: lab-eta\nagents:\n  lab-eta-docs: keeps the docs\n  lab-eta-main: talks to the member\n  lab-eta-aaa: keeps the notes\nstatus: active")
    page("projects/gamma.md","type: project\ntitle: Gamma\ndisplay-name: lab-gamma\nstatus: active")
    page("projects/kappa.md", "type: project\ntitle: Kappa\ndisplay-name: lab-kappa\nhub: projects/theta\nagents:\n  lab-kappa-main: talks to the member\nstatus: active")      # a top-level project that is part of another
    page("projects/kappa/sub.md", "type: project\ntitle: Kappa sub")
    page("projects/theta.md", "type: project\ntitle: Theta\ndisplay-name: lab-theta\nstatus: active")                                                                        # its hub, which lists no agent
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    p.cmd_registry(quiet=True)
    from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
    from stackshot.anchors import anchors as A
    from stackshot.core import roster as R
    from stackshot.projects import roster_read as RD
    from stackshot.service import item_read as IR
    from stackshot.service import item_sync as ISY
    from stackshot.service import store as _svcstore
    from stackshot.web.routes import client_api as _rt_client
    from stackshot.fleet import client
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    me = socket.gethostname(); client.mint(me)

    DELTA, ALPHA = ("prj_%08x" % n for n in (0x2b000001, 0x2b000002))
    def ag(front, surface=None): return {**({"role": "front"} if front else {}), "mandate_line": "x", **({"surface": surface} if surface else {})}
    def roster(record, board="lab-home", others=None):
        pages = {k: {"agents": {}, "back_agents": {}} for k in ("projects/alpha", "projects/delta", "projects/gamma", "projects/alpha/sub", "projects/zeta", "projects/eta", "projects/kappa", "projects/kappa/sub", "projects/theta")}
        return R.build_roster(board, record, pages, others or {})
    REC_DELTA = {DELTA: {"name": "lab-delta", "page": "projects/delta", "agents": {"lab-delta-main": ag(True), "lab-delta-docs": ag(False)}}}
    REC_SURFACE = {DELTA: {"name": "lab-delta", "page": "projects/delta", "agents": {"lab-alpha-chat": ag(True, "slack")}}}
    REC_SUB = {ALPHA: {"name": "lab-alpha", "page": "projects/alpha/sub", "agents": {"lab-delta-main": ag(True)}}}
    lines = []
    RD.emit = lines.append
    def with_roster(ros):
        RD.load_roster = lambda: ros
    def take(): got = list(lines); del lines[:]; return got

    # ---- 1. the roster answers, over the page lists
    page_delta = IR._hub_sessions("projects/delta")[3]
    check("1: the page lists give lab-delta-docs for projects/delta (the fixture's premise: the roster says another)", page_delta == ["lab-delta-docs"], page_delta)
    with_roster(roster(REC_DELTA)); take()
    got = IR._front_keepers("projects/delta", "lab-reader")
    check("1: _front_keepers answers the roster's front agent, not the page's, and writes no line", got == ["lab-delta-main"] and take() == [], got)
    check("1: _front_agents is the roster's list for item-sync's reader", IR._front_agents("projects/delta", "item_sync") == ["lab-delta-main"] and take() == [])
    rec = roster({**REC_DELTA, DELTA: {**REC_DELTA[DELTA], "agents": {"lab-delta-docs": ag(True), "lab-delta-main": ag(True)}}}); with_roster(rec)
    check("1: a -main agent comes first whatever the roster's order", IR._front_keepers("projects/delta") == ["lab-delta-main", "lab-delta-docs"])
    take()

    # ---- 2. the roster is silent: the page lists answer, one line
    with_roster(roster({})); take()
    got = IR._front_keepers("projects/alpha", "lab-reader")
    check("2: no roster front agent: the page lists' answer (-main first)", got == ["lab-alpha-main", "lab-alpha-docs"], got)
    check("2: …and exactly one line, `roster fallback: <reader> <key>`", take() == ["roster fallback: lab-reader projects/alpha"])

    # ---- 3. a project of another board is never answered from the roster at hand
    others = {"lab-other": {"lab-other-front": {"role": "front", "project": "projects/delta"}}}
    ros = roster({}, others=others)
    check("3: the fixture's premise: the roster places projects/delta on the other board and lists its front agent there", ros.board_of_project("projects/delta") == "lab-other" and ros.front_of_project("projects/delta") == ("lab-other-front",), (ros.board_of_project("projects/delta"), ros.front_of_project("projects/delta")))
    with_roster(ros); take()
    got = IR._front_keepers("projects/delta", "lab-reader")
    check("3: the other board's answer is not taken: the page lists answer", got == ["lab-delta-docs"], got)
    check("3: …and the line names the case", take() == ["roster fallback: lab-reader projects/delta: other-board"])

    # ---- 4. a surface agent keeps no item
    with_roster(roster(REC_SURFACE)); take()
    got = IR._front_keepers("projects/delta", "lab-reader")
    check("4: a roster whose only front agent is a surface agent gives no keeper: the page lists answer", got == ["lab-delta-docs"], got)
    check("4: …with the line", take() == ["roster fallback: lab-reader projects/delta"])

    # ---- 5. a sub-page with a hub: the roster is asked for the page's own key, then the hub's
    REC_HUB = {ALPHA: {"name": "lab-alpha", "page": "projects/alpha", "agents": {"lab-delta-main": ag(True)}}}
    with_roster(roster(REC_SUB)); take()
    got = IR._front_keepers("projects/alpha/sub", "lab-reader")
    check("5: a sub-page whose own roster entry lists a front agent answers that, not the page lists'", got == ["lab-delta-main"], got)
    check("5: …with no line", take() == [])
    with_roster(roster(REC_HUB)); take()
    got = IR._front_keepers("projects/alpha/sub", "lab-reader")
    check("5: a sub-page with no front agent of its own answers its hub's from the roster", got == ["lab-delta-main"], got)
    check("5: …with no `: hub` line", take() == [])
    with_roster(roster({})); take()
    got = IR._front_keepers("projects/alpha/sub", "lab-reader")
    check("5: neither the page nor its hub has a roster answer: the page lists answer (its own, its top-level page's and its hub's front agents)", got == ["lab-alpha-main", "lab-alpha-docs"], got)
    check("5: …with the line naming the page and no `: hub`", take() == ["roster fallback: lab-reader projects/alpha/sub"])

    # a sub-page of a project with a `hub:` line: the hub is asked, then the project itself
    KAPPA, THETA = ("prj_%08x" % n for n in (0x2b000003, 0x2b000004))
    REC_KAPPA = {KAPPA: {"name": "lab-kappa", "page": "projects/kappa", "agents": {"lab-kappa-main": ag(True)}}}
    with_roster(roster(REC_KAPPA)); take()
    got = IR._front_agents("projects/kappa/sub", "question")
    check("5: the hub lists none: the sub-page answers its project's front agent", got == ["lab-kappa-main"], got)
    check("5: …and so do the lookups that read anchors.roster_fronts", A.has_front("projects/kappa/sub") and A.fallback_main("projects/kappa/sub") == "lab-kappa-main", A.fallback_main("projects/kappa/sub"))
    check("5: …with no line", take() == [])
    with_roster(roster({**REC_KAPPA, THETA: {"name": "lab-theta", "page": "projects/theta", "agents": {"lab-delta-main": ag(True)}}})); take()
    got = IR._front_agents("projects/kappa/sub", "question")
    check("5: a hub that lists one is asked before the project", got == ["lab-delta-main"], got)

    # ---- 6. a roster that cannot be read
    def boom(): raise RuntimeError("no roster")
    RD.load_roster = boom; take()
    got = IR._front_keepers("projects/alpha", "lab-reader")
    check("6: a roster fault costs the caller nothing: the page lists answer", got == ["lab-alpha-main", "lab-alpha-docs"], got)
    check("6: …and the line ends with the exception class", take() == ["roster fallback: lab-reader projects/alpha: RuntimeError"])

    # ---- 7. the 409 text of the question route
    def q(project, **kw):
        b = {"project": project, "ask": "Decide: whether to cut the retry to three · Recommend: yes · Stakes: the run waits an hour either way · By: Fri Mar 13th", "text": "The run failed twice.\nCut the retry?",
             "sender": "q-script", "options": [{"label": "Cut", "line": "Cut it.", "recommended": True}, {"label": "Keep", "line": "Keep it.", "recommended": False}],
             "subject": "[home] Cut the retry?", "request_id": "fr-%d" % time.monotonic_ns(), **kw}
        return _rt_client._client_post(me, "question", b)
    with_roster(roster({})); take()
    st, e = q("gamma")
    txt = str(e.get("error"))
    check("7: no front agent in the roster, none on the page, no lead: 409", st == 409, (st, e))
    check("7: …the text names the roster and the project, and the fix that exists (post project-agent --front)", "no front agent is listed and no lead is known for projects/gamma (the board's roster;" in txt and "or the project's page" not in txt and 'client.py post project-agent <project> <name> --role <role> --front --mandate "<one line>"' in txt, txt)
    check("7: …the old wording is gone", "under `agents:`" not in txt and "lists itself first" not in txt, txt)
    check("7: …and no fallback line is written for the reader `question`", not any(x.startswith("roster fallback: question ") for x in take()))
    with_roster(roster(REC_DELTA)); take()
    st, e = q("delta")
    said = take()      # this roster stores no builder, so the filing's builder lookups fall back and say so; no lookup of the front does
    check("1: a question on a project whose page lists lab-delta-docs is filed under the roster's lab-delta-main", st == 200 and e.get("owner") == "lab-delta-main" and set(said) <= {"roster fallback: router_builder projects/delta"}, (st, e, said))
    with_roster(roster({**REC_DELTA, ALPHA: {"name": "lab-alpha", "page": "projects/alpha", "agents": {"lab-alpha-engineer": ag(False)}}})); take()
    st, e = q("alpha")
    said = take()      # the filing reaches other roster readers too (the contact, the front), each with its own line
    check("2: a question on a project the roster lists no front agent of is not filed under the page's -main agent, and writes no `question` line", st == 200 and e.get("owner") == "lab-alpha-engineer" and not any(x.startswith("roster fallback: question ") for x in said), (st, e, said))

    # ---- 8. item-sync's front agents and owner
    with_roster(roster(REC_DELTA)); take()
    from stackshot.core import members as _members
    mv = _members.first().name
    texts = {"project": "projects/delta", "subject": "Sync the thing", "step": "look at it", "mover": mv, "then": "lab-delta-main"}
    plan, err = ISY._itemsync_plan(texts)
    check("8: item-sync's plan takes the roster's front agent as a valid `then` and as the owner (the page lists name lab-delta-docs)", err is None and plan.get("owner") == "lab-delta-main", (plan, err))
    plan, err = ISY._itemsync_plan({**texts, "then": "lab-delta-docs"})
    check("8: …and the page's own front agent is no longer a valid `then` once the roster lists another", err is not None and err[0] == 400, (plan, err))
    with_roster(roster({})); take()
    plan, err = ISY._itemsync_plan({**texts, "project": "projects/gamma"})
    check("8: no front agent in the roster or on the page: 409 naming the roster and the fix", err is not None and err[0] == 409 and "no front agent is listed for projects/gamma in the board's roster, or the project's page where the roster does not answer" in err[1]["error"]
          and "post project-agent <project> <name> --role <role> --front" in err[1]["error"] and "under `agents:`" not in err[1]["error"], err)
    check("8: …the line names the reader item_sync", take() == ["roster fallback: item_sync projects/gamma"])
    # the owner among several front agents: a -main one first, else the first the PAGE's `agents` list names (not the roster's order, which is by name)
    ZETA, ETA = ("prj_%08x" % n for n in (0x2b000003, 0x2b000004))
    REC_ORDER = {ZETA: {"name": "lab-zeta", "page": "projects/zeta", "agents": {"lab-zeta-aaa": ag(True), "lab-zeta-docs": ag(True)}},
                 ETA: {"name": "lab-eta", "page": "projects/eta", "agents": {"lab-eta-aaa": ag(True), "lab-eta-docs": ag(True), "lab-eta-main": ag(True)}}}
    for how, ros in (("roster", roster(REC_ORDER)), ("page lists", roster({}))):
        with_roster(ros); take()
        owners = {k: ISY._itemsync_plan({**texts, "project": f"projects/{k}", "then": f"lab-{k}-docs"})[0].get("owner") for k in ("zeta", "eta")}
        check(f"8: owner by the {how}: no front named -main: the first the page's list names, not the first by name; one named -main (listed second): it goes first", owners == {"zeta": "lab-zeta-docs", "eta": "lab-eta-main"}, owners)
    # an agent that is both a roster front agent and a background agent on the page is named once in the `then` refusal
    with_roster(roster(REC_DELTA)); take()
    _real_hub = IR._hub_sessions
    def _both(project):
        h = list(_real_hub(project)); h[2] = ["lab-delta-main", "lab-delta-bg"]
        return tuple(h)
    IR._hub_sessions = _both
    try:
        plan, err = ISY._itemsync_plan({**texts, "then": "lab-nobody"})
    finally:
        IR._hub_sessions = _real_hub
    names = (err[1]["error"].split("(its agents map): ", 1)[1].split(", ")) if err and err[0] == 400 else []
    check("8: an agent both a front and a background agent is named once in the `then` refusal", names == sorted(set(names)) and names.count("lab-delta-main") == 1 and "lab-delta-bg" in names, (names, err))
    take()

    # ---- 9. caller_pass: the item that asks the owner about a pending key goes to the roster's front agent, and its fallback line names it
    from stackshot.service import caller_pass as CP
    with_roster(roster(REC_DELTA)); take()
    got = CP._front_and_rec("projects/delta")
    check("9: caller_pass takes the roster's front agent (the page lists name lab-delta-docs), with no line", got is not None and got[1] == ["lab-delta-main"] and take() == [], got)
    with_roster(roster({})); take()
    got = CP._front_and_rec("projects/alpha")
    check("9: roster silent: the page lists answer, and the line names `caller_pass`, not `front_keepers`", got is not None and got[1] == ["lab-alpha-main", "lab-alpha-docs"] and take() == ["roster fallback: caller_pass projects/alpha"], got)
    got = CP._front_and_rec("projects/gamma")
    check("9: no front agent in the roster or on the page: nothing to file under (None), the line names `caller_pass`", got is None and take() == ["roster fallback: caller_pass projects/gamma"], got)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_front_step_refuse():
    """Scenario test for: a step that opens with a front agent is refused on an item another session moves — fixture data, no live store, no network.

A front agent (a user-facing agent on a project's agents map) gets no work notice and its own reminder wakes are refused, so a step it is given (or gives itself) on an item another session
moves can never fire. The create and update tools refuse a NEW or reworded open step of that kind (service/gates.py gate_front_step); the refusal says who to give the step to or message instead.

  1  create: a front agent's step on an item a background agent moves is refused (the refusal quotes the step, names the agent, its project, the mover and the way out), whoever writes it; nothing is stored
  2  allowed: the item's own mover as opener (the front agent's own item), a background agent as opener, an item nobody moves, an owner-moved item, a step that names no one
  3  update: a new step, an added line of next and a reworded step that open with a front agent are refused and the item stays byte for byte; a reword to a background agent and a done mark pass
  4  a step already held by a front agent is not judged again: an unrelated write, a rewrite of next that keeps the line, a re-sent line and a rebullet pass
  5  not judged: the server's own writes (the internal update), a script's sender, a failing roles read (one stderr line)
  6  front_step.held and month_count: the one test the gate and the monthly count share; the count's numbers (closed in 30 days, closed by someone else, open ones the gate would refuse now)

    tests/run-suite front_agents        → exit 0 / 1"""
    import contextlib, datetime, io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="frontrefuse-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
    MAIN, SIDE, BUILD, REVIEW = "home-delta-main", "home-delta-desk", "home-delta-builder", "home-delta-review"
    ECHO, PEER, OTHER = "home-echo-main", "home-echo-desk", "home-golf-main"      # echo: a front-only project of two front agents; golf: another front-only project
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, SIDE, BUILD, REVIEW, ECHO, PEER, OTHER), 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/delta": page(title="Delta", name="Delta", agents={MAIN: "front", SIDE: "answers questions", BUILD: "builds it", REVIEW: "reviews it"},
                               back_agents={BUILD: "builds it", REVIEW: "reviews it"}),
        "projects/echo": page(title="Echo", name="Echo", agents={ECHO: "front", PEER: "answers questions"}),
        "projects/golf": page(title="Golf", name="Golf", agents={OTHER: "front"}),
        "projects/solo": page(title="Solo", name="Solo")}}))
    _stored_roles.backfill((T / "store/projects.json").parent)
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    def rd(g):
        g = str(g); g = g if not g[:1].isdigit() else "a" + g
        return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
    def raw(i): return (T / f"store/a/{i}.json").read_bytes()
    now0 = time.time()
    def put(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
            "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": BUILD, "project": "projects/delta", **meta}}))

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.audit import front_step as FS; from stackshot.model import steps as ST; from stackshot.audit import audit_run as AR
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import update as _update_svc
    from stackshot.core import instance as _core_instance
    from stackshot.core import members as _own_members
    from stackshot.anchors import anchors as _anc
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import create as _wt_create
    from stackshot.web.tools import update as _wt_update
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda *a, **k: None
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    OWNER = _own_members.first_name()

    def refusal(fn):
        try:
            return fn() and ""
        except Exception as e:  # noqa: BLE001
            return str(e)
    def refused(msg): return msg.startswith("Refused:") and "opens with" in msg and "no work notice" in msg
    def stored_next(i): return rd(i)["metadata"].get("next") or ""

    # ---- 1. create: refused, whoever writes the step
    msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] waits on the handback", description=DESC, project="projects/delta", sender=MAIN, mover=BUILD, needs=[BUILD],
                                                  next=f"{BUILD}: build it\n{MAIN}: after the handback, check it"))
    check("1 create: a front agent's own step on an item a background agent moves is refused", refused(msg) and f'"{MAIN}: after the handback, check it"' in msg and f"{MAIN}, a user-facing agent of projects/delta" in msg, msg)
    check("1 …the refusal names the mover and the way out: give the step to the mover or message it", f"{BUILD} moves the item" in msg and f'open it with "{BUILD}:"' in msg and f'message to projects/delta whose first line starts "For {MAIN},"' in msg and "send " not in msg, msg)
    check("1 …and no item is stored", not (T / "store/a/40.json").exists() and not (T / "store/a/41.json").exists(), sorted(os.listdir(T / "store/a")))
    msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] the builder gives the front a step", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, needs=[BUILD],
                                                  next=f"{MAIN}: confirm the wording\n{BUILD}: then build it"))
    check("1 create: the mover writing a front agent's step on its own item is refused too, told to keep the step and message the front agent", refused(msg) and f"Keep the step with {BUILD}, hand {MAIN} the item with mover={MAIN}" in msg and f'starts "For {MAIN},"' in msg and "and message " not in msg, msg)
    msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] a second front agent", description=DESC, project="projects/delta", sender=REVIEW, mover=BUILD, needs=[BUILD], next=f"{SIDE}: look at it\n{BUILD}: then build it"))
    check("1 create: another front agent's step is refused the same way", refused(msg) and SIDE in msg, msg)

    # ---- 2. allowed
    r = _wt_create.stackshot_create(subject="[home] the front agent's own item", description=DESC, project="projects/delta", sender=MAIN, mover=MAIN, next=f"{MAIN}: carry on\n{MAIN}: then close")
    check("2 create: the item's own mover as the opener of its steps is accepted", r.startswith("created"), r)
    r = _wt_create.stackshot_create(subject="[home] a background agent's step", description=DESC, project="projects/delta", sender=MAIN, mover=BUILD, needs=[BUILD], next=f"{REVIEW}: review it\n{BUILD}: then build it")
    check("2 create: a background agent's step on another session's item is accepted", r.startswith("created"), r)
    r = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's call", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, needs=["decision"],
                                                ask="Decide: a or b · Recommend: yes · Stakes: none · By: no date", then=BUILD))
    check("2 create: an item the owner moves, with a front agent's next on it, is not judged as a session's (control: the owner's own create passes)", r == "", r)
    put(9, mover=BUILD, needs=[BUILD], next=f"{BUILD}: the item a check can name")
    put(1, project="projects/solo", needs=[], next=f"{MAIN}: look at the page")           # a project with no builder and no -main agent: nobody moves the item
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a1", sender=SIDE, next=f"{MAIN}: look at the page\n{MAIN}: and the other page"))
    check("2 update: a front agent's new step on an item nobody moves is accepted", r == "" and "other page" in stored_next(1), (r, client_reads_svc._item_mover(rd(1))))

    # ---- 3. update
    put(2, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
    was = raw(2)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a2", sender=MAIN, next=f"{BUILD}: build it\n{MAIN}: after the handback, look at it"))
    check("3 update: a front agent adding its own step to an item a background agent moves is refused", refused(msg) and "after the handback" in msg and f"{BUILD} moves " in msg, msg)
    check("3 …and the item is byte for byte as it was", raw(2) == was)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a2", sender=BUILD, next=f"{BUILD}: build it\n{SIDE}: check the wording", check="item_closed a1"))
    check("3 update: a builder adding a front agent's step is refused", refused(msg) and SIDE in msg and raw(2) == was, msg)
    put(3, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it\n{BUILD}: then test it")
    was = raw(3)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, reword={"2": f"{MAIN}: then test it"}))
    check("3 update: reword of an open step to one that opens with a front agent is refused", refused(msg) and "then test it" in msg and raw(3) == was, msg)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, reword={"2": f"{REVIEW}: then test it"}))
    check("3 update: reword of an open step to a background agent is accepted", r == "" and f"{REVIEW}: then test it" in stored_next(3), (r, stored_next(3)))
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a3", sender=BUILD, done=[1]))
    check("3 update: marking a step done is not judged", r == "" and stored_next(3) == f"{REVIEW}: then test it", (r, stored_next(3)))

    # ---- 4. what a front agent already holds is not judged again
    put(4, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it\n{MAIN}: look at it once built")
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a4", sender=BUILD, priority="p2"))
    check("4 an unrelated write to an item that carries a front agent's step passes", r == "" and rd(4)["metadata"]["priority"] == "p2", r)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a4", sender=BUILD, next=f"{BUILD}: build it\n{MAIN}: look at it once built\n{BUILD}: then close it"))
    check("4 a new line of the builder's own next beside the held front step passes", r == "" and stored_next(4).endswith(f"{BUILD}: then close it"), (r, stored_next(4)))
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a4", sender=BUILD, next=f"- {BUILD}: build it\n- **{MAIN}:** look at it once built\n- {BUILD}: then close it"))
    check("4 the same lines re-sent with list markers and bold marks are the same steps", r == "", r)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a4", sender=BUILD, dropped=[3], next=f"{BUILD}: build it\n{MAIN}: look at it once built", check="item_closed a9"))
    check("4 dropping a line while the held front step stays passes", r == "", r)

    # ---- 5. not judged: the server's own write, a script, a failing roles read
    put(5, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
    r = _update_svc._update("a5", next=f"{BUILD}: build it\n{MAIN}: look at it", sender=BUILD, check="item_closed a1")
    check("5 the server's internal update is not judged by the tool gate", "Refused" not in r and MAIN in stored_next(5), r)
    put(6, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
    real_roles = _anc.session_roles
    def boom(*a, **k): raise RuntimeError("roles unreadable")
    _anc.session_roles = boom
    errbuf = io.StringIO()
    try:
        with contextlib.redirect_stderr(errbuf):
            msg = refusal(lambda: _wt_update.stackshot_update(item_id="a6", sender=BUILD, next=f"{BUILD}: build it\n{MAIN}: look at it", check="item_closed a1"))
    finally:
        _anc.session_roles = real_roles
    check("5 a failing roles read lets the write through and says so once on stderr", "no work notice" not in msg and "front-step gate" in errbuf.getvalue() and "roles unreadable" in errbuf.getvalue(), (msg, errbuf.getvalue()[:300]))
    put(8, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
    def retired_build(*a, **k): return {**real_roles(*a, **k), BUILD: {**real_roles(*a, **k)[BUILD], "retired": True}}
    _anc.session_roles = retired_build
    try:
        msg = refusal(lambda: _wt_update.stackshot_update(item_id="a8", sender=MAIN, next=f"{BUILD}: build it\n{MAIN}: look at it", check="item_closed a1"))
    finally:
        _anc.session_roles = real_roles
    check("5 a mover that is retired (not running) leaves a front agent's step allowed", "no work notice" not in msg and msg == "" and MAIN in stored_next(8), (msg, stored_next(8)))
    guards_was = _cfg.CFG.setdefault("model", {}).get("guards")
    _cfg.CFG["model"]["guards"] = False
    try:
        put(7, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
        msg = refusal(lambda: _wt_update.stackshot_update(item_id="a7", sender=BUILD, next=f"{BUILD}: build it\n{MAIN}: look at it", check="item_closed a1"))
    finally:
        if guards_was is None: _cfg.CFG["model"].pop("guards", None)
        else: _cfg.CFG["model"]["guards"] = guards_was
    check("5 [model] guards = false switches the check off with the other write guards", "no work notice" not in msg, msg)

    # ---- 6. the shared test and the monthly count
    same = lambda a, b: a.lower() == b.lower()
    isf = lambda n: n in (MAIN, SIDE)
    check("6 held: a front agent's step on a session-moved item is held; its own mover, the owner, nobody, an outside party and a background agent are not",
          FS.held(f"{MAIN}: x", BUILD, isf, same) == MAIN and not FS.held(f"{MAIN}: x", MAIN, isf, same) and not FS.held(f"{OWNER}: x", BUILD, isf, same) and not FS.held(f"{MAIN}: x", "", isf, same)
          and not FS.held(f"{MAIN}: x", OWNER, isf, same) and not FS.held(f"{MAIN}: x", "an outside party", isf, same) and not FS.held(f"{REVIEW}: x", BUILD, isf, same) and not FS.held("a step with no opener", BUILD, isf, same))
    ROLES = {MAIN: {"role": "front", "project": "projects/delta"}, SIDE: {"role": "front"}, BUILD: {"role": "background"}, REVIEW: {"role": "background"}, "old-front": {"role": "front", "retired": True}}
    DAY = 86400.0
    def stp(text, status, by="", at=0): return {"text": text, "status": status, "by": by, "at": at}
    def citem(status, mover, steps, nxt=""):
        meta = {"owner": BUILD, "project": "projects/delta", "mover": mover, "needs": [mover] if mover not in (OWNER, "") else [], "steps": steps}
        if nxt: meta["next"] = nxt
        return {"status": status, "subject": "[home] x", "description": DESC, "metadata": meta, "updated": now0, "state_updated": now0}
    items = {
        "c1": citem("completed", BUILD, [stp(f"{MAIN}: a", "done", BUILD, now0 - 2 * DAY), stp(f"{MAIN}: b", "done", MAIN, now0 - 3 * DAY), stp(f"{MAIN}: c", "dropped", REVIEW, now0 - 10 * DAY),
                                          stp(f"{MAIN}: old", "done", BUILD, now0 - 40 * DAY), stp(f"{REVIEW}: d", "done", BUILD, now0 - 1 * DAY), stp(f"{OWNER}: e", "done", BUILD, now0 - DAY),
                                          stp(f"{SIDE}: f", "done", "stackshot (backfill)", now0 - DAY), stp(f"{SIDE}: g", "done", "", now0 - DAY)]),
        "c2": citem("open", BUILD, [stp(f"{MAIN}: open one", "open"), stp(f"{BUILD}: open two", "open"), stp(f"{SIDE}: closed", "done", REVIEW, now0 - DAY)], nxt=f"{MAIN}: open one\n{BUILD}: open two"),
        "c3": citem("open", MAIN, [stp(f"{MAIN}: its own", "open")], nxt=f"{MAIN}: its own"),
        "c4": citem("open", OWNER, [stp(f"{MAIN}: his item", "open")], nxt=f"{MAIN}: his item"),
    }
    c = FS.month_count(items, ROLES, now0)
    check("6 month_count: closed in the last 30 days is the front agents' closed steps (a 40-day-old one, a background agent's and the owner's are left out)", c["closed"] == 6, c)
    check("6 …by_other counts those a session other than the front agent closed (a server mark and an unsigned close are no session; a front agent's own close is not 'someone else')", c["by_other"] == 3, c)
    check("6 …open counts the open steps the gate would refuse now: the front step on a session-moved item, not the front agent's own item, not the owner's", c["open"] == 1 and c["ids"] == ["c2"], c)
    line = AR.front_step_count([], items, AR.Env(roles=ROLES, fallback=lambda p: MAIN, builder=lambda p: BUILD), now0)
    month = datetime.datetime.fromtimestamp(now0, _cfg.tz()).strftime("%Y-%m")
    check("6 front_step_count: the first run of a month returns the count with its month and the summary line", line[0] and line[0]["month"] == month and "3 of 6 closed by someone else" in line[1] and "1 open step(s)" in line[1], line)
    again = AR.front_step_count([{"front_step_count": line[0]}], items, AR.Env(roles=ROLES, fallback=lambda p: MAIN, builder=lambda p: BUILD), now0)
    check("6 …a month a record already holds one for is not counted again", again == (None, ""), again)

    # ---- 7. a front-only project: a step that opens with a live front peer of the item's own project passes (the step hand-over moves the item to it); every other front agent is still refused, with the working paths named
    r = _wt_create.stackshot_create(subject="[home] a peer's step", description=DESC, project="projects/echo", sender=ECHO, mover=ECHO, next=f"{ECHO}: draft it\n{PEER}: check it")
    check("7 create: in a front-only project a live front peer's step on an item another front agent moves is accepted", r.startswith("created"), r)
    put(60, project="projects/echo", owner=ECHO, mover=ECHO, needs=[], next=f"{ECHO}: draft it")
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a60", sender=ECHO, next=f"{ECHO}: draft it\n{PEER}: check it"))
    check("7 update: …and a new line of next opening with the peer is accepted too", r == "" and PEER in stored_next(60), (r, stored_next(60)))
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a60", sender=ECHO, reword={"2": f"{PEER}: look again"}))
    check("7 update: …and a reword of the second step to the peer", r == "" and stored_next(60).endswith(f"{PEER}: look again"), (r, stored_next(60)))
    # a peer's step needs an open step in front of it: the step hand-over follows a done step, so as the first open step nothing would ever move the item
    was = raw(60)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a60", sender=ECHO, reword={"1": f"{PEER}: draft it"}))
    check("7 update: a reword that makes the peer's step the first open step is refused, naming the ways out, and the item is untouched",
          refused(msg) and "Put an open step before it" in msg and f"mover={PEER}" in msg and f'starts "For {PEER},"' in msg and raw(60) == was, msg)
    before_n = len(os.listdir(T / "store/a"))
    msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] a peer first", description=DESC, project="projects/echo", sender=ECHO, mover=ECHO, next=f"{PEER}: check first\n{ECHO}: then publish"))
    check("7 create: the peer's step as the first open step is refused (nothing would move the item to it) and nothing is stored", refused(msg) and "Put an open step before it" in msg and len(os.listdir(T / "store/a")) == before_n, msg)
    # "in front" is the order of the lines of next, not the stored slot: an old open step listed again keeps its early slot while the lines written after it take later ones
    def stp(text, status="open"): return {"text": text, "status": status, "by": "", "at": 0}
    OLDD = f"{ECHO}: D draft it"
    put(70, project="projects/echo", owner=ECHO, mover=ECHO, needs=[], next=OLDD, steps=[stp(f"{ECHO}: old", "dropped"), stp(OLDD)])
    was = raw(70)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a70", sender=ECHO, next=f"{PEER}: A check it first\n{ECHO}: B publish\n{OLDD}"))
    check("7 replay: the peer's new step is first in next although an old open step holds a lower slot: refused, the item untouched", refused(msg) and "Put an open step before it" in msg and raw(70) == was, msg)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a70", sender=ECHO, next=f"{ECHO}: A check it first\n{ECHO}: B publish\n{OLDD}"))
    check("7 replay: the same lines with the owner's agent first are accepted (A B stored after D)", r == "" and stored_next(70).split("\n")[0] == f"{ECHO}: A check it first", (r, stored_next(70)))
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a70", sender=ECHO, reword={"2": f"{PEER}: D draft it"}))
    check("7 replay: a reword of D (slot 2, lined after A and B) to the peer is accepted, since open steps are before it in next", r == "" and stored_next(70).endswith(f"{PEER}: D draft it"), (r, stored_next(70)))
    # front_only is read only for a live front agent of the item's own project: a failing read touches that case alone
    real_fo = _anc.front_only
    def fo_boom(*a, **k): raise RuntimeError("registry unreadable")
    put(65, project="projects/echo", owner=ECHO, mover=ECHO, needs=[], next=f"{ECHO}: draft it")
    _anc.front_only = fo_boom
    try:
        msg_other = refusal(lambda: _wt_update.stackshot_update(item_id="a65", sender=ECHO, next=f"{ECHO}: draft it\n{OTHER}: check it"))
        msg_peer = refusal(lambda: _wt_update.stackshot_update(item_id="a65", sender=ECHO, next=f"{ECHO}: draft it\n{PEER}: check it"))
    finally:
        _anc.front_only = real_fo
    check("7 a failing front_only read: another project's front agent is still refused (the read is not made for it), and so is the peer (the old behavior)", refused(msg_other) and refused(msg_peer), (msg_other, msg_peer))
    put(61, project="projects/echo", owner=ECHO, mover=ECHO, needs=[], next=f"{ECHO}: draft it")
    was = raw(61)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a61", sender=ECHO, next=f"{ECHO}: draft it\n{OTHER}: check it"))
    check("7 a front agent of another project is refused, even in a front-only project, and the item is untouched", refused(msg) and f"{OTHER}, a user-facing agent of projects/golf" in msg and raw(61) == was, msg)
    check("7 …the tail names the ways that work (the hand-over and the `For <agent>,` line to the agent's page), not a plain message to the front agent",
          f"Keep the step with {ECHO}, hand {OTHER} the item with mover={OTHER}" in msg and f'ask {OTHER} with a message to projects/golf whose first line starts "For {OTHER},"' in msg and "and message " not in msg and "send " not in msg, msg)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a61", sender=BUILD, next=f"{ECHO}: draft it\n{OTHER}: check it", check="item_closed a1"))
    check("7 …and a sender who is not the mover is told to give the step to the mover or to ask through the page", refused(msg) and f'open it with "{ECHO}:"' in msg and f'starts "For {OTHER},"' in msg and "send " not in msg, msg)
    def retired_peer(*a, **k): return {**real_roles(*a, **k), PEER: {**real_roles(*a, **k)[PEER], "retired": True}}
    _anc.session_roles = retired_peer
    try:
        msg = refusal(lambda: _wt_update.stackshot_update(item_id="a61", sender=ECHO, next=f"{ECHO}: draft it\n{PEER}: check it", check="item_closed a1"))
    finally:
        _anc.session_roles = real_roles
    check("7 a retired peer is no peer: the gate does what it did before for a retired opener (it judges live front agents only, so this gate does not refuse the step)", msg == "" and f"{PEER}: check it" in stored_next(61), msg)
    put(62, project="projects/delta", owner=BUILD, mover=BUILD, needs=[BUILD], next=f"{BUILD}: build it")
    was = raw(62)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a62", sender=BUILD, next=f"{BUILD}: build it\n{SIDE}: check it", check="item_closed a1"))
    check("7 a project with a background agent is unchanged: a front agent of the same project is refused, with the new tail", refused(msg) and f"{SIDE}, a user-facing agent of projects/delta" in msg and f'starts "For {SIDE},"' in msg and raw(62) == was, msg)
    msg = refusal(lambda: _wt_update.stackshot_update(item_id="a62", sender=MAIN, next=f"{BUILD}: build it\n{SIDE}: check it", check="item_closed a1"))
    check("7 …whoever writes it", refused(msg) and f'open it with "{BUILD}:"' in msg and raw(62) == was, msg)
    isf7 = lambda n: n in (ECHO, PEER)
    check("7 held: the shared test still holds a front agent's step on a session-moved item; the peer exemption is the gate's and the count's own (front_step.is_peer)",
          FS.held(f"{PEER}: x", ECHO, isf7, same) == PEER)
    rows7 = {ECHO: {"role": "front", "project": "projects/echo"}, PEER: {"role": "front", "project": "projects/echo"}, OTHER: {"role": "front", "project": "projects/golf"}, "gone": {"role": "front", "project": "projects/echo", "retired": True}}
    it7 = {"metadata": {"project": "projects/echo"}}; fo7 = lambda p: p == "projects/echo"
    check("7 is_peer: a live front agent of the item's project in a front-only project; not another project's, a retired one, a project with a builder, no test given or one that fails",
          FS.is_peer(PEER, it7, rows7, fo7) and not FS.is_peer(OTHER, it7, rows7, fo7) and not FS.is_peer("gone", it7, rows7, fo7) and not FS.is_peer(PEER, it7, rows7, lambda p: False)
          and not FS.is_peer(PEER, it7, rows7, None) and not FS.is_peer(PEER, {"metadata": {}}, rows7, fo7) and not FS.is_peer(PEER, it7, rows7, lambda p: 1 / 0))
    fell = {"metadata": {"project": "projects/echo", "handover": {"step": FS.step_hash(f"{PEER}: x"), "kind": "fallback", "to": PEER}}}
    check("7 is_peer: a step the hand-over fell back on (the peer was down) is no peer's step, so the reword applies again; another step of the item, or a moved record, still is one",
          not FS.is_peer(PEER, fell, rows7, fo7, f"{PEER}: x") and FS.is_peer(PEER, fell, rows7, fo7, f"{PEER}: y") and FS.is_peer(PEER, fell, rows7, fo7)
          and FS.is_peer(PEER, {"metadata": {**fell["metadata"], "handover": {**fell["metadata"]["handover"], "kind": "moved"}}}, rows7, fo7, f"{PEER}: x"))
    calls7 = []
    FS.is_peer(OTHER, it7, rows7, lambda p: calls7.append(p) or True); FS.is_peer("gone", it7, rows7, lambda p: calls7.append(p) or True)
    check("7 is_peer reads the project only for a live front agent of the item's own project (not another project's, not a retired one)", calls7 == [], calls7)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


def part_live_registry():
    """Scenario test: a front lookup handed the live registry (anchors.registry()) asks the roster for a project's front agent as one handed None does (S4 of the board-boundaries migration: the page lists
    no longer name the front agent); a registry that is not the live one keeps the answer of its own pages. Fixture data, no sala, no network, no server process.

  1  roster only      a project whose roster lists a front agent and whose page lists none: has_front, fallback_main, background_lead, the page-agents audit (agentless) and the item keeper
                      (telling.page_keeper) answer "has a front" for the live registry, with no fallback line
  2  not the live one a copy of the registry (as a pending change or a fixture is) gets its pages' answer, the roster not asked
  3  roster silent    the roster lists no front for the project: no front, and no line
  4  they agree       roster and page list name the same front: the same answer for both kinds of registry, no line
  5  they differ      roster and page list name different fronts for one project: the live registry gets the roster's, a copy its page's
  6  keeper-mark      the dry run's before/after pair (plain dicts) is read for "has a front, and who" by the roster, as the server does, with no fallback line; a front the pending change lists still counts
  7  audit pass       the page-agents read of several gap pages builds the roster once
  8  router           Context.has_front of a project the roster lists no front for says no, with no line

    tests/run-suite front_agents            → exit 0 / 1"""
    import logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="livereg-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    def page(key, front=(), back=()):
        q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
        lines = ["type: project", f"title: {key}", "status: active", "agents:"] + [f"  {n}: talks to the member" for n in front]
        if back:
            lines += ["  background:"] + [f"    {n}: {m}" for n, m in back]
        q.write_text("---\n" + "\n".join(lines) + "\n---\n\n# x\n", encoding="utf-8")

    page("projects/oak", back=[("lab-oak-hand", "builds it")])          # the page lists no front agent: the roster does
    page("projects/fir", back=[("lab-fir-hand", "builds it")])          # neither lists one
    page("projects/elm", front=["lab-elm-main"], back=[("lab-elm-hand", "builds it")])      # both list the same one
    page("projects/yew", front=["lab-yew-page"], back=[("lab-yew-hand", "builds it")])      # the roster lists another front agent than the page
    for k in ("fir2", "fir3"):
        page("projects/" + k, back=[(f"lab-{k}-hand", "builds it")])                        # more pages with no front agent: the audit's gap pages

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    p.cmd_registry(quiet=True)
    from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
    from stackshot.anchors import anchors as A
    from stackshot.core import roster as R
    from stackshot.projects import keeper_mark as KM
    from stackshot.router import router_live as RL
    from stackshot.projects import roster_read as RD
    from stackshot.service import telling as TL
    from stackshot.tools import page_agent_report as PAR

    def front(): return {"mandate_line": "talks to the member", "role": "front"}
    def back(): return {"front": False, "mandate_line": "builds it", "role": "builder"}
    def entry(n, key, agents): return ("prj_%08x" % (0x2e000000 + n), {"name": key.split("/")[-1], "page": key, "agents": agents})
    keys = ("projects/oak", "projects/fir", "projects/elm", "projects/yew", "projects/fir2", "projects/fir3")
    rec = dict([entry(1, "projects/oak", {"lab-oak-desk": front(), "lab-oak-hand": back()}),
                entry(2, "projects/fir", {"lab-fir-hand": back()}),
                entry(3, "projects/elm", {"lab-elm-main": front(), "lab-elm-hand": back()}),
                entry(4, "projects/yew", {"lab-yew-desk": front(), "lab-yew-hand": back()}),
                entry(5, "projects/fir2", {"lab-fir2-hand": back()}),
                entry(6, "projects/fir3", {"lab-fir3-hand": back()})])
    builds = []
    def load_roster():
        builds.append(1)
        return R.build_roster("lab-home", rec, {k: {"agents": {}, "back_agents": {}} for k in keys}, {}, renames=None)
    RD.load_roster = load_roster
    lines = []
    RD.emit = lines.append
    def take(): got = list(lines); del lines[:]; return got

    live = A.registry()
    plain = dict(live)
    check("0: registry() is the live one, its copy is not", isinstance(live, A.LiveRegistry) and not isinstance(plain, A.LiveRegistry))
    counts = {k: {"open": 2, "recent": 2} for k in keys}
    def audit(key, reg): return PAR.agentless(key, reg[key], reg, counts, set())

    # ---- 1. the roster lists a front agent, the page lists none
    take()
    got = {"has_front": A.has_front("projects/oak", live), "fallback_main": A.fallback_main("projects/oak", live), "background_lead": A.background_lead("projects/oak", live),
           "agentless": audit("projects/oak", live), "page_keeper": TL.page_keeper("projects/oak", live)}
    check("1: the live registry answers the roster's front: a front, named, no lead needed, no audit finding, a keeper", got["has_front"] is True and got["fallback_main"] == "lab-oak-desk" and got["background_lead"] == ""
          and got["agentless"] is None and got["page_keeper"], got)
    check("1: …with no fallback line", take() == [])

    # ---- 2. a registry that is not the live one keeps its own answer
    got = {"has_front": A.has_front("projects/oak", plain), "fallback_main": A.fallback_main("projects/oak", plain), "background_lead": A.background_lead("projects/oak", plain), "page_keeper": TL.page_keeper("projects/oak", plain)}
    check("2: a copy gets its pages' answer: no front, the page's builder is the lead, no front's keeper", got["has_front"] is False and got["fallback_main"] != "lab-oak-desk" and got["background_lead"] == "lab-oak-hand"
          and got["page_keeper"] != TL.page_keeper("projects/oak", live), got)
    check("2: …and the roster was not asked", take() == [])

    # ---- 3. the roster lists no front for the project
    take()
    got = A.has_front("projects/fir", live)
    check("3: no front in the roster nor on the page: no front, and no line", got is False and take() == [], got)

    # ---- 4. roster and page list agree
    got = (A.has_front("projects/elm", live), A.has_front("projects/elm", plain), A.fallback_main("projects/elm", live), A.fallback_main("projects/elm", plain))
    check("4: the same answer for the live registry and a copy", got == (True, True, "lab-elm-main", "lab-elm-main"), got)
    check("4: …and no fallback line", take() == [])

    # ---- 5. the roster and the page list name different fronts for one project
    take()
    got = (A.has_front("projects/yew", live), A.has_front("projects/yew", plain), A.fallback_main("projects/yew", live), A.fallback_main("projects/yew", plain))
    check("5: roster and page name different fronts: the live registry gets the roster's, a copy its page's", got == (True, True, "lab-yew-desk", "lab-yew-page"), got)
    check("5: …and no fallback line", take() == [])

    # ---- 6. the keeper-mark dry run reads the front from the roster, what the change moves from its own registries
    got = (KM._class("projects/oak", plain), KM._class("projects/fir", plain), KM._recipient("projects/oak", plain), KM._stand_in("projects/yew", plain))
    check("6: a project the roster gives a front is a front in the dry run, though its page lists none; one with no front in either is not",
          got[:2] == ("front agents", "background agents only") and got[2] == TL.page_keeper("projects/oak", live) and got[3] == RL.stand_in("projects/yew"), (got, TL.page_keeper("projects/oak", live)))
    check("6: …and the dry run writes no fallback line", take() == [])
    pending = dict(plain); pending["projects/fir"] = {**plain["projects/fir"], "agents": {"lab-fir-new": "talks to the member"}, "back_agents": {}}
    check("6: a front the pending change lists on the page still counts where the roster lists none", KM._class("projects/fir", pending) == "front agents", KM._class("projects/fir", pending))

    # ---- 7. one roster build for the audit's pass, however many gap pages it holds
    import time
    now = time.time()
    its = [{"metadata": {"project": k}, "status": "open", "updated": now} for k in ("projects/fir", "projects/fir2", "projects/fir3")]
    del builds[:]
    res = PAR.read(live, lambda: ({"lab-oak-desk", "lab-oak-hand", "lab-elm-main", "lab-elm-hand", "lab-yew-page", "lab-yew-desk", "lab-yew-hand"}, set()), its, now)
    gaps = [f["page"] for f in res["findings"] if f["line"] != PAR.LINE_AGENTS and f["page"] in ("projects/fir", "projects/fir2", "projects/fir3")]
    check("7: the audit's read of three gap pages finds each and builds the roster once", sorted(gaps) == ["projects/fir", "projects/fir2", "projects/fir3"] and len(builds) == 1, (len(builds), res["findings"]))

    # ---- 8. the router's has_front
    from stackshot.router import router as RT
    take()
    got = RT.Context().has_front("projects/fir")
    check("8: the router's has_front of a project with no front says no, with no line", got is False and take() == [], got)

    print(f"live_registry: {len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "front_agents", [("front_pick", part_front_pick, []), ("front_roster", part_front_roster, []), ("front_step_refuse", part_front_step_refuse, []), ("live_registry", part_live_registry, [])])
