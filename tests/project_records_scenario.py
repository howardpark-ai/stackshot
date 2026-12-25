"""The project record: its activity, its registry, its scope label and its set page.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite project_records  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_project_activity():
    """Scenario test for the project activity read: per project, the newest anchor notice from outside and the newest input of the board's owner
(stackshot/service/project_activity.py, GET /client/project-activity, client.py project-activity) - fixture pages, sessions, routing logs, items and stamp files in a temporary store, no network, no model call.

  1  the anchor time: what counts (a delivered anchor notice, one the router holds, a direct one delivered to a session) and what does not (a routine event on the fleet's own repository, a log-only direct anchor, the hub's
     own warning, a board notice, a message, a line that is no JSON, a time in the future); the newest such line wins whatever follows it in the file; a sub-page's notices count for its project
  2  the owner's board actions: an answer, a decision, a comment on the board or on GitHub, on an open or a closed item; not a step the server settled on a mail, not a time that is no time; the newest wins; an item
     filed on a sub-page counts for its project; an item with no answers or no project counts for none
  3  the owner's front-chat messages: a stamp file of a front agent counts for its project, and so does the only session of a one-session project; a background agent's, an unknown session's, a stamp in the future and a
     stamp that is no number do not; two front agents of one project give the newer; no stamp folder is no stamps, while an unreadable folder, roles that cannot be worked out, an empty page registry with stamps
     present, and a time found while the registry cannot be read all raise Unreadable (a failure is never an empty answer)
  4  the answer: only a project with either time has a row; each time is a whole second or null; the owner's time is the newer of his board action and his front-chat message; rows are by key
  5  the endpoint: the machine token, JSON, no cache, a read (a POST is no write), the empty board answers {"projects": {}}, an unreadable registry with stamps present answers 503 with the reason
  6  the client: plain lines, `-` for none, --json, nothing printed for an empty answer, a server that cannot be asked or refuses is exit 1 with the reason on stderr and nothing on stdout (never an empty answer), misuse
  7  the text: the docs name the read, the served text is neutral (no machine, fleet-tool or person names), and the module only reads

    tests/run-suite project_records       -> exit 0 / 1"""
    import contextlib, io, json, logging, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="pactivity-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml, n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert n == 1      # never the host's fleet store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^ui_open = true', 'ui_open = false'),
                     (r'(?m)^emails = \[[^\]]*\]', 'emails = ["oliver@example.org"]'), (r'(?m)^require_marks = true', 'require_marks = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/site", "state/prompts", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    (T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")

    BUILDS, FRONT = "builds, merges and releases the code", "Oliver's point of contact"
    def page(front=(), back=None, **kw):
        back = back or {}
        return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": kw.pop("session", ""), "status": kw.pop("status", "active"), "board": [], "board_row": False,
                "updated": 1, "mirror": "", "agents": {**{f: FRONT for f in front}, **back}, "back_agents": dict(back), **kw}
    PAGES = {
        "projects/solo": page(["solo-main"], session="solo"),
        "projects/solo/side": page(["side-main"], session="side"),                       # a sub-page of solo
        "projects/alpha": page(["alpha-main", "alpha-desk"], {"alpha-builder": BUILDS}, session="alpha"),
        "projects/quiet": page(["quiet-main"], session="quiet"),                          # never has anything
        "projects/other": page(["other-main"], session="other"),
        "projects/one": page([], session="one-session"),                                  # a one-session project: a name line, no agents map
    }
    def publish(**changes):
        pg = dict(PAGES)
        for k, v in changes.items():
            if v is None: pg.pop(k, None)
            else: pg[k] = v
        p = T / "store/projects.json"; tp = T / "store/projects.json.new"
        tp.write_text(json.dumps({"pages": pg})); os.replace(tp, p)
        for key in pg:
            f = T / f"brain/{key}.md"; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(f"---\ntitle: {key}\n---\n# {key}\n\n## Current state\n\nx\n\n<!-- timeline -->\n")
    publish()
    (T / "store/project-record.json").write_text(json.dumps({"schema": 1, "ids": {}, "pending_agents": {}, "marks": {}}))
    NAMES = ("solo-main", "side-main", "alpha-main", "alpha-desk", "alpha-builder", "quiet-main", "other-main", "loose-session", "one-session")
    U = {n: "%08x-0000-4000-8000-%012x" % (i, i) for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import config as _cfg
    from stackshot.router import routing
    from stackshot.fleet import client
    from stackshot.web import server
    from stackshot.service import project_activity as pa
    from stackshot.projects import projects as _prj
    from stackshot.anchors import anchors as _anc
    NOW = time.time()
    for k in PAGES: _prj.ref(k)        # every page has its project id, as the record gives them

    def routing_reset():
        for p in routing.DIR.glob("*.jsonl"): p.unlink()
    def notice(key, ts, **kw):
        """One routing line as the hub writes it (routing.record), at `ts`; → its id."""
        base = dict(kind="anchor", to="solo-main", label="slack anchor", who="someone", text="a post", target="project-wide", pilot=True, ts=ts)
        base.update(kw)
        return routing.record(key, **base)
    def anchors(): return pa.anchor_times(NOW)

    # ---- 1. the anchor time
    routing_reset()
    check("1a: no routing log: no time", anchors() == {})
    notice("projects/solo", NOW - 5000)
    check("1b: a delivered anchor notice counts, at its own time", anchors() == {"projects/solo": NOW - 5000}, anchors())
    notice("projects/solo", NOW - 4000, to="", live=True)
    check("1c: one the router holds (live, no recipient) counts: it is an event all the same", anchors()["projects/solo"] == NOW - 4000, anchors())
    notice("projects/solo", NOW - 3000, target="direct", to="solo-main", pilot=False)
    check("1d: a direct anchor delivered to a session counts", anchors()["projects/solo"] == NOW - 3000, anchors())
    newest = NOW - 3000
    routing.record_auto("projects/solo", "merged", "log-only: ci_passed on the fleet's own repository", kind="anchor", label="github anchor", who="ci", text="CI passing", target="project-wide", pilot=True, ts=NOW - 100)
    check("1e: a routine event on the fleet's own repository (filed log-only, ruled by the instance) does not count, though it is the newest line", anchors()["projects/solo"] == newest, anchors())
    notice("projects/solo", NOW - 90, target="direct", to="", pilot=False, reason="direct: log only")
    check("1f: a log-only direct anchor (no recipient, nothing delivered) does not count", anchors()["projects/solo"] == newest, anchors())
    notice("projects/solo", NOW - 80, who=pa.HUB_SENDER, label="slack anchor", text="cannot read it")
    check("1g: the hub's own warning that an anchor cannot be read does not count", anchors()["projects/solo"] == newest, anchors())
    routing.record("projects/solo", kind="board", to="solo-main", label="board x", who="stackshot", text="a board notice", ts=NOW - 70)
    routing.record("projects/solo", kind="message", to="solo-main", label="message", who="other-main", text="a message", ts=NOW - 60)
    check("1h: a board notice and a message are other kinds and do not count", anchors()["projects/solo"] == newest, anchors())
    notice("projects/solo", NOW + 86400)
    check("1i: a time a day ahead of the clock did not happen: left out", anchors()["projects/solo"] == newest, anchors())
    f = routing._file("projects/solo")
    with open(f, "a", encoding="utf-8") as fh: fh.write('{"id": "zzzzzz", "kind": "anchor", "ts": "soon"}\nnot json at all "kind": "anchor"\n{"id": "yyyyyy", "kind": "anchor", "ts": true}\n\n')
    check("1j: a line that is no JSON, a time that is no number and a bool are skipped, and the file is still read", anchors()["projects/solo"] == newest, anchors())
    notice("projects/solo", NOW - 3500)
    check("1k: the newest counted line wins, not the last one written (a backlog line after a newer one)", anchors()["projects/solo"] == newest, anchors())
    notice("projects/solo/side", NOW - 1000)
    notice("projects/alpha", NOW - 20000, text="x")
    check("1l: a sub-page's notice counts for its project, and the newer of the two is kept", anchors() == {"projects/solo": NOW - 1000, "projects/alpha": NOW - 20000}, anchors())
    routing.record("projects/quiet", kind="board", to="quiet-main", label="board x", who="stackshot", text="a board notice", ts=NOW - 5)
    check("1m: a project with only board notices has no anchor time", "projects/quiet" not in anchors(), anchors())
    import shutil; shutil.rmtree(routing.DIR)
    check("1n: a routing folder that is missing reads as no time", anchors() == {}, anchors())
    routing.DIR.mkdir(parents=True, exist_ok=True)

    # ---- 2. the owner's board actions
    def item(n, project, answers=None, status="open", letter="a", **meta):
        m = {"project": project, **meta}
        if answers is not None: m["answers"] = answers
        (T / f"store/{letter}").mkdir(parents=True, exist_ok=True)
        (T / f"store/{letter}/{n}.json").write_text(json.dumps({"id": f"{letter}{n}", "subject": f"item {n}", "status": status, "metadata": m}))
    def clear_items():
        for p in (T / "store").glob("*/*.json"): p.unlink()
    def ans(ts, via="board", kind="decision", **kw): return {"ts": ts, "kind": kind, "via": via, **kw}
    def answers(): return pa.answer_times(NOW)
    check("2a: no items: no time", answers() == {})
    item(1, "projects/solo", [ans(NOW - 9000, text="a note", kind="comment")])
    check("2b: a board comment counts, for the item's project, at its time", answers() == {"projects/solo": NOW - 9000}, answers())
    item(2, "projects/solo", [ans(NOW - 8000, choice="Yes"), ans(NOW - 8500, via="github", kind="comment")])
    check("2c: a decision and a GitHub comment count; the newest of an item's answers wins", answers()["projects/solo"] == NOW - 8000, answers())
    item(3, "projects/solo", [ans(NOW - 7000, via="mail", server_note="the mail he sent settled the step")], status="closed")
    check("2d: a step the server settled on a mail (via mail) is no action of his: it does not count, though it is the newest", answers()["projects/solo"] == NOW - 8000, answers())
    item(4, "projects/alpha", [ans(NOW - 6000, via="github", kind="comment")], status="closed")
    check("2e: an answer on a closed item counts", answers()["projects/alpha"] == NOW - 6000, answers())
    item(5, "projects/solo/side", [ans(NOW - 500, kind="comment")])
    check("2f: an item filed on a sub-page counts for the project that owns it", answers()["projects/solo"] == NOW - 500 and "projects/solo/side" not in answers(), answers())
    item(6, "projects/other", [ans("yesterday"), ans(True), ans(NOW + 86400), ans(0), "junk", {"kind": "comment"}])
    check("2g: a time that is a word, a bool, zero or a day ahead, a record that is no object and one with no time count for nothing", "projects/other" not in answers(), answers())
    item(7, "projects/other", [])
    item(8, "projects/other")
    item(9, "", [ans(NOW - 10)])
    item(10, "projects/other", "not a list")
    check("2h: an item with no answers, an empty list, no project or a list that is no list counts for none", "projects/other" not in answers() and "" not in answers(), answers())
    (T / "store/a/11.json").write_text("{not json"); (T / "store/a/12.json").write_text('"answers"'); (T / "store/a/13.json").write_text('{"metadata": "x", "answers": 1}')
    check("2i: an item file that cannot be read or has the wrong shape is skipped, the rest are read", answers().get("projects/solo") == NOW - 500, answers())
    item(14, "projects/alpha", [ans(NOW - 400, kind="comment")], letter="s")
    check("2j: items of every letter are read", answers()["projects/alpha"] == NOW - 400, answers())

    # ---- 3. the owner's front-chat messages
    def stamp(who, ago=0, text=None):
        (T / "state/prompts" / U[who]).write_text(text if text is not None else f"{NOW - ago:.0f}")
    def at(ago): return float(f"{NOW - ago:.0f}")      # the second a stamp written `ago` seconds back holds
    def prompts(): return pa.prompt_times(NOW)
    check("3a: no stamp: no time", prompts() == {})
    stamp("solo-main", 600)
    check("3b: a front agent's stamp counts for its project", prompts() == {"projects/solo": at(600)}, prompts())
    stamp("alpha-builder", 5)
    check("3c: a background agent's pane is not his front chat: its stamp does not count", "projects/alpha" not in prompts(), prompts())
    stamp("loose-session", 5)
    (T / "state/prompts" / "ffffffff-0000-4000-8000-ffffffffffff").write_text(f"{NOW - 5:.0f}")
    check("3d: a session no page lists, and a stamp of a session the fleet does not know, count for none", set(prompts()) == {"projects/solo"}, prompts())
    stamp("quiet-main", text="never")
    stamp("other-main", 86400 * -2)
    check("3e: a stamp that is no number, and one two days ahead of the clock, count for nothing", set(prompts()) == {"projects/solo"}, prompts())
    stamp("alpha-main", 4000); stamp("alpha-desk", 1000)
    check("3f: two front agents of one project give the newer stamp", prompts()["projects/alpha"] == at(1000), prompts())
    stamp("side-main", 30)
    check("3g: a front agent of a sub-page counts for its project, the newer of the two", prompts()["projects/solo"] == at(30) and "projects/solo/side" not in prompts(), prompts())
    (T / "state/prompts/.tmp-partial").write_text(f"{NOW:.0f}"); (T / "state/prompts/emptyfile").write_text("")
    check("3h: a half-written temp stamp and an empty file are left out and the rest read", set(prompts()) == {"projects/solo", "projects/alpha"}, prompts())
    _state = _cfg.state
    try:
        _cfg.state = lambda *a: (_ for _ in ()).throw(FileNotFoundError("no folder"))
        with contextlib.redirect_stderr(io.StringIO()): r_nofolder = pa.prompt_times(NOW)
    finally: _cfg.state = _state
    check("3i: a stamp folder that does not exist is no stamps: no time, nothing raised", r_nofolder == {}, r_nofolder)
    def raises(fn, *a):
        try: fn(*a)
        except pa.Unreadable as e: return str(e)
        except Exception as e: return f"WRONG {e.__class__.__name__}: {e}"
        return None
    try:
        _cfg.state = lambda *a: (_ for _ in ()).throw(PermissionError("denied"))
        r_deny = raises(pa.prompt_times, NOW)
    finally: _cfg.state = _state
    check("3j: a stamp folder that exists but cannot be read raises Unreadable (never an empty answer)", r_deny and "stamp folder" in r_deny, r_deny)
    stamp("one-session", 20)
    check("3k: the only session of a one-session project (no agents map; session_roles calls it keeper) is no front chat any more (a name line keeps no one): its stamp does not count", "projects/one" not in prompts(), prompts())
    _roles = _anc.file_roles
    try:
        _anc.file_roles = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("roles broke"))
        r_roles = raises(pa.prompt_times, NOW)
    finally: _anc.file_roles = _roles
    check("3l: roles that cannot be worked out, with stamps present, raise Unreadable", r_roles and "roles cannot be read" in r_roles, r_roles)
    def break_registry(): (T / "store/projects.json").write_text("{not json")
    _stored_roles.backfill(T / "store")
    break_registry()
    r_empty = raises(pa.prompt_times, NOW)
    check("3m: an empty page registry (cannot be read) with stamps present raises Unreadable: no stamp is dropped silently", r_empty and "roles are empty" in r_empty, r_empty)
    for p in (T / "state/prompts").iterdir(): p.unlink()
    check("3n: …but with no stamps the roles are not asked for: no time, no error", raises(pa.prompt_times, NOW) is None and prompts() == {})
    notice("projects/solo", NOW - 70)
    r_map = raises(pa.activity, NOW)
    check("3o: a time found while the page registry cannot be read (the sub-page mapping would fall back to the sub-page's own key) raises Unreadable", r_map and "registry" in r_map, r_map)
    routing_reset(); publish()
    stamp("solo-main", 600); stamp("alpha-main", 4000); stamp("alpha-desk", 1000); stamp("side-main", 30)
    check("3p: the registry published again, the stamps read as before", prompts() == {"projects/solo": at(30), "projects/alpha": at(1000)}, prompts())

    # ---- 4. the answer
    routing_reset(); clear_items()
    for p in (T / "state/prompts").iterdir(): p.unlink()
    check("4a: nothing anywhere: no row at all", pa.activity(NOW) == {} and pa.payload(NOW) == {"projects": {}})
    notice("projects/solo", NOW - 5000.7)
    check("4b: a project with an anchor time only has a row with the owner's time null, the time a whole second", pa.activity(NOW) == {"projects/solo": {"anchor": int(NOW - 5000.7), "owner": None}}, pa.activity(NOW))
    item(1, "projects/alpha", [ans(NOW - 3000.2)])
    check("4c: a project with a board action only has the anchor time null", pa.activity(NOW)["projects/alpha"] == {"anchor": None, "owner": int(NOW - 3000.2)}, pa.activity(NOW))
    stamp("alpha-main", 100)
    check("4d: the owner's time is the newer of his board action and his front-chat message", pa.activity(NOW)["projects/alpha"]["owner"] == int(at(100)), pa.activity(NOW))
    stamp("alpha-main", 9000)
    check("4e: …whichever is newer: a board action newer than the stamp wins", pa.activity(NOW)["projects/alpha"]["owner"] == int(NOW - 3000.2), pa.activity(NOW))
    notice("projects/alpha", NOW - 50)
    check("4f: both times on one row", pa.activity(NOW)["projects/alpha"] == {"anchor": int(NOW - 50), "owner": int(NOW - 3000.2)}, pa.activity(NOW))
    check("4g: only projects that have either time are listed, by key, and every value is an int or null", list(pa.activity(NOW)) == ["projects/alpha", "projects/solo"]
          and all(isinstance(v, int) or v is None for r in pa.activity(NOW).values() for v in r.values()), pa.activity(NOW))
    check("4h: payload wraps the rows as {\"projects\": …}", pa.payload(NOW) == {"projects": pa.activity(NOW)})
    real_now = pa.activity()
    check("4i: with no clock given it uses the clock", isinstance(real_now, dict) and set(real_now) == {"projects/alpha", "projects/solo"}, real_now)

    # ---- 5. the endpoint
    from starlette.testclient import TestClient
    tok = open(client.mint("testbox")).read().strip(); H = {"Authorization": "Bearer " + tok}
    app = server.mcp.http_app()
    with TestClient(app) as c:
        r = c.get("/client/project-activity"); check("5a: no token: 401, and nothing is read", r.status_code == 401 and "projects/solo" not in r.text, r.status_code)
        r = c.get("/client/project-activity", headers={"Authorization": "Bearer " + "x" * 43}); check("5b: a wrong token: 401", r.status_code == 401 and "projects/solo" not in r.text, r.status_code)
        r = c.post("/client/project-activity", headers=H, json={}); check("5c: it is a read: a POST to it is no write", r.status_code in (400, 404, 405), (r.status_code, r.text[:100]))
        r = c.get("/client/project-activity", headers=H)
        body = r.json() if r.status_code == 200 else {}
        check("5d: with the machine's token: 200, JSON, no cache", r.status_code == 200 and r.headers["content-type"].startswith("application/json") and r.headers["cache-control"] == "no-store", (r.status_code, r.headers.get("content-type")))
        check("5e: the body is {\"projects\": {key: {anchor, owner}}} with the rows above", set(body) == {"projects"} and set(body["projects"]) == {"projects/alpha", "projects/solo"}
              and all(set(v) == {"anchor", "owner"} for v in body["projects"].values()) and abs(body["projects"]["projects/solo"]["anchor"] - int(NOW - 5000.7)) <= 1, body)
        routing_reset(); clear_items()
        for p in (T / "state/prompts").iterdir(): p.unlink()
        r = c.get("/client/project-activity", headers=H); check("5f: an empty board answers 200 {\"projects\": {}}", r.status_code == 200 and r.json() == {"projects": {}}, r.text)
        stamp("solo-main", 5); break_registry()
        r = c.get("/client/project-activity", headers=H)
        check("5f2: a registry that cannot be read with a stamp present: 503 with the reason and no cache, never 200 with a smaller answer", r.status_code == 503 and "roles are empty" in r.text and r.headers["cache-control"] == "no-store", (r.status_code, r.text[:200]))
        publish(); (T / "state/prompts" / U["solo-main"]).unlink()
        r = c.get("/client/recycle-wanted", headers=H); check("5g: the neighboring reads are as before", r.status_code == 200 and r.text.split()[0].isdigit(), r.text)
    check("5h: client.py knows the read", "project-activity" in client.READS)

    # ---- 6. the client
    ROWS = {"projects": {"projects/b": {"anchor": None, "owner": 1700000200}, "projects/a": {"anchor": 1700000100, "owner": None}, "projects/c": {"anchor": 5, "owner": 6}}}
    def run(argv, got):
        out, err = io.StringIO(), io.StringIO(); client.get = got
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = client.main(["client.py", "project-activity", *argv])
        return rc, out.getvalue(), err.getvalue()
    ok = lambda what, key="", timeout=10.0: (200, json.dumps(ROWS)) if what == "project-activity" else (404, "")
    rc, out, err = run([], ok)
    check("6a: plain: one line per project by key, `<key> <anchor> <owner>`, - for none", rc == 0 and out == "projects/a 1700000100 -\nprojects/b - 1700000200\nprojects/c 5 6\n" and err == "", (rc, out, err))
    rc, out, err = run(["--json"], ok)
    check("6b: --json: the server's object, whole", rc == 0 and json.loads(out) == ROWS and out.count("\n") == 1 and err == "", (rc, out, err))
    empty = lambda what, key="", timeout=10.0: (200, '{"projects": {}}')
    check("6c: no project has either time: plain prints nothing, --json prints the empty object, both exit 0", run([], empty) == (0, "", "") and run(["--json"], empty) == (0, '{"projects": {}}\n', ""), (run([], empty), run(["--json"], empty)))
    for label, fn in (("the server cannot be asked", lambda *a, **k: (0, "URLError: refused")), ("a refusal", lambda *a, **k: (401, "unauthorized")), ("no token", lambda *a, **k: (401, "no token on this machine")),
                      ("a server error", lambda *a, **k: (500, "oops")), ("an answer that is not the object", lambda *a, **k: (200, "[]")), ("a body that is no JSON", lambda *a, **k: (200, "<html>")),
                      ("an object without projects", lambda *a, **k: (200, "{}"))):
        for argv in ([], ["--json"]):
            rc, out, err = run(argv, fn)
            check(f"6d: {label} ({' '.join(argv) or 'plain'}): exit 1, the reason on stderr, nothing on stdout (a failure is never an empty answer)", rc == 1 and out == "" and "project activity not read" in err, (rc, out, err))
    for argv in (["--nope"], ["--json", "--json"], ["projects/a"], ["--json", "x"]):
        rc, out, err = run(argv, ok)
        check(f"6e: misuse {argv}: exit 1, the usage on stderr, nothing on stdout, the server not asked", rc == 1 and out == "" and "usage: client.py project-activity [--json]" in err, (rc, out, err))
    rc, out, err = run([], lambda *a, **k: (503, "the session roles cannot be read (RuntimeError: x)"))
    check("6h: a 503 from the server with its reason: exit 1, the reason on stderr, nothing on stdout", rc == 1 and out == "" and "roles cannot be read" in err and "[503]" in err, (rc, out, err))
    def boom(*a, **k): raise RuntimeError("socket")
    rc, out, err = run([], boom)
    check("6f: an exception in the read is exit 1 with the reason on stderr", rc == 1 and out == "" and "project activity not read (RuntimeError" in err, (rc, out, err))
    rows_odd = lambda what, key="", timeout=10.0: (200, json.dumps({"projects": {"projects/x": {"anchor": "soon", "owner": True}, "projects/y": "junk"}}))
    rc, out, err = run([], rows_odd)
    check("6g: a row whose times are not integers prints `-` for them, whatever the server sent", rc == 0 and out == "projects/x - -\nprojects/y - -\n", (rc, out, err))

    # ---- 7. the text
    doc = {p: (pathlib.Path(STACK) / "docs" / p).read_text() for p in ("fleet-tool.md", "client-contract.md")}
    check("7a: the docs name the read and the module", "project-activity" in doc["fleet-tool.md"] and "project_activity.py" in doc["fleet-tool.md"] and "project-activity" in doc["client-contract.md"], [k for k, v in doc.items() if "project-activity" not in v])
    src = pathlib.Path(STACK, "stackshot/service/project_activity.py").read_text()
    check("7b: the module only reads: no save, no routing record, no publish, no push, no subprocess", not re.search(r"\b(_writes|save\(|\.record\(|record_auto|publish|subprocess|\.write_text|write_bytes|os\.replace|open\([^)]*[\"']w)", src.split('"""', 2)[2]), re.findall(r"\b(_writes|save\(|\.record\(|record_auto|publish|subprocess|write_text|open\([^)]*[\"']w)", src))
    _csrc = pathlib.Path(STACK, "stackshot/fleet/client.py").read_text(encoding="utf-8"); usage = _csrc[_csrc.index("  client.py project-activity"):_csrc.index("  client.py recycle-due")]
    served = usage + src.split('"""', 2)[1] + (pathlib.Path(STACK, "stackshot/web/routes/client_api.py").read_text().split('what == "project-activity"')[1].split("\n")[0])
    check("7c: the served text names no machine and no fleet tool by product name", not re.search(r"(?i)\bhp-|\bsala\b|salamander|\bboard#\d", served), re.findall(r"(?i)\bhp-\w+|\bsala\b|salamander|board#\d+", served))
    check("7d: the served text has no Hangul", not re.search(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]", served))
    check("7e: the usage says what is counted and what is not, and that a failure is exit 1", all(w in usage for w in ("anchor notice from outside", "front-chat", "a message", "routine event", "Exit 0", "1 and the reason on stderr")), usage[:300])

    print(f"project_activity: {len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_project_registry():
    """Scenario test for the project record's entries (project_registry.py, tools/migrate_project_record.py): the record is read first and the page lines are the fallback — fixture data,
no live store, no network, no server process (the server module is imported and called in-process, on a temporary config).

Covers: the entry schema and its validation; the registry's readers (projects.py, anchors.py, pages.py, the server's registry reads and the client API's registry) returning the same
values with and without the entries that the migration writes (the current live shape); the record read first (title, name, status, hub, agents and their order, scope) with a page
line for every field an entry does not hold, and for a project that has no entry; a project with no page (no crash in any reader, the item gate accepting it and storing its id) and
one whose pointer is a link elsewhere or a page that does not resolve (still refused); former keys and former names resolving to the project, through a page move and a swap; a damaged
section answered by the pages; the migration (dry run on a copy writes nothing, apply with the undo copy written first, undo, a second pass that is a no-op, the pending agents kept by default, cleared only on request and only for a retired project);
the order of an agents map surviving a rewrite of the file.

    tests/run-suite project_records        → exit 0 / 1"""
    import hashlib, io, json, logging, os, pathlib, re, shutil, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="prjregtest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n'          # no second board until the one-board checks make one
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    NAMES = ("home-sparrow", "home-sparrow-main", "home-sparrow-docs", "home-sparrow-engineer", "home-zeta", "home-zeta-main", "home-nopage-main", "home-sparrow-x")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Oliver\n  home-sparrow-docs: keeps the docs\n"
                              "  background:\n    home-sparrow-engineer: builds and merges\nstatus: active")
    page("projects/alpha/sub.md", "type: project\ntitle: Sub")
    page("projects/zeta.md", "type: project\ntitle: Zeta\ndisplay-name: home-zeta\nstatus: completed\naliases:\n  - projects/zed")
    page("ops/zeta-tool.md", "type: note\ntitle: Zeta tool\ndisplay-name: home-zeta\nhub: projects/zeta")
    page("projects/gamma.md", "type: project\ntitle: Gamma\nagents:\n  home-gamma-main: does it\nstatus: draft")
    page("projects/plain-note.md", "type: note\ntitle: A note")
    page("projects/old-alpha.md", "type: redirect\ntitle: moved\nredirect_to: projects/alpha")
    page("projects/older-alpha.md", "type: redirect\ntitle: moved\nredirect_to: projects/old-alpha")
    page("projects/old-note.md", "type: redirect\ntitle: moved\nredirect_to: ops/zeta-tool")
    page("projects/lost-stub.md", "type: redirect\ntitle: moved\nredirect_to: projects/nowhere")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    REC = T / "store/project-record.json"
    def recfile(): return json.loads(REC.read_text())
    def sha(b): return hashlib.sha256(b).hexdigest()
    TOOL = [sys.executable, f"{STACK}/stackshot/tools/migrate_project_record.py"]
    def tool(*args, store=None):
        r = subprocess.run(TOOL + list(args), capture_output=True, text=True, env=os.environ, cwd=str(T))
        return r.returncode, r.stdout, r.stderr

    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.anchors import anchors; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import create as _wt_create; from stackshot.model import ids as _model_ids
    from stackshot.service import client_reads as client_reads_svc
    from stackshot.service import store as _service_store
    from fastmcp.exceptions import ToolError
    from stackshot.web import publish as _web_publish
    from stackshot.service import gates as _gates
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    p.cmd_registry(quiet=True)
    ids = {k: e["id"] for k, e in reg().items()}
    A, A_SUB, Z, G = (ids[k] for k in ("projects/alpha", "projects/alpha/sub", "projects/zeta", "projects/gamma"))
    prj.add_pending(A, "home-sparrow-x", {"front": True, "role": "x", "mandate_line": "a pending one"}, by="home-sparrow-main", at="2026-11-01T00:00:00Z")
    prj.add_pending(Z, "home-zeta-old", {"front": False, "role": "old", "mandate_line": "a stale one"}, by="home-zeta-main", at="2026-10-01T00:00:00Z")

    # What the readers say, in one value: the registry's readers of every module, the published record, the picker, the client API.
    FIELDS = ("title", "type", "session", "role", "status", "hub", "agents", "back_agents", "owed_agents")
    def snap():
        R = prj.registry(); AR = anchors.registry()
        lay = lambda reg_: {k: ({f: e.get(f) for f in FIELDS}, list(e.get("agents") or {}), list(e.get("back_agents") or {})) for k, e in reg_.items()}
        client = json.loads(client_reads_svc._client_get("registry", {})[2])["pages"]
        return {"projects": lay(R), "anchors": lay(AR), "pages": lay(p.load_registry()), "server": lay(pr._registry("projects")), "client": lay(client),
                "name_lines": {k: (anchors.keeper_session(k, AR), anchors.hub_of(k, AR), anchors.main_of(e), anchors.front_agents(e)) for k, e in AR.items()},
                "roles": anchors.session_roles(AR, set()), "file_roles": anchors.file_roles(AR, set()), "with_pending": lay(prj.with_pending(prj.registry())),
                "agent_gap": {k: prj.agent_gap(k, e, R) for k, e in R.items()}, "build": prj.build(), "list": prj.list_projects(), "hidden": prj.list_projects(q="a"),
                "refs": {i: prj.ref(i) for i in ids.values()}}
    S0 = snap()
    check("baseline: the registry has the four projects and the notes, each with an id", len(ids) == 6 and all(prj.is_id(i) for i in ids.values()), ids)
    check("baseline: no entries yet: the entries are empty and the registry is the pages' own", pr.entries() == {} and prj.registry() == prj.registry_raw() and "scope" not in prj.registry()["projects/alpha"])
    before = REC.read_bytes()
    check("baseline: a pending agent is in the record, shown as the page's owed line", "home-sparrow-x" in S0["build"]["projects"][A]["agents"] and S0["build"]["projects"][A]["agents"]["home-sparrow-x"].get("page_owed") is True)

    # ---- 1. the entry schema
    GOOD = {"name": "home-x", "title": "X", "type": "project", "scope": "home", "status": "active", "agents": {"b": {"role": "front", "mandate_line": "m"}}, "hub": "", "page": "projects/x",
            "former_keys": ["projects/y"], "former_names": ["old"], "made": {"at": "2026-11-05T00:00:00Z", "by": "migration", "how": "migrated"}}
    X = "prj_0000000a"
    def bad(**ch): return {**GOOD, **ch}
    def parse_err(sec, **doc):
        try: pr.parse({"projects": sec, **doc}); return ""
        except ValueError as e: return str(e)
    check("schema: a complete entry parses, and a file with no section has no entries", pr.parse({"projects": {X: GOOD}}) == {X: GOOD} and pr.parse({"schema": 1, "ids": {}}) == {})
    check("schema: an entry with only what it holds is valid (every field is optional)", pr.parse({"projects": {X: {}}}) == {X: {}})
    for label, sec, doc in (("a status that is neither active nor archived", {X: bad(status="done")}, {}), ("retired on an active project", {X: bad(retired={"at": "t", "by": "b", "how": "made"})}, {}),
                            ("a how that is none of made, adopted, migrated", {X: bad(status="archived", retired={"at": "t", "by": "b", "how": "guessed"})}, {}),
                            ("an agent whose front flag is no bool", {X: bad(agents={"b": {"front": "yes", "mandate_line": "m"}})}, {}), ("former_keys not a list", {X: bad(former_keys="projects/y")}, {}),
                            ("an id that is no id", {"x": GOOD}, {}), ("a name that is not a string", {X: bad(name=3)}, {}), ("a section that is not an object", [], {}),
                            ("a section schema this code does not read", {X: GOOD}, {"projects_schema": 2})):
        check(f"schema: refused, naming the problem: {label}", parse_err(sec, **doc) != "", label)

    # ---- 2. the migration: a dry run on a copy writes nothing
    shutil.copytree(T / "store", T / "copy-store"); (T / "copy-state").mkdir()
    copy_before = {f.name: sha(f.read_bytes()) for f in (T / "copy-store").iterdir() if f.is_file()}
    rc, out, err = tool("--store", str(T / "copy-store"), "--state", str(T / "copy-state"), "--brain", str(T / "brain"))
    check("migration, dry run: exit 0, says nothing was written", rc == 0 and "nothing written" in err, (rc, err))
    check("migration, dry run: counts — 4 projects of type project, one of them a sub-page that gets no entry; 3 entries, 2 active and 1 archived", "registry: 6 pages, 4 of type project, 1 of them sub-pages (never projects: no entry)" in out
          and "entries to write: 3; already in the record: 0; no id yet: 0" in out and "status: 2 active, 1 archived" in out, out)
    check("migration, dry run: former keys from the stubs (a chain is followed) and the aliases; a stub to no live page is counted", "former keys: 3 on 2 projects" in out and "4 redirect stubs, 1 of them leading to no live page; 1 aliases" in out, out)
    check("migration, dry run: the default folds the pending agent of the active project into its entry and clears the retired project's, each listed with who and when", "pending agent folded into its project and cleared: projects/alpha" in out
          and "home-sparrow-x" in out and "pending agent to clear: projects/zeta" in out and "home-zeta-old" in out and "by='home-zeta-main'" in out and "1 pending agents folded into their projects and 2 cleared" in err, (out, err))
    rc, outc, errc = tool("--store", str(T / "store"), "--state", str(T / "state"), "--brain", str(T / "brain"), "--keep-pending")
    check("migration, dry run with --keep-pending: both pending agents are listed as kept, none is folded or cleared", "pending agent kept (kept on request): projects/alpha" in outc and "pending agent kept (kept on request): projects/zeta" in outc
          and "pending agent to clear" not in outc and "0 pending agents folded into their projects and 0 cleared" in errc, (outc, errc))
    rc, outh, errh = tool("--help")
    check("migration, --help: names --keep-pending as the opt-out, and no longer says to wait for the writers", "--keep-pending" in outh and "--clear-pending" not in outh and "DO NOT RUN" not in outh, outh)
    check("migration, dry run: the copy and the store are byte for byte as they were, the copy's state dir is empty of anything but the read counter", {f.name: sha(f.read_bytes()) for f in (T / "copy-store").iterdir() if f.is_file()} == copy_before
          and REC.read_bytes() == before and not list((T / "copy-state").iterdir()))
    rc, out2, err2 = tool("--store", str(T / "copy-store"), "--state", str(T / "copy-state"), "--brain", str(T / "brain"), "--apply", "--keep-pending", "--run-dir", str(T / "copy-runs"))
    cp = json.loads((T / "copy-store/project-record.json").read_text())
    check("migration, apply on a copy: the copy gets the entries, the store the test uses does not", rc == 0 and len(cp["projects"]) == 3 and cp["projects_schema"] == 1 and "projects" not in recfile() and REC.read_bytes() == before, (rc, err2))
    shutil.rmtree(T / "copy-store"); shutil.rmtree(T / "copy-state"); shutil.rmtree(T / "copy-runs")

    # ---- 3. apply --keep-pending (a live-shaped pending agent: an active project, a running session): no reader's value changes
    RUNS = T / "runs"
    rc, out, err = tool("--apply", "--keep-pending", "--run-dir", str(RUNS))
    runs = sorted(RUNS.iterdir()) if RUNS.exists() else []
    check("migration, apply: exit 0, one undo folder with the undo file and the previous record file", rc == 0 and len(runs) == 1 and (runs[0] / "undo.json").exists() and (runs[0] / "project-record.before.json").exists(), (rc, err, runs))
    check("migration, apply: the undo copy is the record as it was, whole", (runs[0] / "project-record.before.json").read_bytes() == before)
    R1 = recfile(); E = R1["projects"]
    check("migration, apply: an entry for each top-level project of type project and for nothing else (the sub-page gets none), keyed by the id the project had", set(E) == {A, Z, G} and A_SUB not in E and R1["projects_schema"] == 1 and R1["schema"] == 1, sorted(E))
    check("migration, apply: the older tables are as they were (ids, marks), the pending agents kept", R1["ids"] == json.loads(before)["ids"] and R1.get("pending_agents") == json.loads(before)["pending_agents"])
    check("migration, apply: alpha — page, title, name, status, hub, and no agents (a page lists none for anyone to read)", E[A]["page"] == "projects/alpha" and E[A]["title"] == "Alpha" and E[A]["name"] == "home-sparrow"
          and E[A]["status"] == "active" and E[A]["hub"] == "" and "agents" not in E[A], E[A])
    check("migration, apply: former keys from the stubs (older-alpha → old-alpha → alpha is followed) and from the alias line", E[A]["former_keys"] == ["projects/old-alpha", "projects/older-alpha"] and E[Z]["former_keys"] == ["projects/zed"]
          and E[G]["former_keys"] == [] and E[A]["former_names"] == [], (E[A]["former_keys"], E[Z]["former_keys"]))
    check("migration, apply: zeta (status completed) is archived with a retired stamp; a draft page is active; made says migrated by the migration", E[Z]["status"] == "archived" and E[Z]["retired"]["how"] == "migrated"
          and E[G]["status"] == "active" and "retired" not in E[G] and E[A]["made"]["how"] == "migrated" and E[A]["made"]["by"] == "migration" and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", E[A]["made"]["at"]), (E[Z], E[G]))
    check("migration, apply: a page with a display-name has the name; one with only an agents map has none (the page's own lines still answer)", "name" in E[A] and "name" in E[Z] and "name" not in E[G])
    check("migration, apply: nothing of a note is migrated, and a stub that leads to a note makes no entry", ids["ops/zeta-tool"] not in E and ids["projects/plain-note"] not in E)
    S1 = snap()
    def differ(a, b):
        if isinstance(a, dict) and isinstance(b, dict): return [(k, differ(a.get(k), b.get(k))) for k in set(a) | set(b) if a.get(k) != b.get(k)][:2]
        return (a, b)
    for k in S0: check(f"same values with the entries as without: {k}", S1[k] == S0[k], differ(S0[k], S1[k]))
    LIVE = "home-sparrow-x"
    check("a pending agent on an active project with a running session survives the apply in every view: roles, file roles, with_pending, the build, ref, agent gap",
          LIVE in S1["roles"] and LIVE in str(S1["file_roles"]) and LIVE in S1["with_pending"]["projects/alpha"][0]["agents"] and S1["with_pending"]["projects/alpha"][0]["owed_agents"].get(LIVE) == "x"
          and S1["build"]["projects"][A]["agents"][LIVE].get("page_owed") is True and LIVE in S1["refs"][A]["agents"] and LIVE in R1["pending_agents"][A], (S1["roles"], S1["refs"][A]["agents"]))
    check("…the registry file the pages wrote was not touched, the entries are laid over it at read time", "scope" not in reg()["projects/alpha"] and "scope" in prj.registry()["projects/alpha"])

    # ---- 3b. documented behaviour, pinned: once an entry exists it wins field by field, so an edit made on the page is ignored (the verbs write the record and mirror it to the page, which restores a mirrored line)
    PG = T / "brain/projects/alpha.md"; page_text = PG.read_text(encoding="utf-8")
    PG.write_text(page_text.replace("title: Alpha", "title: Alpha, edited on the page").replace("status: active", "status: archived").replace("  home-sparrow-docs: keeps the docs", "  home-sparrow-docs: keeps the docs\n  home-sparrow-newcomer: a new agent"), encoding="utf-8")
    p.cmd_registry(quiet=True)
    rawa = prj.registry_raw()["projects/alpha"]; ra = prj.registry()["projects/alpha"]
    check("precondition: the page's own registry row carries the edit (title, status) and takes no agent from the page", rawa["title"] == "Alpha, edited on the page" and rawa["status"] == "archived" and not rawa.get("agents"), rawa)
    check("precondition: with an entry the registry ignores all three: the old title, still active, no new agent (so spawn's name-on-the-map check would refuse the newcomer and a retire on the page would leave the project live)",
          ra["title"] == "Alpha" and ra["status"] == "active" and "home-sparrow-newcomer" not in (ra.get("agents") or {}) and "home-sparrow-newcomer" not in (anchors.registry()["projects/alpha"].get("agents") or {})
          and prj.ref(A)["retired"] is False, ra)
    PG.write_text(page_text, encoding="utf-8"); p.cmd_registry(quiet=True)
    check("precondition: the page put back, the registry reads as it did before the edit", snap() == S1)

    # ---- 4. undo restores the file; a second pass is a no-op
    rc, out, err = tool("--undo", str(runs[0] / "undo.json"))
    check("undo: the record file is byte for byte what it was before the pass", rc == 0 and REC.read_bytes() == before and "projects" not in recfile() and pr.entries() == {}, (rc, out, err))
    check("undo: …and the readers answer from the pages again", snap() == S0)
    rc, out, err = tool("--undo", str(runs[0] / "undo.json"))
    check("undo: a second undo changes nothing", rc == 0 and REC.read_bytes() == before and "already" in out, (rc, out, err))
    rc, out, err = tool("--apply", "--run-dir", str(RUNS))
    runs = sorted(RUNS.iterdir()); R2 = recfile(); E2 = R2["projects"]
    check("apply (the default): the entries are back; no pending agent is left in the record, the live one folded into its project's agents and the retired project's cleared", rc == 0 and len(E2) == 3 and not R2.get("pending_agents")
          and list(E2[A]["agents"]) == [LIVE] and len(runs) == 2 and "folded 1" in out and "cleared 2" in out, (rc, err, out[-400:], R2.get("pending_agents"), list(E2[A]["agents"])))
    check("apply (the default): the folded agent keeps its flag, mandate, who registered it and when; an archived project folds nothing", E2[A]["agents"][LIVE] == {"role": "front", "mandate_line": "a pending one", "by": "home-sparrow-main", "at": "2026-11-01T00:00:00Z"}
          and "agents" not in E2[Z] and E2[Z]["status"] == "archived", (E2[A]["agents"].get(LIVE), E2[Z]))
    undo2 = runs[-1] / "undo.json"; meta2 = json.loads(undo2.read_text())
    check("apply: the undo file lists the entries written and every pending agent cleared, and the previous file is kept before the write", sorted(meta2["entries"]) == sorted(E) and sorted(c["name"] for c in meta2["pending_cleared"]) == ["home-sparrow-x", "home-zeta-old"]
          and (runs[-1] / "project-record.before.json").read_bytes() == before and meta2["after_sha256"] == sha(REC.read_bytes()), meta2)
    S2 = snap()
    check("apply (the default), the live-shaped fixture: a pending front agent on an active project with a running session is still a role of the project in session_roles, file_roles, with_pending, build and ref — now as a listed agent, not an owed line",
          LIVE in S2["roles"] and S2["roles"][LIVE].get("project") == "projects/alpha" and not S2["roles"][LIVE].get("page_owed") and LIVE in str(S2["file_roles"]) and LIVE in S2["with_pending"]["projects/alpha"][0]["agents"]
          and S2["build"]["projects"][A]["agents"][LIVE]["front"] is True and "page_owed" not in S2["build"]["projects"][A]["agents"][LIVE] and LIVE in S2["refs"][A]["agents"] and LIVE in S2["name_lines"]["projects/alpha"][3],
          (S2["roles"].get(LIVE), S2["refs"][A]["agents"].get(LIVE)))
    check("apply (the default): every other reader value is as it was before the entries, the retired project's cleared agent is the only one gone", all(S2["agent_gap"][k] == S0["agent_gap"][k] for k in S0["agent_gap"] if k != "projects/alpha") and S2["agent_gap"]["projects/alpha"] is None
          and "home-zeta-old" in S0["build"]["projects"][Z]["agents"] and "home-zeta-old" not in S2["build"]["projects"][Z]["agents"] and S2["build"]["projects"][A]["keeper"] == S0["build"]["projects"][A]["keeper"], differ(S0["build"]["projects"][Z], S2["build"]["projects"][Z]))
    after2 = REC.read_bytes()
    rc, out, err = tool("--apply", "--run-dir", str(RUNS))
    check("a second pass is a no-op: nothing to do, the record is untouched, no new undo folder", rc == 0 and "nothing to do" in out and REC.read_bytes() == after2 and len(sorted(RUNS.iterdir())) == 2, (rc, out, err))
    rc, out, err = tool()
    check("a dry run after the pass says there is nothing left to write", rc == 0 and "entries to write: 0" in out and "already in the record: 3" in out and "0 pending agents folded into their projects and 0 cleared" in err, (rc, out, err))

    # ---- 5. undo after something else wrote to the record: the entries go, the other writes stay
    prj.set_mark(A, on_purpose=True, by="home-sparrow-main"); prj.ensure_ids(["projects/fresh"]); fresh = prj.ensure_ids(["projects/fresh"])["projects/fresh"]
    from stackshot.projects import project_verbs as _pv
    LATER = _pv.create("home-later", "home")["project"]            # a project a verb made after the pass
    rc, out, err = tool("--undo", str(undo2))
    R3 = recfile()
    check("undo, record changed since: the entries the pass made go, the one a verb made since stays, the pending agents back, the mark and the new id kept", rc == 0 and set(R3.get("projects", {})) == {LATER} and set(R3["pending_agents"]) == {A, Z} and R3["marks"][A]["on_purpose"] is True and fresh in R3["ids"]
          and "changed after the pass" in out, (rc, out, err, R3.get("pending_agents")))
    check("…the pending agents are as they were", R3["pending_agents"] == json.loads(before)["pending_agents"])
    rc, out, err = tool("--apply", "--run-dir", str(RUNS))
    check("apply again (a third pass): its own undo folder, entries back", rc == 0 and len(sorted(RUNS.iterdir())) == 3 and len(recfile()["projects"]) == 4 and LATER in recfile()["projects"], (rc, err))

    # ---- 6. the record is read first; the page is the fallback
    def upd(fn): return pr.update(fn)
    def entry_set(pid, **ch):
        def f(e): e[pid] = {**e[pid], **ch}
        return f
    SCOPE2 = prj.scopes()[-1]
    upd(entry_set(A, name="home-renamed", title="Alpha, from the record", scope=SCOPE2, hub="projects/zeta",
                  agents={"home-sparrow-docs": {"front": False, "mandate_line": "docs, now background"}, "home-sparrow-main": {"role": "front", "mandate_line": "main, from the record"}}))
    R = prj.registry(); a = R["projects/alpha"]
    check("record first: title, name (the name line, which keeps no one), hub, agents and the background map are the entry's", a["title"] == "Alpha, from the record" and a["name_line"] == "home-renamed" and not a.get("session") and a["hub"] == "projects/zeta"
          and a["agents"] == {"home-sparrow-docs": "docs, now background", "home-sparrow-main": "main, from the record"} and a["back_agents"] == {"home-sparrow-docs": "docs, now background"}, a)
    check("record first: the agents keep the entry's order (docs before main), though sorted order is the other way", list(a["agents"]) == ["home-sparrow-docs", "home-sparrow-main"])
    check("record first: the page registry file itself still says what the page says", reg()["projects/alpha"]["title"] == "Alpha" and reg()["projects/alpha"]["name_line"] == "home-sparrow")
    rec = prj.ref(A)
    check("record first: the project record (ref) — keeper, title, scope, hub, agents with their roles cut from the entry's name", rec["keeper"] == "" and rec["title"] == "Alpha, from the record" and rec["scope"] == SCOPE2
          and rec["hub"] == "projects/zeta" and rec["agents"]["home-sparrow-docs"]["front"] is False and rec["agents"]["home-sparrow-main"]["mandate_line"] == "main, from the record", rec)
    check("record first: every module's reader sees it — anchors, pages, the server's registry, the client API", anchors.registry()["projects/alpha"]["name_line"] == "home-renamed" and p.load_registry()["projects/alpha"]["title"] == "Alpha, from the record"
          and pr._registry("projects")["projects/alpha"]["hub"] == "projects/zeta" and json.loads(client_reads_svc._client_get("registry", {})[2])["pages"]["projects/alpha"]["back_agents"] == {"home-sparrow-docs": "docs, now background"}
          and anchors.hub_of("projects/alpha") == "projects/zeta" and anchors.front_agents(anchors.registry()["projects/alpha"]) == ["home-sparrow-main"])
    check("record first: a field the entry does not hold is the page's — the status and type of alpha", a["status"] == "active" and a["type"] == "project" and a["org"] == "" and a["updated"] == reg()["projects/alpha"]["updated"])
    upd(lambda e: e[A].pop("title")); upd(lambda e: e[A].pop("agents"))
    a = prj.registry()["projects/alpha"]
    check("page fallback, field by field: no title in the entry → the page's title; no agents in the entry → nobody is listed (the page's lines are not read)", a["title"] == "Alpha" and not a.get("agents") and not a.get("back_agents"), a)
    upd(lambda e: e.pop(A))
    check("page fallback, no entry: the project reads from its page lines, exactly as before", prj.registry()["projects/alpha"] == prj.registry_raw()["projects/alpha"] and prj.ref(A)["keeper"] == "" and prj.registry()["projects/alpha"]["name_line"] == "home-sparrow")
    upd(lambda e: e.update({A: json.loads(json.dumps(E[A]))}))
    upd(entry_set(A, status="archived", retired={"at": "2026-11-05T00:00:00Z", "by": "home-sparrow-main", "how": "made"}))
    check("status: an archived entry retires the project though its page says active; the word is the canonical one", prj.registry()["projects/alpha"]["status"] == "archived" and prj.ref(A)["retired"] is True and prj.ref(A)["status"] == "archived")
    check("status: …and an archived entry keeps the page's own word when it already means archived (zeta: completed)", prj.registry()["projects/zeta"]["status"] == "completed" and prj.ref(Z)["retired"] is True)
    upd(lambda e: (e[Z].update(status="active"), e[Z].pop("retired")))
    check("status: an active entry reactivates a project whose page says completed (the word becomes active)", prj.registry()["projects/zeta"]["status"] == "active" and prj.ref(Z)["retired"] is False)
    upd(lambda e: (e[A].update(status="active"), e[A].pop("retired")))
    upd(entry_set(Z, status="archived", retired={"at": "2026-11-05T00:00:00Z", "by": "migration", "how": "migrated"}))
    check("a sub-page has no entry and reads from its page, beside the projects that have one", A_SUB not in pr.entries() and prj.registry()["projects/alpha/sub"] == prj.registry_raw()["projects/alpha/sub"])
    check("a sub-page is no project: its key resolves to the top-level project that owns it (an item filed on the sub-page belongs to that project's id), not to an id of its own",
          pr.resolve("projects/alpha/sub")["id"] == A and pr.resolve("projects/alpha/sub")["via"] == "sub_page" and pr.resolve("projects/alpha/sub/deeper/still")["id"] == A and pr.resolve("projects/alpha")["via"] == "page"
          and pr.resolve("projects/nowhere/sub") is None)
    check("…and the same through a page with a hub: line (the page that is its hub owns it)", pr.resolve("ops/zeta-tool", hub_of=lambda k: "projects/zeta" if k == "ops/zeta-tool" else "")["id"] == Z)
    before_mtime = REC.stat().st_mtime_ns
    for _ in range(3): prj.registry(); anchors.registry(); pr.resolve(A); prj.ref(A)
    check("reading writes nothing: the record file is untouched by any number of reads", REC.stat().st_mtime_ns == before_mtime)

    # ---- 6b. scope: a mark set on purpose beats the entry's scope, which beats the derived one
    SC = prj.scopes(); DERIVED = prj.derive_scope("projects/gamma", prj.registry_raw()["projects/gamma"], prj.registry_raw())
    E_SC = next(x for x in SC if x != DERIVED); M_SC = next(x for x in SC if x not in (DERIVED, E_SC))
    check("scope: with no scope in the entry and no mark, the derived scope answers", prj.ref(G)["scope"] == DERIVED, prj.ref(G))
    upd(entry_set(G, scope=E_SC))
    check("scope: the entry's scope beats the derived one", prj.ref(G)["scope"] == E_SC and prj.registry()["projects/gamma"]["scope"] == E_SC, prj.ref(G))
    prj.set_mark(G, scope=M_SC, by="home-sparrow-main")
    check("scope: a mark's scope beats the entry's (scope_set true)", prj.ref(G)["scope"] == M_SC and prj.ref(G)["scope_set"] is True, prj.ref(G))
    prj.set_mark(G, scope=None, by="home-sparrow-main")
    check("scope: the mark removed, the entry's scope answers again", prj.ref(G)["scope"] == E_SC)
    upd(lambda e: e[G].pop("scope"))
    check("scope: the entry's scope removed too, the derived scope answers again", prj.ref(G)["scope"] == DERIVED)

    # ---- 7. the agents map keeps its order when the file is rewritten by anything
    upd(entry_set(A, agents={"home-sparrow-z": {"role": "front", "mandate_line": "z first"}, "home-sparrow-b": {"role": "front", "mandate_line": "b second"}}))
    prj.set_mark(G, on_purpose=True, by="home-sparrow-main")
    raw = recfile()
    check("order: an agents map is written in the order it holds, not sorted — and a rewrite of the file for another reason keeps it", list(raw["projects"][A]["agents"]) == ["home-sparrow-z", "home-sparrow-b"], list(raw["projects"][A]["agents"]))
    check("order: the rest of the file is still sorted at every other level (the file is read by people in git)", list(raw) == sorted(raw) and list(raw["projects"]) == sorted(raw["projects"]) and list(raw["projects"][A]) == sorted(raw["projects"][A]))
    upd(entry_set(A, agents={"home-sparrow-main": {"role": "front", "mandate_line": "talks to Oliver"}, "home-sparrow-docs": {"role": "front", "mandate_line": "keeps the docs"}}))

    # ---- 8. a project with no page
    NOPAGE = "prj_0000beef"
    upd(lambda e: e.update({NOPAGE: {"name": "home-nopage", "title": "No page", "type": "project", "scope": "home", "status": "active", "agents": {"home-nopage-main": {"role": "front", "mandate_line": "keeps it"}},
                                     "made": {"at": "2026-11-05T00:00:00Z", "by": "home-sparrow-main", "how": "made"}}}))
    keys0 = set(prj.registry())
    v = pr.resolve(NOPAGE)
    check("no page: resolves by its id, says it has no page, and has no page key", v and v["has_page"] is False and v["page_key"] == "" and v["page"] == "" and v["via"] == "id" and pr.page_key_of(NOPAGE) == "" and pr.pageless(NOPAGE)["id"] == NOPAGE, v)
    check("no page: a project with a page is not 'pageless'", pr.pageless(A) is None and pr.pageless("prj_00000000") is None and pr.pageless("") is None)
    crash = []
    for label, f in (("registry", prj.registry), ("build", prj.build), ("list_projects", prj.list_projects), ("list with a query", lambda: prj.list_projects(q="nopage")), ("ref by id", lambda: prj.ref(NOPAGE)),
                     ("refs", lambda: prj.refs(NOPAGE)), ("id_to_key", lambda: prj.id_to_key(NOPAGE)), ("to_key", lambda: prj.to_key(NOPAGE)), ("with_made", lambda: prj.with_made(prj.registry())),
                     ("with_pending", lambda: prj.with_pending(prj.registry())), ("sync", lambda: prj.sync(force=True)), ("anchors.registry", anchors.registry), ("session_roles", lambda: anchors.session_roles(anchors.registry(), set())),
                     ("pilot_roots", anchors.pilot_roots), ("pages.load_registry", p.load_registry), ("server registry", lambda: pr._registry("projects")), ("client registry", lambda: client_reads_svc._client_get("registry", {})),
                     ("registry hits", lambda: _gates.registry_hits("projects", NOPAGE)), ("recent_items", lambda: prj.recent_items(prj.registry()))):
        try: f()
        except Exception as ex: crash.append((label, repr(ex)))
    check("no page: no reader of the registry crashes on it", not crash, crash)
    check("no page: it adds no row to a registry keyed by page (it is reached by resolve), and the others are as they were", set(prj.registry()) == keys0 and prj.ref(NOPAGE) is None and prj.id_to_key(NOPAGE) == "" and _gates.registry_hits("projects", NOPAGE) == [])
    def create(project, owner, **kw): return _wt_create.stackshot_create(subject="[home] a thing", description="- Goal: A thing\n- It lives here\n- Done when done", project=project, owner=owner, **{"next": f"{owner}: carry on", "mover": owner, **kw})
    def refusal(project, owner="home-nopage-main"):
        try: create(project, owner); return ""
        except ToolError as ex: return str(ex)
    r = create(NOPAGE, "home-nopage-main"); gid = _model_ids._norm_id(r.split()[1]); it = _service_store._load(gid)
    check("no page: an item can be filed on it — the gate does not refuse a project the record says has no page; the item stores the project's id", it["metadata"]["project"] == NOPAGE, it["metadata"])
    check("no page: …and the readers of an item's project take the id as it is (no page key made of it)", anchors.project_of(it) == NOPAGE and not any("prj_" in k for k in prj.recent_items(prj.registry())), (anchors.project_of(it), prj.recent_items(prj.registry())))
    check("no page: a name the record does not hold, and an id it does not hold, are still refused as before", "names no page" in refusal("projects/nowhere") and "names no page" in refusal("prj_00000000"))
    upd(lambda e: e.update({"prj_0000cafe": {"name": "home-link", "page": "https://kb.example/p/1", "status": "active", "made": {"at": "t", "by": "b", "how": "made"}},
                            "prj_0000f00d": {"name": "home-ghost", "page": "projects/ghost", "status": "active", "made": {"at": "t", "by": "b", "how": "made"}}}))
    lv = pr.resolve("prj_0000cafe")
    check("pointer is a link elsewhere: the record says it has a page (not 'pageless'), the page key is none", lv["has_page"] is True and lv["page_key"] == "" and pr.pageless("prj_0000cafe") is None, lv)
    check("pointer is a link elsewhere, or a page that does not resolve: the refusal stays (a project that has a pointer is not a project with no page)", "names no page" in refusal("prj_0000cafe") and "names no page" in refusal("prj_0000f00d"))
    upd(lambda e: (e.pop("prj_0000cafe"), e.pop("prj_0000f00d")))

    # ---- 9. former keys and former names
    check("former key: an old page key resolves to the project, saying how", pr.resolve("projects/old-alpha")["id"] == A and pr.resolve("projects/old-alpha")["via"] == "former_key" and pr.resolve("projects/older-alpha")["id"] == A
          and pr.resolve("projects/zed")["id"] == Z)
    check("former key: a bare slug through the registry's match patterns, a .md and a trailing slash", pr.resolve("old-alpha")["id"] == A and pr.resolve("projects/old-alpha.md")["id"] == A and pr.resolve("projects/old-alpha/")["id"] == A)
    check("former key: a key that was never a project's, and a stub that leads nowhere, resolve to none", pr.resolve("projects/lost-stub") is None and pr.resolve("projects/never") is None and pr.resolve("") is None and pr.resolve(None) is None)
    check("page key: a current page resolves to its project (via page)", pr.resolve("projects/alpha")["id"] == A and pr.resolve("projects/alpha")["via"] == "page" and pr.resolve("alpha")["id"] == A and pr.resolve(A)["page_key"] == "projects/alpha")
    upd(entry_set(A, former_names=["home-sparrow-oldname"]))
    check("former name: resolves to the project, and a name that is not a former one resolves to none", pr.resolve("home-sparrow-oldname")["id"] == A and pr.resolve("home-sparrow-oldname")["via"] == "former_name" and pr.resolve("home-sparrow") is None)
    check("an id that names no entry resolves to none, and a view is a copy (changing it changes nothing)", pr.resolve("prj_00000000") is None and (pr.resolve(A)["agents"].clear() or True) and pr.entries()[A]["agents"])
    # a page move: the id follows and the entry remembers the old key
    prj.rename("projects/alpha", "projects/alpha-two")
    e = recfile()["projects"][A]
    check("page move (projects.rename): the entry points at the new page and lists the old key among the former keys, the older ones kept", e["page"] == "projects/alpha-two" and e["former_keys"] == ["projects/old-alpha", "projects/older-alpha", "projects/alpha"], e["former_keys"])
    check("page move: the old key resolves to the project, the new one is its page, and the id names the new key", pr.resolve("projects/alpha")["id"] == A and pr.resolve("projects/alpha")["via"] == "former_key" and pr.resolve("projects/alpha-two")["via"] == "page"
          and prj.id_to_key(A) == "projects/alpha-two" and recfile()["ids"][A] == "projects/alpha-two")
    prj.rename("projects/alpha-two", "projects/alpha")
    e = recfile()["projects"][A]
    check("page move back: the key is a page again, no longer a former key of the project", e["page"] == "projects/alpha" and "projects/alpha" not in e["former_keys"] and "projects/alpha-two" in e["former_keys"], e)
    Y, W = prj.ensure_ids(["projects/yy", "projects/zz"]).values()
    upd(lambda ents: ents.update({Y: {"page": "projects/yy", "status": "active", "made": {"at": "t", "by": "b", "how": "made"}}, W: {"page": "projects/zz", "status": "active", "made": {"at": "t", "by": "b", "how": "made"}}}))
    prj.rename("projects/yy", "projects/zz")
    ee = recfile()["projects"]
    check("page move onto a key another project holds (the swap): each entry takes the other's key, each lists the key it left", ee[Y]["page"] == "projects/zz" and ee[Y]["former_keys"] == ["projects/yy"] and ee[W]["page"] == "projects/yy" and ee[W]["former_keys"] == ["projects/zz"]
          and recfile()["ids"][Y] == "projects/zz" and recfile()["ids"][W] == "projects/yy", ee[Y])
    prj.rename("projects/zz", "projects/yy")
    check("page move: a project with no entry moves as it did — only the id table changes", (prj.ensure_ids(["projects/mm"]), prj.rename("projects/mm", "projects/nn"), "projects" in recfile())[2] and prj.ids_by_key().get("projects/nn"))

    # ---- 10. a damaged section is answered by the pages; the older tables are untouched by it
    good = REC.read_bytes(); R = json.loads(good)
    REC.write_text(json.dumps({**R, "projects_schema": 2}), encoding="utf-8")
    err_buf = io.StringIO(); real_err = sys.stderr; sys.stderr = err_buf
    try: reads = (pr.entries(), prj.registry() == prj.registry_raw(), prj.ensure_ids(["projects/alpha"])["projects/alpha"], pr.resolve(A))
    finally: sys.stderr = real_err
    check("damaged section (a schema this code does not read): no entries, the pages answer, the ids still work, and one line says so", reads[0] == {} and reads[1] and reads[2] == A and reads[3] is None and "the pages answer" in err_buf.getvalue(), (reads, err_buf.getvalue()))
    check("…the section and its version are kept as they were by a rewrite for another reason (an older code's rewrite keeps the fields it does not know)", (prj.set_mark(G, on_purpose=True, by="x"), recfile().get("projects_schema") == 2 and set(recfile()["projects"]) == set(R["projects"]))[1])
    REC.write_bytes(good); pr.entries()
    REGF = T / "store/projects.json"; reg_good = REGF.read_bytes()
    REGF.write_text("{ not json", encoding="utf-8")
    code, ctype, body = client_reads_svc._client_get("registry", {})
    check("client API: a registry file that does not parse is served as it always was (200, the file's text); only a missing file is 'no registry yet'", code == 200 and body == "{ not json", (code, body))
    REGF.rename(T / "store/projects.gone"); code, ctype, body = client_reads_svc._client_get("registry", {}); (T / "store/projects.gone").rename(REGF)
    check("client API: no registry file gives 503 as before", code == 503 and "no registry" in body, (code, body))
    REGF.write_bytes(reg_good)
    check("…a repaired file reads again", pr.entries() != {} and prj.registry()["projects/alpha"]["name_line"] == "home-sparrow")

    # ---- 9. the migration's --undo puts no agent another board lists back on a project here
    other = T / "boards/dev"
    for d in ("store", "state"): (other / d).mkdir(parents=True)
    (other / "stackshot.toml").write_text(toml.split("\n[board_create]")[0].replace(f'store = "{tmp}/store"', f'store = "{other}/store"').replace(f'state = "{tmp}/state"', f'state = "{other}/state"'), encoding="utf-8")
    def there(*names): (other / "store/project-record.json").write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": "active", "agents": {n: {"mandate_line": "builds"} for n in names}}}}), encoding="utf-8")
    def one_pass(run):
        there(); REC.write_bytes(before)
        rc, out, err = tool("--apply", "--run-dir", str(T / run))
        assert rc == 0, (out, err)
        return str(sorted((T / run).glob("*/undo.json"))[-1])
    def refused_undo(label, undo, name):
        kept = REC.read_bytes(); there(name.upper())
        rc, out, err = tool("--undo", undo)
        check(f"9: {label}: --undo is refused: exit 1, the agent and the board named, nothing written", rc == 1 and f"{name} is already listed on projects/dev of the board dev" in err and REC.read_bytes() == kept, (rc, out, err))
        there()
        rc, out, err = tool("--undo", undo)
        check(f"9: {label}: …and it passes once that board no longer lists it", rc == 0 and name in {n for m in recfile()["pending_agents"].values() for n in m}, (rc, out, err))
    refused_undo("the whole file, a row cleared from an archived project", one_pass("runs9a"), "home-zeta-old")
    u = one_pass("runs9b"); _pv.agent_retire(A, "home-sparrow-x")
    refused_undo("the record changed since, a folded agent retired here", u, "home-sparrow-x")
    u = one_pass("runs9c"); prj.set_mark(A, on_purpose=True, by="home-sparrow-main"); there("home-sparrow-x")
    rc, out, err = tool("--undo", u)
    check("9: an agent this board still lists comes back as pending with no refusal (the undo adds no listing)", rc == 0 and "home-sparrow-x" in recfile()["pending_agents"][A], (rc, out, err))

    print(("ok" if not fails else "FAILED") + f": project registry scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_project_scope_label():
    """Scenario test for a project's scope in its board name — fixture data, no live store, no network.

Covers: projects.scoped_name (scope, a slash, the name; a name that has the scope already is left alone; no scope leaves the name); projects.label_scope ("" for a
single-scope instance, an empty key); both Boards (render.py's text board, ui/render.py's pages) show `<scope>/<name>` for a project (`home/ledger`, `ops/ledger`,
`work/Ledger`: the same name on three scopes reads apart), `<scope>/<row>/<path below the row>` for an unnamed sub-page (`ops/hubkit/sharing/sub-host`, plain slashes) and
`<scope>/<row>/<name>` for a named one; a scope set on purpose (a mark in the id file) wins over the derived one; the Projects page links the scoped name; a single-scope
instance shows the plain name. What is stored is never touched: the page's `display-name:` line, the registry's `session` (the prefix of its agents' session names), the keys.

    tests/run-suite project_records        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="scopelabel-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    import re as _re
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = _re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/example-hub", "brain/projects", "brain/ops"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    # the same name "ledger" on three scopes, as one brain can have it; a project whose scope the session prefix gives; its unnamed and named sub-pages
    page("projects/ledger.md", "type: project\ntitle: Personal ledger\norg: home\nname: ledger\ndisplay-name: home-ledger\nstatus: active")
    page("ops/ledger.md", "type: project\ntitle: Fleet ledger\norg: home\nname: ledger\ndisplay-name: ops-ledger\nstatus: active")
    page("ops/ledger/tide-tables.md", "type: note\ntitle: Tide tables page\nname: Tide tables")
    page("projects/work-ledger.md", "type: project\ntitle: Work ledger\norg: work\nname: Ledger\ndisplay-name: work-ledger\nstatus: active")
    page("projects/hubkit.md", "type: project\ntitle: hubkit\norg: home\nname: hubkit\ndisplay-name: ops-hubkit\nstatus: active")
    page("projects/hubkit/sharing.md", "type: project\ntitle: Sharing")
    page("projects/hubkit/sharing/sub-host.md", "type: project\ntitle: Sub host")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))

    from stackshot.projects import projects as prj; from stackshot.projects import pages as p
    # ---- 1. the pure parts
    check("scoped_name: scope, a slash, the name", prj.scoped_name("ops", "ledger") == "ops/ledger" and prj.scoped_name("work", "Ledger") == "work/Ledger")
    check("scoped_name: a name that has the scope already, no scope and no name are left alone",
          prj.scoped_name("ops", "ops/ledger") == "ops/ledger" and prj.scoped_name("", "ledger") == "ledger" and prj.scoped_name("ops", "") == "")
    check("label_scope: an empty key has none", prj.label_scope("", {}, {}) == "")

    # ---- 2. the boards
    p.cmd_registry(quiet=True); R = json.loads((T / "store/projects.json").read_text())["pages"]
    from stackshot.web import render; import stackshot.web.ui.render as r2
    store = str(T / "store")
    def labels(Bd):
        bd = Bd(store)
        return bd, {k: bd.proj_label(k) for k in ("projects/ledger", "ops/ledger", "projects/work-ledger", "projects/hubkit", "projects/hubkit/sharing/sub-host", "ops/ledger/tide-tables")}
    want = {"projects/ledger": "home/ledger", "ops/ledger": "ops/ledger", "projects/work-ledger": "work/Ledger", "projects/hubkit": "ops/hubkit",
            "projects/hubkit/sharing/sub-host": "ops/hubkit/sharing/sub-host", "ops/ledger/tide-tables": "ops/ledger/Tide tables"}
    for mod, Bd in (("render.py", render.Board), ("ui/render.py", r2.Board)):
        bd, got = labels(Bd)
        check(f"{mod}: the same name on three scopes reads apart; a sub-page keeps its path or name behind the project's, with plain slashes", got == want, got)
        check(f"{mod}: proj_title is the scoped name, proj_name the bare one", bd.proj_title("projects/hubkit") == "ops/hubkit" and bd.proj_name("projects/hubkit") == "hubkit"
              and bd.proj_title("") == "no project" and bd.label_scope("projects/not-a-page") == "", (bd.proj_title("projects/hubkit"), bd.proj_title("")))
        check(f"{mod}: no label puts a space around its slashes", all(" / " not in v for v in got.values()), got)

    # ---- 3. what is stored stays
    check("the registry's name line (the prefix of the agents' session names) and the page's display-name line are as written",
          R["projects/hubkit"].get("name_line") == "ops-hubkit" and R["projects/ledger"].get("name_line") == "home-ledger" and R["ops/ledger"].get("name_line") == "ops-ledger"
          and "display-name: ops-hubkit" in (T / "brain/projects/hubkit.md").read_text(), (R["projects/hubkit"].get("name_line"), R["projects/ledger"].get("name_line")))

    # ---- 4. the Projects page, the project page and the landed scope
    bd = r2.Board(store)
    tbl = bd.projects_table()
    check("the Projects page links each project by its scoped name", all(f">{n}</a>" in tbl for n in ("home/ledger", "ops/ledger", "work/Ledger", "ops/hubkit")), re.findall(r'class="proj">(.*?)</td>', tbl)[:6])
    check("landed_scope reads the same scope the label does", bd.landed_scope("projects/hubkit")[0] == "ops" and bd.landed_scope("projects/ledger")[0] == "home", (bd.landed_scope("projects/hubkit"), bd.landed_scope("projects/ledger")))

    # ---- 5. a scope set on purpose wins over the derived one
    pid = prj.ids_by_key()["projects/ledger"]; prj.set_mark(pid, scope="work")
    check("a scope set on purpose (a mark in the id file) is the label's scope", r2.Board(store).proj_label("projects/ledger") == "work/ledger" and render.Board(store).proj_label("projects/ledger") == "work/ledger",
          r2.Board(store).proj_label("projects/ledger"))
    prj.set_mark(pid, scope=None)

    # ---- 6. a single-scope instance shows the plain name
    _scopes = prj.scopes
    prj.scopes = lambda: ["only"]
    try:
        b1, b2 = r2.Board(store), render.Board(store)
        check("an instance with one scope shows the plain names", b1.proj_label("projects/hubkit/sharing/sub-host") == "hubkit/sharing/sub-host" and b2.proj_title("ops/ledger") == "ledger"
              and b1.proj_label("ops/ledger/tide-tables") == "ledger/Tide tables", (b1.proj_label("projects/hubkit/sharing/sub-host"), b2.proj_title("ops/ledger")))
    finally: prj.scopes = _scopes

    if fails: print(f"FAILED: project scope label scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)
    print(f"ok: project scope label scenario, {len(ran)} checks")


def part_project_set_page():
    """Scenario test for `project.py set-page` (project_verbs.set_page, tools/project.py): point an EXISTING project's entry at a page key. Fixture data in a scratch folder that holds a throwaway git
repository (the store is a folder inside it, as the board's data repository has it); the page store is the plain markdown folder of the scratch config: no live record, no network, no server process,
HOME and git's own config pointed into the scratch folder.

Covers: a project with no page gets the pointer (by name, by id) and the id row, and nothing else in the record changes; a dry run shows the change and writes nothing (record bytes, undo folder);
the page is neither made nor touched (the brain folder is the same before and after); the same key again changes nothing; `mirror` finds the page afterwards (state none before, written after);
another page already there is a 409 until --replace, which keeps the old key as a former key; every refusal (empty key, link, a key outside the page dirs, a key below a page, a sub-page named as the
project, no such project, a page another project has, a former page of another project, an id row another id holds) with the record unchanged; the undo file takes the change back
(`restore --undo`), and `restore` from the git revision before it puts the entry back without a page; the CLI in a subprocess on a COPY of the store (--store, --state): a dry run, the apply, --help; and
that nothing outside the scratch folder was read or written.

    tests/run-suite project_records        -> exit 0 / 1"""
    import json, logging, os, pathlib, re, shutil, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch
    tmp = _scratch.mkdtemp(prefix="prjsetpage-"); T = pathlib.Path(tmp)
    import _instance
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", f"{tmp}/repo"), ("store", f"{tmp}/repo/board-data"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    HOME = T / "home"; HOME.mkdir()
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(HOME), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                      GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    for k in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID"):
        os.environ.pop(k, None)
    for d in ("repo/board-data", "state", "brain/projects", "brain/ops", "secrets", "runs"):
        (T / d).mkdir(parents=True)
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import config as cfg
    from stackshot.projects import projects as prj, project_registry as pr, project_verbs as pv
    from stackshot.router import page_debt
    REPO = T / "repo"; REC = REPO / "board-data" / "project-record.json"; BRAIN = T / "brain"
    check("setup: the record and the lock are inside the scratch folder (never the live board)", str(prj.record_path()) == str(REC) and str(cfg.state("project-record.lock")).startswith(tmp), (prj.record_path(), cfg.state("project-record.lock")))

    def git(*args):
        r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, env=dict(os.environ))
        assert r.returncode == 0, (args, r.stderr)
        return r.stdout.strip()
    git("init", "-q", "-b", "main")
    def pid(n): return "prj_" + format(n, "08x")   # built at run time: no id-shaped literal sits in this file
    A, B, C, S, Q = (pid(0xb00 + n) for n in range(1, 6))
    def ent(name, page=None, **more):
        e = {"name": name, "title": name.title(), "type": "project", "scope": "home", "status": "active", "hub": "", "former_keys": [], "former_names": [], "made": {"at": "2026-11-07T17:13:52Z", "by": "migration", "how": "migrated"}}
        if page: e["page"] = page
        e.update(more); return e
    def put(ents, ids, commit=None):
        d = {"schema": 1, "ids": ids, "pending_agents": {}, "marks": {}, "extra": {pr.SECTION: ents, pr.VERSION: pr.SCHEMA}}
        prj._write(d)
        if commit:
            git("add", "-A"); git("commit", "-q", "-m", commit)
            return git("rev-parse", "HEAD")
    def rec(): return json.loads(REC.read_text(encoding="utf-8"))
    def ents_now(): return rec().get("projects", {})
    def e_of(p): return ents_now()[p]
    def page(rel, name):
        q = BRAIN / (rel + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text(f"---\ntype: project\ntitle: {name.title()}\nstatus: active\n---\n\n# {name}\n", encoding="utf-8")
    def tree():
        return {str(p.relative_to(BRAIN)): p.read_bytes() for p in sorted(BRAIN.rglob("*")) if p.is_file()}

    # the fixture: alpha has a page, beta has none, gamma has a page and a former one; a sub-page row of alpha; the page projects/spare exists and nobody points at it
    page("projects/alpha", "home-alpha"); page("projects/spare", "home-beta"); page("projects/gamma", "home-gamma"); page("ops/beta-notes", "home-beta"); page("projects/alpha/sub", "sub")
    R1 = put({A: ent("home-alpha", "projects/alpha"), B: ent("home-beta"), C: ent("home-gamma", "projects/gamma", former_keys=["projects/gamma-old"]), Q: ent("home-quill")},
             {A: "projects/alpha", C: "projects/gamma", S: "projects/alpha/sub", Q: "projects/reserved"}, commit="r1")
    IO = page_debt.PlainIO()
    UNDO_ROOT = HOME / ".local/share/stackshot-runs/project-restore"
    RUNS = T / "runs"
    before = REC.read_bytes(); pages0 = tree()

    # ---- 1. a dry run writes nothing
    res = pv.set_page("home-beta", "projects/spare", dry=True, by="tester", run_dir=RUNS)
    check("dry run: says what changes (old none, new the key), changed and dry, the entry shows the pointer", res["dry"] and res["changed"] and res["old"] == "" and res["new"] == "projects/spare" and res["entry"]["page"] == "projects/spare" and "dry run" in res["lines"][0], res)
    check("dry run: the record file is byte for byte as it was, no undo file, no page change", REC.read_bytes() == before and not any(RUNS.iterdir()) and not UNDO_ROOT.exists() and tree() == pages0, None)
    check("mirror before: a project with no pointer answers state none", pv.mirror(B, IO)["state"] == "none", None)

    # ---- 2. the apply
    res = pv.set_page("home-beta", "projects/spare", by="tester", run_dir=RUNS, io=IO)
    now = e_of(B)
    check("apply: the entry's page is the key, the id table has the row, status and name stay", res["changed"] and not res["dry"] and now["page"] == "projects/spare" and rec()["ids"][B] == "projects/spare" and now["name"] == "home-beta" and now["status"] == "active", now)
    check("apply: nothing else changed (the other entries and rows are as they were)", {k: v for k, v in ents_now().items() if k != B} == {k: v for k, v in json.loads(before)["projects"].items() if k != B}
          and {k: v for k, v in rec()["ids"].items() if k != B} == json.loads(before)["ids"], None)
    check("apply: no page was made, copied, moved or written", tree() == pages0, None)
    check("apply: an undo file was kept in the folder asked for, named in the answer", res["undo"] and res["undo"].startswith(str(RUNS)) and pathlib.Path(res["undo"]).is_file() and not UNDO_ROOT.exists(), res["undo"])
    check("apply: a project with a pointer is found by its page key and its name", pv.pid_of("projects/spare") == B and pv.pid_of("home-beta") == B, None)
    git("add", "-A"); git("commit", "-q", "-m", "r2")
    m = pv.mirror(B, IO)
    check("mirror after: finds the page and writes the display-name line the record says", m["state"] in ("written", "unchanged") and m["key"] == "projects/spare" and "display-name: home-beta" in (BRAIN / "projects/spare.md").read_text(), m)

    # ---- 3. the same key again
    b2 = REC.read_bytes()
    res = pv.set_page(B, "projects/spare", run_dir=RUNS)
    check("the same key again: changed false, nothing written, no second undo file", not res["changed"] and "already" in res["lines"][0] and REC.read_bytes() == b2 and len(list(RUNS.iterdir())) == 1, res)

    # ---- 4. refusals leave the record as it is
    def refused(name, status, *args, **kw):
        b = REC.read_bytes(); n = len(list(RUNS.iterdir()))
        try:
            pv.set_page(*args, run_dir=RUNS, **kw); got = None
        except pv.VerbError as e:
            got = e
        check(f"refused: {name}", got is not None and got.status == status and REC.read_bytes() == b and len(list(RUNS.iterdir())) == n, (got and (got.status, got.message)))
    refused("an empty key (400)", 400, "home-gamma", "")
    refused("a blank key (400)", 400, "home-gamma", "  / ")
    refused("a link (400)", 400, "home-gamma", "https://example.com/page")
    refused("a key outside the board's page dirs (400)", 400, "home-gamma", "elsewhere/page")
    refused("a bare slug with no dir (400)", 400, "home-gamma", "spare")
    refused("a key below another page (400)", 400, "home-gamma", "projects/alpha/deeper")
    refused("a sub-page's key as the project (400)", 400, "projects/alpha/sub", "projects/new-page")
    refused("no such project (404)", 404, "nobody", "projects/new-page")
    refused("another page already there, no --replace (409)", 409, "home-gamma", "projects/new-page")
    refused("a page another project has (409)", 409, "home-gamma", "projects/alpha", replace=True)
    refused("a former page of another project (409)", 409, "home-alpha", "projects/gamma-old", replace=True)
    refused("a page the id table holds for another id (409)", 409, "home-alpha", "projects/reserved", replace=True)
    refused("a `.` segment (400)", 400, "home-gamma", "projects/.")
    refused("a `..` segment (400)", 400, "home-gamma", "projects/..")
    refused("a backslash (400)", 400, "home-gamma", "projects/new\\page")
    refused("a NUL character (400)", 400, "home-gamma", "projects/new\x00page")
    refused("a control character (400)", 400, "home-gamma", "projects/new\x07page")
    refused("a case variant of another project's page (409)", 409, "home-gamma", "projects/Alpha", replace=True)
    refused("a case variant of a former page of another project (409)", 409, "home-alpha", "projects/Gamma-Old", replace=True)
    refused("a case variant of an id table key of another id (409)", 409, "home-alpha", "projects/RESERVED", replace=True)
    try: pv.set_page("home-gamma", "projects/new-page")
    except pv.VerbError as e: msg = e.message
    check("refused: the 409 names the page the project has and the flag that replaces it", "projects/gamma" in msg and "--replace" in msg, msg)

    # ---- 5. --replace keeps the old key as a former key
    page("projects/gamma2", "home-gamma")
    res = pv.set_page("home-gamma", "projects/gamma2", replace=True, by="tester", run_dir=RUNS)
    g = e_of(C)
    check("--replace: the pointer is the new key, the old key a former key (the earlier one kept), the id row follows", g["page"] == "projects/gamma2" and g["former_keys"] == ["projects/gamma-old", "projects/gamma"] and rec()["ids"][C] == "projects/gamma2" and res["old"] == "projects/gamma", g)
    check("--replace: the old page was not touched or moved", tree()["projects/gamma.md"] == pages0["projects/gamma.md"] and pv.pid_of("projects/gamma") == C, None)
    res = pv.set_page("projects/gamma2", "projects/gamma", replace=True, run_dir=RUNS)
    check("--replace back to a former key of its own: allowed, and the key leaves former_keys", e_of(C)["page"] == "projects/gamma" and "projects/gamma" not in e_of(C)["former_keys"] and "projects/gamma2" in e_of(C)["former_keys"], e_of(C))

    # ---- 6. undo and restore
    git("add", "-A"); git("commit", "-q", "-m", "r3"); R3 = git("rev-parse", "HEAD")
    res = pv.set_page("home-beta", "ops/beta-notes", replace=True, run_dir=RUNS)
    und = res["undo"]
    check("replace by id/name: beta now points at the other page", e_of(B)["page"] == "ops/beta-notes" and "projects/spare" in e_of(B)["former_keys"], e_of(B))
    dry = pv.restore_undo(und, apply=False)
    check("restore --undo, a dry run: changes nothing", e_of(B)["page"] == "ops/beta-notes", dry)
    pv.restore_undo(und, apply=True)
    check("restore --undo --apply: beta points at projects/spare again", e_of(B)["page"] == "projects/spare" and "projects/spare" not in e_of(B)["former_keys"], e_of(B))
    b3 = REC.read_bytes()
    r = pv.restore(B, rev=R1, apply=False)
    check("restore from the git revision before set-page, a dry run: writes nothing", REC.read_bytes() == b3, r)
    r = pv.restore(B, rev=R1, apply=True, run_dir=str(RUNS))
    check("restore from the revision before set-page --apply: the entry is back without a page", "page" not in e_of(B), e_of(B))
    check("restore: the other projects keep what they have (gamma's pointer, alpha's)", e_of(C)["page"] == "projects/gamma" and e_of(A)["page"] == "projects/alpha", None)
    res = pv.set_page("home-beta", "projects/spare", run_dir=RUNS)
    check("set-page again after the restore: the pointer is back", e_of(B)["page"] == "projects/spare", None)

    # ---- 7. the CLI in a subprocess, on a copy of the store
    COPY = T / "copy-store"; shutil.copytree(REPO / "board-data", COPY); STATE2 = T / "state2"; STATE2.mkdir()
    copy_rec = COPY / "project-record.json"
    def cli(*args):
        r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", *args], capture_output=True, text=True, env=dict(os.environ), cwd=str(T))
        return r.returncode, r.stdout, r.stderr
    orig = REC.read_bytes()
    # put the copy back to the state with no page for beta, so the CLI has something to set
    d = json.loads(copy_rec.read_text()); d["projects"][B].pop("page"); d["ids"].pop(B, None); copy_rec.write_text(json.dumps(d, indent=1))
    cb = copy_rec.read_bytes()
    cargs = ["--store", str(COPY), "--state", str(STATE2), "--by", "cli-test"]
    rc, out, err = cli(*cargs, "--dry-run", "set-page", "home-beta", "--page", "projects/spare", "--run-dir", str(T / "cli-runs"))
    check("cli: a dry run exits 0, says dry run and the change, and writes nothing", rc == 0 and out.startswith("dry run: page of") and "projects/spare" in out and copy_rec.read_bytes() == cb and REC.read_bytes() == orig and not (T / "cli-runs").exists(), (rc, out, err))
    rc, out, err = cli(*cargs, "--json", "--dry-run", "set-page", "home-beta", "--page", "projects/spare")
    j = json.loads(out) if rc == 0 else {}
    check("cli: --json carries the answer", rc == 0 and j.get("dry") is True and j.get("new") == "projects/spare" and j["entry"]["page"] == "projects/spare", (rc, out, err))
    rc, out, err = cli(*cargs, "set-page", "home-beta", "--page", "projects/spare", "--run-dir", str(T / "cli-runs"))
    cd = json.loads(copy_rec.read_text())
    check("cli: the apply exits 0 and writes the copy (page and id row), keeps an undo file, and the scratch store's own record is untouched", rc == 0 and cd["projects"][B]["page"] == "projects/spare" and cd["ids"][B] == "projects/spare"
          and "undo file" in out and (T / "cli-runs").is_dir() and REC.read_bytes() == orig, (rc, out, err))
    rc, out, err = cli(*cargs, "set-page", "home-gamma", "--page", "projects/alpha")
    check("cli: a refusal exits 1 with the status and reason on stderr, nothing written", rc == 1 and "[409]" in err and json.loads(copy_rec.read_text()) == cd, (rc, out, err))
    rc, out, err = cli(*cargs, "set-page", "home-gamma", "--page", "")
    check("cli: an empty key exits 1 with a 400", rc == 1 and "[400]" in err, (rc, out, err))
    rc, out, err = cli(*cargs, "set-page", "home-gamma")
    check("cli: no --page is a usage error (exit 2)", rc == 2, (rc, out, err))
    rc, out, err = cli("set-page", "-h")
    check("cli: -h names the flags", rc == 0 and "--page" in out and "--replace" in out, out)
    rc, out, err = cli("-h")
    check("cli: the top-level help lists the verb", "set-page" in out, out[:300])

    # ---- 8. nothing outside the scratch folder
    stray = [p for p in pathlib.Path("/home").glob("*/.local/share/stackshot-runs/project-restore/*") if p.stat().st_mtime > os.stat(tmp).st_ctime]
    check("no undo folder was made in any real home's stackshot-runs during this run", not stray and not UNDO_ROOT.exists(), stray)

    # ---- 9. an id row with no project entry (an orphan) does not hold the page; a row with an entry still does
    O, K = pid(0xc01), pid(0xc02)
    put({A: ent("home-alpha", "projects/alpha"), B: ent("home-beta"), K: ent("home-keep", "projects/keeper")},
        {A: "projects/alpha", O: "projects/orphaned", K: "projects/keeper"})
    d9 = rec(); d9["marks"] = {O: {"keeper": "x"}}; d9["pending_agents"] = {O: {"home-echo-engineer": {"mandate_line": "m", "front": False, "role": "engineer"}}}; REC.write_text(json.dumps(d9, indent=1), encoding="utf-8")
    b9 = REC.read_bytes()
    res = pv.set_page("home-beta", "projects/orphaned", dry=True, run_dir=RUNS)
    check("orphan row, dry run: takes the page, names the dropped row in the answer, warning and lines, writes nothing",
          res["dry"] and res["changed"] and res.get("dropped_id_row") == O and O in res.get("warning", "") and any(O in l for l in res["lines"]) and res["entry"]["page"] == "projects/orphaned" and REC.read_bytes() == b9, res)
    res = pv.set_page("home-beta", "projects/orphaned", run_dir=RUNS)
    r9 = rec()
    check("orphan row, apply: the row (and its marks and pending agents) is gone, the project has the page and its own row",
          res["dropped_id_row"] == O and O not in r9["ids"] and O not in r9.get("marks", {}) and O not in r9.get("pending_agents", {}) and r9["ids"][B] == "projects/orphaned" and e_of(B)["page"] == "projects/orphaned", (res, r9))
    check("orphan row, apply: the other rows and entries are as they were", r9["ids"][A] == "projects/alpha" and r9["ids"][K] == "projects/keeper" and e_of(K)["page"] == "projects/keeper", r9)
    res = pv.set_page("home-beta", "projects/orphaned", run_dir=RUNS)
    check("orphan row, again: nothing more to change, no dropped row", not res["changed"] and "dropped_id_row" not in res, res)
    refused("a row whose id HAS an entry still holds the page (409)", 409, "home-beta", "projects/keeper", replace=True)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "project_records", [("project_activity", part_project_activity, []), ("project_registry", part_project_registry, []), ("project_scope_label", part_project_scope_label, []), ("project_set_page", part_project_set_page, [])])
