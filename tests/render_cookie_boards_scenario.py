"""Scenario test for the render cookie across several boards (web/auth/render_cookie.py, docs/render-cookie.md) — fixture data, no live store, no network.

Each board is its own server with its own state folder (its `render-cookies.json`) and its own `ui-session.key`; two of the three here share one key file, as a board that was set up
from another's does, so a foreign cookie is refused both for "does not verify" and for "not known to this board". The suite runs one child process per board and phase (a board's config is read
once, at import), and the children hand each other only cookie files. The cookie values are never printed.

Covers, for each board X (served at `/<X>/...`, with the `/` shell on):
  * the cookie X issued is served 200, with no redirect, at `/<X>/canvas/<n>`, `/<X>/canvas/<n>/versions/<id>`, `/<X>/items/<id>`, `/<X>/` and `/<X>/closed`, `/<X>/projects`, a project's page `/<X>/projects/<slug>` and `/<X>/fragment-routes.json` (`/<X>/audits` is one 302 to the account's `/audits`, which it gets 200): a headless renderer
    never leaves the board's own server, whose address `/?board=X&canvas=<n>` the shell would send it to is another server (the one at `/`) that cannot know X's cookies;
  * the same cookie still gets 200 at `/<X>/canvas/<n>/raw`, `/<X>/items/<id>/brief`, and, on X's own server, at `/?board=X&canvas=<n>` and `/?item=X/<id>` is one 302 to `/<X>/items/<id>`, the item's one address, which it gets 200;
  * a person's own sign-in (no read-only marker) is still sent to the shell: `/<X>/canvas/<n>` is one 302 to `/?board=X&canvas=<n>`, `/<X>/` to `/?board=X`, `/<X>/items/<id>` is the item's full view, not a redirect;
  * a cookie another board issued is refused 403 ("not known to this board", or "does not verify" with another key) on every one of those addresses, `/?board=X&canvas=<n>` and `/?item=X/<id>` included;
  * at the shell's own addresses (no `/<X>` in front: `/closed`, `/closed?board=...`, `/items/<id>`) the cookie gets the shell's answer, not the board's own page: the one 404 or the shell's Closed page, and `item_redirect` and
    `canvas_redirect` with the guard's mark on a root-address request answer as without it;
  * `/<X>/render-stamp`, the poll of an open page, answers the board's own cookie 200;
  * the write, API, MCP, sign-in and attachment addresses are refused 403 for the board's own cookie; expiry and revocation refuse it 403 on the addresses above;
  * the same board with no `[web] path_prefix`: the cookie still reads an item from its older addresses and at `/<X>/items/<id>`, and nothing else under `/<X>/`.

    tests/run-suite render_cookie_boards      -> exit 0 / 1"""
import ast, base64, hashlib, json, os, pathlib, re, shutil, subprocess, sys, time
import _env
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, SCR)

BOARDS = ("main", "stackshot-dev", "docs-team")      # the first is the owner board (its cookie file has no suffix)
SHARED_KEY = {"docs-team": "main"}      # the board whose ui-session.key this one's is a copy of
ADA = "ada@example.invalid"
T0 = 1_800_000_000.0
DAY = 86400
SOURCE = b"<!doctype html><title>Plan</title><body>storedcanvasword</body>"
VERSION = "20261101T080000.000001Z"


def cookie_path(home: pathlib.Path, board: str) -> pathlib.Path:
    return home / ".config/stackshot" / ("render-cookie" if board == "main" else f"render-cookie.{board}")


