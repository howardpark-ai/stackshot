"""Scenario test for tools/live_check.py, the no-sign-in check of the public site that follows a release: requests with no cookie, no redirect followed, one line per check, exit 0 / 1.

Covers:
  * the real web app (the server module, over HTTP on an ephemeral local port), sign-in on: the tool exits 0 and prints seven lines, one per check, each starting "ok";
    --expect-sha with the commit the server runs passes, with another commit fails and names the health check;
  * the same app with [auth] ui_open on and --ui-open: exit 0; without --ui-open the home page answering 200 is a failure of check 2;
  * a fake server that is right everywhere, and then wrong in one thing at a time: /healthz answers 500, running_commit is another commit, /ui/login answers 200 instead of 302, an icon is
    empty, a script's request to /boards is let in, any answer is a 5xx: each exits 1 and names the check that failed (the others stay ok);
  * a server that is not there: exit 1, never a traceback; --json prints one JSON object with a list of checks.

    tests/run-suite livecheck          -> exit 0 / 1"""
import json, logging, os, pathlib, re, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env, _no_units
_no_units.stub()      # the app it serves asks systemd which releases run
tmp = _scratch.mkdtemp(prefix="livechecktest-"); T = pathlib.Path(tmp)
TOOL = pathlib.Path(STACK, "tools", "live_check.py")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)

