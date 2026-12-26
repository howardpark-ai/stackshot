"""The owner and mover on the board's rows and steps: the mover's kind, the on-rows, the step ahead.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite owner_lines  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_mover_kind():
    # was tests/owner_mover_kind_scenario.py
    """Scenario test for the items API's owner mover kind and the owner names the code reads: made-up data, temp folders, no live store, no network.

The code reads the owner names only (`decision` in needs, `owner_step`, `for_owner`, `[waiting] cap_needs_owner`); a person-named form of them is not read. A fixture store written in the owner names
holds ten items; the made-up owner is Oliver, so the legacy word the items API emits for the owner's move is oliver.

Covers: the item pages of the fixture store are real ones (the ask, the owner as mover, the buttons); the items API's mover.kind is the legacy word by default and "owner" with the switch
[items_api] owner_mover_kind (any other value reads as the default, the value is read without regard to case); an instance that names no owner gets the neutral word, and a two-word name its first word;
the code's own kind for the owner is the neutral word; a person-named needs value is not the owner's; a person-named [waiting] cap key is not read.

    tests/run-suite owner_lines        → exit 0 / 1"""
    import json, os, re, socket, sys, pathlib, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="ownerkind-"); T = pathlib.Path(tmp)
    NAME = "oliver"                                                                             # the made-up owner's first name, as a person-named form spells it


    def free_port() -> int:
        s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


    PORT, HUB_PORT = free_port(), free_port()
    base =_instance.apply(_instance.base_toml(), owner=True)
    base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        base, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', base); assert n == 1, key
    base, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', base); assert n == 1
    base, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', base); assert n == 1
    assert re.search(r"(?m)^name = \"Oliver\"", base), "the example instance names its owner Oliver"
    base, n = re.subn(r"(?m)^port = 8020$", f"port = {PORT}", base); assert n == 1                 # a port nothing listens on
    base, n = re.subn(r"(?m)^hook_port = 8010$", f"hook_port = {HUB_PORT}", base); assert n == 1   # the hub's port, free as well (a real hub may listen on the example's)
    base, n = re.subn(r"(?m)^cap_needs_owner = true( *#.*)?$", "cap_needs_oliver = false   # a legacy key an older config may carry; the code does not read it", base); assert n == 1
    (T / "stackshot.toml").write_text(base, encoding="utf-8")
    CONFIG = T / "stackshot.toml"
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=str(CONFIG), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/example-hub", "brain/projects", "secrets", "transcripts/-home-x", "backups"): (T / d).mkdir(parents=True)
    HERE = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600.0
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({HERE: {"name": "home-here", "machine": "a", "seen": now}}))
    PROJECTS = {"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-here", "status": "active", "board": [], "board_open": 0}}}
    (T / "store/projects.json").write_text(json.dumps(PROJECTS)); (T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")
    ASK = "Decide: whether to ship · Recommend: ship · Stakes: none either way · By: no date"
    OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]
    SU = now - 3 * H - 600
    jd = lambda o: json.dumps(o, ensure_ascii=False, indent=1)               # the layout of an item file
    jl = lambda o: json.dumps(o, ensure_ascii=False)                         # the layout of a log line
    PROSE = f"- the router wrote for_{NAME} and {NAME}_step into old records, and ask_{NAME} was a cold-call action"



    def item(i, subject, status="open", **meta):
        """One stored item, written in the owner names."""
        return {"id": str(i), "subject": subject, "description": "A thing. It lives here.", "status": status, "updated": SU, "state_updated": SU, "confirmed": SU, "metadata": {"owner": HERE, "project": "projects/alpha", **meta}}


    STEP = "Oliver: decide whether to ship"
    FIXTURE = [
        item(1, "[home] ask item", needs=["decision"], ask=ASK, options=OPTS, mover="Oliver", owner_step=STEP, steps=[{"text": STEP, "status": "open", "by": "owner_steps", "at": SU}]),
        item(2, "[home] needs as a string", needs="decision", ask=ASK, options=OPTS, mover="Oliver"),
        item(3, "[home] mixed case and external", needs=["decision", "external"], mover="Oliver", ask=ASK),
        item(4, "[home] a step key", mover="Oliver", next="Oliver: new", owner_step="Oliver: new"),
        item(5, "[home] decision and a session", needs=["decision", "team-other"], ask=ASK, mover="Oliver"),
        item(6, "[home] prose only", mover="team-other", next="team-other: x", note=PROSE),
        item(7, "[home] a closed item", status="completed", needs=["decision"], outcome="done", reason="shipped as asked"),
        item(8, "[home] clean", mover="team-other", next="team-other: x"),
        item(9, "[home] the owner as mover", mover="Oliver", next="Oliver: look"),
        item(10, "[home] the owner as then", mover="team-other", then="Oliver", next="team-other: x"),
    ]
    for it in FIXTURE:
        (T / "store" / "a" / f"{it['id']}.json").write_text(jd(it), encoding="utf-8")


    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))


    try:
        logging.disable(logging.INFO)
        sys.path.insert(0, STACK)
        from stackshot.web.ui import render as ui_render
        from stackshot.core import config as _cfg
        BOX = {"action": "/items/a1/answer", "token": "TOKEN", "sent": ""}
        bd = ui_render.Board(f"{tmp}/store")
        page1 = bd.item_html("a1", answer=BOX)
        check("the fixture store renders real item pages: the ask, the owner as mover (Your move) and the buttons", "Your move · since" in re.sub(r"<[^>]+>", "", page1) and "Ship it now" in page1 and ASK.split(" · ")[0].replace("Decide: ", "") in page1, page1[:300])
        from stackshot.web import server
        from stackshot.service import client_reads as client_reads_svc
        from stackshot.service import agents as _agents
        mv_of =lambda i: client_reads_svc._wait_fields(f"a{i}", json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8")), _agents._WaitCtx(time.time())).get("mover", {})


        # ---- 8. mover.kind in the items API
        check("mover.kind: by default the owner's move is named by the legacy word (the owner's first name in lower case)", mv_of(1) == {"kind": NAME, "who": "Oliver"} and _cfg.owner_mover_kind() == NAME, mv_of(1))
        check("…a session's and an outside party's kinds are unchanged", mv_of(8).get("kind") == "session" and mv_of(3).get("kind") == NAME, (mv_of(8), mv_of(3)))
        def set_kind(value: str) -> None:
            txt, n = re.subn(r'(?m)^owner_mover_kind = "[^"]*"', f'owner_mover_kind = "{value}"', base); assert n == 1
            CONFIG.write_text(txt, encoding="utf-8"); _cfg.reload()
        set_kind("owner")
        check("the switch [items_api] owner_mover_kind = \"owner\" emits the neutral word", mv_of(1) == {"kind": "owner", "who": "Oliver"} and mv_of(8).get("kind") == "session", mv_of(1))
        set_kind("legacy")
        check("…\"legacy\" is the default word", mv_of(1).get("kind") == NAME, mv_of(1))
        set_kind("something else")
        check("…any other value reads as the default", mv_of(1).get("kind") == NAME, mv_of(1))
        set_kind("OWNER")
        check("…the value is read without regard to case", mv_of(1).get("kind") == "owner", mv_of(1))
        set_kind("legacy")
        running = _cfg.CFG["members"][0]["name"]
        try:
            _cfg.CFG["members"][0]["name"] = "the owner"                                   # the name is read at start, so the running value is swapped here
            placeholder = _cfg.owner_mover_kind()
            _cfg.CFG["members"][0]["name"] = "Maria Lopez"
            two_words = _cfg.owner_mover_kind()
        finally:
            _cfg.CFG["members"][0]["name"] = running
        check("an instance that names no owner gets the neutral word by default, and a two-word name its first word", placeholder == "owner" and two_words == "maria", (placeholder, two_words))
        from stackshot.waits import waiting as _w
        check("the code's own kind for the owner is the neutral word", _w.mover_of({"needs": ["decision"], "project": "projects/alpha"})["kind"] == "owner", None)
        check("a person-named needs value is not the owner's (the code reads decision only)", _w.mover_of({"needs": [NAME], "project": "projects/alpha"})["kind"] == "session", None)
        CONFIG.write_text(base, encoding="utf-8"); _cfg.reload()
        check("a person-named [waiting] cap key is not read (the default stands)", _w.cap_needs_owner() is True, None)
        from stackshot.core import members as _mem5                    # stage 5: the kind stays the generic word on a board of several members, the name is the item's member's
        _mem5._seen = (_mem5._inputs(None), [_mem5.Person("Oliver"), _mem5.Person("Sam", ("SM",))])
        try:
            got5 = _w.mover_of({"needs": ["decision"], "mover": "SM", "project": "projects/alpha"})
            check("stage 5: with two members a decision's mover kind is still the neutral word, and who is the item's member", got5 == {"kind": "owner", "who": "Sam"}, got5)
        finally:
            _mem5._seen = None
    except Exception:
        import traceback; traceback.print_exc(); fails.append("scenario raised")
    finally:
        print(("ok" if not fails else "FAILED") + f": owner mover kind scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_on_rows():
    # was tests/owner_on_rows_scenario.py
    """Scenario test for the owner's name staying out of every card header (Board.project_line in ui/render_home.py; the line above a row's title, `.ir-proj`, in ui/kit.py; the brief's head in ui/brief.py) — fixture data, no live store, no network, no server.

