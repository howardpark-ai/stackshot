"""Scenario test for the Cloudflare Access service token of the fleet client (stackshot/fleet/client.py).

The client runs its real urllib stack against one server on this box. `http.client.HTTPSConnection` is replaced by a plain connection to it, so an https address of a
made-up host is answered locally with no certificate, and every request is recorded with the host it was meant for. The token file and both variables are made up.

Covers:
  * no token: the request has no Access header;
  * the file, and a variable over the file: get, post and the file route carry both headers;
  * one of the two, or a value no header takes: neither is sent, one line says which, once, never the value;
  * http, another board's other origin, and an address with no board name in its path: no header; another board on the same origin: both;
  * a redirect to another origin carries neither header;
  * a sign-in redirect, a sign-in page and a 403 page are each one line naming Cloudflare Access; the board's own 403 and a proxy's 502 page are not.

    tests/run-suite client_access        -> exit 0 / 1"""
import contextlib, http.client, http.server, io, os, pathlib, sys, threading

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch
tmp = _scratch.mkdtemp(prefix="clientaccess-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


BOARD = "https://board.invalid/alpha"
(T / "secrets").mkdir(); (T / "secrets/client.token").write_text("machine-token\n")
(T / "stackshot.toml").write_text(f'[paths]\nsecrets = "{T}/secrets"\nstore = "{T}/store"\nstate = "{T}/state"\n[client]\nurl = "{BOARD}"\n')
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml"); os.environ["HOME"] = str(T / "home")
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET", "http_proxy", "https_proxy", "HTTPS_PROXY"): os.environ.pop(k, None)

seen: list[tuple[str, str, str, str]] = []      # (host, path, the id header, the secret header)
ANSWER: dict[str, tuple] = {}                   # host → (status, headers, body); any other host answers the JSON {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        host = self.headers["Host"]
        seen.append((host, self.path, self.headers.get("CF-Access-Client-Id", ""), self.headers.get("CF-Access-Client-Secret", "")))
        status, headers, body = ANSWER.get(host, (200, {"Content-Type": "application/json"}, b"{}"))
        self.send_response(status)
        for k, v in {**headers, "Content-Length": str(len(body))}.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    do_POST = do_GET

    def log_message(self, *a): pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
Plain = http.client.HTTPConnection


class Local(Plain):
    """Stands for HTTPSConnection (and HTTPConnection): the named host is only the Host header."""
    def __init__(self, host, *a, context=None, **kw): super().__init__(host, *a, **kw)

    def connect(self):
        import socket
        self.sock = socket.create_connection(server.server_address, 5)


http.client.HTTPSConnection = http.client.HTTPConnection = Local
from stackshot.fleet import client

TOKEN_FILE = T / "home/.config/stackshot/access-token.env"
FILE_PAIR, ENV_SECRET = ("file-id.access", "file-secret-value"), "env-secret-value"


def token(text):
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True); TOKEN_FILE.write_text(text); TOKEN_FILE.chmod(0o600)


def run(call):
    """→ (what the call returned, the (id, secret) pairs its requests carried, what it printed)."""
    seen.clear(); out = io.StringIO()
    with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out): got = call()
    return got, [(a, b) for _, _, a, b in seen], out.getvalue()