def run_tool(*args, timeout=60):
    """The tool as a user runs it: a process of its own, with the system's python3 (it needs nothing the project installs). → (exit code, stdout, stderr); the exit code is None when it did not run."""
    if "--retry-seconds" not in args and "--url" in args: args = (*args, "--retry-seconds", "0")      # one attempt, unless a check is about the retry
    try:
        p = subprocess.run(["python3", "-I", str(TOOL), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, "", repr(e)
    return p.returncode, p.stdout, p.stderr

def lines_of(out): return [l for l in out.splitlines() if l.startswith(("ok", "FAIL"))]      # the check lines; the last line of all is `live_check: PASS|SOFT|HARD`
def failed_lines(out): return [l for l in lines_of(out) if l.startswith("FAIL")]
def failed(out, n): return any(re.match(rf"FAIL\s+(HARD|SOFT)\s+{n}\b", l) for l in failed_lines(out))
def summary(out): return (out.strip().splitlines() or [""])[-1]

# ------------------------------------------------------------------ the fake server: right everywhere, wrong in the one thing `fault` names
SHA = "abc1234"
ICONS = {"/favicon.svg": ("image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'/>"), "/manifest.webmanifest": ("application/manifest+json", b"{}"),
         "/icon-192.png": ("image/png", b"\x89PNG1"), "/icon-512.png": ("image/png", b"\x89PNG2"), "/icon-maskable-512.png": ("image/png", b"\x89PNG3"),
         "/apple-touch-icon.png": ("image/png", b"\x89PNG4"), "/fonts/StackshotMono-latin.woff2": ("font/woff2", b"wOF2x"), "/robots.txt": ("text/plain; charset=utf-8", b"User-agent: *\n")}

def fake(fault=None, running=None):
    born = time.monotonic()
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def send(self, code, body=b"", ctype="text/plain; charset=utf-8", **headers):
            self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
            for k, v in headers.items(): self.send_header(k.replace("_", "-"), v)
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            path, _, query = self.path.partition("?"); mode = self.headers.get("Sec-Fetch-Mode")
            if fault == "warmup" and time.monotonic() - born < 10: return self.send(503, b"starting")      # a server that is still coming up
            if path == "/healthz":
                if fault == "healthz500": return self.send(500, b"boom")
                if "format=json" in query:
                    return self.send(200, json.dumps({"running_commit": running or ("ffff999" if fault == "wrong_commit" else SHA)}).encode(), "application/json")
                return self.send(200, b"ok")
            if path == "/": return self.send(302, Location="/ui/login?next=%2F")
            if path == "/ui/login":
                if mode == "cors": return self.send(401, b"signed out")
                if fault == "login200": return self.send(200, b"<html>login</html>", "text/html")
                return self.send(302, Location="https://auth.example.test/authorize?response_type=code&code_challenge_method=S256&state=s", Set_Cookie="stackshot_ui_flow=x; Path=/ui; HttpOnly")
            if path == "/boards":
                if fault == "boards_open": return self.send(200, b"[]", "application/json")
                if fault == "boards500": return self.send(503, b"down")
                return self.send(401, b"signed out")
            if path in ICONS:
                ctype, body = ICONS[path]
                if fault == "empty_icon" and path == "/icon-192.png": body = b""
                if fault == "wrong_type" and path == "/favicon.svg": ctype = "text/html"
                return self.send(200, body, ctype)
            self.send(404, b"not found")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def with_fake(fault, *args, running=None):
    srv = fake(fault, running)
    try:
        return run_tool("--url", f"http://127.0.0.1:{srv.server_address[1]}", *args)
    finally:
        srv.shutdown(); srv.server_close()

# ------------------------------------------------------------------ 1. the fake, right everywhere
rc, out, err = with_fake(None, "--expect-sha", SHA, "--auth-base", "https://auth.example.test")
check("a right site: exit 0", rc == 0, (rc, out, err))
check("a right site: one line per check, seven, each ok, then `live_check: PASS`", len(lines_of(out)) == 7 and all(l.startswith("ok") for l in lines_of(out)) and summary(out) == "live_check: PASS", out)
check("a right site: checks 1 and 7 are marked HARD, the others SOFT", [bool(re.match(r"ok\s+HARD", l)) for l in lines_of(out)] == [True, False, False, False, False, False, True], out)
rc, out, err = with_fake(None)
check("no --expect-sha, no --auth-base: still exit 0 (the authorize path and S256 are read)", rc == 0, (rc, out, err))
rc, out, err = with_fake(None, "--json", "--expect-sha", SHA)
try: doc = json.loads(out)
except ValueError: doc = None
check("--json: one JSON object, result PASS, seven checks", rc == 0 and isinstance(doc, dict) and doc.get("result") == "PASS" and len(doc.get("checks", [])) == 7, (rc, out[:300]))

# ------------------------------------------------------------------ 2. wrong in one thing
#   fault, extra args, the check it fails, the other check it fails with it (a 5xx also fails 7), the exit code (1 HARD, 2 SOFT)
for fault, extra, what, also, code in (("healthz500", [], 1, 7, 1), ("wrong_commit", ["--expect-sha", SHA], 1, None, 1), ("login200", [], 3, None, 2), ("empty_icon", [], 5, None, 2),
                                       ("wrong_type", [], 5, None, 2), ("boards_open", [], 6, None, 2), ("boards500", [], 6, 7, 1)):
    rc, out, err = with_fake(fault, *extra)
    check(f"fault {fault}: exit {code}", rc == code, (rc, out, err))
    check(f"fault {fault}: check {what} is named as failed", failed(out, what), out)
    check(f"fault {fault}: no other check fails", {int(re.match(r"FAIL\s+\w+\s+(\d)", l).group(1)) for l in failed_lines(out)} == {what, also} - {None}, out)
    check(f"fault {fault}: the last line says {'HARD' if code == 1 else 'SOFT'}", summary(out) == ("live_check: HARD" if code == 1 else "live_check: SOFT"), out)
rc, out, err = with_fake(None, "--ui-open")
check("a site that asks for sign-in, run with --ui-open: exit 2 (SOFT), check 2 named", rc == 2 and failed(out, 2), (rc, out))
t0 = time.monotonic()
rc, out, err = with_fake("warmup", "--expect-sha", SHA, "--retry-seconds", "30")
took = time.monotonic() - t0
check("a server that answers 503 for 10 s and then is right: exit 0 with --retry-seconds 30, judged on the last attempt", rc == 0 and summary(out) == "live_check: PASS" and 9 < took < 29, (rc, took, out, err))
rc, out, err = with_fake("warmup", "--retry-seconds", "0")
check("the same server with --retry-seconds 0: one attempt, exit 1 (HARD)", rc == 1, (rc, out))

# ------------------------------------------------------------------ 2b. --repo: a release that restarts nothing leaves the server on an older commit (running_commit is read once, when the server starts)
GITENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
REPO = T / "repo"; REPO.mkdir()
def g(*a): return subprocess.run(["git", *a], cwd=REPO, env=GITENV, check=True, capture_output=True, text=True).stdout.strip()
def commit(msg, files):
    for rel, text in files.items():
        f = REPO / rel; f.parent.mkdir(parents=True, exist_ok=True); f.write_text(text)
    g("add", "-A"); g("commit", "-q", "-m", msg); return g("rev-parse", "HEAD")
g("init", "-q", "-b", "main")
(REPO / "deploy.sh").write_text(pathlib.Path(STACK, "deploy.sh").read_text())
(REPO / "units").mkdir(exist_ok=True); (REPO / "units/restart-map.toml").write_text(pathlib.Path(STACK, "units/restart-map.toml").read_text())
BASE = commit("base", {"readme": "a"})
DOCS = commit("docs and tests only", {"docs/a.md": "x", "tests/t.py": "y"})                  # deploy.sh restarts nothing for these
UNIT = commit("a unit file", {"units/stackshot.service.in": "[Service]"})                   # restarts stackshot.service
DOCS2 = commit("docs again", {"docs/b.md": "z"})
def lc(running, expect, *extra, repo=REPO):
    return with_fake(None, "--expect-sha", expect, "--repo", str(repo), *extra, running=running)

rc, out, err = lc(BASE, DOCS)
check("--repo, running behind and only docs and tests differ: exit 0, check 1 ok and says nothing restarts stackshot.service", rc == 0 and lines_of(out)[0].startswith("ok") and "restarts" in lines_of(out)[0] and "behind" in lines_of(out)[0], (rc, out, err))
rc, out, err = lc(BASE, UNIT)
check("--repo, running behind and a file that restarts stackshot.service differs: HARD, exit 1, check 1 names the restart", rc == 1 and failed(out, 1) and "restarts stackshot.service" in out, (rc, out, err))
rc, out, err = lc(UNIT, DOCS2)
check("--repo, running at a restarting release and a docs-only one after it: exit 0", rc == 0, (rc, out, err))
rc, out, err = lc(BASE, DOCS2)
check("--repo, running behind across a restarting file: HARD", rc == 1 and failed(out, 1), (rc, out, err))
rc, out, err = lc(DOCS[:12], DOCS)
check("--repo, running equal (a short sha of it): exit 0", rc == 0 and "ahead" not in out and "behind" not in out, (rc, out, err))
rc, out, err = lc(DOCS2, DOCS)
check("--repo, running ahead of the expected commit: exit 0, the line says it is ahead", rc == 0 and "ahead" in lines_of(out)[0], (rc, out, err))
rc, out, err = lc(DOCS2, UNIT)
check("--repo, running ahead across a restarting file: still exit 0 (a later release deployed past it)", rc == 0 and "ahead" in lines_of(out)[0], (rc, out, err))
rc, out, err = lc("0" * 40, DOCS)
check("--repo, a running commit git does not know: HARD, the line says git cannot say", rc == 1 and failed(out, 1) and "git cannot say" in out, (rc, out, err))
g("checkout", "-q", "-b", "side", BASE); SIDE = commit("a side line", {"side": "s"}); g("checkout", "-q", "main")
rc, out, err = lc(SIDE, DOCS)
check("--repo, running a commit on another line of history: HARD, the line says so", rc == 1 and failed(out, 1) and "history" in out, (rc, out, err))
rc, out, err = lc(BASE, DOCS, repo=T / "nowhere")
check("--repo that is no git checkout: HARD, the line says why", rc == 1 and failed(out, 1) and "cannot say" in out, (rc, out, err))
saved = (REPO / "deploy.sh").read_bytes(); (REPO / "deploy.sh").write_text("#!/usr/bin/env bash\nexit 3\n")
rc, out, err = lc(BASE, DOCS)
check("--repo whose deploy.sh cannot answer: HARD, the line says deploy.sh cannot say", rc == 1 and failed(out, 1) and "deploy.sh" in out, (rc, out, err))
(REPO / "deploy.sh").write_bytes(saved)
rc, out, err = with_fake(None, "--expect-sha", DOCS, running=BASE)
check("without --repo the old strict equality stays: running behind is HARD", rc == 1 and failed(out, 1), (rc, out, err))
rc, out, err = lc(BASE, DOCS, "--json")
try: doc = json.loads(out)
except ValueError: doc = None
check("--repo with --json: one object, PASS, the health detail in it", rc == 0 and isinstance(doc, dict) and doc.get("result") == "PASS" and "restarts" in doc["checks"][0]["detail"], (rc, out[:300]))

(T / "bare" / "tools").mkdir(parents=True); shutil.copy(TOOL, T / "bare" / "tools" / "live_check.py")      # a copy with no stackshot/ package beside it: the freshness rule cannot be loaded
REAL_TOOL, TOOL = TOOL, T / "bare" / "tools" / "live_check.py"
rc, out, err = lc(BASE, DOCS)
TOOL = REAL_TOOL
check("--repo with the freshness rule unloadable: HARD, exit 1, check 1 says the rule could not be loaded, no traceback", rc == 1 and failed(out, 1) and "freshness rule could not be loaded" in out and "Traceback" not in err, (rc, out, err))

# ------------------------------------------------------------------ 2c. hardening: a running_commit is read from the site, so it is never an option for git; --repo needs --expect-sha; one sys.path entry
PWN = T / "pwn"
for bad in ("-x", f"--output={PWN}", "unknown", "abc", "abcdefg1", "a" * 65):
    rc, out, err = lc(bad, DOCS)
    check(f"--repo, running_commit {bad[:20]!r}: HARD, check 1 says it is not a commit, no traceback", rc == 1 and failed(out, 1) and "not a commit" in lines_of(out)[0] and "Traceback" not in err, (rc, out, err))
check("--repo, a hostile running_commit never reaches git: the --output file was not written", not PWN.exists())
rc, out, err = lc("-x", DOCS, repo=T / "nowhere")
check("--repo that is no checkout and a hostile running_commit: still 'not a commit', before git is asked", rc == 1 and "not a commit" in lines_of(out)[0], (rc, out, err))
rc, out, err = lc(BASE, DOCS, "--json")
check("--repo, a valid short running_commit (4 to 64 hex) still reaches the freshness rule", rc == 0 and "restarts" in out, (rc, out, err))

rc, out, err = with_fake(None, "--repo", str(REPO), "--auth-base", "https://auth.example.test")
check("--repo without --expect-sha: exit 0 as before, one line says it is ignored", rc == 0 and sum("--repo" in l and "--expect-sha" in l for l in out.splitlines()) == 1 and len(lines_of(out)) == 7, (rc, out, err))
rc, out, err = with_fake(None, "--repo", str(REPO), "--json", "--auth-base", "https://auth.example.test")
try: doc = json.loads(out)
except ValueError: doc = None
check("--repo without --expect-sha with --json: stdout stays one JSON object, the note goes to stderr", rc == 0 and isinstance(doc, dict) and doc.get("result") == "PASS" and err.count("--expect-sha") == 1, (rc, out[:200], err))
rc, out, err = with_fake(None, "--expect-sha", SHA, "--repo", str(REPO), "--auth-base", "https://auth.example.test")
check("--repo with --expect-sha: no ignored-note", rc == 0 and "ignored" not in out + err, (rc, out, err))
check("the docstring says --repo without --expect-sha is ignored", "--repo without --expect-sha is ignored" in TOOL.read_text())

import importlib.util
spec = importlib.util.spec_from_file_location("live_check_under_test", TOOL); LCM = importlib.util.module_from_spec(spec); spec.loader.exec_module(LCM)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(TOOL)))
sys.path[:] = [p for p in sys.path if p != ROOT]
LCM.judge_commit(str(REPO), BASE, DOCS); LCM.judge_commit(str(REPO), BASE, DOCS)
check("two judge_commit calls (two retries) leave one sys.path entry for the project root", sys.path.count(ROOT) == 1, sys.path.count(ROOT))

