"""Scenario test for the read-only render cookie (web/auth/render_cookie.py, docs/render-cookie.md) — fixture data, no live store, no network.

Covers:
  * `render-cookie issue` writes one line `stackshot_ui=<value>` to ~/.config/stackshot/render-cookie, mode 0600, through a temp file in the same folder (renamed over the target), and prints the id, the expiry date and the path: the
    value is in no stdout, no stderr, no access-log line (journal or file), no state file; a second issue replaces the file and the first cookie stays valid; list shows both, revoke marks one;
  * the cookie is served for GET and HEAD of the page views (home, an item page, a canvas address, a static file) and refused 403 for POST, PUT, PATCH and DELETE and for GET of the API, the token routes, the MCP route and sign-out;
  * it is not renewed (no Set-Cookie on a visit two hours on) and a revoked one, an expired one (the clock moves), one that this server did not sign and an unknown id are refused 403 from the next request;
  * every refusal and every change leaves an access-log line with the id (the method and path for a refused request), never the value; the command refuses off the server box and with a wrong call.

    tests/run-suite render_cookie         -> exit 0 / 1"""
import base64, contextlib, io, json, logging, os, pathlib, re, stat, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')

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
check("the signed payload: the owner's address, 30 days, the read-only marker and the id", payload == {"email": EMAIL, "exp": int(T0) + 30 * DAY, "ro": 1, "rid": rid}, payload)
st = json.loads((T / "state/render-cookies.json").read_text())["cookies"]
check("the state file holds the id and the times, 0600", [(r["id"], r["issued"], r["exp"], r["revoked"]) for r in st] == [(rid, int(T0), int(T0) + 30 * DAY, None)] and stat.S_IMODE((T / "state/render-cookies.json").stat().st_mode) == 0o600, st)

HDR = {"Cookie": f"stackshot_ui={value}"}
app = server.mcp.http_app()
with TestClient(app) as c:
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
    for path in ("/client/brief", "/mcp", "/token", "/authorize", "/register", "/ui/logout", "/ui/login", "/ui/callback", "/answer-tokens", "/items/a1/files/x/y", "/runners.json", "/runners/x", "/open-counts.json", "/fragment-routes.json", "/board.md", "/audit/status", "/healthz"):
        r = c.get(path, headers={**HDR, **NAV}, follow_redirects=False)
        check(f"GET {path} (not a page view) is refused 403", r.status_code == 403 and "set-cookie" not in r.headers, (r.status_code, r.text[:100]))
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
