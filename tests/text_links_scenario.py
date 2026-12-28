"""Links in item text.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite text_links  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts, _env


def part_links():
    """Scenario test for linked item ids in tool replies (server.py `_LinkIds`) — fixture data, no live store, no network.

Every tool is called once through fastmcp's in-memory client, the way a session calls it. Covers: an item id in a reply, its
subject, description and next, a relay or nag line and a refusal, written as [id](<board_url>/items/<id>); the base taken from
[instance] board_url; an id already linked, inside a URL or inline code, glued to a word, a hyphen or a version, or naming no
item (p1) left alone; a JSON reply left as it is.

    tests/run-suite text_links        → exit 0 / 1"""
    import asyncio, json, logging, os, pathlib, re, sys, tempfile
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="linkstest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org/"', toml); assert n == 1
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    S, A = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    (T / "fleet/a/sessions.json").write_text(json.dumps({S: {"name": "home-x", "machine": "a", "url": "", "seen": "x"}, A: {"name": "home-x-main", "machine": "a", "url": "", "seen": "x"}}))
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    page = {"title": "X", "name": "X", "org": "home", "tags": [], "type": "project", "session": "home-x", "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/x"}
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/x": page}})); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def item(i, **kw): (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "A thing. It lives here. Done when done.", "status": "open", "metadata": {"owner": A, "project": "projects/x"}, "updated": 1.0, **kw}))
    item(1); item(2, subject="[home] item 2, after a1", description="- Follows a1.\n- It lives here\n- Done when a1 is a1.")
    push_log = T / "push.log"
    (T / "fakepush.py").write_text(f"import sys, json\nopen({str(push_log)!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\nprint('delivered → ' + sys.argv[-2])\n")
    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.web import server
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web import middleware as _wmw
    from stackshot.service import telling
    from stackshot.core import instance as _core_instance
    _env.no_publish(); telling.PUSH = [sys.executable, str(T / "fakepush.py")]
    from fastmcp import Client
    L = lambda gid: f"[{gid}](https://board.example.org/items/{gid})"

    STRUCT = []      # every reply's structuredContent: claude.ai shows that copy of a `-> str` tool's reply ({"result": <text>}), not the text

    async def call(name, args):
        async with Client(server.mcp) as c:
            r = await c.session.call_tool(name, args)        # the raw MCP reply, as a connector receives it
            text = "".join(getattr(x, "text", "") for x in r.content)
            STRUCT.append((name, text, r.structured_content))
            return bool(r.is_error), text

    def run(tool, **args): return asyncio.run(call(tool, args))

    # ---- the link itself (_link_ids)
    lk = _wmw._link_ids
    check("an item id → a link to its page, from [instance] board_url (its trailing slash dropped)", lk("see a1 now") == f"see {L('a1')} now", lk("see a1 now"))
    check("each id in a line; punctuation around it kept", lk("a1, a2. (a1)") == f"{L('a1')}, {L('a2')}. ({L('a1')})", lk("a1, a2. (a1)"))
    check("an id already linked is left alone (no double link)", lk(f"see {L('a1')}") == f"see {L('a1')}" and lk(lk("a1")) == L("a1"), lk(f"see {L('a1')}"))
    check("…as is a markdown link with other text", lk("[the first](https://x.example/a1)") == "[the first](https://x.example/a1)")
    check("an id inside a URL is left alone", lk("https://board.example.org/items/a1 and https://x.example/#task-a-1?q=a1") == "https://board.example.org/items/a1 and https://x.example/#task-a-1?q=a1")
    check("an id inside inline code is left alone", lk("run `client.py recycle-due --item a1`") == "run `client.py recycle-due --item a1`")
    check("an id-like string glued to a word, a hyphen, a path or a version is left alone",
          lk("ba1 a1b a1-x x-a1 /a1 w1.2 a1.5 a1_x") == "ba1 a1b a1-x x-a1 /a1 w1.2 a1.5 a1_x", lk("ba1 a1b a1-x x-a1 /a1 w1.2 a1.5 a1_x"))
    check("a token that names no item stays plain (priority p1, an unknown s99)", lk("p1 s99 a1") == f"p1 s99 {L('a1')}", lk("p1 s99 a1"))
    mails = "a1@example.com kim+a1@example.org <a2@mail.example.com> mailto:a1@example.com invite(address=\"o'a1+a2@example.com\", remove=true) draft to a1@example.com."
    check("an id inside an email address is left alone", lk(mails) == mails, lk(mails))
    check("…and an id beside an address is still linked", lk("a1: kim@example.com, a2.") == f"{L('a1')}: kim@example.com, {L('a2')}.", lk("a1: kim@example.com, a2."))
    check("a JSON reply is left as it is", lk('{"id": "a1"}') == '{"id": "a1"}' and lk('[{"gid": "a1"}]') == '[{"gid": "a1"}]')
    check("a reply that only starts with a bracket is still linked", lk("[nag] a1 owes") == f"[nag] {L('a1')} owes", lk("[nag] a1 owes"))
    _bu = _core_instance.BOARD_URL; _core_instance.BOARD_URL = ""
    check("no board_url configured: the text unchanged", lk("a1") == "a1"); _core_instance.BOARD_URL = _bu

    # ---- one call of each tool, through the MCP client
    err, out = run("get", item_id="a2")
    check("get: the id, and an id in the subject and description, linked", not err and out.startswith(f"{L('a2')} [open] home · item 2, after {L('a1')}") and f"Follows {L('a1')}." in out and f"Done when {L('a1')} is {L('a1')}." in out, out)
    err, out = run("create", subject="[home] made after a1", description="- Goal: Made after a1\n- It lives here\n- Done when done", project="projects/x", owner="home-x-main", next="home-x-main: ask about a2")
    gid = re.search(r"created \[([a-z]\d+)\]", out); gid = gid.group(1) if gid else ""
    check("create: the new id and the ids in subject, description and next linked", not err and gid and out.startswith(f"created {L(gid)}") and f"made after {L('a1')}" in out and f"home-x-main: ask about {L('a2')}" in out, out)
    check("create: the owner's page-debt line links the id too", f"({L(gid)}," in out or f"{L(gid)}" in out.split("[nag]")[-1], out)
    err, out = run("update", item_id="a1", next="home-x-main: then close a2", sender="home-x-main")
    check("update: the id and an id in next linked", not err and out.startswith(f"updated {L('a1')}.") and f"home-x-main: then close {L('a2')}" in out, out)
    check("update: the relay line to the writer links nothing that is no item, and keeps its URL whole", "https://board.example.org/items/a1)" in out and "](https://board.example.org/items/[" not in out, out)
    err, out = run("update", item_id="a1", description=f"- Goal: Copied from a reply: see {L('a2')}.\n- It lives here\n- Done when done", sender="home-x-main")
    check("a linked id copied back into a write is stored plain", json.loads((T / "store/a/1.json").read_text())["description"] == "- Goal: Copied from a reply: see a2.\n- It lives here\n- Done when done", (T / "store/a/1.json").read_text())
    check("…and shown linked again in the reply", f"see {L('a2')}." in out, out)
    check("an unrelated markdown link in a write is kept", _wmw._unlink_ids("[a2](https://x.example/items/a2) and [x](https://board.example.org/items/a3)") == "[a2](https://x.example/items/a2) and [x](https://board.example.org/items/a3)")
    err, out = run("confirm", item_id="a2", sender="home-x")
    check("confirm: linked", not err and out.startswith(f"confirmed {L('a2')} at"), out)
    err, out = run("complete", item_id="a2")
    check("complete: a refusal links the id it names", err and f"closing {L('a2')} needs" in out, out)
    err, out = run("complete", item_id="a2", outcome="superseded", superseded_by="a1", reason="folded into a1", description="- Folded into a1 with its work", sender="home-x")
    check("complete: the id, superseded_by and the reason linked", not err and L("a2") in out and f"folded into {L('a1')}" in out, out)
    err, out = run("brief")
    check("brief: item ids linked", not err and L("a1") in out, out[:600])
    from stackshot.core import config as _cfg_links
    _cfg_links.CFG.setdefault("board", {})["kind"] = "personal"   # the personal board lists the whole fleet
    err, out = run("sessions", name="home-x-main")
    check("sessions: answers, and a version or machine name is never taken for an id", not err and "home-x-main" in out and "](" not in out, out[:600])
    _cfg_links.CFG["board"].pop("kind", None)
    err, out = run("anchors", project="projects/x", add=["https://github.com/example/repo/issues/1"], items=["a1"])
    check("anchors: the scoped id linked, the anchor URL whole", not err and L("a1") in out and "https://github.com/example/repo/issues/1" in out, out)
    from stackshot.router import routing
    nid = routing.record("projects/x", kind="board", to=S, label="board a1", who="home-x-main", text="changed: a1", url="", target="for home-x-main", pilot=True)
    err, out = run("route", notice=nid, ruling="dropped", reason="a1 is already handled", sender="home-x")
    check("route: an id in the ruling's reason linked", not err and f"{L('a1')} is already handled" in out, out)
    err, out = run("message", to="home-x", text="about a1", sender="home-x-main")
    check("message: the reply comes back (no id in it to link, nothing broken)", not err and "home-x" in out, out)
    sent = [json.loads(l) for l in push_log.read_text().splitlines()] if push_log.exists() else []
    check("message: what is delivered keeps the sender's own text (only tool replies are linked)", any(a[-1].count("about a1") == 1 and "](https://" not in a[-1].split("\n")[1] for a in sent), sent[-1:])
    err, out = run("rules")
    check("rules: answers", not err and len(out) > 0, out[:300])
    err, out = run("bump_versions")
    check("bump_versions: answers", len(out) > 0, out[:300])

    bad = [(n, sc) for n, t, sc in STRUCT if sc is not None and sc.get("result") != t]
    check("every reply's structuredContent result carries the same linked text (claude.ai shows that copy)", STRUCT and not bad, bad[:2])
    check("…and one was actually checked with a link in it", any(sc and L("a1") in str(sc.get("result")) for n, t, sc in STRUCT), [n for n, t, sc in STRUCT if sc])

    print(("ok" if not fails else "FAILED") + f": links scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_item_links():
    """Scenario test for the one writer of item links (github/ghsync.py `item_link`, over the page path `item_page` / `item_path`) — fixture data, no live store, no network.