# a port nobody listens on
import socket
s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
rc, out, err = run_tool("--url", f"http://127.0.0.1:{dead}", timeout=40)
check("no server there: exit 1, no traceback", rc == 1 and "Traceback" not in err and "Traceback" not in out, (rc, out, err))
rc, out, err = run_tool()
check("no --url: a usage error, exit 64 (2 is SOFT)", rc == 64, (rc, err[:200]))

# ------------------------------------------------------------------ 3. the real web app, over HTTP
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", "https://stackshot.test")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
toml, n = re.subn(r"(?m)^emails = .*$", 'emails = ["you@example.com"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
for d in ("store/a", "state/site", "secrets"): (T / d).mkdir(parents=True)
(T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "state/site/robots.txt").write_text("User-agent: *\nDisallow: /\n")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)

from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.routes import board_pages as _bp
_env.no_publish()
import uvicorn
sock = socket.socket(); sock.bind(("127.0.0.1", 0)); PORT = sock.getsockname()[1]
srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), log_level="critical", lifespan="on", timeout_graceful_shutdown=3))
th = threading.Thread(target=lambda: srv.run(sockets=[sock]), daemon=True); th.start()
import time
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
check("the real web app started", srv.started)
URL = f"http://127.0.0.1:{PORT}"
_cfg.CFG["server"]["host"] = "127.0.0.1"; _cfg.CFG["server"]["port"] = PORT      # the sign-in registers its client with the server's own /register, over this port
try:
    running = _bp._RUNNING_COMMIT
    base_args = ["--url", URL, "--auth-base", "https://stackshot.test"]
    rc, out, err = run_tool(*base_args)
    check("real app, sign-in on: exit 0, seven ok lines", rc == 0 and len(lines_of(out)) == 7 and not failed_lines(out), (rc, out, err))
    if running:
        rc, out, err = run_tool(*base_args, "--expect-sha", running)
        check("real app: --expect-sha with the commit it runs passes", rc == 0, (rc, out))
    rc, out, err = run_tool(*base_args, "--expect-sha", "0000000")
    check("real app: --expect-sha with another commit fails check 1 (HARD, exit 1)", rc == 1 and failed(out, 1), (rc, out))
    rc, out, err = run_tool("--url", URL, "--auth-base", "https://elsewhere.example")
    check("real app: another --auth-base fails check 3 (SOFT, exit 2)", rc == 2 and failed(out, 3), (rc, out))
    rc, out, err = run_tool(*base_args, "--ui-open")
    check("real app, sign-in on, run with --ui-open: exit 2, check 2 named", rc == 2 and failed(out, 2), (rc, out))
    _cfg.CFG["auth"]["ui_open"] = True
    try:
        rc, out, err = run_tool("--url", URL, "--ui-open")
        check("real app, ui_open on, --ui-open: exit 0", rc == 0 and not failed_lines(out), (rc, out, err))
        rc, out, err = run_tool("--url", URL)
        check("real app, ui_open on, no --ui-open: exit 2, check 2 named", rc == 2 and failed(out, 2), (rc, out))
    finally:
        _cfg.CFG["auth"]["ui_open"] = False
finally:
    srv.should_exit = True; th.join(15)
    try: sock.close()
    except OSError: pass

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
if fails:
    print("FAILED:", *fails, sep="\n  ", flush=True); os._exit(1)
os._exit(0)
