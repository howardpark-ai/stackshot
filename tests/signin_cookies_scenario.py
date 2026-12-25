"""The board's sign-in and the read-only render cookie.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite signin_cookies  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_render_cookie():
    """Scenario test for the read-only render cookie (web/auth/render_cookie.py, docs/render-cookie.md) — fixture data, no live store, no network.

Covers:
  * `render-cookie issue` writes one line `stackshot_ui=<value>` to ~/.config/stackshot/render-cookie, mode 0600, through a temp file in the same folder (renamed over the target), and prints the id, the expiry date and the path: the
    value is in no stdout, no stderr, no access-log line (journal or file), no state file; a second issue replaces the file and the first cookie stays valid; list shows both, revoke marks one;
  * the cookie is served for GET and HEAD of the page views (home, an item page, a canvas address, a static file) and refused 403 for POST, PUT, PATCH and DELETE and for GET of the API, the token routes, the MCP route and sign-out;
  * the pages sala draws inline (/fragment-routes.json, /audits, a project's page), whole and as fragments, are served for GET and HEAD with no form token filled in, refused for POST, and their near misses stay refused; /audits stays the admin's;
  * it is not renewed (no Set-Cookie on a visit two hours on) and a revoked one, an expired one (the clock moves), one that this server did not sign and an unknown id are refused 403 from the next request;
  * every refusal and every change leaves an access-log line with the id (the method and path for a refused request), never the value; the command refuses off the server box and with a wrong call.

    tests/run-suite signin_cookies         -> exit 0 / 1"""
    import base64, contextlib, io, json, logging, os, pathlib, re, stat, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    sys.path.insert(0, STACK)      # (no logging.disable: the check reads the access log's INFO lines)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)

    tmp =_scratch.mkdtemp(prefix="rendercookietest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", "https://stackshot.test")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
    toml, n = re.subn(r"(?m)^emails = .*$", 'emails = ["you@example.com"]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^mode = "google"', 'mode = "google"', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    toml2, n = re.subn(r"(?m)^\[server\]\n", "[server]\nbox = false\n", toml); assert n == 1
    (T / "elsewhere.toml").write_text(toml2, encoding="utf-8")
    HOME = T / "home"; HOME.mkdir()
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", HOME=str(HOME), STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
    for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH", "STACKSHOT_READ_ONLY"): os.environ.pop(k, None)
    for d in ("store/a", "state/site", "secrets"): (T / d).mkdir(parents=True)
    (T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha"}}}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    # one open decision on a project, so the project's page has a row with an answer form to look at
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] pick a colour", "description": "- A fixture item.", "status": "open", "updated": 1_799_990_000.0, "state_updated": 1_799_990_000.0, "confirmed": 1_799_990_000.0,
                                                  "metadata": {"project": "projects/alpha", "needs": ["decision"], "ask": "Decide: red or blue? · Recommend: red · Stakes: low · By: Mon", "next": "ada: decide the colour"}}))

    from stackshot.web import server
    from stackshot.core import access_log as _access
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.auth import signin as _signin
    from stackshot.web.auth import render_cookie as _rc
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient

    EMAIL, DAY = "you@example.com", 86400
    NAV = {"Sec-Fetch-Mode": "navigate"}
    T0 = 1_800_000_000.0
    CLOCK = [T0]
    _signin._ui_now = lambda: CLOCK[0]
    COOKIE_FILE = HOME / ".config/stackshot/render-cookie"

    class Tap(logging.Handler):
        """Every line the access log writes to the journal, kept."""
        def __init__(self): super().__init__(); self.lines = []
        def emit(self, record): self.lines.append(record.getMessage())
    tap = Tap(); _access.LOG.addHandler(tap); _access.LOG.setLevel(logging.INFO); _access.LOG.propagate = False
    def access_file_text():
        d = T / "state/access"
        return "".join(p.read_text() for p in sorted(d.glob("*.jsonl"))) if d.exists() else ""
    def run_cli(*args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: code = _rc.main(list(args))
            except SystemExit as e: code = e.code if isinstance(e.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    # ============================================================= 1. issue
    replaced = []
    _real_replace = os.replace
    def spy_replace(a, b, *x, **k):
        replaced.append((str(a), str(b), stat.S_IMODE(os.stat(a).st_mode))); return _real_replace(a, b, *x, **k)
    os.replace = spy_replace
    try:
        code, out, err = run_cli("issue")
    finally:
        os.replace = _real_replace
    line = COOKIE_FILE.read_text() if COOKIE_FILE.exists() else ""
    m = re.fullmatch(r"stackshot_ui=(\S+)\n", line)
    value = m.group(1) if m else ""
    check("issue exits 0 and writes one line `stackshot_ui=<value>` to ~/.config/stackshot/render-cookie", code == 0 and bool(value), (code, err))
    check("the file is mode 0600", COOKIE_FILE.exists() and stat.S_IMODE(COOKIE_FILE.stat().st_mode) == 0o600)
    rep = [r for r in replaced if r[1] == str(COOKIE_FILE)]
    check("it was made by a temp file in the same folder, created 0600, renamed over the target", len(rep) == 1 and os.path.dirname(rep[0][0]) == str(COOKIE_FILE.parent) and rep[0][2] == 0o600 and rep[0][0] != rep[0][1], rep)
    check("no temp file is left beside it", [p.name for p in COOKIE_FILE.parent.iterdir()] == ["render-cookie"], list(COOKIE_FILE.parent.iterdir()))
    rid = (re.search(r"^id (\S+)$", out, re.M) or [None, ""])[1]
    exp_day = (re.search(r"^expires (\S+)$", out, re.M) or [None, ""])[1]
    check("it prints the id, the expiry as an ISO date and the file's path", bool(re.fullmatch(r"[0-9a-f]{16}", rid)) and bool(re.fullmatch(r"\d{4}-\d\d-\d\d", exp_day)) and f"file {COOKIE_FILE}" in out, out)
    sig = value.split(".")[0]
    check("the value is in neither stdout nor stderr", bool(value) and value not in out and value not in err and sig not in out + err, (out, err))
    check("the value is in no access-log line (journal or file) and not in the state file", bool(value) and not any(value in l or sig in l for l in tap.lines) and value not in access_file_text() and sig not in (T / "state/render-cookies.json").read_text(), tap.lines)
    check("an issue line names the id and the expiry date", any("render_cookie_issue" in l and rid in l and exp_day in l for l in tap.lines), tap.lines)
    payload = json.loads(_signin._ui_unsign(value) or "{}")
    check("the signed payload: the owner's address, the time made, 30 days, the read-only marker and the id", payload == {"email": EMAIL, "iat": T0, "exp": int(T0) + 30 * DAY, "ro": 1, "rid": rid}, payload)
    st = json.loads((T / "state/render-cookies.json").read_text())["cookies"]
    check("the state file holds the id and the times, 0600", [(r["id"], r["issued"], r["exp"], r["revoked"]) for r in st] == [(rid, int(T0), int(T0) + 30 * DAY, None)] and stat.S_IMODE((T / "state/render-cookies.json").stat().st_mode) == 0o600, st)

    HDR = {"Cookie": f"stackshot_ui={value}"}
    app = server.mcp.http_app()
    with _page_files.whole(TestClient(app)) as c:
        # ============================================================= 2. what it serves
        for path in ("/", "/index.html", "/favicon.svg", "/items/a1", "/canvas/1", "/boards", "/open", "/runners"):
            r = c.get(path, headers={**HDR, **NAV}, follow_redirects=False)
            check(f"GET {path} is not refused by the cookie's check (status {r.status_code})", r.status_code != 403 and r.status_code < 500 and "render cookie" not in r.text, (r.status_code, r.text[:200]))
        r = c.get("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("a page GET is served as the owner's signed-in page (200, no redirect to the sign-in)", r.status_code == 200, r.status_code)
        r = c.head("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("HEAD of a page is served", r.status_code == 200, r.status_code)
        r = c.get("/favicon.svg", headers=HDR, follow_redirects=False)
        check("a static file is served", r.status_code == 200, r.status_code)
        # ============================================================= 3. what it refuses
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            r = c.request(method, "/items/a1/answer", headers=HDR, content=b"{}")
            check(f"{method} is refused 403 with a plain message", r.status_code == 403 and r.text.startswith("refused: a render cookie reads pages only") and "text/plain" in r.headers["content-type"], (r.status_code, r.text[:120]))
        for method, path in (("POST", "/"), ("POST", "/prefs/lang"), ("DELETE", "/canvas/1")):
            r = c.request(method, path, headers=HDR, content=b"{}")
            check(f"{method} {path} is refused 403", r.status_code == 403, r.status_code)
        for path in ("/client/brief", "/mcp", "/token", "/authorize", "/register", "/ui/logout", "/ui/login", "/ui/callback", "/answer-tokens", "/items/a1/files/x/y", "/runners.json", "/runners/x", "/open-counts.json", "/board.md", "/audit/status", "/healthz"):
            r = c.get(path, headers={**HDR, **NAV}, follow_redirects=False)
            check(f"GET {path} (not a page view) is refused 403", r.status_code == 403 and "set-cookie" not in r.headers, (r.status_code, r.text[:100]))
        # ------------------------------------------------------------- the pages sala draws inline
        for path in ("/fragment-routes.json", "/audits", "/projects/alpha"):
            for form, extra in (("", {}), (" as a fragment", {"X-Sala-Shell": "1"})):
                r = c.get(path, headers={**HDR, **NAV, **extra}, follow_redirects=False)
                check(f"GET {path}{form} is served, sets no cookie", r.status_code == 200 and "set-cookie" not in r.headers, (r.status_code, r.text[:200]))
                if extra and not path.endswith(".json"):
                    check(f"GET {path}{form} is the content-only form", "<main" in r.text and not r.text.lstrip().lower().startswith("<!doctype"), r.text[:100])
                check(f"GET {path}{form} carries no filled form token", not any(re.findall(r'name="(?:token|csrf)"[^>]*value="([^"]*)"', r.text)), path)
                if path.startswith("/projects/"):
                    check(f"GET {path}{form} draws the answer form whose token stays empty", 'name="token" value=""' in r.text, r.text[:200])
            r = c.head(path, headers={**HDR, **NAV}, follow_redirects=False)
            check(f"HEAD {path} is served", r.status_code == 200, r.status_code)
            for method in ("POST", "PUT", "DELETE"):
                r = c.request(method, path, headers=HDR, content=b"{}")
                check(f"{method} {path} is refused 403", r.status_code == 403 and r.text.startswith("refused: a render cookie reads pages only"), (r.status_code, r.text[:100]))
        for path in ("/fragment-routes", "/fragment-routes.json.bak", "/x/fragment-routes.json", "/audits/", "/audits/x", "/audits.json", "/audit", "/audit/now", "/projects/", "/projects/alpha/", "/projects/alpha/sub",
                     "/projects/.alpha", "/projectsx/alpha", "/notadir/alpha", "/client/alpha"):
            r = c.get(path, headers={**HDR, **NAV}, follow_redirects=False)
            check(f"GET {path} (near a page view) is refused 403", r.status_code == 403 and r.text.startswith("refused:"), (r.status_code, r.text[:100]))
        from stackshot.web.auth import admin as _admin
        _is_admin = _admin.is_admin
        _admin.is_admin = lambda request: False
        try:
            r = c.get("/audits", headers={**HDR, **NAV}, follow_redirects=False)
        finally:
            _admin.is_admin = _is_admin
        check("GET /audits for an address that is no admin is still the admin's 403: the cookie brings no admin rights", r.status_code == 403 and "board's admin" in r.text.replace("&#x27;", "'"), (r.status_code, r.text[:100]))
        # ============================================================= 4. no renewal, no upgrade
        CLOCK[0] = T0 + 2 * 3600
        r = c.get("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("two hours on, a visit with the cookie sets no cookie at all (it is not renewed or replaced)", r.status_code == 200 and "set-cookie" not in r.headers, (r.status_code, "set-cookie" in r.headers))
        CLOCK[0] = T0
        # ============================================================= 5. forged, unknown
        tampered = value[:-4] + ("0000" if not value.endswith("0000") else "1111")
        r = c.get("/", headers={"Cookie": f"stackshot_ui={tampered}", **NAV}, follow_redirects=False)
        check("a cookie with an edited signature is refused 403", r.status_code == 403, r.status_code)
        forged = base64.urlsafe_b64encode(json.dumps({"email": EMAIL, "exp": T0 + DAY, "ro": 1, "rid": rid}).encode()).decode().rstrip("=") + "." + "0" * 64
        r = c.get("/", headers={"Cookie": f"stackshot_ui={forged}", **NAV}, follow_redirects=False)
        check("a read-only cookie this server did not sign is refused 403", r.status_code == 403, r.status_code)
        other = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": T0 + DAY, "ro": 1, "rid": "feedfeedfeedfeed"}))
        r = c.get("/", headers={"Cookie": f"stackshot_ui={other}", **NAV}, follow_redirects=False)
        check("a signed read-only cookie whose id the state file does not know is refused 403 and says this board does not know it (not that it is revoked or expired)", r.status_code == 403 and "not known to this board" in r.text and "issue one for this board on the server box" in r.text and "revoked or has expired" not in r.text, (r.status_code, r.text[:160]))
        full = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": T0 + 30 * DAY}))
        r = c.get("/", headers={"Cookie": f"stackshot_ui={full}", **NAV}, follow_redirects=False)
        check("a full session (no read-only marker) is not touched by the check: it is served as before", r.status_code == 200, r.status_code)
        r = c.post("/prefs/lang", headers={"Cookie": f"stackshot_ui={full}"}, content=b"{}")
        check("…and its writes are not refused by it", "render cookie" not in r.text, (r.status_code, r.text[:80]))
        # ============================================================= 6. expiry
        CLOCK[0] = T0 + 30 * DAY + 1
        r = c.get("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("an expired cookie (the clock moves past its 30 days) is refused 403 with the state message", r.status_code == 403 and "revoked or has expired" in r.text, (r.status_code, r.text[:100]))
        CLOCK[0] = T0
        # ============================================================= 7. a second issue, list, revoke
        code2, out2, err2 = run_cli("issue")
        rid2 = (re.search(r"^id (\S+)$", out2, re.M) or [None, ""])[1]
        value2 = COOKIE_FILE.read_text().strip().split("=", 1)[1]
        check("a second issue replaces the file with another value and another id", code2 == 0 and rid2 != rid and value2 != value, (code2, rid2))
        r = c.get("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("the first cookie is still valid after the second issue", r.status_code == 200, r.status_code)
        code, out, err = run_cli("list")
        check("list shows both ids with issued, expires and revoked columns, and no value", code == 0 and rid in out and rid2 in out and "revoked" in out.splitlines()[0] and value not in out and value2 not in out, out)
        code, out, err = run_cli("revoke", rid)
        check("revoke marks the id revoked and prints no value", code == 0 and rid in out and value not in out + err, (code, out, err))
        check("a revoke line names the id", any("render_cookie_revoke" in l and rid in l for l in tap.lines), tap.lines[-3:])
        r = c.get("/", headers={**HDR, **NAV}, follow_redirects=False)
        check("the revoked cookie is refused 403 on the very next request", r.status_code == 403 and "revoked or has expired" in r.text, (r.status_code, r.text[:80]))
        r = c.get("/", headers={"Cookie": f"stackshot_ui={value2}", **NAV}, follow_redirects=False)
        check("the other cookie is untouched by it", r.status_code == 200, r.status_code)
        code, out, err = run_cli("list")
        rowline = next((l for l in out.splitlines() if l.startswith(rid)), "")
        check("list shows a revoked date for the revoked one and `-` for the other", bool(re.search(r"\d{4}-\d\d-\d\d\s*$", rowline)) and next(l for l in out.splitlines() if l.startswith(rid2)).rstrip().endswith("-"), out)
        code, out, err = run_cli("revoke", "0123456789abcdef")
        check("revoking an unknown id says so and exits 1", code == 1 and "no cookie has the id" in err, (code, err))

        # ============================================================= 8. the log
        refused = [l for l in tap.lines if '"event":"render_cookie"' in l]
        def has(reason, *words): return any(f'"reason":"{reason}"' in l and all(w in l for w in words) for l in refused)
        check("a refused write is logged with the id, the method and the path", has("write_refused", rid, '"method":"POST"', '"path":"/items/a1/answer"'), refused[:3])
        check("a refused non-page GET is logged with the id, the method and the path", has("not_a_page", rid, '"method":"GET"', '"path":"/mcp"'), refused[:6])
        check("a revoked and an expired cookie are logged with the id", has("revoked", rid) and has("expired", rid), refused)
        check("an unknown id and a bad signature are logged", has("unknown", "feedfeedfeedfeed") and has("bad_signature"), refused)
        everything = "\n".join(tap.lines) + access_file_text() + (T / "state/render-cookies.json").read_text()
        check("after all of it the value is in no log line, no log file and not in the state file", value not in everything and value2 not in everything and sig not in everything)

    # ============================================================= 9. the command line, as a user runs it
    env = {**os.environ, "STACKSHOT_CONFIG": f"{tmp}/stackshot.toml", "HOME": str(HOME), "PYTHONPATH": STACK}
    def cli(*args, cfg=None):
        e = dict(env); e["STACKSHOT_CONFIG"] = cfg or e["STACKSHOT_CONFIG"]
        return subprocess.run([sys.executable, "-m", "stackshot", *args], capture_output=True, text=True, env=e, cwd=STACK, timeout=120)
    p = cli("render-cookie", "issue")
    v3 = COOKIE_FILE.read_text().strip().split("=", 1)[1]
    check("`stackshot render-cookie issue` runs through the package's command line and prints no value", p.returncode == 0 and "id " in p.stdout and v3 not in p.stdout + p.stderr, (p.returncode, p.stderr[-300:]))
    # one cookie file per board: another board's issue writes render-cookie.<board> and leaves the owner board's file alone
    (T / "dev.toml").write_text(toml + '\n[behind_frontdoor]\nboard_name = "stackshot-dev"\n', encoding="utf-8")
    (T / "main.toml").write_text(toml + '\n[behind_frontdoor]\nboard_name = "main"\n', encoding="utf-8")
    DEV_FILE = COOKIE_FILE.with_name("render-cookie.stackshot-dev")
    before = COOKIE_FILE.read_text()
    p = cli("render-cookie", "issue", cfg=f"{tmp}/dev.toml")
    dev_line = DEV_FILE.read_text() if DEV_FILE.exists() else ""
    check("issue for another board writes render-cookie.<board>: one `stackshot_ui=` line, mode 0600, the path printed, no value printed",
          p.returncode == 0 and re.fullmatch(r"stackshot_ui=\S+\n", dev_line) is not None and stat.S_IMODE(DEV_FILE.stat().st_mode) == 0o600 and f"file {DEV_FILE}" in p.stdout and dev_line.strip().split("=", 1)[1] not in p.stdout + p.stderr, (p.returncode, p.stdout[-200:], p.stderr[-200:]))
    check("…and leaves the owner board's render-cookie file as it was", COOKIE_FILE.read_text() == before)
    p = cli("render-cookie", "issue", cfg=f"{tmp}/main.toml")
    check("the owner board (board_name main) still writes the plain render-cookie file, and not a render-cookie.main", p.returncode == 0 and COOKIE_FILE.read_text() != before and not COOKIE_FILE.with_name("render-cookie.main").exists(), (p.returncode, p.stderr[-200:]))
    # a board name that cannot be a file name is refused before anything is stored
    def rows_now():
        f = T / "state/render-cookies.json"; return f.read_text() if f.exists() else ""
    for label, bad in (("a slash", "a/b"), ("an upper-case letter", "Stack"), ("33 characters", "a" * 33)):
        (T / "bad.toml").write_text(toml + f'\n[behind_frontdoor]\nboard_name = "{bad}"\n', encoding="utf-8")
        st_before, files_before = rows_now(), sorted(x.name for x in COOKIE_FILE.parent.iterdir())
        p = cli("render-cookie", "issue", cfg=f"{tmp}/bad.toml")
        check(f"a board name with {label} is refused (exit 2, the shape named), with no cookie stored and no file written",
              p.returncode == 2 and "refused" in p.stderr and "[a-z][a-z0-9-]{1,31}" in p.stderr and "Traceback" not in p.stderr and rows_now() == st_before
              and sorted(x.name for x in COOKIE_FILE.parent.iterdir()) == files_before, (p.returncode, p.stderr[-300:]))
    p = cli("render-cookie")
    check("a call with no subcommand prints the usage and exits 2", p.returncode == 2 and "usage: stackshot render-cookie" in p.stderr and "issue,list,revoke" in p.stderr, p.stderr[-300:])
    p = cli("render-cookie", "revoke")
    check("revoke with no id prints the usage and exits 2", p.returncode == 2 and "usage: stackshot render-cookie" in p.stderr, p.stderr[-300:])
    before = COOKIE_FILE.read_text()
    p = cli("render-cookie", "issue", cfg=f"{tmp}/elsewhere.toml")
    check("off the server box it refuses with a message that says so, and writes nothing", p.returncode == 2 and "not the server host" in p.stderr and "Run it on the server box" in p.stderr and COOKIE_FILE.read_text() == before, (p.returncode, p.stderr[-300:]))
    p = cli("--help")
    check("`stackshot --help` lists the program", "render-cookie" in p.stdout, p.stdout[-200:])
    p = cli("render-cookie", "-h")
    check("`render-cookie -h` says what it does, where the value goes and that it is never printed", p.returncode == 0 and "never printed" in p.stdout and "issue" in p.stdout and "revoke" in p.stdout, p.stdout[-300:])

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
    if fails:
        print("FAILED:", *fails, sep="\n  ", flush=True); os._exit(1)
    os._exit(0)


def part_ui_signin():
    """Scenario test for how long the board's own sign-in lasts and what it asks of the person (server.py, ui/render.py, ui/runners.py) — fixture data, no live store, no network.

Covers:
  * a visit renews the session: the cookie of a signed-in person who opens a page (a browser navigation) is written again with the full days from now, on a clock the test sets; a
    session that was renewed every few weeks never runs out, one left alone for longer than its days does; the cookie is not rewritten on every page load (only after an hour of its
    days are used), not by a script's fetch (a tab left polling does not keep a session alive), not on the sign-in's own /ui/ routes (logout), not on an error;
  * a session that has run out does not renew, nor does a forged one, nor one of an address that is no longer allowed;
  * the Allow page: the board's own sign-in (the client the board registered for itself, its own callback) goes from /authorize to Google with no Allow page, and the consent binding
    cookie is set; another client (claude.ai's callback), and a client that registers itself with the board's callback, still get the Allow page;
  * a lapsed tab does not retry: a script's request (Sec-Fetch-Mode other than navigate) without a session is a plain 401, never a redirect to the sign-in, and /ui/login answers it with
    a 401 too, starting nothing (no OAuth client registered, no flow cookie); a page the browser opens still goes to the sign-in. The page's polling script, run in node on a stub page,
    stops asking after the first 401 (focus, online, a timer: no more requests) and shows "Signed out"; the Runners page's script stops too.

    tests/run-suite signin_cookies         -> exit 0 / 1"""
    import json, logging, os, pathlib, re, shutil, subprocess, sys, time
    from urllib.parse import parse_qs, urlparse

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="uisessiontest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", "https://stackshot.test")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
    toml, n = re.subn(r"(?m)^emails = .*$", 'emails = ["you@example.com"]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^mode = "google"', 'mode = "google"', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
    for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
    for d in ("store/a", "state/site", "secrets"): (T / d).mkdir(parents=True)          # the rest is made where it is first written
    (T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
    (T / "store/projects.json").write_text(json.dumps({"pages": {}}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
    sys.path.insert(0, STACK); logging.disable(logging.WARNING)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)

    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.auth import signin as _signin
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    from starlette.testclient import TestClient

    EMAIL, DAY = "you@example.com", 86400
    NAV, FETCH = {"Sec-Fetch-Mode": "navigate"}, {"Sec-Fetch-Mode": "cors"}
    T0 = 1_800_000_000.0                                    # the test's clock: a fixed moment the sign-in code reads through _signin._ui_now
    CLOCK = [T0]
    _signin._ui_now = lambda: CLOCK[0]
    DAYS = _signin._ui_days()
    def cookie(email=EMAIL, exp=None): return _signin._ui_sign(json.dumps({"email": email, "exp": (CLOCK[0] + DAYS * DAY) if exp is None else exp}))
    def set_cookies(r, name):
        """The Set-Cookie lines of a response that set `name` (a deletion included)."""
        return [v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith(name + "=")]
    def renewed(r):
        """The expiry the response's session cookie carries, None when it set none."""
        ls = [v for v in set_cookies(r, "stackshot_ui") if "max-age=0" not in v.lower() and not v.startswith("stackshot_ui=;") and not v.startswith('stackshot_ui="";')]
        return json.loads(_signin._ui_unsign(ls[0].split(";")[0].split("=", 1)[1].strip('"')))["exp"] if ls else None

    app = server.mcp.http_app()
    with _page_files.whole(TestClient(app)) as c:
        # ============================================================= 1. a visit renews the session
        check("the session is 30 days by default (the test reads the setting, not a number)", DAYS == 30, DAYS)
        old = cookie(exp=T0 + 20 * DAY)                      # signed in 10 days ago
        r = c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
        check("a visit (a browser opening the page) renews the session: the cookie is written again, 30 days from now", r.status_code == 200 and renewed(r) == T0 + DAYS * DAY, (r.status_code, renewed(r)))
        attrs = (set_cookies(r, "stackshot_ui") or [""])[0].lower()
        check("…with the attributes the sign-in gave it (HttpOnly, Secure, SameSite=Lax, the whole site, 30 days)", "httponly" in attrs and "secure" in attrs and "samesite=lax" in attrs
              and "path=/" in attrs and f"max-age={DAYS * DAY}" in attrs, attrs)
        check("…for the same address", bool(set_cookies(r, "stackshot_ui")) and json.loads(_signin._ui_unsign(set_cookies(r, "stackshot_ui")[0].split(";")[0].split("=", 1)[1]))["email"] == EMAIL)
        r = c.get("/", cookies={"stackshot_ui": old}, follow_redirects=False)
        check("a client that says nothing about how it opens the page (a tool) is a visit too", renewed(r) == T0 + DAYS * DAY, renewed(r))
        r = c.get("/", cookies={"stackshot_ui": cookie(exp=T0 + DAYS * DAY - 600)}, headers=NAV, follow_redirects=False)
        check("a session renewed ten minutes ago is not written again (an hour of its days has to be used first)", r.status_code == 200 and renewed(r) is None, renewed(r))
        r = c.get("/", cookies={"stackshot_ui": cookie(exp=T0 + DAYS * DAY - 7200)}, headers=NAV, follow_redirects=False)
        check("…two hours old is", renewed(r) == T0 + DAYS * DAY, renewed(r))
        r = c.get("/render-stamp", cookies={"stackshot_ui": old}, headers=FETCH, follow_redirects=False)
        check("a script's fetch (the open tab's polling) does not renew: a tab left open does not keep a session alive by itself", r.status_code in (200, 503) and renewed(r) is None, (r.status_code, renewed(r)))
        r = c.get("/ui/logout", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
        check("signing out is not undone by the renewal (the /ui/ routes are left alone)", r.status_code == 200 and renewed(r) is None and set_cookies(r, "stackshot_ui"), set_cookies(r, "stackshot_ui"))
        r = c.get("/items/nothing-here", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
        check("a page that is an error (404) does not renew", r.status_code >= 400 and renewed(r) is None, (r.status_code, renewed(r)))
        r = c.get("/favicon.svg?v=1", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
        check("a public file (the icon) carries no cookie", r.status_code == 200 and not set_cookies(r, "stackshot_ui"), dict(r.headers))
        r = c.get("/", headers=NAV, follow_redirects=False)
        check("nobody signed in: the sign-in, and no cookie", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2F" and not set_cookies(r, "stackshot_ui"))

        # a person who visits every three weeks stays signed in for months; one who is away longer than the days is asked again
        ck, seen = cookie(), []
        for visit in range(1, 8):                                       # seven visits, 21 days apart: 147 days in all
            CLOCK[0] = T0 + visit * 21 * DAY
            r = c.get("/", cookies={"stackshot_ui": ck}, headers=NAV, follow_redirects=False)
            seen.append(r.status_code)
            got = set_cookies(r, "stackshot_ui")
            if got: ck = got[0].split(";")[0].split("=", 1)[1].strip('"')
        check("visits every 21 days for 147 days: signed in at each (the 30 days restart at each visit)", seen == [200] * 7, seen)
        CLOCK[0] += (DAYS + 1) * DAY
        r = c.get("/", cookies={"stackshot_ui": ck}, headers=NAV, follow_redirects=False)
        check("…and 31 days away from the board: the session has run out, and the visit goes to the sign-in without renewing it", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and renewed(r) is None, (r.status_code, r.headers.get("location")))
        CLOCK[0] = T0

        # ============================================================= 2. what does not renew
        r = c.get("/", cookies={"stackshot_ui": cookie(exp=T0 - 5)}, headers=NAV, follow_redirects=False)
        check("a session that has run out is not renewed by a visit: the sign-in, and no cookie", r.status_code == 302 and renewed(r) is None and not set_cookies(r, "stackshot_ui"))
        good = cookie(exp=T0 + 20 * DAY)
        forged = good[:-1] + ("0" if good[-1] != "0" else "1")
        r = c.get("/", cookies={"stackshot_ui": forged}, headers=NAV, follow_redirects=False)
        check("a forged cookie is not renewed", r.status_code == 302 and renewed(r) is None)
        r = c.get("/", cookies={"stackshot_ui": cookie("left@example.com", T0 + 20 * DAY)}, headers=NAV, follow_redirects=False)
        check("a cookie of an address that is no longer allowed is not renewed", r.status_code == 302 and renewed(r) is None)
        members_was = _cfg.CFG["members"]; _cfg.CFG["members"] = [{"name": "Pat", "emails": ["listed@example.com"]}]            # the sign-in asks the members reader: a listed address is allowed, one of the list it replaced is not
        try:
            r = c.get("/", cookies={"stackshot_ui": cookie("listed@example.com", T0 + 20 * DAY)}, headers=NAV, follow_redirects=False)
            check("a cookie of an address in [[members]] is allowed", r.status_code == 200, r.status_code)
            r = c.get("/", cookies={"stackshot_ui": cookie(EMAIL, T0 + 20 * DAY)}, headers=NAV, follow_redirects=False)
            check("…and an address only in the list it replaced is not", r.status_code == 302 and renewed(r) is None, r.status_code)
        finally:
            _cfg.CFG["members"] = members_was
        legacy = _signin._ui_sign(json.dumps({"email": EMAIL, "exp": T0 + 25 * DAY}))                # the cookie as it was written before (email and exp only) is read and renewed
        r = c.get("/", cookies={"stackshot_ui": legacy}, headers=NAV, follow_redirects=False)
        check("a cookie written by the earlier release still works and is renewed", r.status_code == 200 and renewed(r) == T0 + DAYS * DAY, (r.status_code, renewed(r)))
        _cfg.CFG["auth"]["ui_open"] = True
        r = c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
        check("ui_open true (an access proxy decides who reaches the board): no session cookie is written", r.status_code == 200 and not set_cookies(r, "stackshot_ui"))
        _cfg.CFG["auth"]["ui_open"] = False

        # ============================================================= 3. the Allow page
        def ui_http(method, path, data, form=False):
            r = c.post(path, data=data) if form else c.post(path, json=data)
            try: return r.status_code, r.json()
            except Exception: return r.status_code, {}
        _signin._ui_http = ui_http
        _signin._UI_CLIENT.clear()
        r = c.get("/ui/login?next=/projects", headers=NAV, follow_redirects=False)
        auth_url = r.headers.get("location", "")
        r = c.get(auth_url.replace("https://stackshot.test", ""), follow_redirects=False)
        consent_url = r.headers.get("location", "")
        check("the board's sign-in: /authorize hands on to the server's /consent step", r.status_code == 302 and "/consent?txn_id=" in consent_url, (r.status_code, consent_url[:100]))
        r = c.get(consent_url.replace("https://stackshot.test", ""), headers={"Sec-Fetch-Site": "cross-site"}, follow_redirects=False)
        check("…which goes on to Google with no Allow page (also when the board was reached from a link on another site)", r.status_code == 302 and r.headers.get("location", "").startswith("https://accounts.google.com/"), (r.status_code, r.headers.get("location", "")[:80], r.text[:100]))
        check("…and sets the consent binding cookie that the Google callback checks", any("consent_binding" in v.lower() or "binding" in v.lower() for v in [h for k, h in r.headers.multi_items() if k == "set-cookie"]),
              [h.split("=")[0] for k, h in r.headers.multi_items() if k == "set-cookie"])
        txn_id = parse_qs(urlparse(consent_url).query)["txn_id"][0]
        r2 = c.get("/auth/callback?code=x&state=" + txn_id, follow_redirects=False)
        check("…and the Google callback of a browser without that cookie is refused (the board's flow keeps the binding)", r2.status_code == 403, (r2.status_code, r2.text[:100]))

        def authorize(client_id, redirect_uri):
            q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "code_challenge": "x" * 43, "code_challenge_method": "S256", "state": "s1", "scope": "openid"}
            from urllib.parse import urlencode
            a = c.get("/authorize?" + urlencode(q), follow_redirects=False)
            loc = a.headers.get("location", "")
            return a, (c.get(loc.replace("https://stackshot.test", ""), follow_redirects=False) if "/consent?txn_id=" in loc else None)
        cl = c.post("/register", json={"client_name": "A connector", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"], "grant_types": ["authorization_code"],
                                        "response_types": ["code"], "token_endpoint_auth_method": "none"})
        a, ct = authorize(cl.json().get("client_id", ""), "https://claude.ai/api/mcp/auth_callback")
        check("another client (a connector) still gets the Allow page", ct is not None and ct.status_code == 200 and "Allow Access" in ct.text, (cl.status_code, a.status_code, ct and ct.status_code))
        fake = c.post("/register", json={"client_name": "stackshot board", "redirect_uris": ["https://stackshot.test/ui/callback"], "grant_types": ["authorization_code"],
                                          "response_types": ["code"], "token_endpoint_auth_method": "none"})
        a, ct = authorize(fake.json().get("client_id", ""), "https://stackshot.test/ui/callback")
        check("…and so does a client that registers itself under the board's name with the board's callback", fake.status_code in (200, 201) and ct is not None and ct.status_code == 200 and "Allow Access" in ct.text,
              (fake.status_code, a.status_code, ct and ct.status_code, ct and ct.text[:80]))
        check("the board's own client is told apart by the id it registered, not by its name or callback", _signin._ui_is_board_client(_signin._UI_CLIENT["id"], "https://stackshot.test/ui/callback")
              and not _signin._ui_is_board_client(fake.json().get("client_id", "x"), "https://stackshot.test/ui/callback")
              and not _signin._ui_is_board_client(_signin._UI_CLIENT["id"], "https://claude.ai/api/mcp/auth_callback")
              and not _signin._ui_is_board_client("", "https://stackshot.test/ui/callback"))

        # ============================================================= 4. a lapsed tab does not retry
        _signin._UI_CLIENT.clear(); _cfg.state("ui-client-id").unlink(missing_ok=True)       # a first run: no client registered yet
        regs = []
        _signin._ui_http = lambda *a, **k: (regs.append(a), ui_http(*a, **k))[1]
        r = c.get("/render-stamp", headers=FETCH, follow_redirects=False)
        check("a script's request with no session (the open tab's poll) is a plain 401 with the text, not a redirect to the sign-in", r.status_code == 401 and "location" not in r.headers
              and "signed out" in r.text and r.headers.get("cache-control") == "no-store", (r.status_code, dict(r.headers)))
        r = c.get("/runners.json", headers=FETCH, follow_redirects=False); r2 = c.get("/audit/status", headers={"Sec-Fetch-Mode": "same-origin"}, follow_redirects=False)
        check("…the same for the Runners page's poll and the audit status", r.status_code == 401 and r2.status_code == 401, (r.status_code, r2.status_code))
        r = c.get("/render-stamp", cookies={"stackshot_ui": cookie(exp=T0 - 5)}, headers=FETCH, follow_redirects=False)
        check("…and for a session that has run out", r.status_code == 401)
        r = c.get("/ui/login?next=/", headers=FETCH, follow_redirects=False)
        check("/ui/login asked by a script starts nothing: 401, no OAuth client registered, no flow cookie, no redirect", r.status_code == 401 and not regs and not set_cookies(r, "stackshot_ui_flow") and "location" not in r.headers, (r.status_code, regs, dict(r.headers)))
        r = c.get("/", headers=NAV, follow_redirects=False); r2 = c.get("/ui/login?next=/", headers=NAV, follow_redirects=False)
        fl = set_cookies(c.get("/ui/login?next=/", headers=NAV, follow_redirects=False), "stackshot_ui_flow")
        check("the sign-in's flow cookie runs ten minutes on the same clock the callback reads", bool(fl) and json.loads(_signin._ui_unsign(fl[0].split(";")[0].split("=", 1)[1].strip('"')))["exp"] == T0 + 600, fl)
        check("a page the browser opens still goes to the sign-in, and the sign-in starts", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2F" and r2.status_code == 302 and set_cookies(r2, "stackshot_ui_flow") and regs)
        # ---- the return address after sign-in stays on this board
        from urllib.parse import quote
        def flow_next(raw_next):
            rr = c.get("/ui/login?next=" + quote(raw_next, safe="/%\\"), headers=NAV, follow_redirects=False)
            fc = set_cookies(rr, "stackshot_ui_flow")
            return json.loads(_signin._ui_unsign(fc[0].split(";")[0].split("=", 1)[1].strip('"')))["next"] if fc else None
        for bad in ("/\\evil.example", "/%5Cevil.example", "/%5cevil.example", "//evil.example", "/%2Fevil.example", "/\t/evil", "/\r\nx", "/a\x00b", "/%09/evil", "/%0d%0ax", "/%00x", "https://evil.example", "evil.example"):
            check(f"the return address {bad!r} is refused, as a missing one is: the board root", _signin._safe_next(bad) == "/", _signin._safe_next(bad))
        for bad in ("/\\evil.example", "/%5Cevil.example", "/%5cevil.example", "//evil.example", "/%2Fevil.example", "/\t/evil", "/\r\nx", "/a\x00b"):
            got = flow_next(bad)
            check(f"/ui/login with next={bad!r} starts the sign-in with the board root as its return address", got == "/", got)
        for good in ("/", "/pages/12", "/ui/home?x=1", "/projects"):
            check(f"the return address {good!r} is kept", _signin._safe_next(good) == good and flow_next(good) == good, (_signin._safe_next(good), flow_next(good)))
        check("a missing return address is the board root", _signin._safe_next(None) == "/" and _signin._safe_next("") == "/")
        check("the landing after sign-in is `/` (the list of boards, the one board, or the home page is `/`'s to choose: tests/my_boards_scenario.py)", _signin._landing() == "/")
        r = c.get("/ui/login", headers=NAV, follow_redirects=False)
        check("…and so is no next at all", json.loads(_signin._ui_unsign(set_cookies(r, "stackshot_ui_flow")[0].split(";")[0].split("=", 1)[1].strip('"')))["next"] == "/")
        r = c.get("/render-stamp", cookies={"stackshot_ui": cookie()}, headers=FETCH, follow_redirects=False)
        check("a script's request with a good session is served as before", r.status_code in (200, 503), r.status_code)
        r = c.get("/receivers.json", headers=FETCH, follow_redirects=False)
        check("the receivers poll with no session is a 401 too", r.status_code == 401, r.status_code)
        HOME = c.get("/", cookies={"stackshot_ui": cookie()}, headers=NAV, follow_redirects=False).text          # the page as drawn, for its scripts

    # ================================================================= 5. the page's scripts, run
    import stackshot.web.ui.render as R; import stackshot.web.ui.runners as RN
    NODE = shutil.which("node")
    HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync(0, 'utf8');
const answers = JSON.parse(process.argv[1]);            // the status the stub answers, per call, then the last one repeats
const calls = [], timers = [], listeners = {}, docListeners = {}, events = [], streams = [];
function el() { return new Proxy(function(){}, { get: (t, k) => k === 'className' ? (t.className || '') : k === 'hidden' ? !!t.hidden : (k in t ? t[k] : (k === 'addEventListener' ? () => {} : k === 'querySelector' ? () => el() : k === 'getAttribute' ? () => null : k === 'content' ? '100' : () => el())), set: (t, k, v) => { t[k] = v; return true; } }); }
const opts = JSON.parse(process.argv[2] || '{}');
const rel = { className: 'fab', _a: { 'aria-label': 'Reload' }, hasAttribute(k) { return k in this._a }, getAttribute(k) { return k in this._a ? this._a[k] : null }, setAttribute(k, v) { this._a[k] = v } };       // the floating #reload
const conn = el(); conn.className = 'conn'; conn.querySelector = (q) => q === '.c-new' ? { textContent: ' The board changed while you were working. Reload to see it. ' } : el(); const connState = () => conn.className + '|' + (conn.hidden ? 'hidden' : 'shown');
const doc = { querySelector: (s) => /stackshot-rendered/.test(s) ? { content: '100' } : /stackshot-shell|stackshot-blocks/.test(s) ? { content: 'x' } : null, querySelectorAll: () => [],
  getElementById: (id) => id === 'conn' ? conn : id === 'reload' ? rel : el(), addEventListener: (n, f) => { (docListeners[n] = docListeners[n] || []).push(f) }, dispatchEvent: (e) => { events.push(e.type); (docListeners[e.type] || []).forEach(f => f(e)); return true }, activeElement: null, hidden: false };
const win = { addEventListener: (n, f) => { (listeners[n] = listeners[n] || []).push(f) }, scrollY: 0, getSelection: () => '' };
if (opts.draft) win.ssBrief = global_ssBrief = { draft: () => true };       // a draft in hand: a newer board is told, not reloaded
let i = 0, stepAns = null;       // stepAns: the answer the steps below force on every request and stream
const clock = { off: 0 };
function ES(url) {       // the event stream: a 200 sends one event, anything else is a lost connection
  const self = this; this.url = url; this.closed = false; streams.push(this); this.addEventListener = () => {}; this.close = () => { self.closed = true };
  setImmediate(() => { if (self.closed) return; const st = stepAns ? stepAns.st : answers[0]; if (st === 200) self.onmessage({ data: JSON.stringify({ ts: (stepAns && stepAns.ts) || opts.ts || 100 }) }); else self.onerror() });
}
win.EventSource = ES;
var global_ssBrief;
const ctx = { document: doc, window: win, get ssBrief() { return global_ssBrief }, location: { pathname: '/', search: '', reload() {} }, Event: function(n) { this.type = n }, CustomEvent: function(n) { this.type = n }, sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  DOMParser: function() { this.parseFromString = () => { if (opts.fail) throw new Error('page'); return {} } }, Date: class extends Date { static now() { return super.now() + clock.off } }, JSON, Object, String, Math, Promise, isNaN, parseInt,
  fetch: (u) => { calls.push(u); const st = stepAns ? stepAns.st : answers[Math.min(i++, answers.length - 1)]; return Promise.resolve({ ok: st >= 200 && st < 300, status: st, redirected: false, json: () => Promise.resolve({ ts: (stepAns && stepAns.ts) || opts.ts || 100 }), text: () => Promise.resolve('') }) },
  setTimeout: (f, ms) => { timers.push([f, ms]); return timers.length }, clearTimeout: (n) => { if (timers[n - 1]) timers[n - 1][2] = true }, setInterval: () => 0, EventSource: ES, console };
Object.defineProperty(ctx, 'ssWatch', { get: () => win.ssWatch });
vm.createContext(ctx);
vm.runInContext(src, ctx);
const tick = () => new Promise(r => setImmediate(r));
(async () => {
  for (let n = 0; n < 5; n++) await tick();
  const first = calls.length, state1 = connState();
  for (const ev of ['focus', 'online']) (listeners[ev] || []).forEach(f => f({}));
  (docListeners['visibilitychange'] || []).forEach(f => f({}));
  (listeners['pageshow'] || []).forEach(f => f({ persisted: true }));
  timers.slice().forEach(([f, ms, off]) => { if (!off && ms < 60000) try { f() } catch (e) {} });       // a pending reconnect (the 60 s one is the watchdog)
  for (let n = 0; n < 5; n++) await tick();
  let hidden = null;
  if (opts.hide) {
    doc.hidden = true; (docListeners['visibilitychange'] || []).forEach(f => f({})); const open = streams.filter(s => !s.closed).length, asked = streams.length;
    doc.hidden = false; (docListeners['visibilitychange'] || []).forEach(f => f({})); for (let n = 0; n < 5; n++) await tick(); hidden = [open, streams.length - asked];
  }
  const snaps = [];       // opts.steps: each answer is forced on the next poll (the clock moves on past its 2 s throttle); the classes of #reload and #conn after each
  for (const s of (opts.steps || [])) { stepAns = s; clock.off += 3000; (listeners['online'] || []).forEach(f => f({})); for (let n = 0; n < 8; n++) await tick(); snaps.push(rel.className + '/' + conn.className + '/' + (conn.hidden ? 'hidden' : 'shown')) }
  console.log(JSON.stringify({ first, snaps, total: calls.length, opens: streams.length, hidden, state1, state2: connState(), rel: rel.className + '|' + rel._a['aria-label'], pending: timers.filter(t => !t[2] && t[1] < 60000).length, urls: calls, events }));
})();
"""
    def run_live(statuses, opts=None):
        js = R._LIVE_JS.replace("@ROOT@", "")
        p = subprocess.run([NODE, "-e", HARNESS, json.dumps(statuses), json.dumps(opts or {})], input=js, capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, p.stderr[:500]
        return json.loads(p.stdout.strip().splitlines()[-1])
    if NODE:
        out = run_live([401])
        check("the page's live script: a refused stream asks once, and the 401 stops it (focus, online, visibility, pageshow and every timer ask for no more)", out["first"] == 1 and out["total"] == 1 and out["opens"] == 1, out)
        check("…it shows the Signed out line, and no timer is set to ask again", "out|shown" in out["state2"] and out["pending"] == 0, out)
        check("…and tells the page's other scripts once (stackshot:signedout)", out["events"].count("stackshot:signedout") == 1, out["events"])
        check("…the floating Reload is not a pill in the signed-out state (class fab, its own label)", run_live([401])["rel"] == "fab|Reload", run_live([401])["rel"])
        out = run_live([200], {"ts": 200, "draft": True, "fail": True})
        check("a newer board (held back by a draft) shows the notice as `new` and the floating Reload becomes the pill with the whole sentence as its label", "new|shown" in out["state2"] and out["rel"] == "fab new|The board changed while you were working. Reload to see it.", out)
        out = run_live([200], {"ts": 200, "draft": True, "fail": True, "steps": [{"st": 500}, {"st": 200, "ts": 200}, {"st": 200, "ts": 100}]})
        check("the notice moves between states and #reload and #conn follow: new -> down, down -> new, new -> idle (the pill goes with `new` only, the strip is hidden when idle)",
              out["state1"] == "conn new|shown" and out["snaps"] == ["fab/conn down/shown", "fab new/conn new/shown", "fab/conn/hidden"], out)
        out = run_live([500, 500, 500])
        check("…and an unreachable board is the strip, not the pill: the floating Reload keeps its own label", "down|shown" in out["state2"] and out["rel"] == "fab|Reload", out)
        out = run_live([200], {"hide": True})
        check("signed in with nothing new: one stream and no request; hidden closes it, shown opens one again", out["total"] == 0 and out["hidden"] == [0, 1], out)
        out = run_live([500, 500, 500])
        check("…and a server that is only unreachable (500) is retried, with the can't-reach line", out["opens"] > 1 and "down|shown" in out["state2"], out)
    else:
        print("note: node is not installed, the page script's checks are skipped")
    if NODE:
        m = re.search(r"<script>((?:(?!</script>).)*?receivers\.json(?:(?!</script>).)*?)</script>", HOME, re.S)
        check("the home page carries the receivers script", bool(m))
        RC = r"""
const fs = require('fs'), vm = require('vm'); const calls = [], ints = [], dl = {}; const mode = process.argv[1];
function el(){ return new Proxy(function(){}, { get: (t,k)=> k in t ? t[k] : (k==='getAttribute' ? ()=> null : k==='querySelector' ? ()=> null : k==='classList' ? {toggle(){}} : ()=> el()), set:(t,k,v)=>{t[k]=v;return true} }) }
const ctx = { window: { addEventListener(){} }, document: { querySelector: ()=> null, querySelectorAll: ()=> [], getElementById: ()=> null, documentElement: el(), body: el(), addEventListener:(n,f)=>{(dl[n]=dl[n]||[]).push(f)}, hidden:false }, Intl, Date, RegExp, String, Math, Object, JSON, parseInt, isNaN,
  fetch:(u)=>{ calls.push(u); return Promise.resolve(mode==='signedout' ? {ok:true,status:200,json:()=>Promise.resolve({})} : {ok:false,status:401,json:()=>Promise.resolve(null)}) },
  setTimeout:(f,ms)=>0, clearTimeout:()=>{}, setInterval:(f,ms)=>{ints.push(f);return 1}, console };
vm.createContext(ctx); vm.runInContext(fs.readFileSync(0,'utf8'), ctx);
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{ for(let n=0;n<5;n++) await tick(); const first=calls.length;
  if(mode==='signedout') (dl['stackshot:signedout']||[]).forEach(f=>f({type:'stackshot:signedout'}));
  ints.forEach(f=>f()); (dl['stackshot:swapped']||[]).forEach(f=>f()); for(let n=0;n<5;n++) await tick();
  console.log(JSON.stringify({first,total:calls.length,ints:ints.length})) })();
"""
        def run_rcv(mode):
            p = subprocess.run([NODE, "-e", RC, mode], input=m.group(1), capture_output=True, text=True, timeout=60)
            return json.loads(p.stdout.strip().splitlines()[-1]) if p.returncode == 0 and p.stdout.strip() else {"error": p.stderr[-400:]}
        o = run_rcv("alone")
        check("the receivers poll stops at its first 401 (the interval and the swap event ask for no more)", o.get("first") == 1 and o.get("total") == 1, o)
        o = run_rcv("signedout")
        check("…and, working until the page's own poll says signed out, it asks no more after that (the interval and the swap event)", o.get("first") == 1 and o.get("total") == 1 and o.get("ints", 0) >= 1, o)
    check("the audit-now click and the panel-order save read a 401 as signed out (the old redirect wording)",
          "if(r.redirected||r.status===401)return[0,'']" in R._AUDIT_JS and "(e===403||e===401?'panel.order_signin':'panel.order_failed')" in pathlib.Path(STACK, "stackshot/web/ui/render_js.py").read_text(encoding="utf-8")
          and __import__("stackshot.web.i18n", fromlist=["t"]).t("panel.order_signin", "en") == "The order is changed on this page but was not saved: sign in to the board to keep it.")     # the sentence is in the string table now; the script picks it by a 401/403
    check("the page's banner has a Signed out line with a link that opens the page again (a visit signs in)", '<span class="c-out">Signed out — <a href="/" id="conn-signin">sign in again</a></span>' in HOME
          and ".conn.out .c-out{display:inline}" in HOME and 'href=""' not in HOME)
    check("the Runners page's script stops asking after a 401 (it keeps a flag and closes the stream)", "if(r.status===401)throw 'login'" in RN._JS and "if(busy||gone)return" in RN._JS and "if(e==='login'){gone=true;if(W)W.stop()}" in RN._JS)
    if NODE:
        rjs = RN._JS % (json.dumps("UTC"), json.dumps("UTC"))
        rjs = re.sub(r"^<script>|</script>$", "", rjs)
        # The real head defines window.SST/SSD/SSI before any page script (the stub's window is not its global, so SST is also put on the global as a browser has it).
        rjs = re.sub(r"^<script>|</script>$", "", R._SST_HEAD) + ";var SST=window.SST;" + rjs
        RH = r"""
const fs = require('fs'), vm = require('vm'); const calls = []; const intervals = []; const dl = {}; const streams = [];
function ES(){ const s = this; streams.push(s); s.addEventListener = () => {}; s.close = () => {}; setImmediate(() => s.onerror()) }
function el(){ return new Proxy(function(){}, { get: (t,k)=> k in t ? t[k] : (k==='getAttribute' ? ()=> '0' : k==='hasAttribute' ? ()=> false : k==='classList' ? {contains:()=>false} : ()=> el()), set:(t,k,v)=>{t[k]=v;return true} }) }
const ctx = { window: { addEventListener(){}, EventSource: ES }, EventSource: ES, document: { querySelector: ()=> null, getElementById: ()=> el(), addEventListener:(n,f)=>{(dl[n]=dl[n]||[]).push(f)}, hidden:false }, Intl, Date, URLSearchParams, FormData: function(){}, AbortController: undefined,
  fetch:(u)=>{ calls.push(u); return Promise.resolve({ok:false,status:401,headers:{get:()=>'text/plain'},text:()=>Promise.resolve('')}) },
  setTimeout:(f,ms)=>0, clearTimeout:()=>{}, setInterval:(f,ms)=>{intervals.push(f);return 1}, console };
Object.defineProperty(ctx, 'ssWatch', { get: () => ctx.window.ssWatch });
vm.createContext(ctx); vm.runInContext(fs.readFileSync(0,'utf8'), ctx);
const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{ for(let n=0;n<5;n++) await tick(); intervals.forEach(f=>f()); for(let n=0;n<5;n++) await tick(); const first=calls.length;
  intervals.forEach(f=>f()); (dl['visibilitychange']||[]).forEach(f=>f()); for(let n=0;n<5;n++) await tick();
  console.log(JSON.stringify({first,total:calls.length,opens:streams.length})) })();
"""
        p = subprocess.run([NODE, "-e", RH], input=rjs, capture_output=True, text=True, timeout=60)
        ok = p.returncode == 0
        res = json.loads(p.stdout.strip().splitlines()[-1]) if ok and p.stdout.strip() else {}
        check("the Runners page's script, run on a stub page: after the first 401 the interval, the visibility event and the stream ask for no more", ok and res.get("first") == 1 and res.get("total") == 1 and res.get("opens") == 1, (p.stderr[:300], res))

    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
    if fails:
        print("FAILED:", *fails, sep="\n  ", flush=True); os._exit(1)
    os._exit(0)


_parts.main(__file__, "signin_cookies", [("render_cookie", part_render_cookie, []), ("ui_signin", part_ui_signin, [])])