A card header names the project alone. The owner (the item's contact, the session the item page's side column shows as Owner) is data, kept in that side column, and never drawn in a header.

Covers:
  * home (Your move, On agent, Waiting) and the Closed page (New, Last 14 days): the line above the title is the project's link alone, whatever the owner (a live pane, none, none stored); an item with no project has no line;
  * a project page: its rows, open and completed, draw no line at all (no owner and no project name), and still have the title with its id and the age;
  * the brief panel's head and the item's brief page: the project and the state tag above `#id title`;
  * the owner is still drawn in the item page's side column (Owner row), so the check above is not passing for want of an owner;
  * the stylesheet no longer carries the owner's link style.

    tests/run-suite owner_lines        -> exit 0 / 1"""
    import datetime, json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="ownrows-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    toml = toml.replace('session_view = ""', 'session_view = "https://sala.example.org/#s={name}"', 1); assert "sala.example.org" in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml = _instance.set_person(toml)
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    ZONE = datetime.timezone(datetime.timedelta(hours=4))
    NOW = datetime.datetime(2026, 10, 27, 10, 0, tzinfo=ZONE)
    now = NOW.timestamp(); H, D = 3600.0, 86400.0
    FRONT, BACK = "00000000-0000-4000-8000-000000000001", "00000000-0000-4000-8000-000000000002"
    LIVE, GONE, OTHER = "team-front", "team-gone", "team-other"      # LIVE has a pane (the fleet lists it now), GONE is a name no pane carries, OTHER stands for a stored contact the resolver overrides
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({FRONT: {"name": LIVE, "machine": "a", "seen": now, "url": "https://example.invalid/front"},
                                                         BACK: {"name": "team-back", "machine": "a", "seen": now, "url": "https://example.invalid/back"}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {
        "projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": LIVE, "status": "active", "board": [], "board_open": 0,
                           "agents": {LIVE: "the front", "team-back": "the back"}, "back_agents": {"team-back": "the back"}},
        "projects/alpha/sub-work": {"title": "Sub work", "name": "Sub work", "org": "home", "tags": [], "type": "project", "session": LIVE, "status": "active", "board": [], "board_open": 0}}}))
    (T / "store/project-record.json").write_text(json.dumps({"projects": {f"prj_{0xcafe:08x}": {"name": "Alpha", "type": "project", "status": "active", "page": "projects/alpha"}}}))
    (T / "brain/projects/alpha.md").write_text(f"---\ntitle: Alpha\ndisplay-name: {LIVE}\nagents:\n  {LIVE}: the front\n  background:\n    team-back: the back\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    (T / "state").mkdir(exist_ok=True); (T / "state/waiting.json").write_text(json.dumps({"baseline": now - 100 * D, "seen": {}, "reported": []}))


    def item(i, subject, status="open", age=3 * H, project="projects/alpha", **meta):
        meta = {"owner": BACK, "next": "team-back: do the thing", **meta}
        if project: meta["project"] = project
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "A fixture item.", "status": status, "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - age, "metadata": meta}))


    # a decision on the owner (Your move), an item on an agent, a wait, each with an owner or without; two closed ones, one of them an agent's close the Closed page lists under New
    item(1, "[home] a decision for the owner", needs=["decision"], ask="Decide: ship it? · Recommend: yes · Stakes: low · By: Fri", next="Oliver: answer the ask", contact=LIVE)          # owner with a live pane
    item(2, "[home] an item on an agent", contact=GONE)                                                                                                                            # owner with no pane
    item(3, "[home] an item with no owner")                                                                                                                                        # no contact
    item(4, "[home] a wait", hold=True, wake=(NOW + datetime.timedelta(days=3)).strftime("%Y-%m-%d"), mover="team-back", contact=LIVE)                                      # Waiting
    item(5, "[home] stored contact is not the owner", contact=OTHER)                                                                                                               # the resolver names LIVE
    item(6, "[home] closed by an agent", status="completed", age=2 * H, outcome="done", reason="shipped", contact=LIVE)                                                              # New and Last 14 days
    item(7, "[home] closed earlier", status="completed", age=3 * D, outcome="done", reason="shipped", contact=GONE)                                                                  # Last 14 days only
    item(8, "[home] closed with no owner", status="completed", age=4 * D, outcome="done", reason="shipped")
    item(9, "[home] no project, an owner", project="", contact=LIVE)                                                                                                                # no project: the owner alone, on home
    item(10, "[home] filed on a sub-page", project="projects/alpha/sub-work", contact=LIVE)                                                                                          # a sub-page of Alpha, with an owner
    item(11, "[home] closed, filed on a sub-page", project="projects/alpha/sub-work", status="completed", age=1 * H, outcome="done", reason="shipped", contact=GONE)                   # New and Last 14 days
    logging.disable(logging.INFO)
    from stackshot.service import landed
    landed.record("a6", now - 2 * H, "done", by="team-back", project="projects/alpha", now=now)
    landed.record("a11", now - 1 * H, "done", by="team-back", project="projects/alpha/sub-work", now=now)

    fails, ran = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    from stackshot.web.ui import render, kit

    def board(**kw): return render.Board(str(T / "store"), now=NOW, **kw)

    LI = re.compile(r'<li class="irow[^"]*"[^>]*>(.*?)</li>', re.S)
    def lines(page):
        """[(item number, the inner html of the row's project line or None)] for every row of the page, in document order."""
        out = []
        for b in LI.findall(page):
            m = re.search(r'href="/items/a?(\d+)"', b)
            pj = re.search(r'<div class="ir-proj">(.*?)</div>', b, re.S)
            out.append((int(m.group(1)), pj.group(1) if pj else None))
        return out
    def of(page, n, which=0):
        got = [pj for i, pj in lines(page) if i == n]
        return got[which] if len(got) > which else "(no row)"
    PROJECT = r'<a class="pjl" href="/projects/alpha">[^<]+</a>'
    OWNERS = (LIVE, GONE, OTHER)
    def named(html): return [o for o in OWNERS if o in html]

    home = board().html()
    closed = board().landed_html()
    proj = board().routing_html("projects/alpha")

    # ---- home and Closed: the project alone, whatever the owner
    check("home: every row with a project has the project's link alone above the title, for an owner with a live pane, with none, and with no owner",
          all(re.fullmatch(PROJECT, of(home, n) or "") for n in (1, 2, 3, 4, 5, 10)), [of(home, n) for n in (1, 2, 3, 4, 5, 10)])
    check("home: an item with no project has no line, though it has an owner", of(home, 9) is None, of(home, 9))
    check("home: no row's line names an owner", not [(i, pj) for i, pj in lines(home) if pj and named(pj)] and len(lines(home)) >= 6 and 'class="pjo"' not in home, lines(home))
    check("Closed, New and Last 14 days: the project alone above the title in every row (the item drawn twice too)",
          all(re.fullmatch(PROJECT, of(closed, n, k) or "") for n, k in ((6, 0), (6, 1), (7, 0), (8, 0), (11, 0), (11, 1))) and [i for i, _ in lines(closed)].count(6) == 2 and not named("".join(pj or "" for _i, pj in lines(closed))),
          [of(closed, n, k) for n, k in ((6, 0), (6, 1), (7, 0), (8, 0))])
    check("a row filed on a sub-page names the top-level project, as before", ">home/Alpha</a>" in of(home, 10) and "Sub work" not in "".join(pj or "" for _i, pj in lines(home)), of(home, 10))

    # ---- a project page: no line, and the row keeps its title, id and age
    rows = {}
    for b in LI.findall(proj): rows[int(re.search(r'href="/items/a?(\d+)"', b).group(1))] = b
    check("project page: no row has a project line (no owner, no project name), open and completed alike", rows and all('class="ir-proj"' not in b for b in rows.values()) and set(rows) >= {1, 2, 3, 4, 6, 7}, sorted(rows))
    check("project page: each row still has its title line with the id and the age, and no empty line above it",
          all('class="ir-top"' in b and 'class="ir-id"' in b and "ir-age" in b and 'class="ir-proj"></div>' not in b for b in rows.values()), next(iter(rows.values()))[:300])
    check("project page: no owner's name in a row's header (everything before its title line)", not [i for i, b in rows.items() if named(b.split('class="ir-top"')[0])], None)

    # ---- the brief panel's head and the item's brief page
    from stackshot.web.ui import brief
    art = {n: brief.article(board(), f"a{n}", None)[0] for n in (1, 2, 3, 4, 9)}
    pg = {n: brief.page(board(), f"a{n}", None) for n in (1, 2, 3)}
    def head_of(html): return re.search(r'<header class="bhead">(.*?)</header>', html, re.S).group(1)
    STATE = r' <span class="tag t-[\w-]+">[^<]*</span>'      # the brief's head says the item's state beside the project
    check("the brief panel's head: the project's link and the state tag above `#id title`, for an owner with a live pane, with none and with none stored",
          all(re.match(rf'<div class="ir-proj">{PROJECT}{STATE}</div><\w+[^>]* class="ir-top"', head_of(art[n])) and not named(head_of(art[n])) for n in (1, 2, 3, 4)), [head_of(art[n])[:300] for n in (1, 2, 3)])
    check("the brief panel's head: an item with no project has the state tag alone: no project link and no owner",
          bool(re.match(r'<div class="ir-proj"><span class="tag t-[\w-]+">[^<]*</span></div>', head_of(art[9]))) and 'class="pjl"' not in head_of(art[9]) and not named(head_of(art[9])), head_of(art[9])[:300])
    check("the item's brief page: the same head, no owner's name in it", all(re.match(rf'<div class="ir-proj">{PROJECT}{STATE}</div><h1 class="ir-top"', head_of(pg[n])) and not named(head_of(pg[n])) for n in (1, 2, 3)), head_of(pg[1])[:300])
    check("no brief head draws an owner's link", 'class="pjo"' not in "".join(art.values()) + "".join(pg.values()), None)

    # ---- the owner stays as data: the item page's side column
    b = board()
    side = {n: b.owner_row(b.item(f"a{n}"), None)[1] for n in (1, 2, 4)}
    detail = b.item_html("a1")
    check("the item page's side column names no session as owner (no Owner row): not for a live pane, not for none, nor for an item without an owner",
          all(side[n] == "" for n in (1, 2, 4)) and LIVE not in detail.split('<aside class="iside"', 1)[1].split("</aside>", 1)[0] and GONE not in detail and b.owner_row(b.item("a3"), None) == ("", ""),
          (side, b.owner_row(b.item("a3"), None)))
    h1 = re.search(r'<h1[^>]*>(.*?)</h1>', detail, re.S)
    check("…and the item page's own header (h1) does not carry it", h1 is not None and not named(h1.group(1)), h1 and h1.group(1)[:200])

    # ---- the stylesheet and the row
    css = kit.CSS
    check("the stylesheet keeps the project line's style and no longer styles an owner link there", re.search(r"\.ir-proj\{[^}]*color:var\(--mut\)", css) and ".ir-proj a.pjl{color:var(--mut)}" in css and "pjo" not in css, None)
    check("kit.row draws whatever project_html it is given in the one line, and none when empty",
          kit.row(href="/items/1", rid="item-1", title="t", project_html='<a class="pjl" href="#">x</a>').count('class="ir-proj"') == 1 and 'ir-proj' not in kit.row(href="/items/1", rid="item-1", title="t"))

    print(f"ok: owner kept out of card headers scenario, {len(ran)} checks" if not fails else f"FAILED: owner kept out of card headers scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1 if fails else 0)


def part_step_ahead():
    # was tests/owner_step_ahead_scenario.py
    """Scenario test for: a step for the board's owner that opens with a time more than 30 days ahead is refused on his move (a nearer one parks itself: dated_step_park), and the park form is accepted - fixture data, no live store, no network.

A step for the owner that opens with a date and a clock time ("Thu Dec 10th 17:00 ...") put on his move with no wait sat there although he could not act before the time. The create and update tools
refuse it (service/gates.py gate_owner_step, step_ahead); the refusal names the form that parks it without his words.

  1  update: the call shape that was missed (step= for him, mover= him, then= the session, no until, no wait kind) is refused with the park form, nothing is stored
  2  the same call parked on the session (mover= the session, until= the day, wait_reason) is accepted and the item shows the session as mover
  3  the step reworded without the time is accepted; a deadline inside the step ("by <day> 17:00") is accepted; an opening time already past is accepted
  4  an unrelated write (the description) to an item already holding such a step is not refused
  5  create: the same step on his move is refused, the park form is accepted
  6  mutant: with the new check removed the replayed call is accepted (the refusal of 1 is the check's)
  7  update that changes only the mover to him, over a stored dated step: refused; the same with no future moment, a session as mover or a kept wait is accepted
  8  update that removes the park (clear_wait, until none) over a stored dated step: refused; with no future moment, a session as mover or the park left standing it is accepted
  9  update that asks a decision whose Decide part opens with a future time: refused; without the time or on a kept wait it is accepted
 10  mutant: with the check removed the writes of 7 to 9 are accepted

    tests/run-suite owner_lines        -> exit 0 / 1"""
    import contextlib, datetime, io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="ownerahead-"); T = pathlib.Path(tmp)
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
    OWNER = _own_members.first_name()
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    def refusal(fn):
        try:
            fn(); return ""
        except Exception as e:  # noqa: BLE001
            return str(e)
    def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
    tz = _cfg.tz(); today = datetime.datetime.now(tz).date()
    def stamp(days, clock="17:00"):
        d = today + datetime.timedelta(days=days)
        return f"{d:%a} {d:%b} {ordinal(d.day)} {clock}", d
    AHEAD, AHEAD_DAY = stamp(40)      # past the 30 days the server parks by itself (part_dated_step_park): only such a step is still refused
    NEAR_DAY = today + datetime.timedelta(days=3)
    PAST, _ = stamp(-3)
    TAIL = "\uCCAB \uC5F0\uB77D\uC744 \uBC1B\uC73C\uBA74 \uC601\uC0C1 \uC778\uC99D\uC744 \uD55C\uB2E4"
    STEP = f"{AHEAD} {TAIL}"
    ASK = "Decide: a or b · Recommend: yes · Stakes: none · By: no date"
    def stored_next(i): return rd(i)["metadata"].get("next") or ""
    def mover_of(i): return rd(i)["metadata"].get("mover") or ""
    def fresh(i, **meta): put(i, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it", **meta)
    def replay(i, **kw): return refusal(lambda: _wt_update.stackshot_update(item_id=f"a{i}", sender=BUILD, step=kw.pop("step", STEP), mover=kw.pop("mover", OWNER), then=BUILD, **kw))
    def is_ahead_refusal(msg): return msg.startswith("Refused:") and AHEAD in msg and "Nothing was written." in msg

    # ---- 1. the replayed call is refused with the park form
    fresh(1); was = raw(1)
    msg = replay(1)
    check("1 update: step for him opening with a future time, mover = him, no wait: refused", is_ahead_refusal(msg), msg)
    check("1 …the refusal names the park form: the session as mover, until with wait_reason, a next line of its own, the step raised at the wake, or the step without the time",
          all(w in msg for w in ("mover=", "until=", "wait_reason", "wait_kind=\"time\"", "wait_basis", "next", "step=", "without the time")), msg)
    check("1 …and nothing is stored", raw(1) == was)

    # ---- 2. the park form is accepted
    fresh(2)
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a2", sender=BUILD, mover=BUILD, next=f"{BUILD}: raise his step shortly before {AHEAD}", until=NEAR_DAY.isoformat(),
                                                wait_reason="the owner is called at that time, nothing to do before"))
    check("2 update: mover = the session with until and wait_reason is accepted", r == "", r)
    check("2 …and the item shows the session as its mover", mover_of(2) == BUILD, rd(2)["metadata"])

    # ---- 3. what is not refused
    fresh(3)
    r = replay(3, step=f"{TAIL}")
    check("3 update: the step reworded without the time is accepted", r == "" and TAIL in stored_next(3), (r, stored_next(3)))
    fresh(4)
    r = replay(4, step=f"\uC601\uC0C1 \uC778\uC99D\uC744 \uD55C\uB2E4, by {AHEAD} \uC774\uC804\uC5D0")
    check("3 update: a deadline inside the step, not opening it, is accepted", r == "", r)
    fresh(5)
    r = replay(5, step=f"{PAST} {TAIL}")
    check("3 update: an opening time already past is accepted", r == "", r)

    # ---- 4. an unrelated write to an item already in that shape
    put(6, mover=OWNER, needs=[OWNER], next=f"{OWNER}: {STEP}")
    r = refusal(lambda: _wt_update.stackshot_update(item_id="a6", sender=BUILD, description=DESC + "\n- one more line"))
    check("4 update: a write that only changes the description of an item already holding such a step is not refused", r == "" and "one more line" in rd(6)["description"], r)

    # ---- 5. create
    n0 = set(os.listdir(T / "store/a"))
    msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's dated step", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, then=BUILD, needs=["decision"], ask=ASK, next=f"{OWNER}: {STEP}"))
    check("5 create: the same step on his move is refused with the park form and nothing is filed", is_ahead_refusal(msg) and "until=" in msg and set(os.listdir(T / "store/a")) == n0, msg)
    r = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's dated step parked", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, needs=[BUILD],
                                                next=f"{BUILD}: raise his step shortly before {AHEAD}", until=NEAR_DAY.isoformat(), wait_reason="the owner is called at that time, nothing to do before"))
    check("5 create: the park form is accepted", r == "", r)
    r = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's step without the time", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, then=BUILD, needs=["decision"], ask=ASK, next=f"{OWNER}: {TAIL}"))
    check("5 create: the step without the time is accepted", r == "", r)

    # ---- 6. mutant: the check removed
    from stackshot.service import gates as _G
    real = getattr(_G, "gate_step_ahead", None)
    check("6 the new check is a function of service/gates.py (gate_step_ahead)", callable(real))
    if real:
        _G.gate_step_ahead = lambda *a, **k: None
        try:
            fresh(7); r = replay(7)
        finally:
            _G.gate_step_ahead = real
        check("6 mutant: with the new check removed the replayed call is accepted (so 1's refusal is the check's)", r == "", r)

    # ---- 7. a write that changes only the mover: the stored dated step reaches his move
    def dated(i, **meta): put(i, mover=BUILD, needs=[BUILD], state="your-step", step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}", **meta)
    def plain(i, **meta): put(i, mover=BUILD, needs=[BUILD], state="your-step", step=TAIL, next=f"{BUILD}: work on it\n{OWNER}: {TAIL}", **meta)
    def mover_write(i, **kw): return refusal(lambda: _wt_update.stackshot_update(item_id=f"a{i}", sender=BUILD, **kw))
    dated(10); was = raw(10)
    msg = mover_write(10, mover=OWNER, then=BUILD)
    check("7 update: mover = him only, on an item whose stored step opens with a future time: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
    check("7 …and nothing is stored", raw(10) == was)
    plain(11)
    r = mover_write(11, mover=OWNER, then=BUILD)
    check("7 update: the same mover write when the step has no future moment is accepted", r == "", r)
    put(12, mover=BUILD, needs=[BUILD], step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}")
    r = mover_write(12, mover=BUILD, description=DESC + "\n- one more line")
    check("7 update: the mover kept as a session (the step is not on his move) is accepted", r == "" and "one more line" in rd(12)["description"], r)
    dated(13, until=AHEAD_DAY.isoformat(), wait_kind="time")
    r = mover_write(13, mover=OWNER, then=BUILD)
    check("7 update: mover = him while the item keeps its wait is accepted", r == "", r)

    # ---- 8. a write that removes the park: the item lands on his move with the stored dated step
    def parked(i, step=STEP, **meta): put(i, mover=OWNER, needs=[OWNER], then=BUILD, state="your-step", step=step, next=f"{BUILD}: raise it\n{OWNER}: {step}", until=AHEAD_DAY.isoformat(), wait_kind="time", **meta)
    for n, (label, kw) in enumerate((("clear_wait", {"clear_wait": True}), ("until = none", {"until": "none"})), 20):
        parked(n); was = raw(n)
        msg = mover_write(n, **kw)
        check(f"8 update: {label} on a parked item whose stored step opens with a future time: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
        check(f"8 …{label}: nothing is stored", raw(n) == was)
    parked(22, step=TAIL)
    r = mover_write(22, clear_wait=True)
    check("8 update: clear_wait when the step has no future moment is accepted", r == "", r)
    parked(23)
    r = mover_write(23, description=DESC + "\n- one more line")
    check("8 update: a write that leaves the park standing is accepted", r == "" and "one more line" in rd(23)["description"], r)
    put(24, mover=BUILD, needs=[BUILD], step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}", until=AHEAD_DAY.isoformat(), wait_kind="time")
    r = mover_write(24, clear_wait=True)
    check("8 update: clear_wait when the mover is a session (not his move) is accepted", r == "", r)

    # ---- 9. a decision ask whose Decide part opens with the time: the server copies it into his step
    ASK_AHEAD = f"Decide: {AHEAD} {TAIL} · Recommend: yes · Stakes: none · By: no date"
    ASK_PLAIN = f"Decide: {TAIL} · Recommend: yes · Stakes: none · By: no date"
    fresh(30); was = raw(30)
    msg = mover_write(30, needs=["decision"], ask=ASK_AHEAD)
    check("9 update: a decision ask whose Decide part opens with a future time, no wait: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
    check("9 …and nothing is stored", raw(30) == was)
    fresh(31)
    r = mover_write(31, needs=["decision"], ask=ASK_PLAIN)
    check("9 update: the same ask without the time is accepted", r == "", r)
    fresh(32, until=AHEAD_DAY.isoformat(), wait_kind="time")
    r = mover_write(32, needs=["decision"], ask=ASK_AHEAD)
    check("9 update: the dated ask on an item that keeps its wait is accepted (or refused for the wait, never for the time)", AHEAD not in r or "Refused: his step opens" not in r, r)

    # ---- 10. mutant: with gate_step_ahead removed the new writes pass
    if real:
        _G.gate_step_ahead = lambda *a, **k: None
        try:
            dated(40); r1 = mover_write(40, mover=OWNER, then=BUILD)
            parked(41); r2 = mover_write(41, clear_wait=True)
            fresh(42); r3 = mover_write(42, needs=["decision"], ask=ASK_AHEAD)
        finally:
            _G.gate_step_ahead = real
        check("10 mutant: with the check removed the mover write is accepted", r1 == "", r1)
        check("10 mutant: with the check removed the park removal is accepted", r2 == "", r2)
        check("10 mutant: with the check removed the dated ask is accepted", r3 == "", r3)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


def part_dated_step_park():
    """A step for the board's owner that names a time ahead parks itself on the server (server_fixes.DATED_STEP) - fixture data, no live store, no network.

  1  update: his step "call the clinic after 08:00 <weekday>" with no wait: the item stores until = ten minutes before, a reason, he stays the mover and his step stays
  2  create: the same step on his move is stored with the wait
  3  the ten-minute pass parks an item stored that way before the fix, and a second run changes nothing
  4  not parked: a moment past, under ten minutes away, over 30 days away, a deadline, an ambiguous step, a step of a session
  4a a bare clock time: still ahead today it parks, already past or under ten minutes away it is left alone (the clock is pinned to noon today in the board's zone, so no check depends on the hour)
  5  a write that ends the wait is not fought: clear_wait leaves the moment alone, in the write and in the pass
  6  the pass only reads the moments of an open item whose step is on his move with no wait: a kept wait is left as it is
"""
    import contextlib, datetime, io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="ownerahead-"); T = pathlib.Path(tmp)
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
    OWNER = _own_members.first_name()
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    def refusal(fn):
        try:
            fn(); return ""
        except Exception as e:  # noqa: BLE001
            return str(e)
    from stackshot.waits import waiting as _wt_w
    from stackshot.audit import audit_run as AR
    from stackshot.service import wait_fixes as _wf
    tz = _cfg.tz()
    # The server reads the board's clock in service/gates.py; this part pins it to noon of today in the board's zone, so what a bare clock time means does not depend on the hour the suite runs.
    import types
    from stackshot.service import gates as _gates
    NOON = datetime.datetime.now(tz).replace(hour=12, minute=0, second=0, microsecond=0)
    class _Pinned(datetime.datetime):
        @classmethod
        def now(cls, tz=None): return NOON if tz is None else NOON.astimezone(tz)
    _gates.dt = types.SimpleNamespace(**{**{k: getattr(datetime, k) for k in ("timedelta", "date", "time", "timezone", "tzinfo")}, "datetime": _Pinned})
    def at_(days, clock="08:00"):
        d = NOON.date() + datetime.timedelta(days=days)
        return d, f"{d:%a} {clock}"
    DAY3, WHEN3 = at_(3)
    STEP = f"call the clinic after {WHEN3}"
    def meta_of(i): return rd(i)["metadata"]
    def hers(i, step=STEP, **meta): put(i, mover=OWNER, needs=[OWNER], then=BUILD, state="your-step", step=step, next=f"{OWNER}: {step}", **meta)
    want_until = f"{DAY3:%Y-%m-%d}T07:50"
    env = AR.Env(dated_step_park=_wf._dated_step_park)
    def run_pass(*ids): return AR.dated_step_park_pass({f"a{i}": rd(i) for i in ids}, time.time(), env)

    # ---- 1. update
    put(1, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    r = _wt_update.stackshot_update(item_id="a1", sender=BUILD, step=STEP, mover=OWNER, then=BUILD)
    m = meta_of(1)
    check("1 update: the step names a moment ahead: until is ten minutes before it", m.get("until") == want_until, m)
    check("1 …he stays the mover, his step stays on the item", m.get("mover") == OWNER and STEP in (m.get("next") or "") + (m.get("step") or ""), m)
    check("1 …the reason of the wait names the moment", bool(_wt_w.basis_of(m)) and "08:00" in _wt_w.basis_of(m), (_wt_w.basis_of(m), m))
    check("1 …the reply says the item was parked", "parked" in r and want_until in r, r)
    check("1 …and History has the server's line", "dated_step" in json.dumps(m), m)
    t1 = raw(1)
    r2 = _wt_update.stackshot_update(item_id="a1", sender=BUILD, description=DESC + "\n- one more line")
    check("1 an unrelated write after it parks nothing more and keeps the wait", meta_of(1).get("until") == want_until and "(parked:" not in r2, r2)

    # ---- 2. create
    r = _wt_create.stackshot_create(subject="[home] the owner's step with a time", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, then=BUILD, needs=["decision"],
                                    ask="Decide: a or b · Recommend: yes · Stakes: none · By: no date", next=f"{OWNER}: {STEP}")
    ids = sorted(int(f[:-5]) for f in os.listdir(T / "store/a") if f[:-5].isdigit())
    m = meta_of(ids[-1])
    check("2 create: the same step is stored with the wait", m.get("until") == want_until and m.get("mover") == OWNER, (m, r))

    # ---- 3. the pass on a stored item
    hers(10)
    rep = run_pass(10)
    check("3 the ten-minute pass parks a stored item whose step names a moment ahead", rep["parked"] == ["a10"] and meta_of(10).get("until") == want_until, (rep, meta_of(10)))
    check("3 …he is still the mover", meta_of(10).get("mover") == OWNER)
    b4 = raw(10)
    rep = run_pass(10)
    check("3 a second run changes nothing", rep["parked"] == [] and raw(10) == b4, rep)

    # ---- 4. what is left alone
    d_, _w = at_(-3); hers(11, f"call the clinic after 08:00 {d_:%Y-%m-%d}")
    d_, _w = at_(40); hers(12, f"call the clinic after 08:00 {d_:%Y-%m-%d}")
    d_, w_ = at_(3); hers(13, f"sign it by {w_}")
    hers(14, "call after 08:00")
    hers(15, "call the clinic after 08:00 Tue or 09:00 Wed")
    put(16, mover=BUILD, needs=[BUILD], step=STEP, next=f"{BUILD}: {STEP}")
    soon = NOON + datetime.timedelta(minutes=5)
    hers(17, f"call at {soon:%H:%M}")
    before = {i: raw(i) for i in (11, 12, 13, 14, 15, 16, 17)}
    rep = run_pass(11, 12, 13, 14, 15, 16, 17)
    check("4 past, over 30 days, a deadline, a bare time, two moments, a session's step, a moment under ten minutes: none is parked", rep["parked"] == [] and all(raw(i) == before[i] for i in before), (rep, [meta_of(i).get("until") for i in before]))

    # ---- 4a. a bare clock time is read against the day it is said: still ahead today it parks, already past it is left alone (no guess that it means tomorrow)
    hers(50, "call after 23:00"); rep = run_pass(50)
    check("4a a bare clock still ahead today parks until ten minutes before it", rep["parked"] == ["a50"] and meta_of(50).get("until") == f"{NOON:%Y-%m-%d}T22:50", (rep, meta_of(50)))
    hers(51, "call after 12:05"); b51 = raw(51); rep = run_pass(51)
    check("4a a bare clock five minutes ahead (under the ten-minute lead) is not parked", rep["parked"] == [] and raw(51) == b51, rep)

    # ---- 4b. a deadline or a time the world fixes is no time to wait for: through the update tool and through the pass
    NOPARK = (f"submit by end of day {WHEN3}", f"deadline: {WHEN3}", f"{WHEN3} is the deadline", f"do it not after {WHEN3}", f"finish it by ({WHEN3})", f"expires {WHEN3}",
              f"ends at 08:00 {WHEN3.split()[0]}", f"buy X, store closes at 08:00 {WHEN3.split()[0]}", f"the office closes at {WHEN3}", f"review the doc; meeting at {WHEN3}",
              f"submit form (closes after {WHEN3})", "send it at 18:00", f"buy it at {WHEN3}", "\uBAA9\uC694\uC77C 17:00 \uC774\uC804\uC5D0")
    wrote = 0
    for n, text in enumerate(NOPARK):
        put(100 + n, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
        why = refusal(lambda: _wt_update.stackshot_update(item_id=f"a{100 + n}", sender=BUILD, step=text, mover=OWNER, then=BUILD))      # a phrase another gate refuses (a "submit" text) is stored nowhere: nothing to park
        m = meta_of(100 + n)
        if why:
            check(f"4b update: {text[:40]!r} refused by another gate, nothing stored or parked", not m.get("until") and m.get("mover") == BUILD, (why, m))
        else:
            wrote += 1
            check(f"4b update: no park for {text[:40]!r}: no wait, he stays the mover, his step is as written",
                  not m.get("until") and not m.get("wait_basis") and m.get("mover") == OWNER and text in (m.get("next") or "") + (m.get("step") or ""), m)
        hers(200 + n, text)
        before = raw(200 + n)
        rep = run_pass(200 + n)
        check(f"4b pass: no park for {text[:40]!r}", rep["parked"] == [] and raw(200 + n) == before, rep)
    check("4b at least four of the phrases went through the update tool", wrote >= 4, wrote)

    # ---- 5. a write that ends the wait is not fought
    hers(20, until=want_until, wait_kind="time"); m20 = meta_of(20)
    _wt_update.stackshot_update(item_id="a20", sender=BUILD, clear_wait=True)
    check("5 clear_wait on an item holding the step: no wait is left behind", not meta_of(20).get("until"), meta_of(20))
    hers(21)
    _wf._dated_step_park("a21", time.time())
    _wt_update.stackshot_update(item_id="a21", sender=BUILD, clear_wait=True)
    m = meta_of(21)
    check("5 the server's own park sent back with clear_wait: the wait is gone", not m.get("until"), m)
    rep = run_pass(21)
    check("5 …and the pass leaves that moment alone", rep["parked"] == [] and not meta_of(21).get("until"), (rep, meta_of(21)))

    # ---- 6. a kept wait
    hers(30, until=f"{DAY3 + datetime.timedelta(days=1):%Y-%m-%d}", wait_kind="time"); b6 = raw(30)
    rep = run_pass(30)
    check("6 an item that already has a wait is left as it is", rep["parked"] == [] and raw(30) == b6, rep)

    # ---- 7. a write that ends the wait and also takes the item off his move still leaves that moment alone
    put(40, mover=OWNER, needs=[OWNER], then=BUILD, step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}", until=want_until, wait_kind="time")
    _wt_update.stackshot_update(item_id="a40", sender=BUILD, clear_wait=True, mover=BUILD)
    m = meta_of(40)
    check("7 clear_wait with the item sent off his move: no wait, and the moment is declined", not m.get("until") and "dated_step" in json.dumps(m.get("fix_declined") or {}), m)
    _wt_update.stackshot_update(item_id="a40", sender=BUILD, mover=OWNER, then=BUILD, step=STEP)
    check("7 …and when it returns to him the server does not park it again", not meta_of(40).get("until") and run_pass(40)["parked"] == [], meta_of(40))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


def part_second_open_step():
    """A write that adds a step of his while another step of his is open gets a note, never a refusal (the duplicate check is a text match, so a paraphrase or a merge passes it).

  1  update: a second open step of his, worded differently, is written and the reply names the open step
  2  update: his first step on an item gets no note
  3  update: a second open step for a session (not him) gets no note
  4  update: a write that adds nothing to a list of two steps of his gets no note
  5  the helper alone: a create's two lines of his get the note, a create's one line gets none
  6  commands with no words on any open step of his are refused (create, update), with the form and a log line; a stored one sent back is not judged; command lines beside a worded line (same write,
     already open, or the step the server makes) are written

    tests/run-suite owner_lines        -> exit 0 / 1"""
    import contextlib, datetime, io, json, os, re, sys, pathlib, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="ownerdup-"); T = pathlib.Path(tmp)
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
    OWNER = _own_members.first_name()
    DESC = "- Goal: A thing\n- It lives here\n- Done when done"
    NOTE = "is already"
    FIRST = "open the reply from the vendor"
    SECOND = "ask the vendor for more slides"

    def say(i, extra):
        stored = rd(i)["metadata"].get("next") or ""
        return _wt_update.stackshot_update(item_id=f"a{i}", sender=BUILD, next=stored + "\n" + extra)

    put(50, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    r = say(50, f"{OWNER}: {FIRST}")
    check("2 his first step: no note", NOTE not in r and FIRST in " ".join(str(x.get("text")) for x in rd(50)["metadata"].get("steps") or []) , r)
    r = say(50, f"{OWNER}: {SECOND}")
    steps = rd(50)["metadata"].get("steps") or []
    open_his = [x for x in steps if x.get("status") == "open" and str(x.get("text")).startswith(f"{OWNER}:")]
    check("1 his second open step: written, with the note naming the open step", len(open_his) == 2 and f"{OWNER}'s open step: {OWNER}: {FIRST}" in r and "merge into it" in r, r)
    r = _wt_update.stackshot_update(item_id="a50", sender=BUILD, description=DESC + "\n- more")
    check("4 a write that adds no step of his: no note", NOTE not in r, r)

    put(51, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    say(51, f"{BUILD}: check the build")
    r = say(51, f"{BUILD}: ship the build")
    check("3 a second open step of a session: no note", NOTE not in r, r)

    # 6  a line of his that is only a command is refused with the form to use and leaves a log line; a stored one sent back and a command inside a worded line are written
    put(52, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    CMD = "ssh build01 'systemctl --user restart sync'"
    def refused(fn):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                out = fn()
            except Exception as e:
                out = str(e)
        return str(out), err.getvalue()
    for label, line in (("bare", f"{OWNER}: `{CMD}`"), ("run cue only", f"{OWNER}: run `{CMD}`"), ("a fence only", f"{OWNER}: run this:\n```\n{CMD}\n```")):
        before = raw(52)
        out, log = refused(lambda: say(52, line))
        check(f"6 update, {label}: refused with the form", "only a command" in out and "good:" in out and raw(52) == before, out)
        check(f"6 update, {label}: logged without the command", "next: refused" in log and "systemctl" not in log, log)
    out, _log = refused(lambda: _wt_create.stackshot_create(subject="[home] The sync runs", sender=BUILD, project="delta", description=DESC, next=f"{OWNER}: `{CMD}`"))
    check("6 create: refused", "only a command" in out, out)
    LONG = "ssh build01 '" + "systemctl --user restart sync; " * 8 + "true'"
    r = say(52, f"{OWNER}: restart the sync, `{LONG}`; good: it prints active")
    check("6 a line that says what to do and what good looks like is written, a long command not counted", "restart the sync" in rd(52)["metadata"].get("next", "") and "only a command" not in r, r)
    put(53, mover=BUILD, needs=[BUILD], next=f"{OWNER}: `{CMD}`")
    out, _log = refused(lambda: say(53, f"{BUILD}: check the build"))
    check("6 a stored bare line sent back unchanged is not judged", "only a command" not in out and "check the build" in rd(53)["metadata"].get("next", ""), out)

    two = f"{OWNER}: `{CMD}`\n{OWNER}: `{CMD} --now`"
    WORDED = f"{OWNER}: restart the sync and see it print active"
    put(54, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    out, _log = refused(lambda: say(54, f"{WORDED}\n{two}"))
    check("6 a command line beside a worded line is refused too: it would show as a step of its own", "only a command" in out and "and 1 more" in out, out)
    r = say(54, f"{OWNER}: restart the sync with `{CMD} --now` and see it print active")
    check("6 a command inside the worded line is written", "only a command" not in r and f"{CMD} --now" in rd(54)["metadata"].get("next", ""), r)
    out, _log = refused(lambda: say(54, f"{OWNER}: `{CMD} --later`"))
    check("6 a command line beside a worded step already open is refused", "only a command" in out and f"{CMD} --later" not in rd(54)["metadata"].get("next", ""), out)
    put(55, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it")
    out, _log = refused(lambda: _wt_create.stackshot_create(subject="[home] The sync is restarted", sender=BUILD, project="delta", description=DESC, mover=BUILD, needs=[BUILD], next=f"{WORDED}\n{two}"))
    check("6 create: a worded line plus command lines are refused", "only a command" in out, out)
    out, _log = refused(lambda: say(55, two))
    check("6 command lines alone, however many, are refused", "only a command" in out and "and 1 more" in out, out)

    from stackshot.model import owner_steps as OS
    mk = lambda *texts: [{"text": t, "status": "open"} for t in texts]
    check("5 create: two lines of his get the note", NOTE in OS.second_open_note([], mk(f"{OWNER}: a", f"{OWNER}: b")))
    check("5 create: one line of his gets none", OS.second_open_note([], mk(f"{OWNER}: a", f"{BUILD}: b")) == "")

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush()
    os._exit(1 if fails else 0)


_parts.main(__file__, "owner_lines", [("mover_kind", part_mover_kind, []), ("on_rows", part_on_rows, []), ("step_ahead", part_step_ahead, []), ("dated_step_park", part_dated_step_park, []), ("second_open_step", part_second_open_step, [])])
