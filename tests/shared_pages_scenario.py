"""Canvases: the pages an agent shares with the board's owner, what a canvas page is checked for and given, and the canvas-words notice.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite shared_pages  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_canvas():
    """Scenario test for canvases: pages an agent shares with the board's owner, kept and served by the board (docs/canvas.md) — fixture data, the HTTP routes
through Starlette's test client, no live store, no network.

Covers: POST /client/canvas-import is refused unless [canvas] import is true, needs a machine token, keeps a page's number, version ids, bytes, hash and times, can be rerun (the same
content is skipped, different content is refused unless newer, a version never changes), and refuses bad input with nothing written; a standby takes no import. Both read routes, /canvas/<n> and
/canvas/<n>/versions/<id>, open an imported page in a shell whose frame is sandboxed with scripts only, and the raw route serves the stored bytes unchanged. Every answer under /canvas and
/mockup, signed in and signed out (pages, redirects, 401, 404, 405, 500, the standby's 503), carries the isolation headers. Creating and editing through /canvas is refused. A page that runs in
the frame has an opaque origin, which no write route of the board accepts. No GET route of the board changes its state, and a request that comes from a canvas neither signs out, renews nor starts a sign-in.
What a browser enforces from these headers is tests/canvas_check.py (CI).

    tests/run-suite shared_pages        → exit 0 / 1"""
    import base64, hashlib, json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="canvastest-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"
    EMAIL = "oliver@example.org"
    TOKEN = "canvas-test-token-" + "x" * 30


    def write_toml():
        toml = _instance.apply(_instance.base_toml())
        toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
        for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                         ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
            toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
        toml = _instance.set_person(toml)
        for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                         (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
            toml, n = re.subn(pat, rep, toml); assert n == 1, pat
        (T / "stackshot.toml").write_text(toml, encoding="utf-8")


    write_toml()
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item a1", "description": "A thing. It lives here. Finished when it works.", "status": "open",
                                                  "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                  "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"],
                                                               "ask": "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"}}))
    (T / "secrets/clients.json").write_text(json.dumps({"testbox": {"sha256": hashlib.sha256(TOKEN.encode()).hexdigest()}}))

    from starlette.testclient import TestClient
    from stackshot.web import server
    from stackshot.web import answers as _web_answers
    from stackshot.web.auth import signin as _signin
    from stackshot.core import config as _cfg
    from stackshot.core import readonly as _ro

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
        if not ok:
            FAILS.append(name)


    _signin._auth_mode = lambda: "oauth"          # the board's own sign-in on, [auth] ui_open = false as this config has it
    COOKIE = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))       # an hour left of its days: a visit renews it
    AUTH = {"Authorization": "Bearer " + TOKEN}
    CANVAS_STORE = T / "state/canvas"


    def tree(*roots):
        """{path: hash} of every file under the instance's folders; lock files and the request logs (state/requests, state/arrivals: a line for every request, GET included, kept as a record of requests and not as the board's state; a standby writes neither, which the requestlog and arrivals suites check) left out."""
        out = {}
        for base in roots or ("state", "store", "secrets", "brain"):
            for p in sorted((T / base).rglob("*")):
                if p.is_file() and not p.name.endswith(".lock") and not str(p.relative_to(T)).startswith(("state/requests/", "state/arrivals/", "state/access/")):
                    out[str(p.relative_to(T))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out


    def changed(before, after):
        return sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))


    V1, V2 = "20261101T080000.000001Z", "20261102T093000.500000Z"
    PAGE = ('<!doctype html><meta name="viewport" content="width=device-width"><title>Plan</title><body data-m="current">' + chr(0xE9) + '<script>1</script></body>').encode()
    OLD1 = b'<!doctype html><title>Plan</title><body data-m="first">one</body>'
    OLD2 = b'<!doctype html><title>Plan</title><body data-m="second">two</body>'
    T0 = 1790000000.25


    def plain(b):
        """A served page without the base theme stylesheet every page is served with and the link script a page with a link or a script gets (the rest of it is the stored bytes)."""
        return re.sub(rb"<script data-canvas-links>.*?</script>", b"", b.replace(b"<style data-canvas-theme>:where(html){color-scheme:light dark}</style>", b"", 1), count=1, flags=re.S)


    def sha(b):
        return hashlib.sha256(b).hexdigest()


    def body(content=PAGE, number=7, version=None, modified=T0, **more):
        d = {"number": number, "version": version, "content": base64.b64encode(content).decode(), "bytes": len(content), "sha256": sha(content), "modified": modified}
        d.update(more)
        return d


    # ---- every answer under /canvas and /mockup
    RAW_CSP = ("sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com data:; "
               "img-src data:; media-src data:; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
    SHELL_CSP = ("default-src 'none'; script-src {hash}; style-src 'unsafe-inline'; img-src 'self'; font-src 'self'; connect-src 'self'; frame-src 'self'; "
                 "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")


    def script_hash(text):
        """The hash the shell's policy must name: that of the one script the shell holds, read from the page itself."""
        scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
        if len(scripts) == 1:      # a HEAD answer has no body: it is checked against the hash of the last page read
            script_hash.last = "'sha256-" + base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode() + "'"
        return script_hash.last if len(scripts) == 1 or not text else "(not one script)"


    script_hash.last = ""
    SEEN = []


    def headers_ok(label, r, shell=False):
        got = {k: r.headers.get_list(k) for k in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy", "cache-control")}
        want = {"content-security-policy": [SHELL_CSP.format(hash=script_hash(r.text)) if shell else RAW_CSP], "x-frame-options": ["SAMEORIGIN"], "x-content-type-options": ["nosniff"],
                "referrer-policy": ["no-referrer"], "cache-control": ["no-store"]}
        check(f"headers: {label} ({r.status_code}) carries the isolation headers, once each", got == want, got)
        if not shell:
            check(f"headers: {label} ({r.status_code}) sets no cookie", "set-cookie" not in r.headers, r.headers.get("set-cookie"))
        SEEN.append(r.status_code)


    with TestClient(server.mcp.http_app(), base_url=BOARD, raise_server_exceptions=False) as c:
        def req(method, path, cookie=COOKIE, headers=None, **kw):
            c.cookies.clear()
            if cookie:
                c.cookies.set(_signin._UI_COOKIE, cookie)
            return c.request(method, path, headers=headers or {}, follow_redirects=False, **kw)

        def get(path, cookie=COOKIE, headers=None):
            return req("GET", path, cookie, headers)

        def post(b, headers=AUTH, **kw):
            return req("POST", "/client/canvas-import", None, headers, json=b, **kw)

        # ---------------------------------------------------------------- 1. the import is off by default
        before = tree()
        r = post(body())
        check("import: off by default, refused with 403", r.status_code == 403 and "[canvas] import" in r.text, (r.status_code, r.text))
        check("import: refused while off, nothing written", not CANVAS_STORE.exists() or not changed(before, tree()), changed(before, tree()))
        for value in ("true", "false", 1, 0):
            _cfg.CFG.setdefault("canvas", {})["import"] = value
            r = post(body())
            check(f"import: [canvas] import = {value!r} is not true, so it stays off", r.status_code == 403, (r.status_code, r.text))
        _cfg.CFG["canvas"]["import"] = True
        r = post(body(), headers={})
        check("import: no machine token, 401", r.status_code == 401, r.status_code)
        r = post(body(), headers={"Authorization": "Bearer " + "y" * 40})
        check("import: a wrong token, 401", r.status_code == 401, r.status_code)

        # ---------------------------------------------------------------- 2. bad input writes nothing
        big = b"a" * (5 * 1024 * 1024 + 1)
        drop = lambda b, k: {x: y for x, y in b.items() if x != k}
        BAD = [("number zero", body(number=0)), ("number as text", body(number="7")), ("number true", body(number=True)), ("number of 11 digits", body(number=10 ** 10)),
               ("number missing", drop(body(), "number")), ("version missing", drop(body(), "version")), ("version not an id", body(version="x")),
               ("version of no real date", body(version="20261301T000000.000000Z")), ("version with a path", body(version="../../x")),
               ("content not base64", {**body(), "content": "***"}), ("content not text", {**body(), "content": 5}), ("content empty", body(content=b"")),
               ("content with a NUL", body(content=b"<p>\x00</p>")), ("content not UTF-8", body(content=b"<p>\xff\xfe</p>")), ("content over 5 MiB", body(content=big)),
               ("byte count wrong", {**body(), "bytes": len(PAGE) + 1}), ("byte count missing", drop(body(), "bytes")), ("hash wrong", {**body(), "sha256": "0" * 64}),
               ("hash missing", drop(body(), "sha256")), ("time missing", drop(body(), "modified")), ("time as text", body(modified="yesterday")),
               ("time negative", body(modified=-1)), ("time true", body(modified=True)), ("item not an id", body(item="nonsense")), ("item not text", body(item=5)),
               ("title not text", body(title=["x"])), ("title too long", body(title="t" * 201)), ("session too long", body(session="s" * 101)),
               ("counter not a number", body(counter="40")), ("counter negative", body(counter=-1)), ("an unknown key", body(vesion=V1)),
               ("a title on a version", body(content=OLD1, version=V1, title="Plan")), ("an item on a version", body(content=OLD1, version=V1, item="a1"))]
        before = tree()
        for label, b in BAD:
            r = post(b)
            check(f"import: bad input refused ({label})", r.status_code in (400, 413) and r.headers.get("content-type", "").startswith("application/json") and r.json().get("error"), (r.status_code, r.text[:200]))
        r = req("POST", "/client/canvas-import", None, {**AUTH, "Content-Type": "application/json"}, content=b"{" + b" " * (8 * 1024 * 1024))
        check("import: a body over the cap is refused with 413", r.status_code == 413, (r.status_code, r.text[:200]))
        for label, raw in (("not JSON", b"{nope"), ("a list", b"[1]")):
            r = req("POST", "/client/canvas-import", None, {**AUTH, "Content-Type": "application/json"}, content=raw)
            check(f"import: bad input refused ({label})", r.status_code == 400, (r.status_code, r.text[:200]))
        check("import: nothing at all written by any refused call", not changed(before, tree()), changed(before, tree()))

        # ---------------------------------------------------------------- 3. a sample set keeps numbers and version ids
        r = post(body(content=OLD1, version=V1, modified=T0 - 200, session="home-here"))
        check("import: a version may come before the current page", r.status_code == 200 and r.json().get("result") == "added", (r.status_code, r.text))
        check("import: a number with versions and no current page is not served", get("/canvas/7").status_code == 404 and get(f"/canvas/7/versions/{V1}").status_code == 404)
        r = post(body(title="Release plan", item="a1", session="home-here"))
        check("import: the current page is added", r.status_code == 200 and r.json() == {"ok": True, "number": 7, "version": None, "result": "added", "sha256": sha(PAGE)}, (r.status_code, r.text))
        r = post(body(content=OLD2, version=V2, modified=T0 - 100))
        check("import: a second version is added", r.status_code == 200 and r.json().get("version") == V2, (r.status_code, r.text))
        big_ok = b"<p>" + b"a" * (5 * 1024 * 1024 - 3)
        r = post(body(content=big_ok, number=3, item="a12"))
        check("import: a page of exactly 5 MiB is taken", r.status_code == 200, (r.status_code, r.text[:200]))
        r = post(body(content=OLD1, number=12, counter=40))
        check("import: a page with no item", r.status_code == 200, (r.status_code, r.text))
        try:
            rec = json.loads((CANVAS_STORE / "7/canvas.json").read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            rec = {"error": str(e)}
        check("store: the record keeps the number, title, item, times, writer, hashes and version ids",
              rec.get("number") == 7 and rec.get("title") == "Release plan" and rec.get("item") == "a1"
              and rec.get("current") == {"sha256": sha(PAGE), "bytes": len(PAGE), "modified": T0, "session": "home-here"}
              and rec.get("versions") == [{"id": V1, "sha256": sha(OLD1), "bytes": len(OLD1), "modified": T0 - 200, "session": "home-here"},
                                          {"id": V2, "sha256": sha(OLD2), "bytes": len(OLD2), "modified": T0 - 100, "session": ""}], rec)
        kept = {p.name: p.read_bytes() for p in (CANVAS_STORE / "7").glob("*.html")} if CANVAS_STORE.exists() else {}
        check("store: each content is kept byte for byte under its hash", kept == {sha(x) + ".html": x for x in (PAGE, OLD1, OLD2)}, sorted(kept))
        counter = (CANVAS_STORE / "counter").read_text().strip() if (CANVAS_STORE / "counter").is_file() else ""
        check("store: the counter holds the highest number ever given, the imported one included", counter == "40", counter)
        r = post(body(content=OLD1, number=2, counter=5))
        check("store: the counter never goes down", r.status_code == 200 and (CANVAS_STORE / "counter").read_text().strip() == "40", (r.status_code, r.text))
        check("store: it is outside the board's git store", not any("canvas" in k for k in tree("store")))

        # ---------------------------------------------------------------- 4. a rerun
        before = tree()
        for label, b in (("current", body(title="Release plan", item="a1", session="home-here")), ("version", body(content=OLD1, version=V1, modified=T0 - 200, session="home-here"))):
            r = post(b)
            check(f"rerun: the same {label} is skipped", r.status_code == 200 and r.json().get("result") == "unchanged", (r.status_code, r.text))
        for label, b in (("older", body(content=OLD2, modified=T0 - 1)), ("as old", body(content=OLD2, modified=T0)), ("a changed version", body(content=OLD2, version=V1, modified=T0 + 999))):
            r = post(b)
            check(f"rerun: different content is refused ({label})", r.status_code == 409 and r.json().get("error"), (r.status_code, r.text))
        check("rerun: skipped and refused calls write nothing", not changed(before, tree()), changed(before, tree()))
        newer = b"<p>newer</p>"
        r = post(body(content=newer, number=12, modified=T0 + 10, title="Twelve"))
        check("rerun: newer content replaces the current page", r.status_code == 200 and r.json().get("result") == "replaced", (r.status_code, r.text))
        check("rerun: the replaced bytes are still on disk", (CANVAS_STORE / "12" / (sha(OLD1) + ".html")).is_file())
        check("rerun: the new page is served", plain(get("/canvas/12/raw").content) == newer)
        check("revision: a replaced page has a new revision, and the open shell's would differ from it", get("/canvas/12/revision").text == sha(newer) != sha(OLD1), get("/canvas/12/revision").text)
        r = post(body(content=newer, number=12, modified=T0 + 20, title="Twelve", item="a1"))
        check("rerun: the same content with a newer time updates the record", r.status_code == 200 and r.json().get("result") == "updated" and 'href="/items/a1"' in get("/canvas/12").text, (r.status_code, r.text))

        # ---------------------------------------------------------------- 5. the read routes
        r = get("/canvas/7")
        frames = re.findall(r"<iframe\b[^>]*>", r.text)
        check("link: /canvas/<n> opens the imported page", r.status_code == 200 and len(frames) == 1 and 'src="/canvas/7/raw"' in frames[0], (r.status_code, frames))
        check("shell: the frame is sandboxed with scripts only", len(frames) == 1 and re.findall(r'sandbox="([^"]*)"', frames[0]) == ["allow-scripts"], frames)
        check("shell: the frame names the board's item address, so its parent opens an item of the board itself and nothing else", len(frames) == 1 and 'data-items="/items/"' in frames[0] and 'data-canvases="/canvas/"' in frames[0], frames)
        check("shell: the one script (named by the policy's hash) opens a link from the frame by message, validated here, and never in the frame",
              "window.addEventListener('message'" in r.text and "canvasLink" in r.text and "window.open" not in r.text and "location.href=p+k" in r.text and "data-canvases" in r.text and "location.href=a.pathname" in r.text and len(re.findall(r"<script>", r.text)) == 1, r.text[-1800:])
        check("raw: the page names the board's canvas address too, so a link to another canvas (the language link) is opened by the shell, not in the frame", 'C="/canvas/"' in get("/canvas/7/raw").text, get("/canvas/7/raw").text[-900:])
        check("raw: the page is served with the link script naming the board's item address, and the script opens and sends nothing else", 'var P="/items/"' in get("/canvas/7/raw").text and "window.open" not in get("/canvas/7/raw").text, get("/canvas/7/raw").text[-900:])
        check("shell: the number, the title, the item's link, the way back to the board", all(x in r.text for x in ("Canvas 7", "Release plan", 'href="/items/a1"', 'href="/"')), r.text[-1500:])
        hrefs = re.findall(r'href="(/canvas/7/versions/[^"]+)"', r.text)
        check("shell: one history control listing the versions, newest first, with their times", r.text.count("<details") == 1 and hrefs == [f"/canvas/7/versions/{V2}", f"/canvas/7/versions/{V1}"]
              and "Until Sun Nov 1st" in r.text and "12:00" in r.text, (hrefs, r.text[-1500:]))
        check("shell: one script, fixed text, and it fits a phone", r.text.count("<script") == 1 and 'name="viewport"' in r.text)
        cur = sha(PAGE)
        bar = re.findall(r'<div class="cv-new"[^>]*>.*?</div>', r.text, re.S)
        check("reload bar: the current shell holds it, hidden, with the revision it was drawn with and the address to ask", len(bar) == 1 and " hidden " in bar[0] and f'data-rev="{cur}"' in bar[0] and 'data-url="/canvas/7/revision"' in bar[0], bar)
        check("reload bar: its words come from the catalog", "A newer version of this page is available." in bar[0] and ">Reload</button>" in bar[0], bar)
        check("reload bar: it follows the board's theme and has a finger-sized button", all(x in r.text for x in ("--nb:", "[data-theme=dark]", "prefers-color-scheme:dark")) and "min-height:44px" in r.text, r.text[:2500])
        check("reload bar: the script holds the event stream of that address, on no timer, and never reloads except on the button", "ssWatch(url+'?live=1'" in r.text and "document.hidden" in r.text and "setInterval" not in r.text and r.text.count("location.reload()") == 1 and "addEventListener('click',function(){location.reload()})" in r.text)
        rv = get("/canvas/7/revision")
        check("revision: the current page's hash as plain text", rv.status_code == 200 and rv.text == cur and rv.headers["content-type"].startswith("text/plain"), (rv.status_code, rv.text))
        check("revision: HEAD answers", req("HEAD", "/canvas/7/revision").status_code == 200)
        check("revision: an unknown canvas is 404", get("/canvas/99/revision").status_code == 404)
        check("revision: a version has none", get(f"/canvas/7/versions/{V1}/revision").status_code == 404)
        frame_rule = re.findall(r"iframe\{([^}]*)\}", r.text)
        check("shell: the frame takes the shell's own canvas color, no fixed light one", len(frame_rule) == 1 and "background:Canvas" in frame_rule[0] and not re.search(r"#[0-9a-fA-F]{3,8}\b|\bwhite\b|rgb", frame_rule[0]), frame_rule)
        headers_ok("the shell", r, shell=True)
        r = get(f"/canvas/7/versions/{V1}")
        check("link: /canvas/<n>/versions/<id> opens the imported version", r.status_code == 200 and f'src="/canvas/7/versions/{V1}/raw"' in r.text and 'href="/canvas/7"' in r.text
              and 'sandbox="allow-scripts"' in r.text, (r.status_code, r.text[-1500:]))
        headers_ok("a version's shell", r, shell=True)
        check("reload bar: a version's shell has none, and no poll address", 'class="cv-new"' not in r.text and 'data-rev="' not in r.text and r.text.count("<script") == 1, r.text[-900:])
        r = req("HEAD", "/canvas/7")
        check("shell: HEAD answers", r.status_code == 200, r.status_code)
        headers_ok("the shell, HEAD", r, shell=True)
        r = get("/canvas/12")
        check("shell: a canvas with no version has no history control", r.status_code == 200 and "<details" not in r.text, r.status_code)
        for path, want in (("/canvas/7/raw", PAGE), (f"/canvas/7/versions/{V1}/raw", OLD1), (f"/canvas/7/versions/{V2}/raw", OLD2), ("/canvas/3/raw", big_ok)):
            r = get(path, headers={"Sec-Fetch-Dest": "iframe", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "same-origin"})
            check(f"raw: {path} is the stored bytes, and the theme stylesheet", r.status_code == 200 and plain(r.content) == want and r.content != want and r.headers.get("content-type") == "text/html; charset=utf-8", (r.status_code, r.headers.get("content-type"), r.content[:80]))
            headers_ok(path, r)
        for q, want_scheme in (("?theme=dark", "dark"), ("?theme=light", "light"), ("?theme=bogus", "light dark"), ("?theme=", "light dark")):
            r = get("/canvas/7/raw" + q, headers={"Sec-Fetch-Dest": "iframe", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Site": "same-origin"})
            check(f"theme: {q or 'none'} serves the page in color-scheme {want_scheme}", r.status_code == 200 and f"<style data-canvas-theme>:where(html){{color-scheme:{want_scheme}}}</style>".encode() in r.content, r.content[:200])
            headers_ok("raw" + q, r)
        headers_ok("raw, HEAD", req("HEAD", "/canvas/7/raw"))

        # ---------------------------------------------------------------- 6. the headers on everything else
        MISSING = ("/canvas/", "/canvas/0", "/canvas/abc", "/canvas/07", "/canvas/99", "/canvas/99/raw", "/canvas/7/", "/canvas/7/versions", "/canvas/7/versions/x",
                   "/canvas/7/versions/20991231T000000.000000Z", "/canvas/7/versions/20991231T000000.000000Z/raw", "/canvas/7/nope", "/canvas/7/canvas.json",
                   f"/canvas/7/{sha(PAGE)}.html", "/mockup", "/mockup/7", "/mockup/7/raw", BOARD + "//canvas/7/x", "/canv%61s/99")      # a doubled slash is written whole: alone it would be read as a host name
        for path in MISSING:
            r = get(path)
            check(f"routes: {path} serves nothing", r.status_code == 404 and b"data-m" not in r.content, (r.status_code, r.content[:80]))
            headers_ok(path, r)
        PAGES = ("/canvas/7", f"/canvas/7/versions/{V1}", "/canvas/7/raw", f"/canvas/7/versions/{V1}/raw", "/canvas/99", "/mockup/7", "/canvas/7/nope", "/canvas/7/revision")
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            before = tree()
            for path in PAGES[:4]:
                r = req(method, path, headers={"Origin": BOARD}, content=b"<p>mine</p>")
                check(f"writes: {method} {path} is refused", r.status_code == 405 and r.headers.get("allow") == "GET, HEAD" and (method == "OPTIONS" or "cutover" in r.text), (r.status_code, r.text[:100]))
                headers_ok(f"{method} {path}", r)
            for path in PAGES[4:]:
                r = req(method, path, headers={"Origin": BOARD}, content=b"x")
                check(f"writes: {method} {path} is refused", r.status_code in (404, 405), r.status_code)
                headers_ok(f"{method} {path}", r)
            check(f"writes: {method} under /canvas changes nothing", not changed(before, tree()), changed(before, tree()))
        for path in PAGES:
            for label, h in (("a browser", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}), ("a frame", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe"}), ("a script", {"Sec-Fetch-Mode": "cors"})):
                for cookie in (None, "forged.cookie"):
                    r = get(path, cookie=cookie, headers=h)
                    check(f"signed out: {path} ({label}) shows no page", r.status_code in (302, 401, 404) and b"data-m" not in r.content and b"Release plan" not in r.content, (r.status_code, r.content[:80]))
                    if path.endswith(("/raw", "/revision")):
                        check(f"signed out: {path} ({label}) is a plain 401, never a redirect inside the frame", r.status_code == 401 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
                    headers_ok(f"signed out {path} ({label})", r)
        # the bare `/canvas` is the board's own list page (docs/canvas.md), not a canvas: no sandbox headers, and the same refusals
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            r = req(method, "/canvas", headers={"Origin": BOARD}, content=b"x")
            check(f"writes: {method} /canvas is refused", r.status_code == 405, r.status_code)
        for cookie in (None, "forged.cookie"):
            r = get("/canvas", cookie=cookie, headers={"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
            check("signed out: the list of canvases shows no page", r.status_code == 302 and b"Release plan" not in r.content, (r.status_code, r.content[:80]))
        r = get("/canvas/7", cookie=None, headers={"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"})
        check("signed out: a browser opening a canvas is sent to sign in and back", r.status_code == 302 and r.headers.get("location") == "/ui/login?next=%2Fcanvas%2F7", (r.status_code, r.headers.get("location")))
        try:
            from stackshot.service import canvas as _canvas
            real = _canvas.read

            def boom(*a, **k):
                raise RuntimeError("forced")

            _canvas.read = boom
            try:
                for path in ("/canvas/7", "/canvas/7/raw"):
                    r = get(path)
                    check(f"500: {path} fails closed", r.status_code == 500, r.status_code)
                    headers_ok(f"500 {path}", r)
            finally:
                _canvas.read = real
        except ImportError as e:
            check("500: a failing canvas route carries the headers", False, e)

        # ---------------------------------------------------------------- 7. the standby serves reads and takes no write
        _ro._RO = True
        try:
            before = tree()
            r = post(body(content=b"<p>s</p>", number=20))
            check("standby: the import is refused", r.status_code == 503, (r.status_code, r.text[:100]))
            r = get("/canvas/7/raw")
            check("standby: the raw page is served as on the primary, no banner", r.status_code == 200 and plain(r.content) == PAGE, (r.status_code, r.content[:120]))
            headers_ok("standby raw", r)
            r = get("/canvas/7")
            check("standby: the shell is served", r.status_code == 200 and 'src="/canvas/7/raw"' in r.text, r.status_code)
            headers_ok("standby shell", r, shell=True)
            r = req("POST", "/canvas/7", headers={"Origin": BOARD})
            check("standby: a write under /canvas is refused", r.status_code == 503, r.status_code)
            headers_ok("standby write", r)
            check("standby: nothing written", not changed(before, tree()), changed(before, tree()))
        finally:
            _ro._RO = False

        # ---------------------------------------------------------------- 8. a page in the frame cannot write the board
        routes = [(getattr(x, "path", ""), set(getattr(x, "methods", None) or ())) for x in c.app.routes]
        fill = lambda p: p.replace("{name:path}", "x").replace("{key}", "a1").replace("{n}", "7").replace("{id}", V1).replace("{what}", "message").replace("{key:path}", "projects/alpha")
        writes = sorted({fill(p) for p, m in routes if m & {"POST", "PUT", "PATCH", "DELETE"} and p not in ("/mcp",) and not p.startswith("/keys/")})
        check("opaque origin: the board's write routes are found", len(writes) >= 8 and "/items/a1/answer" in writes, writes)
        FRAME = {"Origin": "null", "Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Dest": "empty"}
        token = _web_answers._answer_token(EMAIL, "a1")
        before = tree()
        for path in writes:
            r = req("POST", path, headers=FRAME, data={"act": "answer", "answer": "from a canvas", "token": token, "on": "1", "lang": "en"})
            check(f"opaque origin: POST {path} is refused", r.status_code >= 400, (r.status_code, r.text[:100]))
        check("opaque origin: no write route changed anything", not changed(before, tree()), changed(before, tree()))

        # ---------------------------------------------------------------- 9. no board GET changes state
        def gets():
            out = set()
            for p, m in routes:
                if "GET" not in m or p == "/mcp":
                    continue
                if p == "/{name:path}":
                    out |= {"/" + x for x in ("items/a1", "items/1", "projects/alpha", "board.md", "receivers.json", "healthz", "healthz.json", "versions.json", "favicon.svg", "manifest.webmanifest", "nothing", "canvas/7/x")}
                else:
                    u = fill(p)
                    out.add(u)
                    if p == "/search":
                        out.add(u + "?q=item")
            return sorted(out)

        from stackshot.fleet import clients as _cl
        _cl._git_out = lambda *a: (0, "a" * 40)      # a checkout whose HEAD is in origin/main, as on main (the suitemap refresh): a page then records the commit it advertises, whatever this checkout's git says
        urls = gets()
        check("GET: the board's GET routes are found", len(urls) >= 25 and {"/", "/ui/logout", "/ui/login", "/canvas/7", "/canvas/7/raw", "/items/a1/answer-frame", "/audit/now"} <= set(urls), urls)
        BROWSER = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "cross-site"}       # a canvas open as its own tab sending its window to a board address
        before = tree()
        for u in urls:
            for h in ({"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "cross-site"}, BROWSER):
                for q in ("", "?next=/&act=1&q=a&on=1"):
                    if q and "?" in u:
                        continue
                    r = get(u + q, headers=h)
                    cookies = r.headers.get_list("set-cookie")
                    if h["Sec-Fetch-Dest"] == "iframe":
                        check(f"GET from a frame: {u + q} sets no cookie", not cookies, cookies)
                    else:
                        check(f"GET from another origin: {u + q} does not drop the sign-in", not any(x.startswith(_signin._UI_COOKIE + "=") and ("Max-Age=0" in x or '=""' in x) for x in cookies), cookies)
        time.sleep(2)       # a draw or a refresh a GET started in a thread has finished
        CACHES = re.compile(r"^state/(search/|runners-snapshot|clients/advertised-commit$)")      # derived files, rebuilt from the board, its runners or the checkout's git: no page, item, answer or setting
        moved = [k for k in changed(before, tree()) if not CACHES.match(k)]
        check("GET: no GET route changed the board's state", not moved, moved)

        # ---------------------------------------------------------------- 10. the sign-in routes, as a person and as a canvas reach them
        OWN = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none"}
        dropped = lambda r: any(x.startswith(_signin._UI_COOKIE + "=") for x in r.headers.get_list("set-cookie"))
        for label, h in (("a canvas frame", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "cross-site"}), ("a canvas tab", BROWSER),
                         ("a frame on the board", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "same-origin"}),
                         ("a picture", {"Sec-Fetch-Mode": "no-cors", "Sec-Fetch-Dest": "image", "Sec-Fetch-Site": "cross-site"}),
                         ("another site's link", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "same-site"})):
            r = get("/ui/logout", headers=h)
            check(f"sign-out: refused from {label}", r.status_code == 403 and not dropped(r), (r.status_code, r.headers.get_list("set-cookie")))
        for label, h in (("typed in the browser", OWN), ("a link on the board", {**OWN, "Sec-Fetch-Site": "same-origin"}), ("a browser or tool that sends no such headers", {})):
            r = get("/ui/logout", headers=h)
            check(f"sign-out: works when {label}", r.status_code == 200 and dropped(r), (r.status_code, r.headers.get_list("set-cookie")))
        real_client = _signin._ui_client_id
        asked = []
        _signin._ui_client_id = lambda: asked.append(1) or "board-client"
        try:
            r = get("/ui/login", cookie=None, headers={"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "cross-site"})
            check("sign-in: a frame starts none (401, no cookie, no client)", r.status_code == 401 and not r.headers.get_list("set-cookie") and not asked, (r.status_code, r.headers.get_list("set-cookie"), asked))
            r = get("/ui/login", cookie=None, headers={**OWN, "Sec-Fetch-Site": "cross-site"})
            check("sign-in: a link from elsewhere opened as a page still signs in", r.status_code == 302 and r.headers.get_list("set-cookie") and asked, (r.status_code, asked))
        finally:
            _signin._ui_client_id = real_client
        r = get("/", headers={"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "cross-site"})
        check("renewal: a board page opened by a canvas frame does not renew the sign-in", not dropped(r), r.headers.get_list("set-cookie"))
        for label, h in (("a person", OWN), ("a link from elsewhere", {**OWN, "Sec-Fetch-Site": "cross-site"}), ("a frame on a sibling address", {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "iframe", "Sec-Fetch-Site": "same-site"})):
            r = get("/items/a1", headers=h)
            check(f"renewal: a visit by {label} renews the sign-in as before", r.status_code == 200 and dropped(r), (r.status_code, r.headers.get_list("set-cookie")))
        check("headers: the refusals a canvas address can give were all met", {200, 302, 401, 404, 405, 500, 503} <= set(SEEN), sorted(set(SEEN)))

    print(f"\n{len(FAILS)} failed" + ("" if not FAILS else ": " + "; ".join(FAILS[:40])), flush=True)
    sys.stdout.flush()
    os._exit(1 if FAILS else 0)



def part_canvas_page():
    """Scenario test for what a canvas page is checked for and given (stackshot/service/canvas_page.py; docs/canvas.md): pure functions over page text, no store, no network.

Covers: the item link a page must carry in its first part (`href="<board>/items/N"`; the bare text `board#N` does not pass; a link past the first part, in a comment, a style or a script does
not count); whether a page sets a link color; the visible text and its first line; the notices of a decision page (longer than a screen, a first line with no question or no
recommendation); the default link color a page without one is served with (readable on white and on black); the shared click tooltip a page of `data-tip` spans is served with
(and that a page with a script of its own for `data-tip`, or none, is left alone); and that nothing else about the page changes.

    tests/run-suite shared_pages        -> exit 0 / 1"""
    import os, re, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, STACK)
    from stackshot.service import canvas_page as P

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:600]}"), flush=True)
        if not ok:
            FAILS.append(name)


    B = "https://board.example.org"
    N = 42
    BARE = "board" + "#" + str(N)                      # the bare text of an item id, built here so no id stands in this file
    OTHER = "https://other.example.org/" + "items" + f"/{N}"
    LINK = f'<a href="{B}/items/{N}">{BARE}</a>'

    # ---- the item link
    check("link: a page that opens with the item's link passes and names the item", P.item_link(f"<!doctype html><body>{LINK}<p>x</p>", B) == 42)
    check("link: the bare text board#N does not pass", P.item_link(f"<body><p>{BARE} is the item</p></body>", B) is None)
    check("link: a link to another board does not pass", P.item_link(f'<body><a href="{OTHER}">x</a>', B) is None)
    check("link: a link to something other than an item does not pass", P.item_link(f'<body><a href="{B}/canvas/42">x</a>', B) is None)
    check("link: single quotes pass", P.item_link(f"<body><a href='{B}/items/7'>x</a>", B) == 7)
    check("link: a trailing slash on the board's address is the same board", P.item_link(f'<body><a href="{B}/items/7">x</a>', B + "/") == 7)
    check("link: an anchor or a query after the number passes", P.item_link(f'<body><a href="{B}/items/7#steps">x</a>', B) == 7)
    check("link: a longer number is read whole, not cut", P.item_link(f'<body><a href="{B}/items/7x">x</a>', B) is None)
    filler = "<p>" + "word " * 1200 + "</p>"
    check("link: a link after the first part does not count", P.item_link(f"<body>{filler}{LINK}", B) is None)
    check("link: a long head style does not push a link at the top of the body out", P.item_link(f"<style>{'a{margin:0}' * 600}</style><body>{LINK}", B) == 42)
    check("link: a link inside a comment does not count", P.item_link(f"<body><!-- {LINK} --><p>x</p>", B) is None)
    check("link: a link inside a script does not count", P.item_link(f"<script>var s='{LINK}'</script><body>x", B) is None)
    check("link: the first link is the one that counts", P.item_link(f'<body><a href="{B}/items/3">x</a><a href="{B}/items/4">y</a>', B) == 3)
    check("link: an empty board address never matches", P.item_link(LINK, "") is None)
    check("link: a page with no text at all has none", P.item_link("", B) is None)

    # ---- a link color the page sets
    check("color: a page with no style sets none", not P.sets_link_color("<body><a href='x'>x</a>"))
    check("color: a rule on a sets one", P.sets_link_color("<style>a{color:#c00}</style><a>x</a>"))
    check("color: a:link and a:visited rules set one", P.sets_link_color("<style>a:visited { color: red }</style>"))
    check("color: a rule on a descendant a sets one", P.sets_link_color("<style>.card a, nav > a:hover{text-decoration:none;color:#fff}</style>"))
    check("color: a rule on body does not", not P.sets_link_color("<style>body{color:#222;background:#fff}</style><a>x</a>"))
    check("color: a rule on a class that merely starts with a does not", not P.sets_link_color("<style>.a-b, abbr, article{color:red}</style>"))
    check("color: an a rule with no color does not", not P.sets_link_color("<style>a{text-decoration:none}</style>"))
    check("color: background-color on a is not a link color", not P.sets_link_color("<style>a{background-color:#fff}</style>"))
    check("color: a color in a script text is not a rule", not P.sets_link_color("<script>var s='a{color:red}'</script>"))
    check("color: an a rule inside a media query sets one", P.sets_link_color("<style>@media (prefers-color-scheme:dark){a{color:#9cf}}</style>"))

    # ---- the visible text and its first line
    page = f"<!doctype html><head><title>T</title><style>p{{color:red}}</style></head><body>{LINK}<h1>Ship it? Recommend: yes</h1><p>Because it is\n  small.</p><script>var x='no'</script><!-- no --></body>"
    check("text: the lines are the page's visible text, one per block, the item link and scripts and styles left out",
          P.visible_lines(page, B) == ["Ship it? Recommend: yes", "Because it is small."], P.visible_lines(page, B))
    check("text: inline tags do not break a line", P.visible_lines("<p>one <b>two</b> three</p>", B) == ["one two three"])
    check("text: br breaks one", P.visible_lines("one<br>two", B) == ["one", "two"])
    check("text: entities are read", P.visible_lines("<p>a &amp; b</p>", B) == ["a & b"])

    # ---- the notices of a decision page
    good = f"<body>{LINK}<h1>Ship the new layout? I recommend yes.</h1><p>Short.</p>"
    check("notice: a page that is not a decision page gets none", P.notices("<body><p>" + "x" * 5000 + "</p>", B, decision=False) == [])
    check("notice: a short decision page with a question and a recommendation gets none", P.notices(good, B, decision=True) == [])
    long_page = good + "<p>" + "word " * 400 + "</p>"
    n = P.notices(long_page, B, decision=True)
    check("notice: a decision page longer than one screen is told so", len(n) == 1 and "longer than one screen" in n[0], n)
    n = P.notices(f"<body>{LINK}<h1>I recommend we ship the new layout</h1><p>Short.</p>", B, decision=True)
    check("notice: a first line with no question is told so", len(n) == 1 and "question" in n[0] and "recommendation" not in n[0], n)
    n = P.notices(f"<body>{LINK}<h1>Ship the new layout?</h1><p>Recommend: yes</p>", B, decision=True)
    check("notice: a first line with a question and no recommendation is told so", len(n) == 1 and "recommendation" in n[0], n)
    n = P.notices(f"<body>{LINK}<h1>Ship the new layout</h1>", B, decision=True)
    check("notice: a first line with neither says both in one notice", len(n) == 1 and "question" in n[0] and "recommendation" in n[0], n)
    n = P.notices(long_page.replace("Ship the new layout?", "Ship the new layout"), B, decision=True)
    check("notice: both findings are two notices", len(n) == 2, n)
    check("notice: a decision page with no visible text is told its first line has none", len(P.notices("<body></body>", B, decision=True)) == 1)
    check("notice: a recommendation in the second line does not stand for the first", len(P.notices(f"<body>{LINK}<p>Ship it?</p><p>I recommend yes</p>", B, decision=True)) == 1)
    check("notice: the length counts visible text, not markup", P.notices(good.replace("<p>Short.</p>", "<p style='" + "x" * 5000 + "'>Short.</p>"), B, decision=True) == [])

    # ---- the default link color
    SKY = re.compile(r"#[0-9a-f]{6}")


    def lum(h):
        def lin(c):
            c /= 255
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


    check("color: the default is readable on white and on black (contrast of 4.5 or more on both)",
          (1.05 / (lum(P.LINK_COLOR) + 0.05) >= 4.5) and ((lum(P.LINK_COLOR) + 0.05) / 0.05 >= 4.5), P.LINK_COLOR)
    def bare(out):
        """A served page without the base theme sheet every page gets and the link script a page with a link gets."""
        return re.sub(r"<script data-canvas-links>.*?</script>", "", re.sub(r"<style data-canvas-theme>.*?</style>", "", out, count=1), count=1, flags=re.S)


    plain = "<!doctype html><html><head><meta charset=utf-8><title>t</title></head><body><a href='#x'>x</a></body></html>"
    out = bare(P.served(plain))
    check("served: a page with no link color gets the default style, once, at the end of its head", P.LINK_COLOR in out and out.count("<style") == 1 and out.index("<style") < out.index("</head>") and out.index("<style") > out.index("<title>"), out[:300])
    check("served: the rest of the page is untouched", out.replace(re.search(r"<style[^>]*>.*?</style>", out, re.S).group(0), "", 1) == plain)
    check("served: a default is under any rule the page has (zero specificity)", ":where(" in out)
    colored = "<head><style>a{color:#c00}</style></head><body><a>x</a></body>"
    check("served: a page with its own link color is returned as it is", bare(P.served(colored)) == colored)
    check("served: a page with no head gets the style at the top, after a doctype", P.served("<!doctype html><p><a href='#'>x</a></p>").startswith("<!doctype html><style"))
    check("served: a fragment gets it first", P.served("<p><a href='#'>x</a></p>").startswith("<style"))
    check("served: a page with no link at all is returned as it is", bare(P.served("<body><p>hi</p></body>")) == "<body><p>hi</p></body>")
    check("served: serving twice adds nothing more", P.served(P.served(plain)) == P.served(plain))

    # ---- the shared tooltip
    tip = "<body><p>An <span data-tip='what it means'>idea</span> here</p></body>"
    out = P.served(tip)
    check("tip: a page of data-tip spans gets the tooltip script and style, once each", out.count("<script") == 1 and out.count("data-tip") >= 2 and out.count("data-canvas-tip") >= 1, out[:200])
    check("tip: the page's own markup is kept whole", "<span data-tip='what it means'>idea</span>" in out)
    check("tip: a page without data-tip gets no script", "<script" not in P.served("<body><a>x</a></body>"))
    own = "<body><span data-tip='x'>a</span><script>document.querySelectorAll('[data-tip]').forEach(function(e){})</script></body>"
    check("tip: a page whose own script handles data-tip is left alone", "data-canvas-tip" not in P.served(own))
    check("tip: data-tip in text only (no attribute) gets none", "data-canvas-tip" not in P.served("<body><p>use data-tip=\"x\" on a span</p></body>"))
    check("tip: serving twice adds nothing more", P.served(P.served(tip)) == P.served(tip))
    js = re.search(r"<script[^>]*>(.*?)</script>", out, re.S).group(1)
    check("tip: the script opens on click and never on hover", "click" in js and "mouseover" not in js and "mouseenter" not in js and "pointerenter" not in js and "hover" not in js, js[:300])
    check("tip: it closes on Escape and on a click outside", "Escape" in js and re.search(r"closest\(", js) is not None, js[:300])
    check("tip: the text is put in as text, never as markup", "innerHTML" not in js and "textContent" in js, js[:300])
    check("tip: no hover rule in the style", ":hover" not in re.search(r"<style[^>]*>(.*?)</style>", out, re.S).group(1))
    check("tip: the script holds no end-of-script sequence of its own", "</script" not in js.lower())

    # ---- weak spots of the item link check, the hover rule, dark backgrounds and the head's end
    for what, html in (("a data-href", f'<body><span data-href="{B}/items/5">x</span>'), ("a link element in the head", f'<head><link rel="x" href="{B}/items/5"></head><body>x'),
                       ("a title", f'<head><title><a href="{B}/items/5">x</a></title></head><body>x'), ("a textarea", f'<body><textarea><a href="{B}/items/5">x</a></textarea>'),
                       ("a noscript", f'<body><noscript><a href="{B}/items/5">x</a></noscript>'), ("a template", f'<body><template><a href="{B}/items/5">x</a></template>'),
                       ("a hidden anchor", f'<body><a hidden href="{B}/items/5">x</a>'), ("a display:none anchor", f'<body><a style="display: none" href="{B}/items/5">x</a>'),
                       ("a link in plain text", f'<body><p>href="{B}/items/5"</p>'), ("a link to another host that holds the board's address", f'<body><a href="https://evil.example/{B}/items/5">x</a>'),
                       ("a link to a host that starts like the board", f'<body><a href="{B}.evil.example/items/5">x</a>')):
        check(f"link: {what} does not count", P.item_link(html, B) is None, html)
    check("link: an unquoted href counts", P.item_link(f"<body><a href={B}/items/8>x</a>", B) == 8)
    check("link: a trailing slash after the number counts", P.item_link(f'<body><a href="{B}/items/8/">x</a>', B) == 8)
    check("link: an entity in the href is read", P.item_link(f'<body><a href="{B}/items/8?a=1&amp;b=2">x</a>', B) == 8)
    for what, html in (("a hidden div", f'<body><div hidden><a href="{B}/items/5">x</a></div>'), ("a display:none span", f'<body><span style="display:none"><p><a href="{B}/items/5">x</a></p></span>'),
                       ("a hidden div with a div inside", f'<body><div hidden><div>y</div><a href="{B}/items/5">x</a></div>')):
        check(f"link: {what} hides the anchor inside it", P.item_link(html, B) is None, html)
    check("link: a hidden element ahead does not hide a link after it", P.item_link(f'<body><div hidden><div>y</div></div><a href="{B}/items/6">y</a>', B) == 6)
    check("link: a head never closed does not hide a link after the title", P.item_link(f'<html><head><title>t</title><a href="{B}/items/7">x</a>', B) == 7)
    check("link: a head never closed still hides a link element", P.item_link(f'<head><title>t</title><link href="{B}/items/7">', B) is None)
    check("served: a style attribute with no value on html or body is served", all("<a" in P.served(f"<html{x}><body{x}><a href=x>x</a>") for x in (" style", " style=''")))
    check("link: a hidden anchor does not hide the one after it", P.item_link(f'<body><a hidden href="{B}/items/5">x</a><a href="{B}/items/6">y</a>', B) == 6)
    check("link: a long head does not push the body's link out of the first part", P.item_link(f"<head><title>t</title>{'<meta name=a content=b>' * 200}</head><body>{LINK}", B) == 42)
    check("link: the item the page names is the first link's, whatever number follows", P.item_link(f'<body><a href="{B}/items/9">x</a><a href="{B}/items/{N}">y</a>', B) == 9)
    check("color: a:hover alone is not a link color", not P.sets_link_color("<style>a:hover{color:#c00}</style><a>x</a>"))
    check("color: a:focus and a:active are not either", not P.sets_link_color("<style>a:focus, a:active { color: red }</style>"))
    check("color: a:hover beside a plain a rule still counts", P.sets_link_color("<style>a, a:hover{color:#c00}</style>"))
    hov = "<head><style>a:hover{color:#c00}</style></head><body><a href='#'>x</a></body>"
    check("served: a page with only a hover color gets the default", "data-canvas-link" in P.served(hov))
    for bg in ("#000", "#121212", "#1e1e1e", "#333", "rgb(30,30,30)", "hsl(0,0%,10%)", "black", "navy"):
        css = P.link_style(f"<style>body{{background:{bg}}}</style><a href=x>x</a>")
        color = re.search(r"color:(#[0-9a-f]{6})", css).group(1)
        check(f"dark: background {bg} gets a link color with contrast 4.5 or more", P.contrast(P._rgb(color), P._background(f"body{{background:{bg}}}")) >= 4.5, (css, color))
    check("dark: a page with no background keeps the default", "#2f72de" in P.link_style("<a href=x>x</a>") and P.LINK_LIGHT not in P.link_style("<a href=x>x</a>"))
    check("dark: a light background keeps the default", P.LINK_LIGHT not in P.link_style("<style>body{background:#fff}</style>"))
    check("dark: the html rule and a shorthand with an image are read", P.LINK_LIGHT in P.link_style("<style>html{background: #111 no-repeat}</style>"))
    check("dark: a gradient or a var is no plain color: the default stays", P.LINK_LIGHT not in P.link_style("<style>body{background:linear-gradient(#000,#111)}</style>") and P.LINK_LIGHT not in P.link_style("<style>body{background:var(--bg)}</style>"))
    check("dark: the body's style attribute is read", P.LINK_LIGHT in P.served('<body style="background:#111"><a href=x>x</a>'))
    check("dark: a dark scheme in a media query gets its own rule, the light one keeps the default",
          P.link_style("<style>body{background:#fff}@media (prefers-color-scheme: dark){body{background:#111}}</style>").count("color:") == 2
          and "#2f72de}@media" in P.link_style("<style>body{background:#fff}@media (prefers-color-scheme: dark){body{background:#111}}</style>"))
    check("dark: a media query's background is not the page's own", P.LINK_LIGHT not in P.link_style("<style>@media print{body{background:#000}}</style>"))
    check("dark: served puts the light color in a dark page", P.LINK_LIGHT in P.served("<head><style>body{background:#1e1e1e}</style></head><body><a href=x>x</a></body>"))
    check("dark: the light color reads on #1e1e1e and #121212", all(P.contrast(P._rgb(P.LINK_LIGHT), P._rgb(c)) >= 4.5 for c in ("#1e1e1e", "#121212", "#000000")))
    for tag in ("</head>", "</HEAD>", "</HEAD >", "</Head\n>", "</head foo=bar>"):
        out = P.served(f"<html><head><title>t</title>{tag}<body><a href=x>x</a></body></html>")
        check(f"head: {tag!r} is the end of the head", out.index("data-canvas-link") < out.index(tag) and out.index("data-canvas-link") > out.index("</title>"), out)
    out = P.served("<html><head><!-- </head> --><script>var s='</head>'</script><title>t</title></head><body><a href=x>x</a></body></html>")
    check("head: a closing tag in a comment or a script is not the end", out.index("data-canvas-link") > out.index("<title>"), out)
    out = bare(P.served("<!doctype html>\n<html>\n<head>\n<title>t</title>\n<body><a href=x>x</a>"))
    check("head: with no closing tag the style goes right after the opening tag, on a page of many lines", "<head><style data-canvas-link>" in out.replace("<head>\n", "<head>", 1) and out.index("data-canvas-link") < out.index("<title>"), out)

    # ---- the board's theme
    PLAIN = "<!doctype html><html><head><title>t</title></head><body><p>hi</p></body></html>"
    check("theme: every page gets the base sheet, the device's scheme with no theme", "<style data-canvas-theme>:where(html){color-scheme:light dark}</style>" in P.served(PLAIN))
    check("theme: dark and light are written into the sheet", ":where(html){color-scheme:dark}" in P.served(PLAIN, "dark") and ":where(html){color-scheme:light}" in P.served(PLAIN, "light"))
    check("theme: anything else is the device's", ":where(html){color-scheme:light dark}" in P.served(PLAIN, "sepia"))
    check("theme: the sheet has no specificity (a :where rule), so a page's own rules win", "<style data-canvas-theme>:where(html)" in P.served(PLAIN) and P.served(PLAIN).index("data-canvas-theme") < P.served(PLAIN).index("</head>"))
    check("theme: serving twice adds no second sheet", P.served(P.served(PLAIN, "dark"), "dark").count("data-canvas-theme") == 1)
    META = '<head><meta name="color-scheme" content="only light"><title>t</title></head><body>x</body>'
    check("theme: with no theme a page's own color-scheme meta is kept", "data-canvas-theme" not in P.served(META))
    check("theme: with a theme given the board's wins over the meta", ":where(html){color-scheme:dark}" in P.served(META, "dark"))
    OWN = "<style>body{background:#fff;color:#111}@media (prefers-color-scheme: dark){body{background:#111;color:#eee}}</style><a href=x>x</a>"
    out = P.served(OWN, "dark")
    check("theme: a dark theme answers the page's own dark query", "@media (min-width:0px)" in out and "prefers-color-scheme" not in out, out)
    out = P.served(OWN, "light")
    check("theme: a light theme makes the page's own dark query not match", "@media (min-width:99999px)" in out and "prefers-color-scheme" not in out, out)
    check("theme: with no theme the page's own query is left to the device", "@media (prefers-color-scheme: dark)" in P.served(OWN))
    check("theme: a query in a script or text is not rewritten", "(prefers-color-scheme: dark)" in P.served("<body><script>matchMedia('(prefers-color-scheme: dark)')</script></body>", "dark"))
    check("theme: the generated link color follows the theme too", "prefers-color-scheme" not in P.served("<style>body{background:#fff}@media (prefers-color-scheme: dark){body{background:#111}}</style><a href=x>x</a>", "dark"))
    check("fit: a page served for the board's panel gets the height script, once, and a bare page gets none",
          P.served(PLAIN, "", True).count("<script data-canvas-fit>") == 1 and "data-canvas-fit" not in P.served(PLAIN))

    # ---- the dark-mode check
    LIGHT_ONLY = "<style>body{background:#fff;color:#111}</style><p>x</p>"
    check("darkcheck: a page with light colors of its own and no dark styles is told", len(P.dark_notices(LIGHT_ONLY)) == 1 and "dark" in P.dark_notices(LIGHT_ONLY)[0])
    check("darkcheck: colors in a style attribute count", len(P.dark_notices('<p style="color:#111">x</p>')) == 1)
    check("darkcheck: bgcolor and a font color count", len(P.dark_notices('<body bgcolor="#fff"><font color="red">x</font>')) == 1)
    check("darkcheck: a page with no colors of its own is not told", P.dark_notices("<h1>Plan</h1><p>x</p><style>p{margin:0;border-color:red}</style>") == [])
    check("darkcheck: a prefers-color-scheme dark query passes", P.dark_notices(OWN) == [])
    check("darkcheck: a color-scheme property or meta passes", P.dark_notices("<style>:root{color-scheme:light dark;color:#111}</style>") == [] and P.dark_notices('<meta name="color-scheme" content="light dark"><style>p{color:#111}</style>') == [])
    check("darkcheck: a dark background of its own passes", P.dark_notices("<style>body{background:#111;color:#eee}</style>") == [] and P.dark_notices('<body style="background:#111;color:#eee">x') == [])
    check("darkcheck: a query only for print is no dark style", len(P.dark_notices("<style>p{color:#111}@media print{p{color:#000}}</style>")) == 1)
    check("darkcheck: a color in a comment or a script is not the page's", P.dark_notices("<!-- p{color:#111} --><script>var s='style=\"color:red\"'</script><p>x</p>") == [])

    # ---- a page that assumes a light surface is drawn on one, in either theme
    DARK_INK = "<style>body{color:#1a1a1a}code{background:#eee}</style><a href=x>x</a><p>dark text, no dark rules</p>"
    LIGHT_SHEET = "<style data-canvas-theme>:where(html){color-scheme:light;background-color:#fff}</style>"
    check("light: a page with dark text and no dark rules is served light, on white, whatever the theme",
          all(LIGHT_SHEET in P.served(DARK_INK, t) for t in ("dark", "light", "")) and "color-scheme:dark" not in P.served(DARK_INK, "dark"))
    check("light: its generated link color is the one for white, with no dark variant", "prefers-color-scheme" not in P.served(DARK_INK, "dark") and "#2f72de" in P.served(DARK_INK, "dark"))
    check("light: a page with a style attribute color and no dark rules is too", LIGHT_SHEET in P.served('<p style="color:#111">x</p>', "dark"))
    check("light: a page with its own dark query keeps the board's theme", ":where(html){color-scheme:dark}" in P.served(OWN, "dark") and "background-color:#fff" not in P.served(OWN, "dark"))
    check("light: a page with its own color-scheme keeps the board's theme", ":where(html){color-scheme:dark}" in P.served("<style>:root{color-scheme:light dark;color:#111}</style><p>x</p>", "dark"))
    check("light: a page with a dark background of its own keeps the board's theme", ":where(html){color-scheme:dark}" in P.served("<style>body{background:#111;color:#eee}</style><p>x</p>", "dark"))
    check("light: a page with no colors follows the board's theme, as before", ":where(html){color-scheme:dark}" in P.served(PLAIN, "dark") and "background-color" not in P.served(PLAIN, "dark"))
    check("light: serving the light page twice adds nothing", P.served(P.served(DARK_INK, "dark"), "dark") == P.served(DARK_INK, "dark"))
    NOCOLOR_LINK = "<h1>Plan</h1><a href=x>x</a>"
    check("adaptive: a page with no colors gets the light link color on a dark scheme and the default on a light one",
          "color:#2f72de}@media (prefers-color-scheme:dark){:where(a:link,a:visited){color:#8ab4f8}}" in P.served(NOCOLOR_LINK), P.served(NOCOLOR_LINK))
    check("adaptive: with the board's theme dark the dark variant is answered by it",
          "#8ab4f8" in P.served(NOCOLOR_LINK, "dark") and "prefers-color-scheme" not in P.served(NOCOLOR_LINK, "dark") and "(min-width:0px)" in P.served(NOCOLOR_LINK, "dark"))
    check("adaptive: with the board's theme light the dark variant never matches", "(min-width:99999px)" in P.served(NOCOLOR_LINK, "light"))

    # ---- a link clicked in the frame is sent to the window that holds it, never loaded in the frame
    LINKED = "<!doctype html><html><head><title>t</title></head><body><a href='/board/items/2127'>x</a></body></html>"
    IT = "/items/"
    out = P.served(LINKED, items=IT)
    check("links: a page with a link gets the link script, once, in its head, named with the board's item address", out.count("<script data-canvas-links>") == 1 and out.index("data-canvas-links") < out.index("</head>") and 'var P="/items/"' in out, out[:300])
    check("links: the script stops only a link to an item of this board (same origin, the item address, a plain id) and sends it to the parent; nothing else is stopped or opened",
          "parent.postMessage({canvasLink:u.href},'*')" in out and out.count("preventDefault") == 1 and "if(u.origin!==O)return" in out and "n.indexOf(P)===0" in out and "if(parent===window)return" in out
          and "window.open" not in out and "_blank" not in out and "location" not in out.replace("location.href", ""))
    CV = "/canvas/"
    outc = P.served(LINKED, items=IT, canvases=CV)
    check("links: a canvas of the board is named too, and a link to one (a number, perhaps a version) is sent to the parent, not loaded in the frame", 'C="/canvas/"' in outc and "n.indexOf(C)===0" in outc and "versions" in outc and outc.count("preventDefault") == 1 and 'C=""' in out, outc[:600])
    check("links: a canvas address that is no path is not taken", 'C=""' in P.served(LINKED, items=IT, canvases='/a"</script>/') and 'C=""' in P.served(LINKED, items=IT, canvases="javascript:x"))
    check("links: with no item address given the page is served with no link script", "data-canvas-links" not in P.served(LINKED) and "data-canvas-links" not in P.served(LINKED, items="javascript:x") and "data-canvas-links" not in P.served(LINKED, items='/a"</script>/'))
    check("links: a page with a script (it may build links) gets it too, a page with neither does not",
          "data-canvas-links" in P.served("<body><script>document.body.append('x')</script></body>", items=IT) and "data-canvas-links" not in P.served("<body><p>hi</p></body>", items=IT) and "data-canvas-links" not in P.served("<body><a>x</a></body>", items=IT))
    check("links: serving twice adds nothing more", P.served(P.served(LINKED, items=IT), items=IT) == P.served(LINKED, items=IT))
    check("links: the page's own text is untouched", bare(P.served(LINKED, items=IT)).replace(P.link_style(LINKED, "", True), "") == LINKED, bare(P.served(LINKED, items=IT))[:300])

    print(f"\n{len(FAILS)} failed")
    sys.exit(1 if FAILS else 0)



def part_canvas_words_note():
    """Scenario test for the canvas-words notice (stackshot/service/canvas_words_note.py; the line create and update replies end with) — fixture data, no live store, no network.

Covers: a `notice:` line (never a refusal) when the ask's Decide clause or an option label is not in the linked canvas's page text; none when the words match (tags, entities, curly
quotes and spacing aside), when no canvas is linked, when the page cannot be read, or when the item holds no ask. `line` is not compared.

    tests/run-suite shared_pages        -> exit 0 / 1"""
    import json, os, pathlib, re, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="canvaswords-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.org"

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/g", "fleet/a", "state", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    OWNER = "00000000-0000-4000-8000-000000000001"
    now = time.time()
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-other",
                                                                                    "agents": {"home-agent": "builds it"}, "back_agents": {"home-agent": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
    ASK = "Decide: whether to approve the schema · Recommend: Approve · Stakes: a week · By: no date"
    OPTS = [{"label": "Approve", "line": "ship it"}, {"label": "Hold off", "line": "wait"}]
    for n, ask in {7: ASK, 8: ASK.replace("approve", "reject"), 9: ""}.items():
        (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                        "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "options": OPTS, **({"ask": ask} if ask else {})}}))

    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _canvas, canvas_words_note as _cw
    from stackshot.web.tools import canvas as TOOL

    FAILS = []


    def check(name, ok, detail=""):
        print(("ok    " if ok else "FAIL  ") + name + ("" if ok else f"  :: {str(detail)[:500]}"), flush=True)
        if not ok:
            FAILS.append(name)


    _cfg.CFG.setdefault("canvas", {})["write"] = True
    STORE = T / "state/canvas"; STORE.mkdir(parents=True)
    check("no canvas linked: silent", _cw.note("g7") == "", _cw.note("g7"))
    PAGE = (f'<html><body><a href="{BOARD}/items/7">item 7</a><h1>Whether to  <b>approve</b> the schema</h1>'
            '<p>Choose <i>Approve</i> or &ldquo;Hold off&rdquo; (or don\u2019t).</p><script>var x = "Reject";</script></body></html>')
    TOOL.stackshot_canvas(action="add", page=PAGE, sender="my-x")
    check("words match (tags, spacing, entities aside): silent", _cw.note("g7") == "", _cw.note("g7"))
    it = json.loads((T / "store/g/7.json").read_text())
    check("a passed item is read too", _cw.note("g7", it) == "")
    it["metadata"]["options"] = [{"label": "Approve", "line": "text not in the page"}, {"label": "Hold   off", "line": ""}, {"label": "Reject", "line": ""}]
    out = _cw.note("g7", it)
    check("a changed label: a note naming it, not the matching ones", out.startswith("\nnotice: ") and 'option label "Reject"' in out and "Hold" not in out and "Approve" not in out, out)
    it["metadata"]["options"] = OPTS
    it["metadata"]["ask"] = ASK.replace("approve", "decline")
    out = _cw.note("g7", it)
    check("a changed ask: a note naming the Decide clause", out.startswith("\nnotice: ") and "Decide clause" in out and "option label" not in out, out)
    changed = json.loads(json.dumps(it))
    it["metadata"]["ask"] = ""
    check("no ask: silent", _cw.note("g7", it) == "")
    check("a canvas for another item: silent for this one", _cw.note("g8") == "", _cw.note("g8"))
    from stackshot.core import canvas_words as _cwc


    def mk(n, ask, opts=OPTS):
        (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": f"[home] item {n}", "description": "A thing. It lives here.", "status": "open", "updated": now, "state_updated": now,
                                                        "metadata": {"owner": OWNER, "project": "projects/alpha", "needs": ["decision"], "options": opts, **({"ask": ask} if ask else {})}}))


    def page(n, body):
        TOOL.stackshot_canvas(action="add", page=f'<html><body><a href="{BOARD}/items/{n}">item {n}</a>{body}</body></html>', sender="my-x")


    def dec(text):
        return f"Decide: {text} · Recommend: Approve · Stakes: a week · By: no date"


    # 1  an inline tag leaves no gap; a block tag does
    mk(10, dec("approve the design."), [{"label": "Approve", "line": ""}])
    page(10, "<p>Approve the <b>design</b>.</p>")
    check("inline tag before a period: silent", _cw.note("g10") == "", _cw.note("g10"))
    mk(11, dec("design, now"), [])
    page(11, '<p>Ship the <a href="/x">design</a>, now</p>')
    check("a link before a comma: silent", _cw.note("g11") == "", _cw.note("g11"))
    check("an unknown tag is inline", _cwc.plain("<p>de<foo-x>sign</p>".replace("foo-x", "blink")) == "design")
    check("a block tag keeps a gap", _cwc.plain("<p>one</p><p>two</p>") == "one two" and _cwc.plain("a<br>b<li>c") == "a b c")
    check("a block tag still splits what must not join", _cwc.missing(_cwc.plain("<p>approve</p><p>design</p>"), "approvedesign", []) == ["ask"])
    mk(12, dec("approve the design"), [])
    page(12, "<p>Approve</p><p>the</p><p>design</p>")
    check("block tags give spaces, words still match", _cw.note("g12") == "", _cw.note("g12"))
    # 2  markdown in the clause or a label
    mk(13, dec("approve the [design](https://example.org/x/y) **now** and `soon`"), [{"label": "- **Approve**", "line": ""}, {"label": "1. _Hold_ off", "line": ""}])
    page(13, '<p>Approve the <a href="https://example.org/x/y">design</a> now and <code>soon</code>. <b>Approve</b> or <i>hold</i> off</p>')
    check("markdown link, bold, code, list markers: silent", _cw.note("g13") == "", _cw.note("g13"))
    mk(14, dec("approve the <https://example.org/a> design"), [])
    page(14, "<p>approve the design</p>")
    check("a bare autolink is dropped: silent", _cw.note("g14") == "", _cw.note("g14"))
    mk(15, dec("approve the [schema](https://example.org/a) now"), [])
    page(15, "<p>approve the design now</p>")
    check("markdown reduced, words differ: a note", "Decide clause" in _cw.note("g15"), _cw.note("g15"))
    check("snake_case keeps its underscore", _cwc.missing(_cwc.plain("<p>set my_var now</p>"), "set my_var now", []) == [] and _cwc.missing(_cwc.plain("<p>set myvar now</p>"), "set my_var now", []) == ["ask"])
    # 3  unicode
    NFD = __import__("unicodedata").normalize("NFD", "café schéma")
    check("NFD page, NFC ask: silent", _cwc.missing(_cwc.plain(f"<p>{NFD}</p>"), "café schéma", []) == [] and NFD != "café schéma")
    check("ellipsis, dashes, minus", _cwc.missing(_cwc.plain("<p>wait… a–b c—d e−f</p>"), "wait... a-b c-d e-f", []) == []
          and _cwc.missing(_cwc.plain("<p>wait... a-b</p>"), "wait… a—b", []) == [])
    check("nbsp and zero-width", _cwc.missing(_cwc.plain("<p>a b c​d</p>"), "a b cd", []) == [])
    # script / style
    mk(16, dec("reject the design"), [])
    page(16, '<script>var s = "reject the design";</script><style>.x{content:"reject the design"}</style><p>approve the design</p>')
    check("script/style text is no match: a note", "Decide clause" in _cw.note("g16"), _cw.note("g16"))
    mk(17, dec("approve the design"), [])
    page(17, "<script>if (a < b) { x = '</p>'; }</script><p>approve the <style>.q{}</style>design</p>")
    check("script/style dropped, the rest matches: silent", _cw.note("g17") == "", _cw.note("g17"))
    # several canvases on one item: the newest is compared
    mk(18, dec("approve the design"), [])
    page(18, "<p>approve the design</p>")
    page(18, "<p>reject the design</p>")
    check("two canvases: the newest decides (differs: a note)", "canvas " + str(_canvas.for_item("g18")[0]["number"]) in _cw.note("g18"), _cw.note("g18"))
    page(18, "<p>approve the design</p>")
    check("a newer matching canvas: silent", _cw.note("g18") == "", _cw.note("g18"))
    # update: the note only for a call that carries ask or options; ask="none" / clear
    from stackshot.web import server; from stackshot.web.tools import update as _wt_update
    CALLS = []
    _real = _cw.note
    _cw.note = lambda gid, item=None: (CALLS.append(gid), "")[1]
    try:
        mk(19, ASK)
        upd = lambda **kw: _wt_update.stackshot_update("g19", sender="home-agent", **kw)
        upd(description="- Goal: A thing\n- It lives here\n- Finished when it works")
        check("update without ask or options: note not called", CALLS == [], CALLS)
        upd(ask=ASK.replace("a week", "two weeks"))
        check("update with ask: note called", CALLS == ["g19"], CALLS)
        upd(options=[{"label": "Approve", "line": "go", "recommended": True}, {"label": "Hold off", "line": "wait"}])
        check("update with options: note called", CALLS == ["g19", "g19"], CALLS)
        upd(ask="none")
        check("ask none: no ask left, and no failure", not json.loads((T / "store/g/19.json").read_text())["metadata"].get("ask"), json.loads((T / "store/g/19.json").read_text())["metadata"])
        upd(clear_ask=True)
    finally:
        _cw.note = _real
    mk(20, dec("approve the design"), [])
    page(20, "<p>reject</p>")
    it20 = json.loads((T / "store/g/20.json").read_text())
    check("a note before the ask is cleared", "Decide clause" in _cw.note("g20", it20))
    it20["metadata"]["ask"] = ""
    check("ask cleared: silent", _cw.note("g20", it20) == "")

    rec = _canvas.for_item("g7")[0]
    (STORE / str(rec["number"]) / f"{rec['current']['sha256']}.html").unlink()
    check("page file gone: silent, no failure", _cw.note("g7", changed) == "")
    (STORE / str(rec["number"]) / "canvas.json").write_text("{damaged")
    try:
        check("a damaged record: silent, no failure", _cw.note("g7", changed) == "")
    except Exception as e:      # noqa: BLE001
        check("a damaged record: silent, no failure", False, repr(e))
    print(f"\n{len(FAILS)} failed")
    sys.exit(1 if FAILS else 0)


_parts.main(__file__, "shared_pages", [("canvas", part_canvas, []), ("canvas_page", part_canvas_page, []), ("canvas_words_note", part_canvas_words_note, [])])
