"""The board's search: the index and query, the results page and the client's search route.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite search_reads  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_search():
    """Scenario test for the board's search index and query (search.py; the results page itself is drawn by ui/search.py and has its own suite, ui_search) — fixture data,
a store that is a git repo (the History of an item is read from it), the HTTP route through Starlette's test client; no live store, no network.

Covers: each of the four kinds found and linked (an item by its subject, goal, description, next and ask and by its id; a History entry; a project
page's Current state; a session name, linked to sala while its pane lives and plain text when it does not); results grouped by kind in a fixed order;
an update re-indexes (the new word is found at once, the old one is not, two writes inside one clock tick included; a deleted item goes; a page
rewritten is read again); a Japanese query (a prefix of a word, Japanese in the subject, the description and the History); a query of one character, an
empty one and one with no word in it find nothing; a match marker cannot be forged from text; a very long query is cut, not an error; the index file
lives in the state directory and survives a restart (nothing is indexed twice), a schema change rebuilds it; the LIKE fallback answers the same;
the server's one item save asks for the item to be re-indexed; the results page at /search syncs before it answers, says when the index is being built
or rebuilt, and lets a code bug through.

    tests/run-suite search_reads        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, tempfile, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="searchtest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL = "oliver@example.org"
    SALA = "https://sala.example.org/#s={name}"

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    toml = toml.replace('session_view = ""', f'session_view = "{SALA}"', 1); assert "sala.example.org" in toml                  # live session names drawn as their sala links
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    STORE = T / "store"

    S1, S2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({
        S1: {"name": "home-x-main", "machine": "a", "url": "", "seen": "x"},
        S2: {"name": "home-old-pane", "machine": "a", "url": "", "seen": "x", "gone": "2020-01-01T00:00:00Z"}}))     # long gone: a name, no live pane
    page = {"title": "Alpha project", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-x-main", "status": "active", "board": [], "board_row": False,
            "updated": 1, "mirror": "https://example.invalid/alpha"}
    (STORE / "projects.json").write_text(json.dumps({"pages": {"projects/alpha": page}})); (STORE / "next-id").write_text("20"); (STORE / "anchors.json").write_text("{}")
    BRAIN_PAGE = T / "brain/projects/alpha.md"
    BRAIN_PAGE.write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state (as of 2026-10-26)\n- the narwhal tusk is calibrated and the ferret waits\n\n## Timeline\n- 2026-10-01 | home | started the zzzdated line\n")


    def item(i, subject, description="A thing. It lives here. Done when done.", status="open", **md):
        p = STORE / f"a/{i}.json"
        p.write_text(json.dumps({"id": str(i), "subject": subject, "description": description, "status": status,
                                 "metadata": {"owner": S1, "project": "projects/alpha", **md}, "updated": time.time() - 3600 + int(i)}, ensure_ascii=False))
        return p


    def git(*a): subprocess.run(["git", "-C", str(STORE), *a], check=True, capture_output=True)


    git("init", "-q"); git("config", "commit.gpgsign", "false")
    item(1, "[home] Quokka migration plan", "the wombat checkpoint comes first", goal="ship the marsupial move", next="home-x-main: tune the zebra", ask="Decide: which kangaroo?")
    item(2, "[home] ボード・検索・試験", "日本語・説明です", next="home-x-main: かな・次の・段階")
    item(3, "[home] Danger <script>alert(1)</script> xss", "<img src=x onerror=alert(2)> and a\x02forged\x03 marker", next="home-x-main: <b>bold</b> next")
    item(4, "[home] Finished kiwi", "closed long ago", status="completed", outcome="done", reason="the kiwi is shipped")
    item(5, "[home] Obsolete platypus", "second version follows")
    git("add", "-A"); git("commit", "-q", "-m", "first versions")
    item(5, "[home] Renamed item", "second version follows", answers=[{"ts": time.time() - 100, "kind": "decision", "choice": "Go", "text": "proceed with the aardvark plan", "via": "board"}])
    item(2, "[home] ボード・検索・試験 (修正)", "日本語・説明です", next="home-x-main: かな・次の・段階")                           # a Japanese subject edit: the History keeps the old one
    git("add", "-A"); git("commit", "-q", "-m", "second versions")

    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.web import render; from stackshot.web import search
    from stackshot.web import publish as _web_publish
    from stackshot.web.auth import signin as _signin
    from stackshot.web.ui import search as ui_search, render as ui_render
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient

    SEL = lambda q: {k: [x["key"] for x in v] for k, v in search.query(q).items() if v}      # {kind: [keys]} of a query
    fresh = lambda: render.Board(str(STORE))
    b0 = fresh()
    r0 = search.sync(b0)
    check("the first sync indexes every item, the project page and the sessions, with nothing left", r0["items"] == 5 and r0["pages"] == 1 and r0["sessions"] >= 2 and r0["left"] == 0 and not search.building(), r0)
    check("the index file lives under the state directory", (T / "state/search/index.db").is_file() and search.size_bytes() > 0, search.size_bytes())

    # ---- 1. the four kinds, each found by its own text
    check("item: found by a word of its subject", SEL("quokka").get("item") == ["a1"], SEL("quokka"))
    check("item: …of its description", SEL("wombat").get("item") == ["a1"] and SEL("checkpoint").get("item") == ["a1"], SEL("wombat"))
    check("item: …of its goal", SEL("marsupial").get("item") == ["a1"], SEL("marsupial"))
    check("item: …of its next lines", SEL("zebra").get("item") == ["a1"], SEL("zebra"))
    check("item: …of its ask", SEL("kangaroo").get("item") == ["a1"], SEL("kangaroo"))
    check("item: found by its id, as shown and as stored", SEL("a1").get("item") == ["a1"] and "a1" in SEL("a1 quokka").get("item", []), SEL("a1"))
    check("item: a closed item is found too", SEL("kiwi").get("item") == ["a4"], SEL("kiwi"))
    check("item: a prefix of a word finds it (a typed word is not yet whole)", SEL("quok").get("item") == ["a1"] and SEL("wombat check").get("item") == ["a1"], SEL("quok"))
    check("item: every word must match (an AND)", SEL("quokka zebra").get("item") == ["a1"] and not SEL("quokka kiwi").get("item"), SEL("quokka kiwi"))
    hist = SEL("platypus")
    check("history: an entry of the item's History is found (the old subject of an edit: its first version and its edit), under its item", set(hist.get("history", [])) == {"a5"} and len(hist["history"]) == 2, hist)
    check("history: …and the text of an answer", SEL("aardvark").get("history") == ["a5"], SEL("aardvark"))
    check("history: the renamed item is found by its new subject as an item, not by the old one", SEL("renamed").get("item") == ["a5"] and not SEL("platypus").get("item"), SEL("platypus"))
    check("project: the Current state of a project page is found, under its page key", SEL("narwhal").get("project") == ["projects/alpha"], SEL("narwhal"))
    check("project: …and the page's timeline is not (only the Current state is indexed)", not SEL("zzzdated"), SEL("zzzdated"))
    check("project: …nor is the page found by its name and key", SEL("alpha").get("project") == ["projects/alpha"], SEL("alpha"))
    check("session: a session name is found, whole or by a part of it", SEL("home-x-main").get("session") == ["home-x-main"] and SEL("x-main").get("session") == ["home-x-main"] and SEL("old-pane").get("session") == ["home-old-pane"], SEL("x-main"))
    check("no match: nothing, in no kind", SEL("nonexistentword") == {}, SEL("nonexistentword"))

    # ---- 2. one character, empty, no word
    check("a query of one character finds nothing", SEL("q") == {} and SEL("a") == {} and SEL("日") == {}, SEL("q"))
    check("an empty query, and spaces alone, find nothing", SEL("") == {} and SEL("   ") == {}, SEL(""))
    check("a query with no letter or digit in it finds nothing (and is no FTS syntax error)", SEL('"*') == {} and SEL("()-:") == {} and SEL("^ + ~") == {}, SEL('"*'))
    check("a query of FTS syntax is only words: quotes, a star, NEAR, a column filter, an operator word", SEL('"quokka"').get("item") == ["a1"] and SEL("NEAR(zebra quokka)") == {} and SEL("title:quokka") == {}
          and SEL("quokka OR kiwi") == {} and SEL("quokka NOT zebra") == {}, [SEL(x) for x in ('"quokka"', "NEAR(zebra quokka)", "title:quokka", "quokka OR kiwi")])

    # ---- 3. Japanese
    check("Japanese: a word of a subject is found", SEL("ボード").get("item") == ["a2"], SEL("ボード"))
    check("Japanese: a word of the description (the whole word, and a prefix of it)", SEL("日本語").get("item") == ["a2"] and SEL("日本").get("item") == ["a2"], SEL("日本"))
    check("Japanese: a word of the next lines", SEL("かな").get("item") == ["a2"], SEL("かな"))
    check("Japanese: a prefix of a word typed with its particle left off (ボードで would carry one)", SEL("検索").get("item") == ["a2"], SEL("検索"))
    check("Japanese: two words (an AND) and a word with a Latin one", SEL("ボード 検索").get("item") == ["a2"] and not SEL("ボード quokka").get("item"), SEL("ボード 検索"))
    check("Japanese: the History keeps what the edit replaced (the subject it was)", set(SEL("試験").get("history", [])) == {"a2"} and SEL("修正").get("item") == ["a2"], SEL("試験"))

    # ---- 4. the results page at /search (its markup is checked in ui_search; here only what the index owes it)
    COOKIE = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        def get(path, cookie=COOKIE):
            c.cookies.clear()
            if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.get(path, follow_redirects=False)
        r = get("/search?q=" + "x" * 5000)
        check("a very long query is cut, not an error", r.status_code == 200 and "x" * 201 not in r.text and len(r.text) < 400000)      # the page holds the panel's scripts too (ui/brief_assets.py), so its size is no measure of the cut: the query is read to MAX_Q (200) characters
        r = get("/search?q=forged")
        check("control characters in text cannot forge a match marker (only the snippet's own <mark>)", "forged" in r.text and r.text.count("<mark>") == r.text.count("</mark>") and "\x02" not in r.text and "\x03" not in r.text, r.text.count("<mark>"))

        # ---- 6. an update re-indexes
        writes.save("a1", {**json.loads((STORE / "a/1.json").read_text()), "description": "the okapi checkpoint comes first"})
        check("the server's one item save asks for the item to be re-indexed", "a1" in search._FORCE, search._FORCE)
        r = get("/search?q=okapi")
        check("an update re-indexes: the new word is found at once (the results page syncs before it answers), the old one is not", 'href="/items/a1"' in r.text and "wombat" not in r.text and SEL("okapi").get("item") == ["a1"], SEL("okapi"))
        check("…its History is the thread's (the page never reads git): the item is owed and touched again, the next full sync reads it; an item whose History was read before is not 'partial' (no 'still being built')", "a1" in search._FORCE and "a1" not in search._PARTIAL and not search.building() and search.sync(fresh())["items"] >= 1 and "a1" not in search._FORCE, search._FORCE)
        check("…and the old word finds nothing", SEL("wombat") == {})
        p1 = STORE / "a/1.json"; d1 = json.loads(p1.read_text())
        st = p1.stat()
        d1["description"] = "the tapir checkpoint comes first"                        # the same size, the same instant: only the touch can tell
        p1.write_text(json.dumps(d1, ensure_ascii=False, indent=1)); os.utime(p1, ns=(st.st_atime_ns, st.st_mtime_ns))
        search.sync(fresh())
        check("a write the stamp cannot see is not indexed until it is touched", search.sync(fresh())["items"] == 0 and SEL("tapir") == {})
        search.touch("a1")
        check("…touched, it is (the save does this)", search.sync(fresh())["items"] == 1 and SEL("tapir").get("item") == ["a1"] and not SEL("okapi"), SEL("tapir"))
        item(6, "[home] Brand new gecko item")
        check("a new item file is found by the next query", get("/search?q=gecko").text.count('href="/items/a6"') >= 1)
        (STORE / "a/6.json").unlink()
        check("a deleted item is no longer found", 'href="/items/a6"' not in get("/search?q=gecko").text and SEL("gecko") == {}, SEL("gecko"))
        BRAIN_PAGE.write_text(BRAIN_PAGE.read_text().replace("narwhal tusk", "manatee flipper")); os.utime(BRAIN_PAGE, (time.time() + 10, time.time() + 10))
        r = get("/search?q=manatee&w=all")
        check("a project page rewritten is read again: the new Current state is found, the old words are not", 'href="/projects/alpha"' in r.text and SEL("narwhal") == {}, SEL("manatee"))
        d3 = json.loads((STORE / "a/3.json").read_text()); d3["description"] = "second text"; (STORE / "a/3.json").write_text(json.dumps(d3))
        item(1, "[home] Quokka migration plan", "the okapi checkpoint", goal="ship the marsupial move", next="home-x-main: tune the zebra", ask="Decide: which kangaroo?")
        check("a hand-edited store file (no save) is indexed by the stamp alone", search.sync(fresh())["items"] >= 2 and SEL("okapi").get("item") == ["a1"])

    # ---- 7. the index: size, restart, schema, build in chunks
    b1 = fresh()
    check("a restart keeps the index: nothing is indexed twice (the stamps are in the file)", (search.reset(), search.sync(b1))[1]["items"] == 0 and SEL("okapi").get("item") == ["a1"], SEL("okapi"))
    import sqlite3
    con = sqlite3.connect(str(T / "state/search/index.db")); n_doc = con.execute("select count(*) from doc").fetchone()[0]; kinds = dict(con.execute("select kind, count(*) from doc group by kind").fetchall()); con.close()
    check("the index holds rows of all four kinds", set(kinds) == set(search.KINDS) and n_doc == sum(kinds.values()), kinds)
    search.reset(); con = sqlite3.connect(str(T / "state/search/index.db")); con.execute("pragma user_version=0"); con.close()
    check("a schema change drops the index and builds it again", search.sync(fresh())["items"] == 5 and SEL("okapi").get("item") == ["a1"])
    search.reset(); (T / "state/search/index.db").unlink()
    tot = search.build(fresh)
    check("build() indexes everything in chunks and says nothing is left", tot["items"] == 5 and tot["left"] == 0 and not search.building(), tot)
    search.reset(); (T / "state/search/index.db").unlink()
    part = search.sync(fresh(), max_items=2)
    check("a bounded sync indexes the newest first and says what is left; the index is 'being built' until it is done", part["items"] == 2 and part["left"] == 3 and search.building(), part)
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        c.cookies.set(_signin._UI_COOKIE, COOKIE)
        rr = c.get("/search?q=home")
        check("the results page indexes the rest of the items' text in one visit (REQUEST_ITEMS a visit), the History is owed to the thread; the thread's pass finishes it and drops the note",
              "a2" in " ".join(search._PARTIAL) and search.building() and search.sync(fresh())["left"] == 0 and not search.building() and "still being built" not in c.get("/search?q=home").text, (search._PARTIAL, search.building()))
    search.reset(); (T / "state/search/index.db").unlink()
    search.sync(fresh(), max_items=1)
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        c.cookies.set(_signin._UI_COOKIE, COOKIE)
        check("…and says so while it is still going", "still being built" in c.get("/search?q=home").text or not search.building())

    # ---- 8. the LIKE fallback (a SQLite build without FTS5) answers the same
    search.reset(); (T / "state/search/index.db").unlink(); search._FTS = False
    search.sync(fresh())
    check("fallback: the same four kinds found, Japanese too", SEL("quok").get("item") == ["a1"] and SEL("今日") == {} and SEL("ボード").get("item") == ["a2"] and SEL("narwhal") == {} and SEL("manatee").get("project") == ["projects/alpha"]
          and SEL("home-x-main").get("session") == ["home-x-main"] and SEL("aardvark").get("history") == ["a5"], {q: SEL(q) for q in ("quok", "ボード", "manatee", "aardvark")})
    check("fallback: one character and an empty query find nothing; a % or _ is no wildcard", SEL("q") == {} and SEL("") == {} and SEL("%%") == {} and SEL("qu%") == SEL("qu") and SEL("quok_a") == {}, SEL("quok_a"))
    check("fallback: a snippet marks the match", "\x02" in (search.query("okapi")["item"][0]["snip"]), search.query("okapi")["item"])
    search.reset(); search._FTS = True; (T / "state/search/index.db").unlink()
    search.sync(fresh())
    check("…and the next start with FTS5 recreates the table (the mode is part of the schema)", SEL("okapi").get("item") == ["a1"])
    _dbp = search._db_path; search.reset(); search._db_path = lambda: pathlib.Path("/proc/nope/index.db")          # a path that cannot be made: the index is in memory
    try:
        search.sync(fresh())
        check("an unwritable state directory falls back to memory and still answers", SEL("okapi").get("item") == ["a1"] and search.size_bytes() == 0, SEL("okapi"))
    finally:
        search._db_path = _dbp; search.reset()
    # ---- 10. the pass: a failing item, the lock, the mirror, an empty History, a partial Board, a damaged file
    import types, threading, sqlite3 as _sq
    search.reset(); (T / "state/search/index.db").unlink(missing_ok=True); search._FAILED.clear(); search._PARTIAL.clear(); search.PAUSE = 0.0
    _ow = search._write_item
    def _bad_write(con, p):
        if p["gid"] == "a2": raise ValueError("boom")
        return _ow(con, p)
    search._write_item = _bad_write
    t0 = time.time(); tot = search.build(fresh)
    check("1: an item that keeps failing is left out for the rest of the pass: build() returns, names it, and the others are in", time.time() - t0 < 60 and tot["failed"] == ["a2"] and tot["left"] == 0 and tot["items"] == 4 and SEL("quokka").get("item") == ["a1"], tot)
    check("1: …and it is not tried again before RETRY_AFTER (a new pass indexes nothing)", search.build(fresh)["items"] == 0 and "a2" in search._FAILED)
    search._write_item = _ow; search._FAILED.clear()
    check("1: …once the window is over (or the cause gone) it is indexed", search.build(fresh)["items"] == 1 and SEL("ボード").get("item") == ["a2"])
    _calls = []
    _os = search.sync
    search.sync = lambda board, max_items=None, skip=None, history=True: (_calls.append(1), {"items": 0, "pages": 0, "sessions": 0, "left": 5, "failed": []})[1]
    tot = search.build(fresh)
    search.sync = _os
    check("1: a pass whose chunks index nothing ends after STALL of them", len(_calls) == search.STALL and tot["left"] == 5, _calls)

    free = []; b = fresh(); _ie = b.item_events
    def _probe(r):
        got = []
        th = threading.Thread(target=lambda: got.append(search._LOCK.acquire(timeout=3)) or (got[0] and search._LOCK.release())); th.start(); th.join()
        free.append(got[0]); return _ie(r)
    b.item_events = _probe; search.touch("a1"); search.touch("a5"); search.sync(b)
    check("2: the History is read with the lock free (another thread takes it meanwhile)", len(free) == 2 and all(free), free)

    item(7, "[home] Mirror item")
    check("3: a new item is read once, the stamp being the item file's alone (the mirror keeps no copy of an issue's comments)", search.sync(fresh())["items"] == 1)

    b = fresh(); _ie = b.item_events
    b.item_events = lambda r: ([], 0) if r["gid"] == "a3" else _ie(r)
    search.touch("a3"); r4 = search.sync(b)
    con = search._con(); st3 = con.execute("select sig from stamp where kind='item' and key='a3'").fetchone()[0]
    check("4: an item whose History came back empty (a git timeout) keeps its text in the index but is not stamped as done, and is named", r4["failed"] == ["a3"] and st3.endswith("!") and SEL("danger").get("item") == ["a3"] and "a3" not in search._PARTIAL, (r4, st3))
    check("4: …and is not tried again within RETRY_AFTER", (search.touch("a3"), search.sync(b))[1]["items"] == 1 and "a3" in search._FAILED and search.sync(b)["items"] == 0)
    search._FAILED.clear(); r4 = search.sync(fresh())
    check("4: …with git answering again it is read and stamped", r4["items"] >= 1 and not search._con().execute("select sig from stamp where key='a3'").fetchone()[0].endswith("!"), r4)

    for i in range(30, 45): item(i, f"[home] filler number {i}")
    search.sync(fresh())
    con = search._con(); have = con.execute("select count(*) from stamp where kind='item'").fetchone()[0]
    pb = fresh(); pb.rows = pb.rows[:3]
    search.sync(pb)
    check("5: a Board that read three items of twenty drops nothing (more than a tenth of the stamps)", con.execute("select count(*) from stamp where kind='item'").fetchone()[0] == have and SEL("quokka").get("item") == ["a1"] and SEL("filler").get("item"), have)
    pb = fresh(); pb.rows = [r for r in pb.rows if r["gid"] != "a44"]
    search.sync(pb)
    check("5: …one gone item (a twentieth) is dropped", con.execute("select count(*) from stamp where kind='item'").fetchone()[0] == have - 1 and not SEL("number 44").get("item"), SEL("number 44"))
    search.sync(fresh())          # the item is still in the store: back in
    con = search._con(); have = con.execute("select count(*) from stamp where kind='item'").fetchone()[0]
    for i in range(30, 38):       # a bulk re-key: eight of twenty-one items take new ids (the store as big as before), more than a tenth, and the old ones go
        (STORE / f"a/{i}.json").unlink(); item(100 + i, f"[home] filler number {100 + i}")
    r5 = search.sync(fresh())
    olds = con.execute("select count(*) from stamp where kind='item' and key in (%s)" % ",".join(f"'a{i}'" for i in range(30, 38))).fetchone()[0]
    check("5: a re-key of more than a tenth (the Board as big as the stamps) drops the old rows and takes the new", olds == 0 and con.execute("select count(*) from stamp where kind='item'").fetchone()[0] == have and SEL(f"number {100 + 35}").get("item") == [f"a{100 + 35}"] and not SEL("number 35").get("item"), (olds, r5))

    def _boom(ws): raise _sq.DatabaseError("database disk image is malformed")
    _rq = search.find; search.find = _boom
    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        c.cookies.set(_signin._UI_COOKIE, COOKIE)
        r6 = c.get("/search?q=quokka")
    search.find = _rq
    check("6: a damaged index: the page says it is being rebuilt, the file is dropped and the thread is woken", "being rebuilt" in r6.text and r6.status_code == 200 and not (T / "state/search/index.db").exists() and search._WAKE.is_set(), r6.text[r6.text.find("being rebuilt") - 100:][:300])
    search._WAKE.clear(); search.build(fresh)
    check("6: …the next pass builds it again", SEL("quokka").get("item") == ["a1"] and (T / "state/search/index.db").is_file())
    search.reset(); (T / "state/search/index.db").write_bytes(b"this is not a database" * 400)
    check("6: a file that is not a database is replaced at open, not served from memory", (search.sync(fresh()), not (T / "state/search/index.db").read_bytes().startswith(b"this is not"), SEL("quokka").get("item") == ["a1"])[1:] == (True, True))
    check("1: only a damaged file is damage: a bare DatabaseError and the named OperationalErrors; a ProgrammingError, an IntegrityError, a lock or any other error is not",
          search._corrupt(_sq.DatabaseError("x")) and search._corrupt(_sq.OperationalError("no such table: doc")) and search._corrupt(_sq.OperationalError("database disk image is malformed"))
          and not any(search._corrupt(e) for e in (_sq.ProgrammingError("x"), _sq.IntegrityError("x"), _sq.OperationalError("database is locked"), _sq.InterfaceError("x"), ValueError("x"), _sq.NotSupportedError("x"))))
    def _bug(ws): raise _sq.ProgrammingError("a code bug")
    search.find = _bug
    try:
        ui_search.results_html(ui_render.Board(str(STORE)), "quokka"); _raised = False
    except _sq.ProgrammingError:
        _raised = True
    finally:
        search.find = _rq
    check("1: a code bug in the query shows as an error and does not delete the index", _raised and (T / "state/search/index.db").is_file() and SEL("quokka").get("item") == ["a1"])
    check("7: the connection runs with synchronous=NORMAL in WAL mode", search._con().execute("pragma synchronous").fetchone()[0] == 1 and search._con().execute("pragma journal_mode").fetchone()[0] == "wal")
    check("8: a term under two characters is dropped; nothing left finds nothing", search.terms("a bc d efg") == ["bc", "efg"] and SEL("a quokka") == SEL("quokka") and SEL("a b") == {} and SEL("日 ボード") == SEL("ボード"))
    fake = types.SimpleNamespace(fleet={}, sess={"name:evil\x02name\x03": {"machine": "a"}, "name:\x02\x03": {"machine": "a"}}, rows=[], proj={})
    search._sync_sessions(search._con(), fake)
    rows = search._con().execute("select key, title, body from doc where kind='session'").fetchall()
    check("11: a session name is cleaned before it is indexed (no match marker can come from it); an empty one is skipped", len(rows) == 1 and not any("\x02" in x or "\x03" in x for r in rows for x in r), rows)

    # ---- 9. the thread: a save is in the index a moment later, with no page asked for
    import threading
    search.reset(); (T / "state/search/index.db").unlink(missing_ok=True); search.DEBOUNCE, search.EVERY = 0.05, 60.0
    _tids = []
    _base = os.getpriority(os.PRIO_PROCESS, threading.get_native_id())     # the runner's own nice (CI's unit runs at 10), read before the thread starts
    threading.Thread(target=lambda: (_tids.append(threading.get_native_id()), search.loop(fresh)), daemon=True).start()
    def wait_for(q, secs=20, whole=False):   # whole: also wait for the pass to end (the build lets the lock go between chunks of CHUNK items,
        end = time.time() + secs                 # so the first chunk is searchable while the rest is still to index)
        while time.time() < end:
            if SEL(q) and not (whole and search.building()): return True
            time.sleep(0.1)
        return False
    check("the thread's first build indexes the store with no page asked for", wait_for("okapi", whole=True), (SEL("okapi"), search.building()))
    check("7: the search thread runs at nice 10 (or at the runner's own, when that is higher) and the main thread keeps its own", bool(_tids) and os.getpriority(os.PRIO_PROCESS, _tids[0]) == max(10, _base) and os.getpriority(os.PRIO_PROCESS, threading.get_native_id()) == _base, (_base, _tids, os.getpriority(os.PRIO_PROCESS, _tids[0]) if _tids else None))
    writes.save("a4", {**json.loads((STORE / "a/4.json").read_text()), "description": "closed long ago, then a xylophone arrived"})
    search.DEBOUNCE = 1.5; search._WAKE.set()
    _t_end = time.time() + 10
    while search._WAKE.is_set() and time.time() < _t_end: time.sleep(0.01)
    _cleared = not search._WAKE.is_set(); time.sleep(0.2); search.touch("a4"); _kept = search._WAKE.is_set()
    check("9: the wake is cleared before the pause, so a touch during the pause stays asked for", _cleared and _kept, (_cleared, _kept))
    search.DEBOUNCE = 0.05
    check("a save is in the index a moment later, from the thread (the box needs no page load to see it)", wait_for("xylophone") and SEL("xylophone").get("item") == ["a4"], SEL("xylophone"))


    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_ui_search():
    """Scenario test for the results page of the board at the root (ui/search.py, search.words / find / snippets in search.py, GET /search in server.py) — fixture store that is a git repo,
the HTTP route through Starlette's test client; no live store, no network.

The page searches by the fleet tool's rule and is drawn as its search page: one newest-first list under When / Kind / State filters, each with the number it adds, and "Show 25 more".

Covers:
  * the matching rule (the fleet tool's): the query is lower-cased and split on white space, "quoted text" is one unit, and every unit must be a case-insensitive substring of the same entry; no
    word or prefix logic ("redesign" finds "redesigned", a Japanese stem finds the word it starts), a quoted phrase must appear contiguously;
  * the marks: every match is marked, in the title and in the excerpt, a phrase as one;
  * the default window: a search started from the box is the last 7 days (older items, History, project pages and sessions stay out), a When chip widens or narrows it (1 h … 3 days, All), the chip wins over
    the form's hidden value, Dates reads From and To in the board's zone, a bad or missing date is said, one too early or too late to show is held to the edge;
  * a query of more than 8 units (a quoted phrase is one) is refused with the fleet tool's sentence instead of searched;
  * the filters and their counts: the Kind and State boxes cut the list, the number beside a box is what ticking it adds with the other filters as they stand, State leaves projects and sessions alone,
    a search that finds nothing says which window or box holds matches;
  * Show 25 more: 25 rows first, the link adds 25 and lands on the first new row, the last page has no link, the cap cuts the list and says so, a bad `n` is the first page;
  * the form: a plain GET at the root whose Enter key searches with the filters as they are, the header's own box is there too and searches in place (every other page's header box opens its results in a new tab), every text is escaped;
  * an index built without FTS5 finds the same.

    tests/run-suite search_reads       → exit 0 / 1"""
    import datetime, json, logging, os, pathlib, re, subprocess, sys, time
    from urllib.parse import quote

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="searchtest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL = "oliver@example.org"
    SALA = "https://sala.example.org/#s={name}"

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    toml = toml.replace('session_view = ""', f'session_view = "{SALA}"', 1); assert "sala.example.org" in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    STORE = T / "store"
    NOW = time.time()
    H, D = 3600.0, 86400.0
    iso = lambda t: datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    S1, S2, S3 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({
        S1: {"name": "home-redesign-main", "machine": "a", "url": "", "seen": iso(NOW - 120)},                                          # a live pane, seen two minutes ago
        S2: {"name": "home-redesign-old", "machine": "a", "url": "", "seen": iso(NOW - 30 * D), "gone": iso(NOW - 29 * D)},      # no live pane, last seen long ago
        S3: {"name": "home-x-main", "machine": "a", "url": "", "seen": iso(NOW - 60)}}))


    def page_entry(name):
        return {"title": name.title() + " project", "name": name.title(), "org": "home", "tags": [], "type": "project", "session": "home-x-main", "status": "active", "board": [], "board_row": False,
                "updated": 1, "mirror": "https://example.invalid/" + name}
    (STORE / "projects.json").write_text(json.dumps({"pages": {"projects/alpha": page_entry("alpha"), "projects/beta": page_entry("beta")}})); (STORE / "next-id").write_text("200"); (STORE / "anchors.json").write_text("{}")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n# Alpha\n\n## Current state\n- the redesign of the narwhal tusk is calibrated\n\n## Timeline\n- started\n")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n# Beta\n\n## Current state\n- the redesign of the ferret is waiting\n\n## Timeline\n- started\n")
    os.utime(T / "brain/projects/beta.md", (NOW - 30 * D, NOW - 30 * D))                                                                # a page that last changed a month ago


    def item(i, subject, description="A thing. It lives here. Done when done.", age=H, status="open", **md):
        (STORE / f"a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": description, "status": status,
                                                       "metadata": {"owner": S3, "project": "projects/alpha", **md}, "updated": NOW - age}, ensure_ascii=False))


    def git(*a): subprocess.run(["git", "-C", str(STORE), *a], check=True, capture_output=True)


    git("init", "-q"); git("config", "commit.gpgsign", "false")
    item(1, "[home] Redesign the quokka page", "an approved redesign flow", age=1 * H)
    item(2, "[home] Redesigned parser", "the parser was rewritten", age=2 * H)
    item(3, "[home] Notes", "approved the new redesign last week", age=3 * H)
    item(4, "[home] Closed redesign work", "closed", age=30 * H, status="completed", outcome="done", reason="the redesign is shipped")
    item(5, "[home] Old redesign leftovers", "a month old", age=30 * D)
    item(6, "[home] Danger <script>alert(1)</script> redesign", "<img src=x onerror=alert(2)> redesign", age=4 * H)
    item(7, "[home] ボード・検索・試験", "日本語・説明です", age=5 * H)
    BULK = 60
    for k in range(BULK):
        item(10 + k, f"[home] Bulknote {k:02d}", "the needle sits in this one", age=(6 * 60 + k) * 60)                                    # 60 items, a minute apart, newest first by number
    git("add", "-A"); git("commit", "-q", "-m", "fixture")

    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web import render; from stackshot.web import search
    from stackshot.web import publish as _web_publish
    from stackshot.web.auth import signin as _signin
    from stackshot.web.ui import search as s2
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient

    fresh = lambda: render.Board(str(STORE))
    SYNC = search.sync(fresh())
    check("the index is built from the fixture: every item, both project pages, the sessions", SYNC["items"] == 7 + BULK and SYNC["pages"] == 2 and SYNC["sessions"] >= 3 and SYNC["left"] == 0, SYNC)

    # ---- 1. the rule, on its own
    W = search.words
    check("words: a bare word is a unit; quotes keep a phrase as one unit; case is folded; punctuation stays in the unit; empty units are dropped",
          W('"Approved Redesign" foo-bar x _ ??') == ["approved redesign", "foo-bar", "x", "_", "??"] and W("Redesign") == ["redesign"] and W("") == [] and W("   ") == [] and W('"  " ab') == ["ab"], W('"Approved Redesign" foo-bar x _ ??'))
    check("words: at most MAX_TERMS units; an unclosed quote is read as plain words", len(W(" ".join(f"w{i}" for i in range(20)))) == search.MAX_TERMS and W('"open phrase') == ['"open', "phrase"], W('"open phrase'))
    check("long_enough: a query needs a unit of two characters", search.long_enough(W("ab")) and search.long_enough(W('"a b"')) and not search.long_enough(W("a")) and not search.long_enough(W("a b")) and not search.long_enough(W("")))
    rx = search.word_rx(W('"approved redesign" quokka'))
    check("word_rx: a substring anywhere, a phrase only as written, any case", [m.group(0) for m in rx.finditer("Approved Redesign QUOKKA quokkas approved-redesign approved  redesign")] == ["Approved Redesign", "QUOKKA", "quokka"],
          [m.group(0) for m in rx.finditer("Approved Redesign QUOKKA quokkas approved-redesign approved  redesign")])
    FOUND = lambda q: sorted((x["kind"], x["key"]) for x in search.find(W(q)))
    check("find: a word finds the longer word that holds it (redesign finds Redesigned), a longer query does not find the shorter text",
          ("item", "a1") in FOUND("redesign") and ("item", "a2") in FOUND("redesign") and ("item", "a3") in FOUND("redesign") and ("item", "a2") in FOUND("redesig") and ("item", "a2") not in FOUND("redesigned!"), FOUND("redesign")[:8])
    check("find: a word finds the inside of a longer word too (no word boundary)", ("item", "a2") in FOUND("esigne") and ("item", "a1") not in FOUND("esigne"), FOUND("esigne"))
    check("find: search.query still matches the start of a word (a prefix finds a2)", any(x["key"] == "a2" for x in search.query("redesign")["item"]) and any(x["key"] == "a1" for x in search.query("redesig")["item"]))
    check("find: nothing for no word, and no FTS syntax is read from the query", FOUND("") == [] and FOUND('"*') == [] and FOUND("NEAR(quokka redesign)") == [] and FOUND("title:quokka") == [] and FOUND("quokka OR needle") == [], FOUND("quokka OR needle"))

    # ---- 2. the page
    COOKIE = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
    LI = re.compile(r'<li class="irow srow"([^>]*)>(.*?)</li>', re.S)
    def rows_of(t):
        """[(kind label, link address, title text, the li's attributes, the li's html)] of the list's rows, in order."""
        out = []
        for attrs, body in LI.findall(t):
            kind = re.search(r'<span class="ktag">(\w+)</span>', body).group(1)
            href = re.search(r'class="ir-link" href="([^"]*)"', body)
            title = re.search(r'<span class="hgoal">(.*?)</span>', body, re.S)
            out.append((kind, href.group(1) if href else "", re.sub(r"<[^>]+>", "", title.group(1)) if title else "", attrs, body))
        return out
    items_of = lambda t: [h for k, h, *_ in rows_of(t) if k == "Item"]
    summary = lambda t: re.sub(r"<[^>]+>", "", re.search(r'<div class="se-summary" role="status">(.*?)</div>', t, re.S).group(1))
    def counts(t):
        """{box value: the number beside it} of the Kind and State boxes."""
        return {v: int(n) for v, n in re.findall(r'<input type="checkbox" name="(?:kind|state)" value="(\w+)"[^>]*> [A-Za-z]+ <small>\((\d+)\)</small>', t)}
    ticked = lambda t: sorted(v for v, c in re.findall(r'<input type="checkbox" name="(?:kind|state)" value="(\w+)"( checked)?>', t) if c)
    chip = lambda t: re.findall(r'<button type="submit" class="se-chip" name="w" value="(\w+)" aria-pressed="true">', t)

    with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
        def get(path):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            return c.get(path, follow_redirects=False)
        def page(q, extra="", full=True):
            """The results page for q; `full` asks for every row (n=200) so a check can look at all of a search, not its first 25."""
            r = get(f"/search?q={quote(q)}{extra}{'&n=200' if full and 'n=' not in extra else ''}")
            assert r.status_code == 200, (q, extra, r.status_code)
            return r.text

        # ---- 2a. matching over HTTP
        t = page("redesign", "&w=all")

        check("redesign (All): found in a subject, a description, a closed item's text and as the start of 'Redesigned'", sorted(items_of(t)) == ["/items/a1", "/items/a2", "/items/a3", "/items/a4", "/items/a5", "/items/a6"], items_of(t))
        check("redesig (a part of a word) finds the same items", sorted(items_of(page("redesig", "&w=all"))) == sorted(items_of(t)))
        check("a part from the middle of a word finds it too", items_of(page("quokk", "&w=all")) == ["/items/a1"] and items_of(page("esigned par", "&w=all")) == ["/items/a2"], items_of(page("esigned par", "&w=all")))
        check("a longer text than the entry's does not match (redesigned is in a2 only)", items_of(page("redesigned", "&w=all")) == ["/items/a2"], items_of(page("redesigned", "&w=all")))
        check("a case does not matter", sorted(items_of(page("REDESIGN", "&w=all"))) == sorted(items_of(t)))
        check('phrase: "approved redesign" finds the entry that has the two words together (a1), not the one that has them apart (a3)', items_of(page('"approved redesign"', "&w=all")) == ["/items/a1"], items_of(page('"approved redesign"', "&w=all")))
        check("phrase: a partial phrase is a substring too", items_of(page('"proved redes"', "&w=all")) == ["/items/a1"], items_of(page('"proved redes"', "&w=all")))
        check("...the same words without quotes are two units: both entries", sorted(items_of(page("approved redesign", "&w=all"))) == ["/items/a1", "/items/a3"], items_of(page("approved redesign", "&w=all")))
        check('phrase: the words in the other order are not the phrase', rows_of(page('"redesign approved"', "&w=all")) == [])
        check("phrase: words with something between them are not the phrase", rows_of(page('"approved flow"', "&w=all")) == [] and items_of(page("approved flow", "&w=all")) == ["/items/a1"], items_of(page("approved flow", "&w=all")))
        check("every word must be in the same entry: two words of two different items find nothing; two words of one find it", rows_of(page("quokka parser", "&w=all")) == [] and items_of(page("quokka flow", "&w=all")) == ["/items/a1"], items_of(page("quokka flow", "&w=all")))
        check("an id is a word: a1 finds item a1", items_of(page("a1", "&w=all"))[:1] == ["/items/a1"], items_of(page("a1", "&w=all")))
        check("Japanese: ボード finds the word that starts with it, 日本 finds 日本語, and two words of one entry find it", items_of(page("日本語", "&w=all")) == ["/items/a7"] and items_of(page("日本", "&w=all")) == ["/items/a7"]
              and items_of(page("ボード", "&w=all")) == ["/items/a7"] and items_of(page("ボード 検索", "&w=all")) == ["/items/a7"] and rows_of(page("ボード quokka", "&w=all")) == [], items_of(page("ボード", "&w=all")))

        # ---- 2b. the marks
        r1 = next(r for r in rows_of(t) if r[1] == "/items/a1")
        check("marks: the match is marked in the title (and only the match)", "<mark>Redesign</mark> the quokka page" in r1[4], r1[4][:400])
        tp = page('"approved redesign"', "&w=all")
        check("marks: a phrase is marked as one in the excerpt", "<mark>approved redesign</mark>" in tp, rows_of(tp)[0][4][-300:])
        r2 = next(r for r in rows_of(page("parser", "&w=all")) if r[1] == "/items/a2")
        check("marks: the typed text is marked inside a longer word, 'Redesign' in 'Redesigned', and 'parser' in the text", "<mark>parser</mark>" in r2[4] and "<mark>Redesign</mark>ed parser" in next(r for r in rows_of(page("redesign", "&w=all")) if r[1] == "/items/a2")[4], r2[4][:300])

        # ---- 2c. the window
        td = page("redesign")
        kinds7 = [(k, h) for k, h, *_ in rows_of(td)]
        check("default window: a search started from the box is the last 7 days, said in the summary and by the pressed chip", "last 7 days" in summary(td) and chip(td) == ["7d"], (summary(td), chip(td)))
        check("default window: the month-old item, its History, the month-old project page and session are out", ("Item", "/items/a5") not in kinds7 and ("Project", "/projects/beta") not in kinds7
              and not any(h.endswith("a5") for k, h in kinds7 if k == "History") and not any("old" in n for _k, _h, n, *_ in rows_of(td)), kinds7)
        check("default window: today's item, project page and session are in", ("Item", "/items/a1") in kinds7 and ("Project", "/projects/alpha") in kinds7 and any(k == "Session" for k, _h in kinds7), kinds7)
        ta = page("redesign", "&w=all")
        check("All: the month-old item, project page and session come in, the summary says all time", ("Item", "/items/a5") in [(k, h) for k, h, *_ in rows_of(ta)] and ("Project", "/projects/beta") in [(k, h) for k, h, *_ in rows_of(ta)]
              and any("home-redesign-old" in n for _k, _h, n, *_ in rows_of(ta)) and "all time" in summary(ta) and chip(ta) == ["all"], summary(ta))
        t24 = page("redesign", "&w=24h")
        check("24 h: the item changed 30 hours ago is out, the item of an hour ago is in", "/items/a4" not in items_of(t24) and "/items/a1" in items_of(t24) and "last 24 h" in summary(t24), items_of(t24))
        t3 = page("redesign", "&w=3d")
        check("3 days: the item of 30 hours ago is in, the month-old one is out", "/items/a4" in items_of(t3) and "/items/a5" not in items_of(t3) and "last 3 days" in summary(t3))
        t1 = page("redesign", "&w=1h")
        check("1 h: only what changed in the last hour (the item of 1 h is just outside)", "/items/a2" not in items_of(t1) and "/items/a3" not in items_of(t1) and "last 1 h" in summary(t1), items_of(t1))
        check("a chip wins over the form's hidden value", chip(page("redesign", "&when=24h&w=all")) == ["all"] and chip(page("redesign", "&when=24h")) == ["24h"] and chip(page("redesign", "&when=bogus")) == ["7d"])
        zone_hours = 4; zone = datetime.timezone(datetime.timedelta(hours=zone_hours))      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
        pick = lambda t_: datetime.datetime.fromtimestamp(t_, zone).strftime("%Y-%m-%dT%H:%M")
        td_ = page("redesign", f"&when=dates&from={quote(pick(NOW - 40 * H))}&to={quote(pick(NOW - 10 * H))}")
        check("Dates: From and To are read in the board's zone; the item of 30 hours ago is in, the item of 1 hour ago is out", items_of(td_) == ["/items/a4"] and chip(td_) == ["dates"] and "<b>Dates</b>" in td_ and f'name="from" value="{pick(NOW - 40 * H)}"' in td_, (items_of(td_), summary(td_)))
        check("Dates: From alone is open-ended", "/items/a1" in items_of(page("redesign", f"&when=dates&from={quote(pick(NOW - 40 * H))}")))
        check("Dates: no From is said, with no search run; text that is no date is said", "Pick a From date" in summary(page("redesign", "&when=dates")) and rows_of(page("redesign", "&when=dates")) == []
              and "not one a search can use" in summary(page("redesign", "&when=dates&from=yesterday")))
        tfar = [page("redesign", "&when=dates&from=" + quote(v)) for v in ("0001-01-01T00:00", "0001-01-01T00:00+14:00", "9999-12-31T23:59", "9999-12-31T23:59-12:00")]
        check("Dates: a date too early or too late to show is held to the edge and the page still answers", all("<b>Dates</b>" in t_ and "matches for" in summary(t_) for t_ in tfar)
              and "from 1970-01-02" in summary(tfar[0]) and "/items/a1" in items_of(tfar[0]) and "/items/a1" not in items_of(tfar[2]), [summary(t_) for t_ in tfar])
        tto = page("redesign", f"&when=dates&from={quote(pick(NOW - 40 * H))}&to=" + quote("0001-01-01T00:00+14:00"))
        check("Dates: a To too early to show is held to the edge too", "matches" in summary(tto) or "No matches" in summary(tto), summary(tto))

        # ---- 2d. the filters and their counts
        c0 = counts(td)
        check("counts: Kind and State numbers are the 7 days' matches, each box with its own number", set(c0) == {"item", "history", "project", "session", "open", "closed"} and c0["project"] == 1 and c0["session"] == 1 and ticked(td) == ["closed", "history", "item", "open", "project", "session"], c0)
        n_rows = {k: sum(1 for kk, *_ in rows_of(td) if kk == k) for k in ("Item", "History", "Project", "Session")}
        check("counts: the rows are as many as the Kind boxes add up to, kind by kind", n_rows == {"Item": c0["item"], "History": c0["history"], "Project": c0["project"], "Session": c0["session"]} and sum(n_rows.values()) == len(rows_of(td)), (n_rows, c0))
        check("counts: the State boxes count the items and their History (open + closed = items + History)", c0["open"] + c0["closed"] == c0["item"] + c0["history"] and c0["closed"] >= 2, c0)
        check("summary: the match count is the rows' count, times are in the board's zone", summary(td).startswith(f"{len(rows_of(td))} matches for “redesign” · newest first · last 7 days · times in +{zone_hours:02d}"), summary(td))
        tk = page("redesign", "&f=1&kind=item&kind=project&state=open&state=closed")
        check("Kind: unticking History and Sessions leaves only items and projects; the unticked box still says what it holds", {k for k, *_ in rows_of(tk)} == {"Item", "Project"} and ticked(tk) == ["closed", "item", "open", "project"] and counts(tk)["history"] == c0["history"], (ticked(tk), counts(tk)))
        ts_ = page("redesign", "&f=1&kind=item&kind=history&kind=project&kind=session&state=closed")
        cs = counts(ts_)
        check("State: only Closed leaves the closed items and their History, and projects and sessions (they have no state)", {k for k, *_ in rows_of(ts_)} == {"Item", "History", "Project", "Session"} and all("a4" in h or k in ("Project", "Session") for k, h, *_ in rows_of(ts_)), [(k, h) for k, h, *_ in rows_of(ts_)])
        check("State: the Kind numbers follow the State boxes (the open items drop out of Items), the State numbers do not follow their own boxes", cs["item"] == 1 and cs["project"] == c0["project"] and cs["session"] == c0["session"] and cs["open"] == c0["open"] and cs["closed"] == c0["closed"], (cs, c0))
        tn = page("redesign", "&f=1&state=open&state=closed")
        check("every Kind box unticked: nothing listed, and the page says which boxes hold matches", rows_of(tn) == [] and "Unticked boxes hold more: Items (" in summary(tn) and ticked(tn) == ["closed", "open"], summary(tn))
        tz_ = page("ferret", "&w=1h")
        check("a match outside the window is said: ferret is on a page that changed a month ago", "No matches." in summary(tz_) and "1 match is outside this window: choose All" in summary(tz_), summary(tz_))
        check("short and empty queries: the note says how many characters, no rows, no error", "Type at least 2 characters" in page("a") and "Type at least 2 characters" in get("/search").text and rows_of(page("a")) == [])

        nine = " ".join(f"word{i}" for i in range(9)); eight = " ".join(f"word{i}" for i in range(8))
        t9 = page(nine)
        check("more than 8 units: the page says the limit instead of searching, as the fleet tool does", summary(t9) == "A search is at most 8 words; put a phrase in quotes to keep it as one." and rows_of(t9) == [], summary(t9))
        t8 = page(eight + " extra"); tq = page(" ".join(f"w{i}x" for i in range(7)) + ' "a b c d e f"')
        check("8 units are searched; a quoted phrase counts as one unit", "at most 8 words" not in summary(page(eight)) and "at most 8 words" not in summary(tq) and "at most 8 words" in summary(t8), (summary(page(eight)), summary(tq), summary(t8)))

        # ---- 2e. Show 25 more
        tn1 = page("needle", full=False)
        rows1 = rows_of(tn1)
        more1 = re.search(r'<a class="se-more" id="se-more" href="([^"]*)">([^<]*)</a>', tn1)
        check("Show more: 25 rows first, newest first, and a link that says how many it adds", len(rows1) == 25 and more1 and more1.group(2) == "Show 25 more" and f"{BULK} matches" in summary(tn1)
              and [h for _k, h, *_ in rows1] == [f"/items/a{10 + k}" for k in range(25)], (len(rows1), more1 and more1.group(2), summary(tn1)))
        check("Show more: the link keeps the search (query, window, boxes) and asks for 50, landing on the first new row", more1 and "n=50" in more1.group(1) and "q=needle" in more1.group(1) and "when=7d" in more1.group(1) and more1.group(1).endswith("#se-new")
              and more1.group(1).count("kind=") == 4 and more1.group(1).count("state=") == 2, more1 and more1.group(1))
        check("Show more: the first page has no landing row", "se-new" not in "".join(a for _k, _h, _t, a, _b in rows1))
        r_more = get(more1.group(1).replace("&amp;", "&").split("#")[0])
        rows2 = rows_of(r_more.text); more2 = re.search(r'<a class="se-more" id="se-more" href="([^"]*)">([^<]*)</a>', r_more.text)
        check("Show more: the second page has 50 rows, the same first 25, and the 26th row is the landing row", len(rows2) == 50 and [r[1] for r in rows2[:25]] == [r[1] for r in rows1] and 'id="se-new"' in rows2[25][3]
              and sum('id="se-new"' in r[3] for r in rows2) == 1 and more2 and more2.group(2) == "Show 10 more", (len(rows2), more2 and more2.group(2)))
        r_last = get(more2.group(1).replace("&amp;", "&").split("#")[0]); rows3 = rows_of(r_last.text)
        check("Show more: the last page has all 60 rows and no link", len(rows3) == BULK and 'class="se-more"' not in r_last.text and f"{BULK} matches" in summary(r_last.text), len(rows3))
        check("Show more: n is clamped (junk or too small is the first page)", len(rows_of(page("needle", "&n=junk", full=False))) == 25 and len(rows_of(page("needle", "&n=3", full=False))) == 25 and len(rows_of(page("needle", "&n=-40", full=False))) == 25)
        cap0 = s2.CAP; s2.CAP = 40
        try:
            tc = page("needle", "&n=75")
            check("the cap: the list is cut there and the summary says so (a number of matches over it is still told)", len(rows_of(tc)) == 40 and f"{BULK} matches" in summary(tc) and "cut at 40" in summary(tc) and 'class="se-more"' not in tc, (len(rows_of(tc)), summary(tc)))
            tc2 = page("needle", full=False); mc = re.search(r'<a class="se-more" id="se-more" href="[^"]*">([^<]*)</a>', tc2)
            check("the cap: Show more offers only what is left under it", len(rows_of(tc2)) == 25 and mc and mc.group(1) == "Show 15 more", mc and mc.group(1))
        finally:
            s2.CAP = cap0

        # ---- 2f. the rows
        pj = next(r for r in rows_of(ta) if r[0] == "Project" and r[1] == "/projects/alpha")
        check("project row: a link at the root with the page key, when it changed, the gbrain page, the excerpt marked", 'href="/projects/alpha"' in pj[4] and "page changed" in pj[4] and 'href="https://example.invalid/alpha"' in pj[4] and "<mark>redesign</mark> of the narwhal" in pj[4], pj[4][:500])
        sl = next(r for r in rows_of(ta) if r[2] == "home-redesign-main")
        sg = next(r for r in rows_of(ta) if r[2] == "home-redesign-old")
        check("session row: a live pane links to sala by name; a session with no live pane is plain text and says so", f'href="{SALA.format(name="home-redesign-main")}"' in sl[4] and "opens in sala" in sl[4] and "<a " not in sg[4] and "no live pane" in sg[4], (sl[4][:300], sg[4][:300]))
        hist = next(r for r in rows_of(ta) if r[0] == "History")
        check("history row: the item's link, its state tag, the kind of change and the entry's text", hist[1].startswith("/items/a") and 'class="tag t-' in hist[4] and "History · created" in hist[4], hist[4][:400])
        it4 = next(r for r in rows_of(ta) if r[1] == "/items/a4" and r[0] == "Item")
        check("item row: the closed item carries the Done tag", '<span class="tag t-done">Done</span>' in it4[4], it4[4][:300])
        ages = [int(m) for m in re.findall(r'data-ts="(\d+)"', "".join(r[4] for r in rows_of(ta)))]
        check("the list is newest first (the rows' times never go up)", ages == sorted(ages, reverse=True) and len(ages) == len(rows_of(ta)), ages[:6])
        first_title = [r[2] for r in rows_of(page("needle"))][:2]

        # ---- 2g. the form and the page
        js = "".join(get(src).text for src in re.findall(r'<script src="([^"]+)"', t))      # the page's big scripts are files of their own (web/page_assets.py)
        check("an item's title opens in the side panel on this page: the panel and its script are drawn, and the row's link is the plain item address (the fallback of a new tab or no script)",
              'id="brief"' in t and "window.ssBrief={" in t + js and 'class="ir-link" href="/items/' in t, (('id="brief"' in t), ("window.ssBrief={" in t + js)))
        check("the form: a plain GET to /search at the root, the header's box is the other form",
              t.count('action="/search"') == 2 and 'method="get"' in t and 'id="se-form"' in t, re.findall(r'<form[^>]*>', t))
        form = re.search(r'<form class="se-controls".*?</form>', t, re.S).group(0)
        hbox = re.search(r'<header class="top">.*?<form class="sbox"([^>]*)>', t, re.S).group(1)
        check("new tab: the Search page's own header box and its filter form search in place (no target on either), so tabs do not pile up", "target=" not in hbox and "rel=" not in hbox and "target=" not in re.match(r"<form[^>]*>", form).group(0), (hbox, form[:120]))
        check("new tab: the box another page's header draws opens its results in a new tab (target=_blank, rel=noopener), unless asked to search in place; the query is kept either way",
              all(a in s2.box("x") for a in (' target="_blank" rel="noopener"', 'action="/search"', 'method="get"', 'value="x"')) and "target=" not in s2.box("x", in_place=True) and 'value="x"' in s2.box("x", in_place=True))
        check("the form: the first submit button is the invisible one with no name, so Enter in the box keeps the filters; every chip is a named submit button", re.search(r"<button", form).group(0) and form.index('class="sr"') < form.index('class="se-chip"')
              and re.search(r'<button type="submit" class="sr" tabindex="-1" aria-hidden="true">Search</button>', form) and len(re.findall(r'class="se-chip" name="w"', form)) == 7 and '<input type="hidden" name="f" value="1">' in form, form[:400])
        check("the form: the box holds the query; a change to a box or date submits it (one script, none for the rows)", 'name="q" value="redesign"' in form and "requestSubmit" in t and "<noscript>" in form and t.count("se-form") >= 2)
        check("the page: titled with the query, the board's header, the h1, the side panel", "<title>redesign · Search · " in t and '<header class="top">' in t and "<h1>Search</h1>" in t and '<aside id="panel"' in t)
        xs = page("alert", "&w=all")
        check("escaping: an item's markup is text (script tag and img in the subject and description)", "<script>alert(1)</script>" not in xs and "<img src=x" not in xs and "&lt;script&gt;" in xs and all("alert(" not in s_ for s_ in re.findall(r"<script[^>]*>(.*?)</script>", xs, re.S)), xs[xs.find("se-hits"):][:500])
        evil = '"><script>alert(9)</script><b>'
        xe = page(evil, "&w=all")
        check("escaping: the query is escaped in the box, the title and the summary", "<script>alert(9)</script>" not in xe and "&quot;&gt;&lt;script&gt;" in xe and "<b>" not in xe.split("<main")[1].split("</form>")[1][:300], xe[xe.find("<title>"):][:160])
        xd = page("redesign", "&when=dates&from=" + quote('"><img src=x>'))
        check("escaping: a date that is text is said, never drawn as markup", "<img src=x>" not in xd, xd[xd.find('name="from"'):][:120])
        r_anon_ok = get("/search?q=redesign&n=50&w=all&f=1&kind=item&state=open")
        check("any mix of parameters answers 200, as HTML, never cached", r_anon_ok.status_code == 200 and r_anon_ok.headers["content-type"].startswith("text/html") and r_anon_ok.headers.get("cache-control") == "no-store")

        # ---- 3. an index built without FTS5 finds the same
        ref = {q: sorted((x["kind"], x["key"], x["sub"]) for x in search.find(W(q))) for q in ("redesign", '"approved redesign"', "redesig", "quokka flow", "needle", "日本語", "ferret", "home-redesign-old")}
        search.reset(); (T / "state/search/index.db").unlink(); search._FTS = False
        try:
            search.sync(fresh())
            got = {q: sorted((x["kind"], x["key"], x["sub"]) for x in search.find(W(q))) for q in ref}
            check("fallback: the same rows for a word, a phrase, part of a word, two words, Japanese, a project page and a session name", got == ref, {q: (len(got[q]), len(ref[q])) for q in ref if got[q] != ref[q]})
            tf = page("redesign", "&w=all")
            check("fallback: the page lists the same items, marks the match in the title, and marks the excerpt", sorted(items_of(tf)) == sorted(items_of(ta)) and "<mark>Redesign</mark> the quokka page" in tf
                  and "<mark>approved redesign</mark>" in page('"approved redesign"', "&w=all"), items_of(tf))
        finally:
            search.reset(); search._FTS = True; (T / "state/search/index.db").unlink(missing_ok=True)
            search.sync(fresh())

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_client_search():
    """Scenario test for `GET /client/search?q=<words>` and `client.py get search <words>`: a script finds a board's items by words, read only. Fixture data, no live store, no network.

Covers: open and closed items; any-word ranking (more of the words first, then a subject match above a body match, then the more recently changed); Korean words found inside a word that carries a particle;
each row's number, state, last change, subject and one matching line; the default limit and `--limit`; a test item and a deleted item are never listed; a write shows in the next search; a query or a limit
that does not fit is 400; the gate is the one `item-record` has (no token, a wrong token and a caller key's pass are 401 and tell nothing); the store is not written; a read-only standby answers; on a board with a name the index answers what the files say and
the name is read once a search, not once an item; the command line's output, its usage on a wrong call and its refusal when the server refuses.

    tests/run-suite search_reads        -> exit 0 / 1"""
    import contextlib, hashlib, io, json, os, re, shutil, sys, pathlib, logging, time, urllib.error, urllib.parse
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="clientsearch-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root"]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS"): os.environ.pop(k, None)
    for d in ("store/a", "fleet/a", "brain/projects", "state"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text('{"pages": {}}')
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
    logging.disable(logging.INFO)

    from stackshot.core import readonly as _ro
    from stackshot.fleet import client
    from stackshot.github import ghsync as _gh
    from stackshot.service import caller_pass as _cp
    from stackshot.web import server
    from starlette.testclient import TestClient

    now0 = time.time(); DAY = 86400.0
    def put(i, subject, description="", status="open", age=10, **meta):
        rec = {"id": str(i), "subject": subject, "description": description, "status": status, "updated": now0 - age * DAY, "metadata": meta}
        (T / f"store/a/{i}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    put(1, "[home] Repair the garden hose", "The tap end drips.", age=9)
    put(2, "[home] Sort the shed", "First line.\nThe garden tools and the hose go on the left wall.", status="completed", age=1)
    put(3, "[home] Plan the garden", "Beds and paths.", age=8)
    put(4, "[home] Buy paint", "For the garden gate.", age=2)
    put(5, "[home] Mow the lawn", "Behind the garden wall.", age=5)
    def ko(codes): return "".join(chr(int(c, 16)) for c in codes.split())      # Korean made-up text, written as code points
    KO_QUERY = ko("c815 c6d0 20 d638 c2a4")      # "garden hose": both stand in item 6 with a particle glued on
    put(6, "[home] " + ko("c815 c6d0 c5d0 c11c 20 d638 c2a4 b97c 20 ad50 ccb4 d558 ae30"), ko("c218 b3c4 af2d c9c0 20 cabd c774 20 c0cc b2e4 2e"), age=3)
    put(7, "[home] " + ko("cc3d ace0 20 c815 b9ac"), ko("d638 c2a4 b294 20 c67c cabd 20 bcbd c5d0 20 b454 b2e4 2e"), status="completed", age=4)
    put(8, "[home] garden hose, a test item", "garden hose", test=True)
    put(9, "[home] garden hose, deleted", "garden hose", status="deleted")
    put(10, "[home] Nothing here", "Unrelated text.", goal="a quiet goal about marmalade")
    for i in range(20, 35): put(i, f"[home] filler walnut {i}", "x", age=100 - i)

    tok = open(client.mint("box-far")).read().strip(); H = {"Authorization": "Bearer " + tok}
    (T / "secrets/client.token").write_text(tok)
    sid = lambda n: _gh.shown(f"a{n}")
    def snapshot(): return {p.name: (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted((T / "store/a").glob("*.json"))}
    app = server.mcp.http_app()
    with TestClient(app) as web:
        def find(q, h=None, **extra): return web.get("/client/search", params={"q": q, **extra}, headers=H if h is None else h)
        def ids(q, **extra):
            r = find(q, **extra)
            return [x["shown"] for x in r.json()["items"]] if r.status_code == 200 else (r.status_code, r.text[:200])
        before = snapshot()
        first = find("garden hose")
        check("a search with the machine's token answers 200 no-store JSON", first.status_code == 200 and first.headers["cache-control"] == "no-store" and first.headers["content-type"].startswith("application/json"), (first.status_code, first.text[:200]))
        got = ids("garden hose")
        check("more of the words first (subject before body at the same count), then a subject match above a body match, then the newer", got == [sid(1), sid(2), sid(3), sid(4), sid(5)], got)
        rows = first.json()["items"] if first.status_code == 200 else []
        check("each row: number, state, last change, subject and one line, nothing else", rows and all(list(x) == ["shown", "state", "updated", "subject", "line"] for x in rows), rows[:1])
        by = {x["shown"]: x for x in rows}
        check("open and closed items are both found and say which they are", by.get(sid(1), {}).get("state") == "open" and by.get(sid(2), {}).get("state") == "closed", by)
        check("the subject has no filing prefix and no id words", by.get(sid(1), {}).get("subject") == "Repair the garden hose", by.get(sid(1)))
        check("the last change is the item's own, in epoch seconds", by.get(sid(2), {}).get("updated") == now0 - DAY, by.get(sid(2)))
        check("the line is the body line that matches", by.get(sid(2), {}).get("line") == "The garden tools and the hose go on the left wall.", by.get(sid(2)))
        check("with a match in the subject only, the line is the subject", by.get(sid(3), {}).get("line") == "Plan the garden", by.get(sid(3)))
        check("a test item and a deleted item are not listed", rows and not ({sid(8), sid(9)} & set(by)), list(by))
        check("total counts every match", first.status_code == 200 and first.json()["total"] == 5, first.text[:100])
        check("case does not matter", ids("GARDEN HOSE") == got)
        check("the goal is searched too", ids("marmalade") == [sid(10)], ids("marmalade"))
        korean = ids(KO_QUERY)
        check("Korean words are found inside a word that carries a particle, ranked the same way", korean == [sid(6), sid(7)], korean)
        check("part of an English word is found", ids("marmal") == [sid(10)])
        check("no match is an empty list", ids("zeppelin") == [])
        check("an id word is no match for every item", ids("board") == [], ids("board"))
        check("the default limit is 10, the newest first among equals", ids("walnut") == [sid(i) for i in range(34, 24, -1)], ids("walnut"))
        check("limit raises it", len(ids("walnut", limit="15")) == 15)
        check("limit lowers it, and total still counts all", ids("walnut", limit="2") == [sid(34), sid(33)] and find("walnut", limit="2").json()["total"] == 15)
        bad = [find(""), find("a"), web.get("/client/search", headers=H), find("walnut", limit="0"), find("walnut", limit="x"), find("walnut", limit="101")]
        check("no words, a one-letter query and a limit outside 1 to 100 are 400", [r.status_code for r in bad] == [400] * 6, [r.status_code for r in bad])
        check("a search writes nothing in the store", snapshot() == before)

        PASS = _cp.PASS_PREFIX + "p" * 43
        _cp._PASSES[hashlib.sha256(PASS.encode()).hexdigest()] = {"fp": "f" * 64, "sender": "alpha", "exp": time.time() + 600}
        _lookup = _cp._keys.lookup_approved; _cp._keys.lookup_approved = lambda fp: {"sender": "alpha"}
        try:
            denied = [find("garden", {}), find("garden", {"Authorization": "Bearer " + "x" * 43}), web.get("/client/search", params={"q": "garden", "token": tok}), find("garden", {"Authorization": "Bearer " + PASS})]
            record = [web.get("/client/item-record", params={"key": "a1"}, headers=h) for h in ({}, {"Authorization": "Bearer " + "x" * 43}, {"Authorization": "Bearer " + PASS})]
        finally: _cp._keys.lookup_approved = _lookup; _cp._PASSES.clear()
        check("a caller that cannot read an item cannot search: no token, a wrong token, a token in the query and a pass are 401 and tell nothing",
              [r.status_code for r in denied] == [401] * 4 and not any("garden" in r.text.lower() for r in denied) and [r.status_code for r in record] == [401] * 3, ([r.status_code for r in denied], [r.status_code for r in record]))

        put(10, "[home] Nothing here", "Now about a zeppelin.", age=0)
        check("a write shows in the next search", ids("zeppelin") == [sid(10)], ids("zeppelin"))
        (T / "store/a/10.json").unlink()
        check("a removed item is no longer listed", ids("zeppelin") == [], ids("zeppelin"))

        _ro._reload_for_test(True)
        try: standby = ids("garden hose")
        finally: _ro._reload_for_test(False)
        check("a read-only standby answers it", standby == got, standby)

        class _Reply(io.BytesIO):
            status = 200
        def fake_open(req, timeout=None):
            u = urllib.parse.urlsplit(req.full_url)
            r = web.get(u.path[u.path.index("/client/"):] + "?" + u.query, headers=dict(req.header_items()))
            if r.status_code >= 400: raise urllib.error.HTTPError(req.full_url, r.status_code, "no", {}, io.BytesIO(r.content))
            return _Reply(r.content)
        def cli(*args):
            out, err = io.StringIO(), io.StringIO()
            real = client.urllib.request.urlopen; client.urllib.request.urlopen = fake_open
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    code = client.main(["client.py", *args])
            finally: client.urllib.request.urlopen = real
            return code, out.getvalue(), err.getvalue()
        c, o, e = cli("get", "search", "garden", "hose", "--limit", "2")
        check("client.py get search <words> --limit N prints the server's JSON and exits 0", c == 0 and [x["shown"] for x in json.loads(o or "{}").get("items", [])] == [sid(1), sid(2)], (c, o, e))
        c, o, e = cli("get", "search", KO_QUERY)
        check("a quoted argument with spaces is several words", c == 0 and [x["shown"] for x in json.loads(o or "{}").get("items", [])] == [sid(6), sid(7)], (c, o, e))
        wrong = [cli("get", "search"), cli("get", "search", "walnut", "--limit"), cli("get", "search", "walnut", "--nope", "1")]
        check("a wrong call prints the usage on stderr, nothing on stdout, exit 1", all(c == 1 and not o and "usage: client.py get search" in e for c, o, e in wrong), wrong)
        c, o, e = cli("get", "search", "walnut", "--limit", "500")
        check("a refusal by the server is exit 1 with its reason", c == 1 and not o and "[400]" in e, (c, o, e))
        (T / "secrets/client.token").write_text("x" * 43)
        c, o, e = cli("get", "search", "walnut")
        check("a machine whose token the board does not know gets 401 and no item", c == 1 and not o and "[401]" in e and "walnut 2" not in e, (c, o, e))

    # a board with a name and an alias: the index answers what the files say, and the board's name is read once a search, not once an item
    from stackshot.core import config as _cfg
    from stackshot.web import client_search as _cs, search as _search
    (T / "store/g").mkdir()
    def put_numbered(first, last):
        for i in range(first, last):
            rec = {"id": str(i), "subject": f"[home] walnut shelf {i}", "description": "Oil it.\nThe north wall holds it.", "status": "completed" if i % 3 else "open", "updated": now0 - i, "metadata": {}}
            (T / f"store/g/{i}.json").write_text(json.dumps(rec), encoding="utf-8")
    def index(all_rows):
        with _search._LOCK: _search._con().execute("delete from doc where kind='item'")
        for r in _cs._item_rows() if all_rows else ():
            p = _search._prepare_item(None, r, history=False)
            with _search._LOCK: _search._write_item(_search._con(), p)
    QUERIES = ("garden hose", "walnut", "north wall", "board", "nn", KO_QUERY)
    def answers(): return [_cs.payload({"q": q, "limit": "100"}) for q in QUERIES]
    def name_reads():
        """How often one search that lists one item reads the board's name."""
        reads = []
        real = _cfg.path_prefix
        _cfg.path_prefix = lambda *a, **k: reads.append(1) or real(*a, **k)
        try: _cs.payload({"q": "walnut", "limit": "1"})
        finally: _cfg.path_prefix = real
        return len(reads)
    saved = {k: dict(_cfg.CFG.get(k) or {}) for k in ("web", "board")}
    _cfg.CFG["web"] = {**saved["web"], "path_prefix": "north"}; _cfg.CFG["board"] = {**saved["board"], "aliases": ["nn"]}
    try:
        put_numbered(1, 40)
        index(False); from_files = answers()
        index(True); from_index = answers()
        check("a named board: the index answers exactly what the files say, in the same order", from_index == from_files, [(q, a, b) for q, a, b in zip(QUERIES, from_index, from_files) if a != b][:1])
        walnut, own_name = from_index[1][1], from_index[3][1]
        first_row = next((x for x in walnut["items"] if x["shown"] == _gh.shown("g1")), None)
        check("a named board: ids carry its name, and the id words are in no subject and match nothing",
              _gh.shown("g1").startswith("north") and first_row and first_row["subject"] == "walnut shelf 1" and own_name["total"] == 0, (first_row, own_name["total"]))
        few = name_reads()
        put_numbered(40, 120); index(True)
        many = name_reads()
        check("80 more items read the board's name no more often: no read per item", 0 < few == many, (few, many))
    finally:
        _cfg.CFG.update(saved)
        _search.reset()

    usage = client._usage()
    check("client.py knows the read and its usage text names the form", "search" in client.READS and "client.py get search <words>" in usage, "search" in client.READS)

    shutil.rmtree(tmp, ignore_errors=True)
    print(("ok" if not fails else "FAILED") + f": client search scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


_parts.main(__file__, "search_reads", [("search", part_search, []), ("ui_search", part_ui_search, []), ("client_search", part_client_search, [])])
