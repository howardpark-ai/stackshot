"""The client's inline read and item read.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite client_reads  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_inline_read():
    # was tests/client_inline_read_scenario.py
    """Scenario test for `GET /client/canvases/{n}` of the client API: the current page of one canvas for a client caller (the item view draws it inline), read only — fixture data, no live store, no network.

Covers: a canvas with a current page answers `{number, title, html}` with the page as the raw address serves it (the stored markup, the base theme added where the page needs it, byte for byte what `/canvas/<n>/raw` gives
with no theme); the newest page, not an older version; a number that is no canvas number (zero, a word, a negative one, one with a letter), a canvas the store lacks and one with no current page yet are 404 with a JSON error;
a record that is not a canvas record is 500 with a JSON error and no traceback; a page that is not UTF-8 reads with U+FFFD; no token, a wrong token, the token in the query string, a Basic credential and a bare Authorization value are
401 and tell nothing of the canvas; a machine's token and a live pass of an approved key are 200, a pass that was never given is 401; a POST is not a write; the answer is no-store JSON, made in a worker thread; a read-only standby
serves it.

    tests/run-suite client_reads        -> exit 0 / 1"""
    import hashlib, json, logging, os, pathlib, re, sys, threading, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientcanvasread-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "brain/projects", "state/canvas"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    now0 = time.time()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)

    from stackshot.core import readonly as _ro
    from stackshot.fleet import client
    from stackshot.service import caller_pass as _cp
    from stackshot.web import server
    from stackshot.web.routes import client_api as _rt_client

    OLD = b"<!doctype html><html><body><p>the old page</p></body></html>"
    NEW = "<!doctype html><html><head><title>t</title></head><body><p>the new page, with a <a href=\"https://example.test/x\">link</a> and a dot ·</p></body></html>".encode("utf-8")
    BAD = b"<!doctype html><html><body><p>bad byte \xff here</p></body></html>"
    def canvas(n, title, pages=None, current=True, record=None):
        """a canvas record with `pages` (bytes, oldest first); the last is the current page when `current`"""
        d = T / "state/canvas" / str(n); d.mkdir(parents=True)
        if record is not None:
            (d / "canvas.json").write_text(record); return
        entries = []
        for i, data in enumerate(pages or []):
            sha = hashlib.sha256(data).hexdigest(); (d / f"{sha}.html").write_bytes(data)
            entries.append({"id": f"20261203T0{i}0000.000000Z", "sha256": sha, "bytes": len(data), "modified": now0 - 100 + i, "session": "alpha-main"})
        cur = ({"sha256": entries[-1]["sha256"], "bytes": entries[-1]["bytes"], "modified": entries[-1]["modified"], "session": "alpha-main"} if entries and current else None)
        (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": title, "item": "a1", "current": cur, "versions": entries}))
    canvas(7, "the view", [OLD, NEW]); canvas(8, "no page yet", [], current=False); canvas(9, "raw bytes", [BAD]); canvas(10, "x", record="not a record")

    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    from starlette.testclient import TestClient
    seen_threads = []; _real = _rt_client._rt_canvas.client_payload
    def spy(n, locale="en"):
        seen_threads.append(threading.current_thread().name); return _real(n, locale)
    _rt_client._rt_canvas.client_payload = spy
    app = server.mcp.http_app()
    try:
        with TestClient(app) as web:
            got = lambda n, h=None: web.get(f"/client/canvases/{n}", headers=H if h is None else h)
            c7, c8, c9, c10, c99 = got(7), got(8), got(9), got(10), got(99)
            junk = [got(x) for x in ("0", "abc", "-3", "7a", "07x", "12345678901")]
            r0 = got(7, {}); r1 = got(7, {"Authorization": "Bearer " + "x" * 43})
            r2 = web.get("/client/canvases/7", params={"token": tok}); r3 = got(7, {"Authorization": "Basic " + tok}); r4 = got(7, {"Authorization": tok})
            PASS = _cp.PASS_PREFIX + "p" * 43
            never = got(7, {"Authorization": "Bearer " + PASS})
            _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
            _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
            try: rp = got(7, {"Authorization": "Bearer " + PASS})
            finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
            wr = web.post("/client/canvases/7", headers=H, json={})
            raw7 = web.get("/canvas/7/raw")
            _ro._reload_for_test(True)
            try: sb = got(7)
            finally: _ro._reload_for_test(False)
    finally: _rt_client._rt_canvas.client_payload = _real

    j7 = c7.json()
    check("a canvas with a current page: 200 and exactly {number, title, html}", c7.status_code == 200 and sorted(j7) == ["html", "number", "title"] and j7["number"] == 7 and j7["title"] == "the view", (c7.status_code, list(j7)))
    check("html is the newest page, not an older version", "the new page" in j7["html"] and "the old page" not in j7["html"], j7["html"][:200])
    check("html keeps the page's own markup, a link and a non-ASCII character whole", 'href="https://example.test/x"' in j7["html"] and "·" in j7["html"], j7["html"][:300])
    check("html is what the raw address serves for the same canvas with no theme", raw7.status_code == 200 and raw7.text == j7["html"], (raw7.status_code, raw7.text[:100], j7["html"][:100]))
    check("a canvas with no current page is 404 with a JSON error", c8.status_code == 404 and "error" in c8.json(), (c8.status_code, c8.text[:100]))
    check("a canvas the store lacks is 404 with a JSON error", c99.status_code == 404 and "error" in c99.json(), (c99.status_code, c99.text[:100]))
    check("a number that is no canvas number is 404 with a JSON error and no traceback", all(x.status_code == 404 and "error" in x.json() for x in junk) and "Traceback" not in "".join(x.text for x in junk), [(x.status_code, x.text[:60]) for x in junk])
    check("a record that is no canvas record is 500 with a JSON error and no traceback", c10.status_code == 500 and "error" in c10.json() and "Traceback" not in c10.text, (c10.status_code, c10.text[:120]))
    check("a page that is not UTF-8 reads with U+FFFD for the bad byte", c9.status_code == 200 and "bad byte � here" in c9.json()["html"], (c9.status_code, c9.text[:200]))
    check("http: no token, a wrong token, the token in the query string, a Basic credential and a bare Authorization value are 401 and tell nothing of the canvas",
          [x.status_code for x in (r0, r1, r2, r3, r4)] == [401] * 5 and not any("the view" in x.text or "new page" in x.text for x in (r0, r1, r2, r3, r4)), [x.status_code for x in (r0, r1, r2, r3, r4)])
    check("http: a pass that was never given is 401", never.status_code == 401, never.status_code)
    check("http: a live pass of an approved key reads the canvas as the machine's token does", rp.status_code == 200 and rp.json() == j7, (rp.status_code, rp.text[:100]))
    check("http: the route reads only: a POST to it is not a write", wr.status_code in (404, 405), wr.status_code)
    check("http: no-store JSON, answered in a worker thread (it reads the store)", c7.headers["cache-control"] == "no-store" and c7.headers["content-type"].startswith("application/json")
          and seen_threads and all("worker" in t.lower() or "anyio" in t.lower() for t in seen_threads), (c7.headers, seen_threads))
    check("http: a read-only standby serves it", sb is not None and sb.status_code == 200 and sb.json() == j7, (None if sb is None else (sb.status_code, sb.text[:200])))

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": client inline read scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


def part_item_read():
    # was tests/client_item_read_scenario.py
    """Scenario test for `GET /client/items/{key}` of the client API: one item for a signed-in client caller (a chat strip), read only — fixture data, no live store, no network.

