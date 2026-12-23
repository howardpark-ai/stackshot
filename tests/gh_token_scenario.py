"""Scenario test for the token the GitHub client sends (ghsync.token) — a fake `gh` on PATH, a fake GitHub on a local port that accepts one token
at a time, a clock the test moves forward; no network, no real login.

A `gh` signed in as a GitHub App hands out a token that lives one hour. Covers: with no [github] token_file the token from `gh auth token` is kept for
a few minutes only, so after the first token has stopped being accepted and `gh` hands out a second one the same client's next call succeeds; a new
token leaves one log line that holds neither token; inside those minutes `gh` is not run again; a `gh` that fails when asked again leaves the held token
in use; a 401 is sent once, for a read and for a write; the migration CLI does not hold its own copy; a token from token_file is read at each call and
`gh` is never run; a `gh` on PATH with no login falls back to ~/.local/bin/gh; with no token at all nothing is sent to api.github.com.

    tests/run-suite gh_token        → exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="ghtokentest-"); T = pathlib.Path(tmp)

ONE, TWO, THREE = "fake-token-one", "fake-token-two", "fake-token-three"
VALID = [ONE]               # the one token the fake GitHub accepts ("" = none)
SENT: list = []             # (method, status, the token sent)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        tok = str(self.headers.get("Authorization") or "").removeprefix("Bearer ")
        code = 200 if VALID[0] and tok == VALID[0] else 401
        SENT.append((self.command, code, tok))
        body = json.dumps({"ok": True} if code == 200 else {"message": "Bad credentials"}).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    do_GET = do_POST = do_PATCH = _answer


srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
API = f"http://127.0.0.1:{srv.server_address[1]}"

BIN = T / "bin"; BIN.mkdir()
(BIN / "gh").write_text(f'#!/bin/sh\necho run >> "{T}/gh.runs"\n[ -f "{T}/gh.fails" ] && exit 1\ncat "{T}/gh.token"\n')
(BIN / "gh").chmod(0o755)
os.environ["PATH"] = f"{BIN}{os.pathsep}{os.environ['PATH']}"
os.environ["HOME"] = str(T / "home")          # never the host's own ~/.local/bin/gh


def hands_out(tok): (T / "gh.token").write_text(tok + "\n")
def gh_runs(): return len((T / "gh.runs").read_text().splitlines()) if (T / "gh.runs").exists() else 0


toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^api_url = "[^"]*"', f'api_url = "{API}"', toml); assert n == 1
assert re.search(r'(?m)^token_file = ""', toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
sys.path.insert(0, STACK)

LATER = [0.0]               # seconds the clock has been moved forward
_monotonic = time.monotonic
time.monotonic = lambda: _monotonic() + LATER[0]

from stackshot.github import ghsync, ghmigrate   # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        FAILS.append(name)


def call(client, method="GET"):
    """-> the HTTP status the call ended on (200, or the refusal's)."""
    try:
        client.request(method, client.repo_path("/issues"), {"title": "t"} if method == "POST" else None)
        return 200
    except ghsync.GitHubError as e:
        return e.status


# ---- 1. the token from gh is kept for a few minutes, then asked for again
hands_out(ONE)
c = ghsync.GitHub("o/r", API, pace=0)
check("the first call carries the token gh hands out", call(c) == 200 and SENT[-1][2] == ONE, SENT[-1:])
LATER[0] += 60
check("a minute later gh is not run again", call(c) == 200 and gh_runs() == 1, gh_runs())

VALID[0] = TWO; hands_out(TWO)                # the first token has expired; gh has a new one
LATER[0] += 240                               # five minutes after the first token was fetched
log = io.StringIO()
with contextlib.redirect_stderr(log):
    got = [call(c), call(c)]
check("the first token stops being accepted, gh hands out a second one: the next call succeeds", got == [200, 200] and SENT[-1][2] == TWO, (got, [s[1] for s in SENT[-2:]]))
lines = [x for x in log.getvalue().splitlines() if "token" in x]
check("the new token leaves one log line", len(lines) == 1, lines)
check("the log holds no part of either token", "fake-token" not in log.getvalue() and "-two" not in log.getvalue() and "-one" not in log.getvalue(), "a token is in the log")

LATER[0] += 300
log, runs = io.StringIO(), gh_runs()
with contextlib.redirect_stderr(log):
    got = call(c)
check("asked again and given the same token: no log line", got == 200 and gh_runs() == runs + 1 and not log.getvalue(), (got, gh_runs() - runs, log.getvalue()))

(T / "gh.fails").write_text("")
LATER[0] += 300
check("gh fails when asked again: the held token is still sent, never a call without one", call(c) == 200 and SENT[-1][2] == TWO, SENT[-1:])
(T / "gh.fails").unlink()

# ---- 2. a refusal is not retried
VALID[0] = ""
for method in ("GET", "POST"):
    n = len(SENT)
    got = call(c, method)
    check(f"a 401 that persists: the {method} is sent exactly once", got == 401 and len(SENT) == n + 1, (got, len(SENT) - n))

# ---- 3. the migration CLI's client follows the token too
VALID[0] = TWO
SEEN_BY_MIGRATE = []


def fake_migrate(store, gh, dry_run=False, limit=0):
    SEEN_BY_MIGRATE.append(call(gh))
    VALID[0] = THREE; hands_out(THREE); LATER[0] += 300
    SEEN_BY_MIGRATE.append(call(gh))
    return {"plan": [], "items": 0, "created": 0, "skipped": 0, "moved": 0}


real_migrate, ghsync.migrate = ghsync.migrate, fake_migrate
argv, sys.argv = sys.argv, ["ghmigrate.py", "--store", tmp, "--repo", "o/r", "--api", API]
try:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        rc = ghmigrate.main()
finally:
    sys.argv, ghsync.migrate = argv, real_migrate
check("a migration that outlives its first token goes on with the new one", rc == 0 and SEEN_BY_MIGRATE == [200, 200], (rc, SEEN_BY_MIGRATE))

# ---- 4. [github] token_file: read at each call, gh never run
TF = T / "file.token"; TF.write_text(ONE + "\n")
ghsync._cfg.CFG.setdefault("github", {})["token_file"] = str(TF)
runs, VALID[0] = gh_runs(), ONE
c = ghsync.GitHub("o/r", API, pace=0)
a = call(c)
TF.write_text(TWO + "\n"); VALID[0] = TWO
b = call(c)
check("token_file: a rewritten file is read at the next call", (a, b) == (200, 200) and SENT[-1][2] == TWO, (a, b))
LATER[0] += 3600
check("token_file: gh is never run", call(c) == 200 and gh_runs() == runs, gh_runs() - runs)

# ---- 5. a unit with no ~/.local/bin on its PATH: the gh found there has no login, the one in ~/.local/bin has
ghsync._cfg.CFG["github"]["token_file"] = ""
ghsync._TOKEN = ("", 0.0)
(T / "gh.fails").write_text("")
LOCAL = T / "home" / ".local" / "bin"; LOCAL.mkdir(parents=True)
(LOCAL / "gh").write_text(f'#!/bin/sh\necho {TWO}\n'); (LOCAL / "gh").chmod(0o755)
got = call(c)
check("the gh on PATH has no login: the call is signed by ~/.local/bin/gh", got == 200 and SENT[-1][2] == TWO, (got, SENT[-1:]))

# ---- 6. no token anywhere: nothing goes to GitHub unsigned
(LOCAL / "gh").unlink()
ghsync._TOKEN = ("", 0.0)
UNSIGNED = []


def no_network(req, timeout=0):
    UNSIGNED.append((req.get_method(), req.full_url, req.get_header("Authorization")))
    raise OSError("the scenario sends nothing to the real GitHub")


real_open, ghsync._OPENER.open = ghsync._OPENER.open, no_network
try:
    c = ghsync.GitHub("o/r", ghsync.API_DEFAULT, pace=0, shared=True)
    errs = []
    for method in ("GET", "POST"):
        try:
            c.request(method, c.repo_path("/pulls/1"), {"title": "t"} if method == "POST" else None)
        except ghsync.GitHubDown as e:
            errs.append(str(e))
finally:
    ghsync._OPENER.open = real_open
check("no token: neither a read nor a write is sent", not UNSIGNED, UNSIGNED)
check("no token: the caller is told why", len(errs) == 2 and all("no GitHub token" in e for e in errs), errs)

srv.shutdown()
print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
