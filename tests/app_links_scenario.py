"""Scenario test for the Android App Links file (web/routes/app_links.py): `GET /.well-known/assetlinks.json` against the real app with the sign-in on, made-up values, no network.

Covers:
  * with `[android_app_links]` set, a request with no session gets 200, application/json, the statement, no redirect and no cookie; HEAD too; also on a board served under a name;
  * a change of the table is served at the next request;
  * with the table unset or malformed the answer is 404 (never a redirect or a 500) and a line is logged;
  * another path under /.well-known/ and the board's pages still ask for the sign-in.

    tests/run-suite app_links        → exit 0 / 1"""
import asyncio, contextlib, io, json, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-links-"); T = pathlib.Path(tmp)
HOST = "board.example.invalid"
BOARD = f"https://{HOST}"
URL = "/.well-known/assetlinks.json"
PACKAGE = "invalid.example.madeup"
PRINT = ":".join(["AB"] * 32)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"):
    (T / d).mkdir(parents=True)

from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.web import app as _webapp
from stackshot.web.auth import signin as _signin

_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
app = server.mcp.http_app()


def asgi(method, path, under=app):
    """One request with no session, as a browser or Android sends it. -> (status, {name: value}, body)"""
    out = {"start": None, "body": b""}

    async def go():
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m):
            if m["type"] == "http.response.start":
                out["start"] = m
            elif m["type"] == "http.response.body":
                out["body"] += m.get("body", b"")
        await under({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"",
                     "root_path": "", "headers": [(b"host", HOST.encode()), (b"accept", b"text/html")], "client": ("203.0.113.9", 40000), "server": (HOST, 443), "state": {}}, receive, send)
    asyncio.run(go())
    s = out["start"]
    return s["status"], {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in s["headers"]}, out["body"]


def logged(path=URL):
    """(the answer, what was written to stderr while it was made)"""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        answer = asgi("GET", path)
    return answer, err.getvalue()


def table(value):
    if value is None:
        _cfg.CFG.pop("android_app_links", None)
    else:
        _cfg.CFG["android_app_links"] = value


GOOD = {"package_name": PACKAGE, "sha256_cert_fingerprints": [PRINT.lower()]}
table(dict(GOOD))
status, headers, body = asgi("GET", URL)
check("set: 200, no sign-in", status == 200, (status, headers))
check("set: application/json", headers.get("content-type") == "application/json", headers.get("content-type"))
check("set: no redirect and no cookie", "location" not in headers and "set-cookie" not in headers, headers)
want = [{"relation": ["delegate_permission/common.handle_all_urls"], "target": {"namespace": "android_app", "package_name": PACKAGE, "sha256_cert_fingerprints": [PRINT]}}]
check("set: the statement, fingerprints in upper case", status == 200 and json.loads(body) == want, body)
check("set: HEAD answers 200 too", asgi("HEAD", URL)[0] == 200)
check("under a board's own name the root address is still served", asgi("GET", URL, _webapp.BoardAddress(app, "/main"))[0] == 200)
table({**GOOD, "package_name": PACKAGE + ".next"})
check("a changed table is served at the next request", PACKAGE.encode() + b".next" in asgi("GET", URL)[2])

for name, value in (("no table", None), ("not a table", "x"), ("empty table", {}), ("no package", {"sha256_cert_fingerprints": [PRINT]}),
                    ("bad package", {**GOOD, "package_name": "one word"}), ("package not text", {**GOOD, "package_name": 7}), ("no fingerprints", {**GOOD, "sha256_cert_fingerprints": []}),
                    ("fingerprints not a list", {**GOOD, "sha256_cert_fingerprints": PRINT}), ("short fingerprint", {**GOOD, "sha256_cert_fingerprints": [PRINT, "AB:CD"]}),
                    ("fingerprint not text", {**GOOD, "sha256_cert_fingerprints": [7]})):
    table(value)
    (status, headers, _), err = logged()
    check(f"{name}: 404, no redirect", status == 404 and "location" not in headers, (status, headers))
    check(f"{name}: one line logged", err.count("app_links:") == 1, err)

table(dict(GOOD))
for path in ("/.well-known/other.json", "/"):
    status, headers, _ = asgi("GET", path)
    check(f"{path} still asks for the sign-in", status == 302 and headers.get("location", "").startswith("/ui/login"), (status, headers))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