Covers: the fields (key, title, state, mover, needs, ask, ask_ref, step, brief, description, canvases, updated) of a decision item, of the owner's step item, of an item an agent moves and of a closed item; brief and description
come back as stored (a markdown link and an id stay in the text); canvases lists every canvas shown with the item, lowest number first, with the board's address in each url (the path alone when the instance has none);
no answer field is in the answer; the key as a store id in either case reads the same item; a key that names no item and a key that is no id are 404; no token, a wrong token, the token in the
query string, a Basic credential and a bare Authorization value are 401, as for `your-move`; a machine's token and a live pass of an approved key are 200, a pass that was never given is 401, and a pass opens no
other read; the answer is no-store JSON, made in a worker thread; a read-only standby serves it; the same item as `your-move` lists it carries the same ask, title and updated time.

    tests/run-suite client_reads        -> exit 0 / 1"""
    import contextlib, io, json, os, re, sys, pathlib, logging, time, threading
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientitemread-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml, n = re.subn(r'(?m)^session_links = ""', f'session_links = "{tmp}/links"', toml); assert n == 1
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "links/a", "brain/projects", "state/canvas"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    SESS = {"alpha-main": "00000000-0000-4000-8000-000000000001", "alpha-builder": "00000000-0000-4000-8000-000000000002"}
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in SESS.items()}))
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-11-20T00:00:00Z", "sessions": {u: {
        "id": u, "name": n, "aliases": [], "project": "", "state": "live", "created": "2026-11-01T00:00:00Z",
        "transcripts": [{"id": u, "machine": "a", "at": "2026-11-01T00:00:00Z", "why": "start"}]} for n, u in SESS.items()}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "alpha-main", "status": "active", "board": [], "board_open": 0,
        "agents": {"alpha-main": "the main", "alpha-builder": "the builder"}, "back_agents": {"alpha-builder": "the builder"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: alpha-main\nagents:\n  alpha-main: the main\n  background:\n    alpha-builder: the builder\n---\n\n# Alpha\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    now0 = time.time(); DAY = 86400.0
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)

    from stackshot.core import instance as _inst

    from stackshot.core import members as _own_members
    from stackshot.core import readonly as _ro
    from stackshot.fleet import client
    from stackshot.github import ghsync as _gh
    from stackshot.service import caller_pass as _cp
    from stackshot.service import client_reads as cr
    from stackshot.web import server
    from stackshot.web.routes import client_api as _rt_client

    OWNER = _own_members.first_name()
    ASK = "Decide: take the cheaper plan? · Recommend: yes · Stakes: low · By: Mon"
    BRIEF = "Why: see [the page](https://example.test/p) and a7.\nRecommend: yes."
    DESC = "- A thing, see [it](https://example.test/x)\n- Related to a7"
    UPDATED = now0 - 3 * DAY
    def put(i, status="open", subject=None, **meta):
        rec = {"id": str(i), "subject": subject or f"[home] item {i}", "description": meta.pop("description", DESC), "status": status, "updated": UPDATED,
               "metadata": {"project": "projects/alpha", **meta}}
        (T / f"store/a/{i}.json").write_text(json.dumps(rec, ensure_ascii=False))
    put(1, subject="[home] a decision with its ask", needs=["decision"], ask=ASK, then="alpha-builder", brief=BRIEF, step="Oliver: pick one",
        options=[{"label": "Approve", "line": "Take it.", "recommended": True}, {"label": "Decline", "line": "Leave it.", "recommended": False}],
        answers=[{"ts": now0 - DAY, "kind": "comment", "text": "a private answer text", "via": "board"}])
    put(2, subject="[home] a step of the owner's", mover=OWNER, state="your-step", step="Oliver: open the preview and look at the header")
    put(3, subject="[home] a session moves it", mover="alpha-builder", description="plain")
    put(4, status="completed", subject="[home] closed", mover=OWNER, outcome="done", step="Oliver: gone")
    put(5, subject="[home] no description", mover="alpha-builder", description="")
    def canvas(n, title, item, current=True):
        d = T / "state/canvas" / str(n); d.mkdir(parents=True)
        page = {"sha256": "a" * 64, "bytes": 1, "modified": now0, "session": "alpha-main"}
        (d / "canvas.json").write_text(json.dumps({"schema": 1, "number": n, "title": title, "item": item, "current": page if current else None, "versions": []}))
    canvas(12, "second view", "a3"); canvas(7, "first view", "a3"); canvas(9, "another item's", "a1"); canvas(15, "no page yet", "a3", current=False)

    BASE0 = _inst.BOARD_URL.rstrip("/")
    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    from starlette.testclient import TestClient
    seen_threads = []; _real = _rt_client._client_item.payload
    def spy(key, locale="en"):
        seen_threads.append(threading.current_thread().name); return _real(key, locale)
    _rt_client._client_item.payload = spy
    app = server.mcp.http_app()
    FIELDS = ["key", "title", "state", "mover", "needs", "ask", "ask_ref", "step", "brief", "description", "options", "work", "answers", "timeline", "canvases", "updated"]
    try:
        with TestClient(app) as web:
            got = lambda key, h=None: web.get(f"/client/items/{key}", headers=H if h is None else h)
            a1, a2, a3, a4, a5 = (got(f"a{n}") for n in (1, 2, 3, 4, 5))
            by_n, by_gid = got("A1"), got("a1")
            miss, miss2, junk = got("a999"), got("board%23999"), got("not%20an%20id%3B%20x")
            r0 = got("a1", {}); r1 = got("a1", {"Authorization": "Bearer " + "x" * 43})
            r2 = web.get("/client/items/a1", params={"token": tok}); r3 = got("a1", {"Authorization": "Basic " + tok}); r4 = got("a1", {"Authorization": tok})
            miss_open = got("a999", {})
            PASS = _cp.PASS_PREFIX + "p" * 43
            import hashlib
            never = got("a1", {"Authorization": "Bearer " + PASS})            # a pass that was never given
            _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
            _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
            try:
                live = _cp.pass_machine("Bearer " + PASS)
                rp = got("a1", {"Authorization": "Bearer " + PASS}); rp_who = web.get("/client/whoami", headers={"Authorization": "Bearer " + PASS})
                rp_miss = got("a999", {"Authorization": "Bearer " + PASS})
            finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
            wr = web.post("/client/items/a1", headers=H, json={})
            _inst.BOARD_URL = ""
            try: bare = got("a3").json()
            finally: _inst.BOARD_URL = BASE0
            from stackshot.web import ui as _ui
            _inst.BOARD_URL = "https://x.example/demo-board"; _ui.PREFIX = "/demo-board"      # a board served under its name: the url carries the name once
            try: named = got("a3").json()
            finally: _inst.BOARD_URL = BASE0; _ui.PREFIX = ""
            _inst.BOARD_URL = "https://x.example"
            try: host_only = got("a3").json()
            finally: _inst.BOARD_URL = BASE0
            ym = {x["shown"]: x for x in json.loads(cr._client_get("your-move", {})[2])["items"]}
            _ro._reload_for_test(True)
            try: sb = got("a1")
            finally: _ro._reload_for_test(False)
    finally: _rt_client._client_item.payload = _real
    j1, j2, j3, j4, j5 = (x.json() for x in (a1, a2, a3, a4, a5))
    check("a decision item: every field, in this order, and nothing else", list(j1) == FIELDS, list(j1))
    check("a decision item: key, title without its prefix, state, mover, needs, ask and step",
          (j1["key"], j1["title"], j1["state"], j1["mover"], j1["needs"], j1["ask"], j1["step"]) == (_gh.shown("a1"), "a decision with its ask", "your-move", OWNER, ["decision"], ASK, "Oliver: pick one"), j1)
    check("brief and description are the stored text: the markdown link and the id stay, no HTML", j1["brief"] == BRIEF and j1["description"] == DESC and "<" not in j1["brief"] + j1["description"], j1)
    check("options and answers are carried as stored: label and line, the answer's text, no more", j1["options"] == [{"label": "Approve", "line": "Take it."}, {"label": "Decline", "line": "Leave it."}] and [x["text"] for x in j1["answers"]] == ["a private answer text"] and j1["work"] == [] and j1["timeline"] == [], j1)
    check("the owner's step: state your-move, mover the owner, no ask, the step as stored, no needs", (j2["state"], j2["mover"], j2["needs"], j2["ask"], j2["step"]) == ("your-move", OWNER, [], "", "Oliver: open the preview and look at the header"), j2)
    check("an item an agent moves: state agents, the agent as mover", (j3["state"], j3["mover"], j3["step"], j3["ask"]) == ("agents", "alpha-builder", "", ""), j3)
    check("a closed item: state closed, no mover, no needs, no ask, no step", (j4["state"], j4["mover"], j4["needs"], j4["ask"], j4["step"]) == ("closed", "", [], "", ""), j4)
    check("an item with no description or brief: empty strings, an empty canvases list", (j5["description"], j5["brief"], j5["canvases"]) == ("", "", []), j5)
    check("canvases: every canvas with a page shown with the item, lowest number first, {number, title, url}; none of another item's, none without a page",
          j3["canvases"] == [{"number": 7, "title": "first view", "url": BASE0 + "/canvas/7"}, {"number": 12, "title": "second view", "url": BASE0 + "/canvas/12"}] and [c["number"] for c in j1["canvases"]] == [9], (j3["canvases"], j1["canvases"]))
    check("canvases: the url is the path alone when the instance has no board address", [c["url"] for c in bare["canvases"]] == ["/canvas/7", "/canvas/12"], bare["canvases"])
    check("canvases: on a board under its name the url is the board's address + /canvas/<n>, the name once",
          [c["url"] for c in named["canvases"]] == ["https://x.example/demo-board/canvas/7", "https://x.example/demo-board/canvas/12"] and all(c["url"].count("/demo-board/") == 1 for c in named["canvases"]), named["canvases"])
    check("canvases: on a board with no name in its address the url is the host + /canvas/<n>", [c["url"] for c in host_only["canvases"]] == ["https://x.example/canvas/7", "https://x.example/canvas/12"], host_only["canvases"])
    check("updated is the item's last write in epoch seconds", j1["updated"] == UPDATED, j1["updated"])
    check("the same item as your-move lists it: the same title, ask and updated time", j1["key"] in ym and ym[j1["key"]]["subject"] == j1["title"] and ym[j1["key"]]["ask"] == j1["ask"] and ym[j1["key"]]["updated"] == j1["updated"], (ym.get(j1["key"]), j1))
    check("the key reads the same in either case", by_n.json() == by_gid.json() == j1, [x.status_code for x in (by_n, by_gid)])
    check("a key that names no item is 404, and one that is no id is 404 too, with a JSON error and no traceback",
          [x.status_code for x in (miss, miss2, junk)] == [404] * 3 and "error" in miss.json() and "Traceback" not in miss.text + junk.text, [(x.status_code, x.text[:80]) for x in (miss, miss2, junk)])
    check("http: no token, a wrong token, the token in the query string, a Basic credential and a bare Authorization value are 401 and tell nothing of the item",
          [x.status_code for x in (r0, r1, r2, r3, r4)] == [401] * 5 and not any("decision" in x.text or "title" in x.text for x in (r0, r1, r2, r3, r4)), [x.status_code for x in (r0, r1, r2, r3, r4)])
    check("http: with no token a missing key is 401 as well (no item is told apart from another)", miss_open.status_code == 401, miss_open.status_code)
    check("http: a pass that was never given is 401", never.status_code == 401, never.status_code)
    check("http: a live pass of an approved key reads the item (the machine's own answer), a missing key is 404 with it, and the pass opens no other read (whoami is 401)",
          live.startswith(_cp.MACHINE_PREFIX) and rp.status_code == 200 and rp.json() == j1 and rp_miss.status_code == 404 and rp_who.status_code == 401, (live, rp.status_code, rp_miss.status_code, rp_who.status_code))
    check("http: the item route reads only: a POST to it is not an answer", wr.status_code in (404, 405), wr.status_code)
    check("http: no-store JSON, answered in a worker thread (it reads the store)", a1.headers["cache-control"] == "no-store" and a1.headers["content-type"].startswith("application/json")
          and seen_threads and all("worker" in t.lower() or "anyio" in t.lower() for t in seen_threads), (a1.headers, seen_threads))
    check("http: a read-only standby serves it", sb.status_code == 200 and sb.json() == j1, (sb.status_code, sb.text[:300]))

    import shutil; shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": client item read scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


_parts.main(__file__, "client_reads", [("inline_read", part_inline_read, []), ("item_read", part_item_read, [])])