FILE_ID = "0" * 32
try:
    got, sent, out = run(lambda: client.get("whoami"))
    check("no token: no header", got == (200, "{}") and sent == [("", "")] and not out, (got, sent, out))

    token(f"CF_ACCESS_CLIENT_ID={FILE_PAIR[0]}\nCF_ACCESS_CLIENT_SECRET={FILE_PAIR[1]}\n")
    for name, call in (("get", lambda: client.get("whoami")), ("post", lambda: client.post("poll", {})), ("file", lambda: client.fetch_file("1", FILE_ID))):
        got, sent, out = run(call)
        check(f"the file's token on {name}", got[0] == 200 and sent == [FILE_PAIR] and not out, (got, sent, out))
    os.environ["CF_ACCESS_CLIENT_SECRET"] = ENV_SECRET
    got, sent, out = run(lambda: client.get("whoami"))
    check("a variable is over the file", sent == [(FILE_PAIR[0], ENV_SECRET)], sent)
    del os.environ["CF_ACCESS_CLIENT_SECRET"]

    token(f"CF_ACCESS_CLIENT_ID={FILE_PAIR[0]}\n")
    got, sent, out = run(lambda: (client.get("whoami"), client.post("poll", {})))
    check("one of the two: neither is sent", sent == [("", ""), ("", "")], sent)
    check("one of the two: one line, once", out.count("\n") == 1 and "CF_ACCESS_CLIENT_SECRET is missing" in out and FILE_PAIR[0] not in out, out)
    os.environ["CF_ACCESS_CLIENT_SECRET"] = "two\nlines-of-secret"
    got, sent, out = run(lambda: client.get("whoami"))
    check("an unfit value is not sent or quoted", got[0] == 200 and sent == [("", "")] and "lines-of-secret" not in out + str(got), (got, sent, out))
    del os.environ["CF_ACCESS_CLIENT_SECRET"]

    token(f"CF_ACCESS_CLIENT_ID={FILE_PAIR[0]}\nCF_ACCESS_CLIENT_SECRET={FILE_PAIR[1]}\n")
    for name, url, want in (("http", "http://board.invalid/alpha", ("", "")), ("no board in the path", "https://board.invalid", ("", ""))):
        os.environ["STACKSHOT_URL"] = url
        got, sent, out = run(lambda: client.get("whoami"))
        check(f"{name}: no header", got[0] == 200 and sent == [want], (got, sent))
    del os.environ["STACKSHOT_URL"]
    for name, url, want in (("another origin", "https://other.invalid/beta", ("", "")), ("another port", "https://board.invalid:8443/beta", ("", "")), ("the same origin", "https://board.invalid/beta", FILE_PAIR)):
        client._CALL.update(url=url, token_file=str(T / "secrets/client.token"))
        got, sent, out = run(lambda: client.get("whoami"))
        check(f"another board on {name}", got[0] == 200 and sent == [want], (got, sent))
        client._CALL.clear()

    ANSWER["board.invalid"] = (302, {"Location": "https://elsewhere.invalid/alpha/client/whoami"}, b"")
    got, sent, out = run(lambda: client.get("whoami"))
    check("a redirect to another origin carries neither header", [s[0] for s in seen] == ["board.invalid", "elsewhere.invalid"] and sent == [FILE_PAIR, ("", "")], (seen, got))

    ANSWER["team.cloudflareaccess.com"] = (200, {"Content-Type": "text/html"}, b"<html>sign in</html>")
    ANSWER["board.invalid"] = (302, {"Location": "https://team.cloudflareaccess.com/cdn-cgi/access/login/board.invalid"}, b"")
    for name, call in (("get", lambda: client.get("whoami")), ("post", lambda: client.post("poll", {})), ("file", lambda: client.fetch_file("1", FILE_ID))):
        got, sent, out = run(call)
        check(f"a sign-in redirect on {name} is a refusal", got[0] == 0 and str(got[1]).startswith("Cloudflare Access refused") and "\n" not in got[1] and FILE_PAIR[1] not in got[1], got)
        check(f"a sign-in redirect on {name} passes no header on", sent[1:] == [("", "")], sent)
    ANSWER["board.invalid"] = (403, {"Content-Type": "text/html; charset=UTF-8"}, b"<html>Forbidden</html>")
    for name, call in (("get", lambda: client.get("whoami")), ("post", lambda: client.post("poll", {}))):
        got, sent, out = run(call)
        check(f"a 403 page on {name} is a refusal", got == (403, "Cloudflare Access refused the request [403]: it did not accept the service token"), got)
    TOKEN_FILE.unlink()
    got, sent, out = run(lambda: client.get("whoami"))
    check("a refusal with no token names the file", got[0] == 403 and "no service token was sent" in got[1] and client.ACCESS_FILE in got[1], got)
    ANSWER["board.invalid"] = (403, {"Content-Type": "application/json"}, b'{"error": "not yours"}')
    got, sent, out = run(lambda: client.post("poll", {}))
    check("the board's own 403 stays", got == (403, {"error": "not yours"}), got)
    ANSWER["board.invalid"] = (502, {"Content-Type": "text/html"}, b"<html>bad gateway</html>")
    got, sent, out = run(lambda: client.get("whoami"))
    check("a proxy's 502 page stays", got == (502, "<html>bad gateway</html>"), got)
finally:
    server.shutdown(); server.server_close()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