Every link stackshot writes to an item is `<site root>/<board name>/items/<id>` (ghsync.item_link), the item's full view: the board in it says where the item lives and no `board=` is in it, so opening it never sets the home page's board chip. [instance] board_url is
the site root; a value that still ends in the board's name (`https://<host>/<address>`, the old form) is read as that root and that name and writes the same link. A board with no name (no prefix, no shell) writes
`https://<host>/items/N`, byte for byte as before. Covers:
- a grep (the syntax tree of every module under stackshot/): no string spells a page address "/items/..." outside the builder, except the listed readers, route tables and page scripts;
- a producer table: no file joins the board's address and an item path itself (a new producer that bypasses `item_link` fails here), and the writer is called with board_url written every way, for both boards, with real keys;
- the same checks with and without a path in board_url: `_item_url`, `telling.notice_link` (and its no-board fallback), the mirrored issue's footer link, the reverse a write stores
  (`_unlink_ids`, which takes the new form and the old bare-origin form), the canvas page's item link check, and the claim audiences (the board's address and the origin, so a
  claim signed with the old string still holds after the switch).

    tests/run-suite text_links        → exit 0 / 1"""
    import ast, json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="itemlinks-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^board_url = "[^"]*"', 'board_url = "https://board.example.org"', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    sys.path.insert(0, STACK); logging.disable(logging.CRITICAL)
    fails = []
    def check(name, cond, got=None):
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))

    # ---- the grep: where a string may spell an item page's address
    ALLOWED = {      # path -> why a string there may hold "/items/"
        "stackshot/github/ghsync.py": "the builder",
        "stackshot/model/ids.py": "reads an address (the matchers of an id in a path or a text)",
        "stackshot/model/bare_board_id.py": "reads an address (the matcher of the board an item link names)",
        "stackshot/projects/pages.py": "reads an address (a matcher)",
        "stackshot/web/legacy_redirect.py": "reads an address (the old root item address's matcher)",
        "stackshot/router/router_live.py": "reads an address (a matcher)",
        "stackshot/web/routes/answers.py": "reads an address (the back path matcher) and registers the write routes",
        "stackshot/web/routes/answer_frame.py": "registers its route and reads the route's name",
        "stackshot/web/routes/brief.py": "registers its route",
        "stackshot/web/auth/render_cookie.py": "reads an address (the page-view matcher of the read-only cookie)",
        "stackshot/web/routes/memo_files.py": "registers its routes",
        "stackshot/web/routes/sessions_proxy.py": "reads an address (the matcher of the pages drawn in the manager's frame)",
        "stackshot/web/routes/client_api.py": "registers the client routes",
        "stackshot/web/app.py": "the write-route guard's path prefixes",
        "stackshot/web/member_reach.py": "the route templates a member's request is matched against (compared, not linked)",
        "stackshot/web/tools/get.py": "the client files route (a machine address, not a page)",
        "stackshot/fleet/client.py": "a request path to the board's own API",
        "stackshot/web/ui/brief_assets.py": "a page script: its root is replaced by the prefix when the page is drawn",
        "stackshot/web/ui/static/brief.js": "a page script: its root is replaced by the prefix when the page is drawn",
        "stackshot/web/ui/static/home.js": "a page script: its root is replaced by the prefix when the page is drawn",
        "stackshot/web/ui/render.py": "a page script: its root is replaced by the prefix when the page is drawn",
    }
    def strings(path):
        t = ast.parse(path.read_text(encoding="utf-8"))
        docs = set()
        for n in ast.walk(t):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                docs.add(id(n.body[0].value))
        for n in ast.walk(t):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                yield n.lineno, n.value
    bad = []
    for p in sorted((pathlib.Path(STACK) / "stackshot").rglob("*.py")):
        rel = str(p.relative_to(STACK))
        if rel in ALLOWED: continue
        for line, s in strings(p):
            if "/items/" in s or s.startswith("items/"): bad.append(f"{rel}:{line}: {s[:60]!r}")
    for p in sorted((pathlib.Path(STACK) / "stackshot").rglob("*.js")):      # the page scripts kept as files (web/ui/static/), read whole
        rel = str(p.relative_to(STACK))
        if rel not in ALLOWED and "/items/" in p.read_text(encoding="utf-8"): bad.append(rel)
    check("no string outside the builder (and the listed readers) spells an item page address: use ghsync.item_page / item_path", not bad, bad)
    b = pathlib.Path(STACK, "stackshot/github/ghsync.py"); check("the builder itself spells /items/ once", sum(s.count("/items/") for _l, s in strings(b)) == 1)

    # ---- the same output, with and without a path in board_url
    from stackshot.github import ghsync as _gh
    from stackshot.core import instance as _inst
    from stackshot.core import config as _cfg
    from stackshot.model import ids as _ids
    from stackshot.service import telling, canvas_page
    from stackshot.web import middleware as _mw
    from stackshot.service import caller_pass
    ORIGIN = "https://board.example.org"; BW = "bo" + "ard"
    n7 = _gh.href_id("g7")
    _real_prefix = _cfg.path_prefix
    _cfg.path_prefix = lambda cfg=None: ""      # no board name of its own here: a name comes from the board_url's last part, as on a client box
    check("item_page / item_path", _gh.item_page("s5") == "/items/s5" and _gh.item_page("7", "/brief") == "/items/7/brief" and _gh.item_path("g7", "/answer") == f"/items/{n7}/answer")
    for prefix in ("", "/zebra"):
        base = ORIGIN + prefix; tag = prefix or "no prefix"
        _inst.BOARD_URL = base + "/"
        _gh.board_url = lambda base=base: base
        name = prefix.strip("/")
        canon = lambda key: f"{ORIGIN}/{name}/items/{key}" if name else f"{ORIGIN}/items/{key}"      # the one address, whichever way board_url is written
        check(f"{tag}: _item_url", _ids._item_url("g7") == canon(n7), _ids._item_url("g7"))
        check(f"{tag}: _item_url of a letter id", _ids._item_url("s5") == canon("s5"), _ids._item_url("s5"))
        check(f"{tag}: notice_link", telling.notice_link("g7") == canon(n7))
        _inst.BOARD_URL = ""
        check(f"{tag}: notice_link with no board address is the bare path", telling.notice_link("g7") == f"/items/{n7}", telling.notice_link("g7"))
        _inst.BOARD_URL = base
        body = _gh.body_of("g7", {"subject": "x"})
        check(f"{tag}: the mirrored issue's footer link", f"]({canon(n7)})" in body, body)
        # the reverse a write stores: the link as the board writes it now (the canonical address), the page address of the old forms, and the one from before the board had a name
        for form, start, mid in ((("canonical", ORIGIN, f"/{name}/items/"), ("older query", ORIGIN, f"/?item={name}/")) if name else ()) + (("page", base, "/items/"), ("old", ORIGIN, "/items/")):
            got = _mw._unlink_ids(f"see [board#{n7}]({start}{mid}{n7}) now")
            check(f"{tag}: unlink a board#N link ({form} form)", got == f"see board#{n7} now", got)
            check(f"{tag}: unlink a letter id link ({form} form)", _mw._unlink_ids(f"[s5]({start}{mid}s5)") == "s5")
            check(f"{tag}: unlink a temporary id link ({form} form)", _mw._unlink_ids(f"[{BW}-tmp-m#3]({start}{mid}{BW}-tmp-m-3)") == f"{BW}-tmp-m#3")
            got = canvas_page.item_link(f'<a href="{start}{mid}{n7}">board#{n7}</a>', base)
            check(f"{tag}: the canvas page's item link ({form} form)", got == int(n7), got)
        other = "[s5](https://other.example.org/items/s5)"
        check(f"{tag}: another host's link stays", _mw._unlink_ids(other) == other)
        under_other = f"[s5]({ORIGIN}/other/items/s5)"
        check(f"{tag}: a link on this host under another address stays", prefix == "" or _mw._unlink_ids(under_other) == under_other)
        # a claim's audience: the board's address and its origin (the string a claim carried before the board had a name)
        _real = _cfg.get
        _cfg.get = lambda sec, key=None, *a, **k: base + "/" if (sec, key) == ("instance", "board_url") else _real(sec, key, *a, **k)
        try: auds = caller_pass._audiences()
        finally: _cfg.get = _real
        check(f"{tag}: claim audiences", auds == {base, ORIGIN}, auds)

    # the writer with board_url written every way, for two boards, with item numbers of the size a real board holds (four digits, three digits): the same address, `board=` nowhere, a name only in the path
    sys.path.insert(0, str(pathlib.Path(STACK, "tools")))
    import move_item as M
    for board_name, number, gid in (("north", 2570, "g2570"), ("south-dev", 896, "g896")):
        here = f"{ORIGIN}/{board_name}/items/{number}"
        for written in (ORIGIN, ORIGIN + "/", f"{ORIGIN}/{board_name}", f"{ORIGIN}/{board_name}/"):
            _inst.BOARD_URL = written; _gh.board_url = lambda w=written: w.rstrip("/"); _cfg.path_prefix = lambda cfg=None, n=board_name: "/" + n
            tag = f"{board_name}#{number}, board_url {written!r}"
            check(f"{tag}: the one canonical address", _ids._item_url(gid) == here and telling.notice_link(gid) == here, (_ids._item_url(gid), telling.notice_link(gid), here))
            check(f"{tag}: no `board=`, no `item=` query", "board=" not in _ids._item_url(gid) and "item=" not in _ids._item_url(gid), _ids._item_url(gid))
            check(f"{tag}: the mirrored issue's footer link", f"]({here})" in _gh.body_of(gid, {"subject": "x"}), _gh.body_of(gid, {"subject": "x"}))
            check(f"{tag}: a message holding the address names the item", [m.group(2) for m in _ids._ITEM_REF.finditer(f"see {here} please")] == [str(number)], [m.groups() for m in _ids._ITEM_REF.finditer(f"see {here} please")])
            check(f"{tag}: the board's other pages keep its name (a canvas, the machines' routes)", _gh.board_base(written) == f"{ORIGIN}/{board_name}", _gh.board_base(written))
            _real_get = _cfg.get
            _cfg.get = lambda sec, key=None, *a, w=written, **k: w if (sec, key) == ("instance", "board_url") else _real_get(sec, key, *a, **k)
            try: auds = caller_pass._audiences()
            finally: _cfg.get = _real_get
            check(f"{tag}: a claim signed with the board's address with or without its name holds", {ORIGIN, f"{ORIGIN}/{board_name}"} <= auds, auds)
        for written in (ORIGIN, f"{ORIGIN}/{board_name}"):
            b = M.Board(name=board_name, config=T, cfg={}, store=T, state=T, issue_ids=True, issue_letter="g", local_letter="l", board_url=written, words=(board_name,))
            check(f"tools/move_item.py {board_name}#{number}, board_url {written!r}: its link is the canonical address", b.link(gid) == here, b.link(gid))
    _cfg.path_prefix = lambda cfg=None: ""

    # the producer table: a file that joins the board's address and an item path itself is a producer that bypasses the writer, and fails here
    PRODUCERS = {      # file -> what it writes, every one through ghsync.item_link (or _item_url, which is it)
        "stackshot/github/ghsync.py": "the mirrored issue's footer link",
        "stackshot/model/ids.py": "_item_url: notices, Slack posts, mail, tool replies, the answer and ask lines",
        "stackshot/service/client_reads.py": "the client reads' item urls (your-move, mine, test-items)",
        "stackshot/service/github_events.py": "the notice of an item that took its issue number",
        "stackshot/web/render.py": "the your-move rows' urls",
        "stackshot/service/telling.py": "notice_link, through _item_url",
        "tools/move_item.py": "the moved-from and moved-to links of an item",
    }
    WRITER = re.compile(r"item_link|_item_url|item_address|notice_link")
    check("every file the producer table names calls the writer", all(WRITER.search(pathlib.Path(STACK, f).read_text(encoding="utf-8")) for f in PRODUCERS), [f for f in PRODUCERS if not WRITER.search(pathlib.Path(STACK, f).read_text(encoding="utf-8"))])
    JOINS = re.compile(r"(?:BOARD_URL|board_url\(\)|\bbase\b|\bbu\b|\broot\b)[^\n#]{0,60}\bitem_(?:path|page)\(|\bitem_(?:path|page)\([^\n#]{0,60}(?:BOARD_URL|board_url\(\))")
    JOIN_OK = {      # a join that is no item link: file -> why
        "stackshot/service/canvas_write.py": "the hint of how to link a canvas page's item: the page address, which the frame's link handler (canvas_bar LINK_FN) reads",
        "stackshot/github/ghsync.py": "the writer itself (item_address)",
        "stackshot/web/tools/files.py": "the machines' file route, not an item page",
    }
    joins = []
    for root_dir in ("stackshot", "tools"):
        for p in sorted((pathlib.Path(STACK) / root_dir).rglob("*.py")):
            rel = str(p.relative_to(STACK))
            if rel in JOIN_OK: continue
            for no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith(("#", '"', "'")): continue
                if "item_link(" not in line and JOINS.search(line.split("  # ", 1)[0]): joins.append(f"{rel}:{no}: {line.strip()[:90]}")
    check("no file joins the board's address and an item path itself: every item link goes through ghsync.item_link", not joins, joins)
    _cfg.path_prefix = _real_prefix

    # no prefix: exactly the strings the board wrote before the builder
    _inst.BOARD_URL = ORIGIN
    check("no prefix: the link is byte for byte the old one", _ids._item_url("g7") == f"{ORIGIN}/items/{n7}" and telling.notice_link("g7") == f"{ORIGIN}/items/{n7}")

    # the canvas tool and the links: a read answers the page's source untouched, a save stores a page plain, another tool's reply is still linked
    import asyncio, types
    (T / "store/g").mkdir(exist_ok=True); (T / f"store/g/{n7}.json").write_text(json.dumps({"id": n7, "subject": "x"}))
    _inst.BOARD_URL = ORIGIN; _gh.board_url = lambda: ORIGIN
    PLAIN = f'<p><a href="{ORIGIN}/items/{n7}">board#{n7}</a> and g{n7}</p>'
    LINKED = f'<p><a href="{ORIGIN}/items/{n7}">[board#{n7}]({ORIGIN}/items/{n7})</a></p>'
    def call(name, args, text):
        seen = []
        async def nxt(ctx):
            seen.append(dict(ctx.message.arguments))
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=text)], structured_content={"result": text})
        ctx = types.SimpleNamespace(message=types.SimpleNamespace(name=name, arguments=args))
        r = asyncio.run(_mw._LinkIds().on_call_tool(ctx, nxt))
        return r, seen[0]
    r, _a = call("canvas", {"action": "read", "number": 7}, PLAIN)
    check("canvas read: the reply is byte-identical, in content and structured_content", r.content[0].text == PLAIN and r.structured_content["result"] == PLAIN, (r.content[0].text, r.structured_content))
    r, _a = call("canvas", {"action": "list"}, f"7 12 bytes now {ORIGIN}/canvas/7 board#{n7}")
    check("canvas list: the reply stays linked", f"[board#{n7}]({ORIGIN}/items/{n7})" in r.content[0].text, r.content[0].text)
    for act in ("add", "update"):
        r, a = call("canvas", {"action": act, "number": 7, "page": LINKED, "title": f"board#{n7}"}, "ok")
        check(f"canvas {act}: a linked board id in the page is stored plain", a["page"] == f'<p><a href="{ORIGIN}/items/{n7}">board#{n7}</a></p>', a["page"])
        check(f"canvas {act}: the other arguments are untouched", a["title"] == f"board#{n7}" and a["action"] == act and a["number"] == 7, a)
    r, _a = call("get", {"id": "g" + n7}, f"see board#{n7}")
    check("another tool's reply (get) is still linked", r.content[0].text == f"see [board#{n7}]({ORIGIN}/items/{n7})" and r.structured_content["result"] == r.content[0].text, r.content[0].text)

    print("ok" if not fails else f"{len(fails)} failed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "text_links", [("links", part_links, []), ("item_links", part_item_links, [])])