def write_board(root: pathlib.Path, board: str) -> pathlib.Path:
    """The folder of one board: its config, state, secrets, store and members file. Returns the config's path."""
    import _instance
    b = root / board
    for d in ("store/g", "state", "secrets", "brain/projects", "touch", "fleet", "home"):
        (b / d).mkdir(parents=True)
    (b / "members.json").write_text(json.dumps({"ada": {"boards": list(BOARDS), "emails": [ADA]}}), encoding="utf-8")
    (b / "secrets/identity").write_text("[masked secret]" + "s" * 32); (b / "secrets/identity").chmod(0o600)
    (b / "secrets/main-token").write_text("token-" + "t" * 40); (b / "secrets/main-token").chmod(0o600)
    if board in SHARED_KEY:
        shutil.copy(root / SHARED_KEY[board] / "secrets/ui-session.key", b / "secrets/ui-session.key")
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", b), ("store", b / "store"), ("markdown", b / "board.md"), ("brain", b / "brain"), ("state", b / "state"), ("secrets", b / "secrets"),
                     ("project_touch", b / "touch"), ("rules", b / "RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', 'board_url = "https://stackshot.example.invalid"'),
                     (r'(?m)^base_url = "[^"]*"', 'base_url = "https://stackshot.example.invalid"'), (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'),
                     (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^mode = "[^"]*"', 'mode = "google"')):
        toml, n = re.subn(pat, rep, toml, count=1); assert n == 1, pat
    toml += f'''
[web]
path_prefix = "{board}"

[behind_frontdoor]
members_file = "{b}/members.json"
board_name = "{board}"
identity_secret_file = "{b}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{b}/secrets/identity"
members_file = "{b}/members.json"

[[frontdoor.backends]]
name = "{board}"
url = "http://127.0.0.1:8010/mcp"
token_file = "{b}/secrets/main-token"
'''
    (b / "stackshot.toml").write_text(toml, encoding="utf-8")
    (b / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (b / "store/g/48.json").write_text(json.dumps({"id": "48", "subject": "[work] an item", "description": "- A fixture item.", "status": "open", "updated": T0, "state_updated": T0,
                                                    "confirmed": T0, "metadata": {"project": "projects/alpha"}}))
    (b / "store/next-id").write_text("60"); (b / "store/anchors.json").write_text("{}")
    (b / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha"}}}))
    git = lambda *a: subprocess.run(["git", "-C", str(b / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    return b / "stackshot.toml"


def child(phase: str, board: str, root: pathlib.Path) -> int:
    """Run inside a board's own process: `issue` makes this board's cookie; `serve` asks this board's server with its own cookie and with each other board's; `bare` asks it when it has no path prefix."""
    import logging
    logging.disable(logging.INFO)
    b = root / board
    from stackshot.web import server, publish as _web_publish, ui as _ui
    from stackshot.web.auth import signin as _signin, render_cookie as _rc
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.core import config as _cfg
    _env.no_publish()
    _signin._ui_client_id = lambda: "test-client"
    _env.sign_in("google")
    clock = [T0]
    _env.clock(lambda: clock[0], "signin")
    if phase == "issue":
        code = _rc.main(["issue"])
        return 0 if code == 0 and cookie_path(pathlib.Path(os.environ["HOME"]), board).exists() else 1
    fails: list[str] = []

    def check(name, cond, got=None):
        if not cond:
            fails.append(name); print(f"FAIL [{board}] {name}" + (f": {str(got)[:400]}" if got is not None else ""), flush=True)

    from stackshot.service import canvas as _canvas
    _cfg.CFG.setdefault("canvas", {})["import"] = True
    for n, version in ((1, VERSION), (1, None)):
        st, out = _canvas.post("testbox", {"number": n, "version": version, "content": base64.b64encode(SOURCE).decode(), "bytes": len(SOURCE), "sha256": hashlib.sha256(SOURCE).hexdigest(),
                                           "modified": T0, **({} if version else {"title": "Plan", "item": "g48"})})
        assert st == 200, (st, out)
    from stackshot.service import store as _svcstore, writes as _writes
    with _writes.ITEM_LOCK:
        _writes.save("g48", _svcstore._load("g48"))
    from starlette.testclient import TestClient
    pre = "/" + board

    def mine(name):
        return "stackshot_ui=" + re.fullmatch(r"stackshot_ui=(\S+)\n", (root / "cookies" / name).read_text()).group(1)

    own = mine(board)
    person = "stackshot_ui=" + _signin._ui_sign(json.dumps({"email": ADA, "exp": T0 + 3600}))
    NAV = {"Sec-Fetch-Mode": "navigate", "Accept": "text/html", "Sec-Fetch-Dest": "document"}
    with TestClient(server.mcp.http_app(), base_url="https://stackshot.example.invalid", raise_server_exceptions=False) as c:
        def get(path, cookie, method="GET", **kw):
            c.cookies.clear()
            return c.request(method, path, headers={"Cookie": cookie, **NAV}, follow_redirects=False, **kw)

        if phase == "bare":
            for p in (f"/items/48?board={board}", f"/?item={board}/48", f"{pre}/items/48"):      # follow the hops: the item's page is what the cookie ends on
                r = get(p, own)
                if r.status_code == 302:
                    r = get(r.headers["location"], own)
                check(f"no prefix, own cookie: GET {p} reads the item", r.status_code == 200 and "an item" in r.text, (r.status_code, r.headers.get("location"), r.text[:80]))
            other = next(x for x in BOARDS if x != board)
            for method, p in (("GET", f"/{other}/items/48"), ("GET", f"{pre}/items/48/files/a/b"), ("GET", f"{pre}/items/48/brief"), ("GET", f"{pre}/board.md"), ("GET", f"{pre}/"), ("GET", f"{pre}/projects/alpha"), ("GET", f"{pre}/audits"), ("GET", f"{pre}/fragment-routes.json"), ("POST", f"{pre}/items/48"), ("POST", f"{pre}/items/48/answer")):
                r = get(p, own, method=method)
                check(f"no prefix, own cookie: {method} {p} is refused 403", r.status_code == 403, (r.status_code, r.text[:80]))
            print(f"[{board} no prefix] {len(fails)} failing")
            return 1 if fails else 0
        own_pages = (f"{pre}/canvas/1", f"{pre}/canvas/1/versions/{VERSION}", f"{pre}/items/48", f"{pre}/", f"{pre}/closed", f"{pre}/projects", f"{pre}/projects/alpha", f"{pre}/fragment-routes.json")
        shell_pages = (f"/?board={board}&canvas=1", f"/?item={board}/48")
        # the board's own cookie, at the board's own address: served where it is, never sent on to the shell (another server)
        for p in own_pages:
            r = get(p, own)
            check(f"own cookie: GET {p} is 200 and stays there", r.status_code == 200 and "location" not in r.headers, (r.status_code, r.headers.get("location"), r.text[:100]))
        # an open page polls the stamp of the home the server holds (drawn above by `/<board>/`): refused, the page says the board cannot be reached
        for p in (f"{pre}/render-stamp", f"{pre}/render-stamp?after=0"):
            r = get(p, own)
            body = r.json() if r.status_code == 200 else {}
            check(f"own cookie: GET {p} is 200 with the stamp", isinstance(body.get("ts"), int) and set(body) <= {"ts", "v"}, (r.status_code, r.text[:100]))
        r = get(f"{pre}/audits", own)
        check("own cookie: GET /<board>/audits is one 302 to the account's /audits", r.status_code == 302 and r.headers.get("location") == "/audits", (r.status_code, r.headers.get("location")))
        r = get("/audits", own)
        check("own cookie: GET /audits is 200", r.status_code == 200, (r.status_code, r.text[:100]))
        r = get(f"{pre}/canvas/1", own)
        check("own cookie: the canvas page holds its one frame at the raw address", r.status_code == 200 and f"{pre}/canvas/1/raw" in r.text, r.text[:200])
        for p in (f"{pre}/canvas/1/raw", f"{pre}/items/48/brief", f"{pre}/canvas/1/revision", shell_pages[0]):
            r = get(p, own)
            check(f"own cookie: GET {p} is 200", r.status_code == 200, (r.status_code, r.text[:100]))
        for p, to in ((shell_pages[1], f"{pre}/items/48"), ("/items/48", f"{pre}/items/48"), (f"/items/48?board={board}", f"{pre}/items/48?board={board}")):      # an item's other addresses: one hop to the one, which the cookie reads
            r = get(p, own)
            check(f"own cookie: GET {p} is one 302 to {to}", r.status_code == 302 and r.headers.get("location") == to, (r.status_code, r.headers.get("location")))
        # the cookie opens this board's pages only: another board's name in the address is no page here
        for other in BOARDS:
            if other != board:
                for p, want in ((f"/?board={other}&canvas=1", 404), (f"/projects?board={other}", 404), (f"/{other}/canvas/1", 403), (f"/{other}/", 403), (f"/{other}/closed", 403)):
                    r = get(p, own)
                    check(f"own cookie: GET {p} (another board) is {want}", r.status_code == want and "storedcanvasword" not in r.text, (r.status_code, r.headers.get("location")))
        # the shell's own addresses (no `/<board>` in front) are not the board's own address: the cookie is not read there as it is at `/<board>/...`
        from starlette.requests import Request
        from stackshot.web.routes import my_boards_links as _mbl

        def at_root(path, query="", marked=True):
            """A request for a root address (no `board_own_address` mark) that carries the guard's mark of a read-only cookie, as the guard would have set it; `marked=False` is the same request with none."""
            scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": query.encode(), "headers": [], "scheme": "https", "server": ("stackshot.example.invalid", 443)}
            return Request({**scope, _rc.MARK: "rid"} if marked else scope)

        r = get("/closed", own)
        check("own cookie: GET /closed (at the root address) is the shell's Closed page, which lists every board (this board's own page, `/<board>/closed`, does not)", r.status_code == 200 and all(b in r.text for b in BOARDS), (r.status_code, [b for b in BOARDS if b in r.text]))
        r = get("/closed?board=nosuchboard", own)
        check("own cookie: GET /closed?board=<no such board> is the one 404", r.status_code == 404, r.status_code)
        for other in BOARDS:
            if other != board:
                r = get(f"/closed?board={other}", own)
                check(f"own cookie: GET /closed?board={other} (at the root address) is the shell's Closed page, which lists the boards, not this board's own page", r.status_code == 200 and all(b in r.text for b in BOARDS), (r.status_code, [b for b in BOARDS if b in r.text]))
                got = _mbl.item_redirect(at_root("/items/48", f"board={other}"), "48")
                check(f"item_redirect with the mark at the root address `/items/48?board={other}` is the one 404, as without the mark", got is not None and got.status_code == 404, got and got.status_code)
        for marked, query in ((True, ""), (True, f"board={board}"), (False, "")):
            got = _mbl.item_redirect(at_root("/items/48", query, marked=marked), "48")
            check(f"item_redirect at the root address `/items/48?{query}` (mark {marked}) goes to the item's one address", got is not None and got.status_code == 302 and got.headers.get("location") == f"{pre}/items/48", got and (got.status_code, got.headers.get("location")))
        got = _mbl.canvas_redirect(at_root("/canvas/1"), 1)
        check("canvas_redirect with the mark at the root address `/canvas/1` is a 302 to `/` (the mark does not draw it)", got is not None and got.status_code == 302 and got.headers.get("location") == "/", got and (got.status_code, got.headers.get("location")))
        # a person's own sign-in is still moved to the shell
        for p, to in ((f"{pre}/canvas/1", f"/?board={board}&canvas=1"), (f"{pre}/", f"/?board={board}"), (f"{pre}/closed", f"/closed?board={board}")):
            r = get(p, person)
            check(f"a person's session: GET {p} is one 302 to {to}", r.status_code == 302 and r.headers.get("location") == to, (r.status_code, r.headers.get("location")))
        r = get(f"{pre}/items/48", person)
        check(f"a person's session: GET {pre}/items/48 is the item's full view, no redirect", r.status_code == 200 and 'id="brief-page"' in r.text, (r.status_code, r.headers.get("location")))
        # what the cookie never does
        for method, p in (("POST", f"{pre}/items/48/answer"), ("POST", f"{pre}/"), ("POST", f"{pre}/render-stamp"), ("DELETE", f"{pre}/canvas/1"), ("PUT", f"{pre}/canvas/1")):
            r = get(p, own, method=method, content=b"{}")
            check(f"own cookie: {method} {p} is refused 403", r.status_code == 403, r.status_code)
        for p in ("/mcp", f"{pre}/answer-tokens", f"{pre}/items/48/files/a/b", "/client/brief", "/ui/logout", "/token", f"{pre}/board.md", f"{pre}/runners.json"):
            r = get(p, own)
            check(f"own cookie: GET {p} (not a page view) is refused 403", r.status_code == 403, (r.status_code, r.text[:80]))
        # a cookie another board issued, on every address the board answers
        for other in BOARDS:
            if other == board:
                continue
            foreign = mine(other)
            for p in (*own_pages, *shell_pages, f"{pre}/render-stamp", f"{pre}/canvas/1/raw", f"{pre}/items/48/brief"):
                r = get(p, foreign)
                check(f"the cookie of {other}: GET {p} is refused 403", r.status_code == 403 and r.text.startswith("refused:") and "location" not in r.headers, (r.status_code, r.text[:80]))
        # expiry and revocation
        clock[0] = T0 + 31 * DAY
        for p in (f"{pre}/canvas/1", f"{pre}/", *shell_pages):
            r = get(p, own)
            check(f"an expired cookie: GET {p} is refused 403", r.status_code == 403 and "expired" in r.text, (r.status_code, r.text[:80]))
        clock[0] = T0
        rid = _rc.load()[0]["id"]
        _rc.revoke(rid, quiet=True)
        for p in (f"{pre}/canvas/1", f"{pre}/", *shell_pages):
            r = get(p, own)
            check(f"a revoked cookie: GET {p} is refused 403", r.status_code == 403 and "revoked" in r.text, (r.status_code, r.text[:80]))
    print(f"[{board}] {len(fails)} failing")
    return 1 if fails else 0


def links_import_guard() -> bool:
    """Whether routes/my_boards_links.py imports the guard, at the top or inside a function: the guard imports it, so that would close the cycle again (the scope key they share is in web/auth/__init__.py)."""
    source = pathlib.Path(__file__).resolve().parents[1] / "stackshot/web/routes/my_boards_links.py"
    nodes = [n for n in ast.walk(ast.parse(source.read_text(encoding="utf-8"))) if isinstance(n, (ast.Import, ast.ImportFrom))]
    return any(part == "render_cookie" for n in nodes for a in n.names for part in f"{getattr(n, 'module', '')}.{a.name}".split("."))


def main() -> int:
    import _scratch
    root = pathlib.Path(_scratch.mkdtemp(prefix="rendercookieboards-"))
    (root / "cookies").mkdir()
    failed: list[str] = []
    if links_import_guard():
        print("FAIL routes/my_boards_links.py imports web/auth/render_cookie.py, which imports it")
        failed.append("import cycle")
    env0 = {k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_") and k not in ("BOARD_MCP_AUTH",)}

    def run(phase, board):
        env = {**env0, "STACKSHOT_CONFIG": str(root / board / "stackshot.toml"), "HOME": str(root / board / "home"),
               "STACKSHOT_GOOGLE_CLIENT_ID": "test-client-id.apps.googleusercontent.com", "STACKSHOT_GOOGLE_CLIENT_SECRET": "test-secret"}
        p = subprocess.run([sys.executable, os.path.abspath(__file__), phase, board, str(root)], env=env, capture_output=True, text=True, timeout=900)
        sys.stdout.write("".join(l + "\n" for l in p.stdout.splitlines() if l.startswith(("FAIL", "["))))
        if p.returncode not in (0, 1) or (phase == "issue" and p.returncode):
            sys.stdout.write(f"{phase} {board}: exit {p.returncode}\n{p.stderr[-1500:]}\n")
        return p.returncode

    # the owner's key is made on first use, so the boards that copy it are set up after it has signed
    order = [b for b in BOARDS if b not in SHARED_KEY]
    for board in order:
        write_board(root, board)
    for board in order:
        if run("issue", board):
            failed.append(f"issue {board}")
    for board in BOARDS:
        if board in SHARED_KEY:
            write_board(root, board)
            if run("issue", board):
                failed.append(f"issue {board}")
    for board in BOARDS:
        shutil.copy(cookie_path(root / board / "home", board), root / "cookies" / board)
        (root / "cookies" / board).chmod(0o600)
    try:
        toml = root / BOARDS[0] / "stackshot.toml"      # before the `serve` phases, which revoke the cookies
        prefixed = toml.read_text(encoding="utf-8")
        toml.write_text(prefixed.replace(f'[web]\npath_prefix = "{BOARDS[0]}"\n', ""), encoding="utf-8")
        assert "path_prefix = " + f'"{BOARDS[0]}"' not in toml.read_text(encoding="utf-8")
        if run("bare", BOARDS[0]):
            failed.append(f"bare {BOARDS[0]}")
        toml.write_text(prefixed, encoding="utf-8")
        for board in BOARDS:
            if run("serve", board):
                failed.append(f"serve {board}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("FAIL" if failed else "ok", *failed)
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("issue", "serve", "bare"):
        sys.exit(child(sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])))
    sys.exit(main())
