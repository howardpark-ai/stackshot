"""Scenario test for the sessions page proxy (web/routes/sessions_proxy.py, core/sessions_proxy_config.py): `/sessions/...` for the board's owner, passed on to a private HTTPS listener —
made-up members, a temp folder, a fake upstream with its own certificate authority on 127.0.0.1, no real network.

Covers:
  * the config table: parse, defaults, the faults that disable it (an address that is no https origin, an IP as the certificate name), its notes;
  * who may: signed out is the sign-in (302 for a browser, 401 for a script), a signed-in member who is no owner is 403 and nothing reaches the upstream, the owner is let in; with no table the path is 404;
  * what the upstream gets: the path without `/sessions`, the query, the owner's address and the key as the two trusted headers, `Host` and the TLS server name as the certificate name, a POST's body, the Origin
    put in the upstream's own name; never the board's cookie or authorization; a cross-site POST is 403 and never sent;
  * the key file: missing, empty, too weak, or of a loose mode is 403 for every request and nothing is sent; it is read again when its modification time changes (no restart);
  * the terminal's page passes like any other address; tricked addresses are 404 and not sent; bare `/sessions` goes to `/sessions/`; the answer's Set-Cookie is dropped and its Location is put under `/sessions`;
  * PUT, DELETE and PATCH pass with the same checks as POST (owner, Origin, 1 MiB body cap), and the chunked upload's PUT streams a body above that cap through the relay; any other method is a 405;
  * an account removed while its terminal or live stream is open: both are closed; sala's "no" closes, sala not answering does not;
  * the terminal's WebSocket against a fake TLS upstream: text and binary frames both ways, the two trusted headers and the `tty` subprotocol upstream, the Origin in the upstream's name, no browser cookie or forged
    identity header, a close on either side closes the other (same code), an idle socket is closed; refused (and nothing sent upstream) for no sign-in, a non-owner, a foreign, `null` or missing Origin, a standby copy, no table;
  * the event stream's first chunk is handed on while the upstream is still holding the rest;
  * the Sessions link is on the owner's page and nobody else's.

    tests/run-suite sessions_proxy        → exit 0 / 1"""
import asyncio, contextlib, io, datetime, http.server, json, logging, os, pathlib, re, socket, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="sessions-proxy-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
NAME = "sessions.example.test"
KEY1, KEY2 = "k1-" + "a" * 29, "k2-" + "b" * 29
toml = _instance.apply(_instance.base_toml())
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
_env.write(tmp, toml)
os.environ.update(STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "boxmark-a", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")
(T / "state/site/versions.json").write_text(json.dumps({"packages": []}))
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


# ---------------------------------------------------------------- the fake upstream: its own authority, a certificate for NAME, on 127.0.0.1
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _make(cn, issuer=None, ca=False, san=None):
    k = ec.generate_private_key(ec.SECP256R1())
    nm = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    b = x509.CertificateBuilder().subject_name(nm).issuer_name(issuer[1].subject if issuer else nm).public_key(k.public_key()).serial_number(x509.random_serial_number())
    b = b.not_valid_before(now - datetime.timedelta(hours=1)).not_valid_after(now + datetime.timedelta(hours=2)).add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    b = b.add_extension(x509.SubjectKeyIdentifier.from_public_key(k.public_key()), critical=False)
    if issuer:
        b = b.add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer[1].public_key()), critical=False)
    if ca:
        b = b.add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
    if san:
        b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
    return k, b.sign(issuer[0] if issuer else k, hashes.SHA256())


ca_key, ca_cert = _make("test authority", ca=True)
srv_key, srv_cert = _make(NAME, issuer=(ca_key, ca_cert), san=NAME)
(T / "ca.pem").write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
(T / "srv.pem").write_bytes(srv_cert.public_bytes(serialization.Encoding.PEM) + srv_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ["SSL_CERT_FILE"] = str(T / "ca.pem")

seen = []          # one dict per request the upstream got
gate = threading.Event()
held = threading.Event()      # holds the `/held/stream` answer open after its first chunk
sni_names = []
answer_with = []     # holding a status: the upstream answers every request with it, as a proxy in front of a manager that is not running does


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body, "sni": sni_names[-1] if sni_names else None, "forwarded": self.headers.get_all("x-forwarded-for", [])})
        if answer_with:
            self.send_response(answer_with[-1]); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path.startswith("/held/"):
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            self.wfile.write(b"b\r\ndata: one\n\n\r\n"); self.wfile.flush()
            held.wait(20); return
        if self.path.startswith("/stream"):
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            for part in (b"data: one\n\n", None, b"data: two\n\n"):
                if part is None:
                    gate.wait(15); continue
                self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n"); self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n"); self.wfile.flush(); return
        if self.path.startswith("/bounce"):
            self.send_response(302); self.send_header("Location", f"https://{NAME}/s/one"); self.send_header("Set-Cookie", "up=1"); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path.startswith("/chat?none"):      # no chat session set: the manager sends /chat to its root
            self.send_response(302); self.send_header("Location", "./"); self.send_header("Content-Length", "0"); self.end_headers(); return
        out = json.dumps({"path": self.path}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Set-Cookie", "up=1"); self.send_header("Content-Length", str(len(out))); self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(out)

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_PATCH = _go


# the terminal's socket: a second fake upstream (websockets, same certificate), because the HTTP one above cannot upgrade
import websockets.asyncio.server as _wss
import websockets.exceptions
ws_seen, ws_closed, ws_ready, ws_state = [], [], threading.Event(), {}


def _ws_record(conn, request, response):      # before the answer leaves: the handler starts after it, and the test reads `ws_seen` as soon as the board has the answer
    ws_seen.append({"path": request.path, "forwarded": request.headers.get_all("x-forwarded-for"), "headers": {k.lower(): v for k, v in request.headers.items()}, "sub": conn.subprotocol})


async def _ws_handler(conn):
    try:
        async for m in conn:
            if m == "close-me":
                await conn.close(4001, "bye"); return
            await conn.send(("echo:" + m) if isinstance(m, str) else bytes(reversed(m)))
    except websockets.exceptions.ConnectionClosedError:      # the board closed for a removed account (1008)
        pass
    finally:
        ws_closed.append((conn.request.path, conn.close_code))


def _ws_thread():
    loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)

    async def main():
        sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); sctx.load_cert_chain(str(T / "srv.pem"))
        srv = await _wss.serve(_ws_handler, "127.0.0.1", 0, ssl=sctx, subprotocols=["tty"], compression=None, process_response=_ws_record)
        ws_state["port"], ws_state["srv"] = srv.sockets[0].getsockname()[1], srv
        ws_ready.set()
        await srv.serve_forever()
    try:
        loop.run_until_complete(main())
    except BaseException:
        pass
    ws_state["loop"] = loop


ws_state["thread"] = threading.Thread(target=_ws_thread, daemon=True); ws_state["thread"].start()
assert ws_ready.wait(15)


ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(T / "srv.pem"))
ctx.sni_callback = lambda sock, name, c: sni_names.append(name)
httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Up); httpd.daemon_threads = True
httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
PORT = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()

from stackshot.core import config as _cfg, sessions_proxy_config as _spc
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import sessions_proxy as _sp

_env.client_id()
_env.sign_in("google")
from starlette.testclient import TestClient

KEYF = T / "sala.key"


def setkey(text, mode=0o600, bump=0):
    KEYF.write_text(text, encoding="utf-8"); os.chmod(KEYF, mode)
    t = time.time() + bump; os.utime(KEYF, (t, t))


setkey(KEY1 + "\n")
TABLE = {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}
_cfg.CFG["sessions_proxy"] = dict(TABLE)

# ---------------------------------------------------------------- the config table
s = _spc.settings()
check("the table is read: enabled, the certificate name and the key file", s.enabled and s.host == NAME and s.key_file == str(KEYF) and s.timeout_seconds == 30.0, s)
d, probs = _spc.parse({"sessions_proxy": {"url": "https://sessions.example.test:8443"}})
check("the certificate name defaults to the address's host, and the key file to the default path", d.host == NAME and d.key_file == _spc.DEFAULT_KEY_FILE and d.enabled and not probs, (d, probs))
for bad, why in (({"url": "http://sessions.example.test"}, "plain http"), ({"url": "https://u:p@sessions.example.test"}, "userinfo"), ({"url": "https://sessions.example.test/x"}, "a path"),
                 ({"url": "https://192.0.2.10:8445"}, "an IP with no name"), ({"url": "https://192.0.2.10:8445", "host": "192.0.2.10"}, "an IP as the name")):
    d, probs = _spc.parse({"sessions_proxy": bad})
    check(f"{why} disables it with a line saying why", not d.enabled and bool(probs), (d, probs))
d, probs = _spc.parse({})
check("no table is off and silent", not d.enabled and not probs, probs)
check("an unknown key gets a note", any("nope" in n for n in _spc.notes({"sessions_proxy": {"url": "https://sessions.example.test", "nope": 1}})), _spc.notes({"sessions_proxy": {"url": "https://sessions.example.test", "nope": 1}}))

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
app = server.mcp.http_app()
VISITOR, FORGED = "203.0.113.9", "198.51.100.1"
with TestClient(app, base_url=BOARD, raise_server_exceptions=False, client=(VISITOR, 40000)) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who:
            c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        n = len(seen)
        r = c.request(method, path, follow_redirects=False, **kw)
        return r, seen[n:]

    # ------------------------------------------------------------ what a refusal writes
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        req("GET", "/sessions/api/sessions")
        req("GET", "/sessions/s/private-name?at=query-value", who=BEA)
    lines = [x.split(" time=")[0] for x in said.getvalue().splitlines() if x.startswith("sign-in refused:")]
    check("a refusal is one line with the reason and the route, a part of the path that is not the board's own as *", lines == ["sign-in refused: reason=signed_out route=/sessions/api", "sign-in refused: reason=not_owner route=/sessions/s"], said.getvalue())
    check("... and it names no address, no query and nothing the path named", not any(x in said.getvalue().split("sign-in refused:", 1)[-1] for x in (BEA, "private-name", "query-value")), said.getvalue())

    # ------------------------------------------------------------ who may
    r, got = req("GET", "/sessions/api/sessions")
    check("signed out, a browser: 302 to the sign-in that comes back here", r.status_code == 302 and r.headers["location"].startswith("/ui/login?next=%2Fsessions%2Fapi") and not got, (r.status_code, r.headers))
    r, got = req("GET", "/sessions/api/sessions", headers={"accept": "application/json", "sec-fetch-mode": "cors"})
    check("signed out, a script: 401 and nothing sent", r.status_code == 401 and not got, (r.status_code, r.text))
    r, got = req("GET", "/sessions/api/sessions", BEA)
    check("a member who is no owner: 403, nothing sent", r.status_code == 403 and not got, (r.status_code, r.text, got))
    r, got = req("GET", "/sessions/api/sessions?a=1&b=two%20words", ADA, headers={"cookie": f"{_signin._UI_COOKIE}={COOKIE[ADA]}; other=1", "authorization": "Bearer nope", "accept": "application/json", "referer": BOARD + "/x"})
    check("the owner: 200 with the upstream's answer", r.status_code == 200 and r.json() == {"path": "/api/sessions?a=1&b=two%20words"} and len(got) == 1, (r.status_code, r.text, got))
    h = got[0]["headers"] if got else {}
    check("the path is sent without /sessions and with its query", bool(got) and got[0]["path"] == "/api/sessions?a=1&b=two%20words", got)
    check("the owner's address and the key go as the two trusted headers", h.get("x-forwarded-user") == ADA and h.get("x-stackshot-proxy-key") == KEY1, {k: v for k, v in h.items() if k != "x-stackshot-proxy-key"})
    check("Host and the TLS server name are the certificate name (the certificate was checked: the call worked with the authority only the test knows)", h.get("host") == NAME and got[0]["sni"] == NAME, (h.get("host"), got and got[0]["sni"]))
    r2, got2 = req("GET", "/sessions/api/sessions", ADA, headers={"x-forwarded-user": "someone@else.test", "x-stackshot-proxy-key": "forged-forged-forged", "x-verified-user": "x"})
    h2 = got2[0]["headers"] if got2 else {}
    check("client-sent identity and key headers never reach the upstream: the server's own go, none of the forged values", r2.status_code == 200 and h2.get("x-forwarded-user") == ADA and h2.get("x-stackshot-proxy-key") == KEY1 and "x-verified-user" not in h2
          and "forged" not in json.dumps({k: v for k, v in h2.items() if k != "x-stackshot-proxy-key"}), {k: v for k, v in h2.items() if k != "x-stackshot-proxy-key"})
    check("the prefix header is ours: X-Forwarded-Prefix: /sessions", h.get("x-forwarded-prefix") == "/sessions", h.get("x-forwarded-prefix"))
    r, got = req("GET", "/sessions/api/sessions", ADA, headers={"x-forwarded-prefix": "/elsewhere"})
    check("a prefix header the browser sends never reaches the upstream (only ours does)", r.status_code == 200 and got and got[0]["headers"].get("x-forwarded-prefix") == "/sessions", got and got[0]["headers"].get("x-forwarded-prefix"))
    check("the board's cookie, authorization and referer never leave", not any(k in h for k in ("cookie", "authorization", "referer")), sorted(h))
    check("the accept header goes", h.get("accept") == "application/json", h)
    for m, path in (("GET", "/sessions/s/one"), ("POST", "/sessions/api/s/7/send"), ("PUT", "/sessions/api/upload/chunked/folder1")):
        r, got = req(m, path, ADA, headers={"origin": BOARD, "x-forwarded-for": FORGED})
        check(f"{m} {path}: the manager is told the visitor's address, never the one the visitor wrote", r.status_code == 200 and got and got[0]["forwarded"] == [VISITOR], (r.status_code, got and got[0]["forwarded"]))
    check("the upstream's Set-Cookie is dropped", "up=1" not in r.headers.get("set-cookie", ""), r.headers.get("set-cookie", "")[:40])
    _cfg.CFG["sessions_proxy"] = {}
    r, got = req("GET", "/sessions/api/sessions", ADA)
    check("with no table the path is 404 and nothing is sent", r.status_code == 404 and not got, r.status_code)
    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    # ------------------------------------------------------------ the prefix, the terminal, tricks
    r, got = req("GET", "/sessions?x=1", ADA)
    check("bare /sessions goes to /sessions/ with its query", r.status_code == 302 and r.headers["location"] == "/sessions/?x=1" and not got, (r.status_code, r.headers))
    r, got = req("GET", "/sessions/", ADA)
    check("/sessions/ asks the upstream for /", r.status_code == 200 and got and got[0]["path"] == "/", (r.status_code, got))
    for p, want in (("/sessions/tty", "/tty"), ("/sessions/tty/?arg=s1", "/tty/?arg=s1"), ("/sessions/tty/abc", "/tty/abc"), ("/sessions/TTY/x", "/TTY/x"), ("/sessions/terminal", "/terminal"), ("/sessions/terminal/x", "/terminal/x")):
        r, got = req("GET", p, ADA)
        check(f"the terminal's address {p} is passed on as {want}, with the two trusted headers", r.status_code == 200 and len(got) == 1 and got[0]["path"] == want and got[0]["headers"].get("x-forwarded-user") == ADA
              and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1 and "cookie" not in got[0]["headers"], (r.status_code, got))
    r, got = req("GET", "/sessions/tty/", None, headers={"accept": "application/json", "sec-fetch-mode": "cors"})
    check("the terminal's page signed out is still 401 and nothing is sent", r.status_code == 401 and not got, (r.status_code, got))

    # ------------------------------------------------------------ the app's sign-out, passed on: /ui/logout's rule
    PAGE = {"sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
    for p in ("/sessions/app-signin/signout", "/sessions/app-signin/signout/", "/sessions/app-signin/signout?to=/x", "/sessions/app%2Dsignin/%73ignout", "/sessions/%61pp-signin/signout%2F"):
        for method in ("GET", "HEAD"):
            for label, more in (("another site's link", {**PAGE, "sec-fetch-site": "cross-site"}), ("a sister origin", {**PAGE, "sec-fetch-site": "same-site"}),
                                ("a frame", {"sec-fetch-dest": "iframe", "sec-fetch-site": "same-origin"}), ("an image", {"sec-fetch-dest": "image", "sec-fetch-site": "same-origin"})):
                r, got = req(method, p, ADA, headers=more)
                if p.endswith("%2F"):      # an encoded slash is no address at all
                    check(f"{method} {p} from {label}: 404, nothing sent", r.status_code == 404 and not got, (r.status_code, got))
                else:
                    check(f"{method} {p} from {label}: 403, nothing sent", r.status_code == 403 and not got, (r.status_code, got))
    for p, want in (("/sessions/app-signin/signout", "/app-signin/signout"), ("/sessions/app-signin/signout?to=/x", "/app-signin/signout?to=/x")):
        for label, more in (("this origin", {**PAGE, "sec-fetch-site": "same-origin"}), ("a typed address", {**PAGE, "sec-fetch-site": "none"}), ("a client with no fetch metadata", {})):
            r, got = req("GET", p, ADA, headers=more)
            check(f"{p} from {label} is passed on", r.status_code == 200 and len(got) == 1 and got[0]["path"] == want, (r.status_code, got))
    r, got = req("GET", "/sessions/api/sessions", ADA, headers={"sec-fetch-site": "cross-site", "sec-fetch-dest": "empty"})
    check("another address passed on is not held to the sign-out's rule", r.status_code == 200 and len(got) == 1, (r.status_code, got))
    r, got = req("GET", "/sessions/tty/", BEA)
    check("the terminal's page for a member who is no owner is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    for p in ("/sessions//api", "/sessions/a%2fb", "/sessions/a%5cb", "/sessions/%2e%2e/x", "/sessions/a%00b", "/sessions/a\\b"):
        r, got = req("GET", p, ADA)
        check(f"the tricked address {p} is 404 and nothing is sent", r.status_code == 404 and not got, (r.status_code, got))
    from starlette.requests import Request      # the test client tidies a dot segment away before it sends: these two reach the route as a browser-less caller would send them
    for p in ("/sessions/a/../s/x", "/sessions/./x"):
        n = len(seen)
        scope = {"type": "http", "method": "GET", "path": p, "raw_path": p.encode(), "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
                 "headers": [(b"host", b"board.example.invalid"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode())]}
        resp = asyncio.run(_sp.sessions(Request(scope)))
        check(f"the tricked address {p} is 404 and nothing is sent", resp.status_code == 404 and len(seen) == n, (resp.status_code, seen[n:]))
    scope = {"type": "http", "method": "GET", "path": "/sessions/s/one", "raw_path": b"/sessions/s/one", "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
             "headers": [(b"host", b"board.example.invalid"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode()), (b"x-forwarded-for", FORGED.encode())]}

    async def nameless():
        resp = await _sp.sessions(Request(scope))
        return resp.status_code
    n = len(seen)
    status = asyncio.run(nameless())
    check("a connection with no usable address sends no forwarded-for at all", status == 200 and len(seen) == n + 1 and seen[n]["forwarded"] == [], (status, seen[n:]))
    r, got = req("GET", "/sessions/s/one", ADA)
    check("a page address goes through", r.status_code == 200 and got and got[0]["path"] == "/s/one", (r.status_code, got))
    r, got = req("GET", "/sessions/bounce", ADA)
    check("an upstream's own-name Location is put under /sessions", r.status_code == 302 and r.headers.get("location") == "/sessions/s/one", (r.status_code, dict(r.headers)))
    r, got = req("OPTIONS", "/sessions/api/sessions", ADA)
    check("a method that is none of GET, HEAD, POST, PUT, DELETE and PATCH is 405 and nothing is sent", r.status_code == 405 and not got, r.status_code)

    # ------------------------------------------------------------ writes
    r, got = req("POST", "/sessions/api/s/7/send", ADA, content=b'{"text":"hi"}', headers={"content-type": "application/json", "origin": BOARD})
    check("a same-site POST goes with its body, and its Origin in the upstream's name", r.status_code == 200 and got and got[0]["body"] == b'{"text":"hi"}' and got[0]["method"] == "POST" and got[0]["headers"].get("origin") == f"https://{NAME}", (r.status_code, got))
    r, got = req("POST", "/sessions/api/s/7/send", ADA, content=b"{}", headers={"content-type": "application/json", "origin": "https://evil.example.invalid"})
    check("a cross-site POST is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("POST", "/sessions/api/s/7/send", ADA, content=b"{}", headers={"content-type": "application/json", "origin": "null"})
    check("a POST with Origin null is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("POST", "/sessions/api/s/7/send", ADA, content=b"{}", headers={"content-type": "application/json"})
    check("a POST with no Origin is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("GET", "/sessions/api/sessions", ADA)
    check("a GET with no Origin is let through", r.status_code == 200 and len(got) == 1, r.status_code)
    r, got = req("POST", "/sessions/api/s/7/send", ADA, content=b"x" * ((1 << 20) + 1), headers={"content-type": "application/json", "origin": BOARD})
    check("a body above 1 MiB is 413 and nothing is sent", r.status_code == 413 and not got, r.status_code)
    r, got = req("HEAD", "/sessions/api/sessions", ADA)
    check("HEAD goes and has no body", r.status_code == 200 and r.content == b"", r.status_code)

    # ------------------------------------------------------------ PUT, DELETE, PATCH
    OWN = {"origin": BOARD, "content-type": "application/json"}
    for m, p, body in (("PUT", "/sessions/api/prefs", b'{"a":1}'), ("PUT", "/sessions/api/account/name", b'{"name":"x"}'), ("PATCH", "/sessions/api/s/7", b'{"b":2}'), ("DELETE", "/sessions/api/s/7", b"")):
        r, got = req(m, p, ADA, content=body or None, headers=OWN)
        h = got[0]["headers"] if got else {}
        check(f"{m} {p} passes with its body, the two trusted headers and its Origin in the upstream's name", r.status_code == 200 and len(got) == 1 and got[0]["method"] == m and got[0]["path"] == p[len("/sessions"):] and got[0]["body"] == body
              and h.get("x-forwarded-user") == ADA and h.get("x-stackshot-proxy-key") == KEY1 and h.get("origin") == f"https://{NAME}" and "cookie" not in h, (r.status_code, got))
        r, got = req(m, p, ADA, content=body or None, headers={**OWN, "origin": "https://evil.example.invalid"})
        check(f"{m} with a foreign Origin is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
        r, got = req(m, p, ADA, content=body or None, headers={k: v for k, v in OWN.items() if k != "origin"})
        check(f"{m} with no Origin is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
        r, got = req(m, p, BEA, content=body or None, headers=OWN)
        check(f"{m} by a member who is no owner is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
        r, got = req(m, p, None, content=body or None, headers={**OWN, "sec-fetch-mode": "cors"})
        check(f"{m} signed out is 401 and nothing is sent", r.status_code == 401 and not got, (r.status_code, got))
        r, got = req(m, p, ADA, content=body or None, headers={**OWN, "x-forwarded-user": "someone@else.test", "x-stackshot-proxy-key": "forged-forged-forged"})
        check(f"{m}: a forged identity or key header is never sent on, the server's own are", r.status_code == 200 and got and got[0]["headers"].get("x-forwarded-user") == ADA and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1, (r.status_code, got and got[0]["headers"]))
    r, got = req("PUT", "/sessions/api/prefs", ADA, content=b"x" * ((1 << 20) + 1), headers=OWN)
    check("a PUT above 1 MiB on an ordinary address is 413 and nothing is sent", r.status_code == 413 and not got, r.status_code)
    big = os.urandom((3 << 20) + 5)
    r, got = req("PUT", "/sessions/api/upload/chunked/folder1?n=2", ADA, content=big, headers={"origin": BOARD, "content-type": "application/octet-stream"})
    check("a chunked upload's PUT streams a body above 1 MiB through the relay, whole, with the two trusted headers", r.status_code == 200 and len(got) == 1 and got[0]["method"] == "PUT" and got[0]["path"] == "/api/upload/chunked/folder1?n=2"
          and got[0]["body"] == big and got[0]["headers"].get("x-forwarded-user") == ADA and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1 and got[0]["headers"].get("origin") == f"https://{NAME}", (r.status_code, got and (got[0]["path"], len(got[0]["body"]))))
    r, got = req("PUT", "/sessions/api/upload/chunked/folder1", ADA, content=big, headers={"origin": "https://evil.example.invalid", "content-type": "application/octet-stream"})
    check("a chunked upload's PUT with a foreign Origin is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("PUT", "/sessions/api/upload/chunked/folder1", BEA, content=b"abc", headers=OWN)
    check("a chunked upload's PUT by a member who is no owner is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("DELETE", "/sessions/api/upload/chunked/folder1", ADA, headers=OWN)
    check("a chunked upload's DELETE passes (through the relay)", r.status_code == 200 and len(got) == 1 and got[0]["method"] == "DELETE" and got[0]["path"] == "/api/upload/chunked/folder1" and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1, (r.status_code, got))
    r, got = req("PUT", "/sessions/api/upload/chunkedx/f", ADA, content=big, headers={"origin": BOARD, "content-type": "application/octet-stream"})
    check("only the chunked upload's address is exempt from the 1 MiB cap: a look-alike is 413", r.status_code == 413 and not got, (r.status_code, got))

    # ------------------------------------------------------------ the key file
    for label, setup in (("empty", lambda: setkey("\n", bump=10)), ("too short", lambda: setkey("short\n", bump=20)), ("of a loose mode", lambda: setkey(KEY1 + "\n", mode=0o644, bump=30)),
                         ("missing", lambda: KEYF.unlink())):
        setup()
        r, got = req("GET", "/sessions/api/sessions", ADA)
        check(f"a key file that is {label}: 403 and nothing is sent (never an empty key)", r.status_code == 403 and not got and KEY1 not in r.text, (r.status_code, got))
    setkey(KEY1 + "\n", bump=40)
    r, got = req("GET", "/sessions/api/sessions", ADA)
    check("the file back in order: sent with the key again", r.status_code == 200 and got and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1, (r.status_code, got))
    reads = []
    _orig_read = _sp._files.read_secret
    _sp._files.read_secret = lambda *a, **k: (reads.append(1), _orig_read(*a, **k))[1]
    req("GET", "/sessions/api/sessions", ADA); req("GET", "/sessions/api/sessions", ADA)
    check("an unchanged key file is not read again (the cache holds)", reads == [], len(reads))
    setkey(KEY2 + "\n", bump=50)      # same size as KEY1: only the modification time differs
    r, got = req("GET", "/sessions/api/sessions", ADA)
    check("a changed time is one fresh read of the file", len(reads) == 1, len(reads))
    _sp._files.read_secret = _orig_read
    check("the key re-read after its file's time changes (no restart)", r.status_code == 200 and got and got[0]["headers"].get("x-stackshot-proxy-key") == KEY2, (r.status_code, got and got[0]["headers"].get("x-stackshot-proxy-key")))

    # ------------------------------------------------------------ the link
    from stackshot.web.routes import my_boards_links as _mbl
    from stackshot.web.board_home import _board_home_drop
    _shell_enabled = _mbl.enabled
    _mbl.enabled = lambda: True      # the shell (the header's icon group) is drawn: it needs the front door's members file, which this suite has no use for
    _board_home_drop()
    adm, mem, out = req("GET", "/closed", ADA)[0].text, req("GET", "/closed", BEA)[0].text, req("GET", "/closed")[0]
    check("the owner's page has no Sessions icon in its header (the sala menu holds the way to the manager), and no marker", 'href="/sessions/"' not in adm and 'sbtn' not in adm and "\x00sess\x00" not in adm, ('href="/sessions/"' in adm, "sbtn" in adm, "\x00sess\x00" in adm))
    check("a member who is no owner has no link and no marker", 'href="/sessions/"' not in mem and "\x00sess\x00" not in mem)
    check("no link and no marker on a page drawn for nobody", 'href="/sessions/"' not in out.text and "\x00sess\x00" not in out.text)
    _cfg.CFG["sessions_proxy"] = {}
    _board_home_drop()
    check("with no table the owner's page has no link", 'href="/sessions/"' not in req("GET", "/closed", ADA)[0].text)
    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    # ------------------------------------------------------------ the event stream: its first chunk before the upstream is done
    async def stream():
        from starlette.requests import Request
        scope = {"type": "http", "method": "GET", "path": "/sessions/stream", "raw_path": b"/sessions/stream", "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
                 "headers": [(b"host", b"board.example.invalid"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode()), (b"accept", b"text/event-stream")]}
        resp = await _sp.sessions(Request(scope))
        assert hasattr(resp, 'body_iterator'), (resp.status_code, resp.body)
        it = resp.body_iterator.__aiter__()
        first = await asyncio.wait_for(it.__anext__(), 8)
        before = not gate.is_set()
        gate.set()
        rest = b"".join([p async for p in it])
        return resp.status_code, first, before, rest
    status, first, before, rest = asyncio.run(stream())
    check("the stream's first chunk arrives while the upstream still holds the rest", status == 200 and first == b"data: one\n\n" and before and rest == b"data: two\n\n", (status, first, before, rest))

    # ------------------------------------------------------------ the terminal's socket
    from starlette.websockets import WebSocketDisconnect
    WSTABLE = {**TABLE, "url": f"https://127.0.0.1:{ws_state['port']}"}
    _cfg.CFG["sessions_proxy"] = dict(WSTABLE)
    WSP = "/sessions/tty/ws?arg=s1"

    def wsargs(who=ADA, origin=BOARD, extra=None):
        c.cookies.clear()      # the client's own jar goes on a socket too: only the header below says who is calling
        h = {"host": "board.example.invalid"}      # the test client's own socket Host is `testserver`: a browser sends the board's name
        if who:
            h["cookie"] = f"{_signin._UI_COOKIE}={COOKIE[who]}"
        if origin is not None:
            h["origin"] = origin
        h.update(extra or {})
        return dict(headers=h, subprotocols=["tty"])

    def refused(**kw):
        n = len(ws_seen)
        try:
            with c.websocket_connect(WSP, **wsargs(**kw)):
                return "accepted", len(ws_seen) - n
        except WebSocketDisconnect as e:
            return e.code, len(ws_seen) - n
        except Exception as e:  # noqa: BLE001
            return repr(e)[:100], len(ws_seen) - n

    n0 = len(ws_seen)
    try:
        with c.websocket_connect(WSP, **wsargs(extra={"x-forwarded-user": "someone@else.test", "x-stackshot-proxy-key": "forged-forged-forged", "x-forwarded-prefix": "/elsewhere", "x-forwarded-for": FORGED})) as w:
            sub = w.accepted_subprotocol
            w.send_text("hello"); t = w.receive_text()
            w.send_bytes(b"\x00\x01\x02abc"); b = w.receive_bytes()
            w.send_bytes(b"y" * 300000); big_back = w.receive_bytes()
            w.send_text("close-me")
            try:
                w.receive_text(); code = "no close"
            except WebSocketDisconnect as e:
                code = e.code
        err = None
    except Exception as e:  # noqa: BLE001
        err = repr(e)[:200]; sub = t = b = big_back = code = None
    check("the terminal's socket is accepted with the manager's subprotocol `tty`", err is None and sub == "tty", (err, sub))
    check("a text frame goes up and its answer comes back", t == "echo:hello", (err, t))
    check("a binary frame goes up and its answer comes back", b == b"cba\x02\x01\x00", (err, b))
    check("a large binary frame (no size cap) goes both ways", big_back == b"y" * 300000, (err, big_back and len(big_back)))
    up_h = ws_seen[n0]["headers"] if len(ws_seen) > n0 else {}
    check("upstream: the path with its query, `tty` offered, the owner's address and the key, the prefix ours, the Host and Origin in the upstream's name",
          len(ws_seen) == n0 + 1 and ws_seen[n0]["path"] == "/tty/ws?arg=s1" and ws_seen[n0]["sub"] == "tty" and up_h.get("x-forwarded-user") == ADA and up_h.get("x-stackshot-proxy-key") == KEY2
          and up_h.get("x-forwarded-prefix") == "/sessions" and up_h.get("host") == NAME and up_h.get("origin") == f"https://{NAME}", (err, ws_seen[n0:]))
    check("upstream: the socket carries the visitor's address, never the one the visitor wrote", len(ws_seen) > n0 and ws_seen[n0]["forwarded"] == [VISITOR], ws_seen[n0:])
    check("upstream: the Origin is the manager's own name, never the browser's (the manager compares it with the Host it sees)", up_h.get("origin") == f"https://{NAME}" and up_h.get("origin") != BOARD and up_h.get("host") == NAME, (up_h.get("origin"), up_h.get("host")))
    check("upstream: the browser's cookie and its forged identity and key headers never arrive", "cookie" not in up_h and "forged" not in json.dumps({k: v for k, v in up_h.items() if k != "x-stackshot-proxy-key"}), sorted(up_h))
    check("the manager closing (4001) closes the browser's socket with the same code", code == 4001, (err, code))

    def closed_with(tag):      # the close code the manager saw on the socket opened with ?arg=<tag> (None if it never saw one closed)
        deadline = time.time() + 8
        while time.time() < deadline:
            for path, code in ws_closed:
                if path.endswith("arg=" + tag):
                    return code
            time.sleep(0.05)
        return None
    with c.websocket_connect("/sessions/tty/ws?arg=byuser", **wsargs()) as w:
        w.send_text("ping"); w.receive_text(); w.close(code=1001)
    check("the browser closing closes the manager's side, with the same code", closed_with("byuser") == 1001, ws_closed)

    sent_before = len(ws_seen)
    for label, kw in (("a signed-out browser", {"who": None}), ("a member who is no owner", {"who": BEA}), ("a page with a foreign Origin", {"origin": "https://evil.example.invalid"}), ("a page with Origin null", {"origin": "null"}),
                      ("a caller with no Origin", {"origin": None}), ("a page with a look-alike Origin", {"origin": "https://board.example.invalid.evil.test"})):
        code, sent = refused(**kw)
        check(f"a socket from {label} is refused with the policy code and the manager is never contacted", code == 1008 and sent == 0, (code, sent))
    code, sent = refused(who=None, extra={"x-forwarded-user": ADA})
    check("a forged X-Forwarded-User from a signed-out browser buys nothing: refused, never contacted", code == 1008 and sent == 0, (code, sent))
    _cfg.CFG["sessions_proxy"] = {}
    code, sent = refused()
    check("with no table a socket is refused and nothing is sent", code == 1008 and sent == 0, (code, sent))
    _cfg.CFG["sessions_proxy"] = dict(WSTABLE)
    _orig_ro = _sp._ro.is_read_only; _sp._ro.is_read_only = lambda: True
    code, sent = refused()
    _sp._ro.is_read_only = _orig_ro
    check("a read-only standby copy refuses the terminal's socket (it takes input) and nothing is sent", code == 1008 and sent == 0, (code, sent))
    setkey("\n", bump=100)
    code, sent = refused()
    setkey(KEY1 + "\n", bump=110)
    check("a key file that is empty refuses the socket and nothing is sent", code == 1008 and sent == 0, (code, sent))
    code, sent = refused()
    check("the socket works again with the file back in order", code == "accepted" and sent == 1, (code, sent))
    check("no refused socket reached the manager", len(ws_seen) == sent_before + 1, len(ws_seen) - sent_before)

    _orig_idle = _sp.WS_IDLE_SECONDS; _sp.WS_IDLE_SECONDS = 1.0
    t0 = time.time()
    try:
        with c.websocket_connect("/sessions/tty/ws?arg=idle", **wsargs()) as w:
            try:
                w.receive_text(); idle_code = "got a frame"
            except WebSocketDisconnect as e:
                idle_code = e.code
    except Exception as e:  # noqa: BLE001
        idle_code = repr(e)[:100]
    took = time.time() - t0
    up_code = closed_with("idle")
    _sp.WS_IDLE_SECONDS = _orig_idle
    check("a socket with no traffic for the idle time is closed (both sides)", idle_code == 1000 and 0.8 < took < 6 and up_code == 1000, (idle_code, took, up_code))
    _sp.WS_IDLE_SECONDS = 1.5
    t0 = time.time()
    with c.websocket_connect(WSP, **wsargs()) as w:
        for _ in range(4):
            time.sleep(0.8); w.send_text("k"); w.receive_text()
        alive = time.time() - t0 > 3
    _sp.WS_IDLE_SECONDS = _orig_idle
    check("traffic in either direction keeps a socket open past the idle time", alive)
    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    # ------------------------------------------------------------ an account removed while a connection is open: the server closes it
    _sp.RECHECK_SECONDS = 0.1
    members = _cfg.CFG["members"]
    without_ada = [m for m in members if ADA not in m["emails"]]

    closes = {}

    def after(w):      # what an open socket does once the server has had time to look again: its close code, or "open"
        if id(w) in closes:      # a closed socket has nothing more to send, so asking it again would wait for good
            return closes[id(w)]
        time.sleep(1.0)
        try:
            w.send_text("k")
            w.receive_text()
            return "open"
        except WebSocketDisconnect as e:
            closes[id(w)] = e.code
            return e.code

    _cfg.CFG["sessions_proxy"] = dict(WSTABLE)
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        with c.websocket_connect("/sessions/tty/ws?arg=removed", **wsargs()) as w:
            kept = after(w)
            _cfg.CFG["members"] = without_ada
            gone = after(w)
    _cfg.CFG["members"] = members
    check("a terminal whose account still stands stays open", kept == "open", kept)
    check("removing the account closes its open terminal, both sides", gone == 1008 and closed_with("removed") == 1008, (gone, ws_closed[-3:]))
    check("the close is logged, once, as a refusal line with no address", log.getvalue().count("sign-in refused: reason=access_ended route=/sessions/tty time=") == 1 and ADA not in log.getvalue(), log.getvalue())

    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    async def held_stream():
        from starlette.requests import Request
        scope = {"type": "http", "method": "GET", "path": "/sessions/held/stream", "raw_path": b"/sessions/held/stream", "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
                 "headers": [(b"host", b"board.example.invalid"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode())]}
        it = (await _sp.sessions(Request(scope))).body_iterator.__aiter__()
        first = await asyncio.wait_for(it.__anext__(), 8)
        _cfg.CFG["members"] = without_ada
        try:
            await asyncio.wait_for(it.__anext__(), 5)
            return first, "another chunk"
        except StopAsyncIteration:
            return first, "ended"
        except asyncio.TimeoutError:
            return first, "open"
        finally:
            _cfg.CFG["members"] = members
    first, end = asyncio.run(held_stream())
    held.set()
    check("removing the account ends its open live stream", first == b"data: one\n\n" and end == "ended", (first, end))

    # the sala app's cookie as the proof: sala's own "no" closes, no answer from sala does not
    _cfg.CFG["sessions_proxy"] = dict(WSTABLE)
    _real_sala = (_sp._sala.enabled, _sp._sala.cookie_of, _sp._sala.verify)
    said = {"v": _sp._sala.Verdict("ok", ADA)}

    async def verdict(_value):
        return said["v"]
    _sp._sala.enabled, _sp._sala.cookie_of, _sp._sala.verify = (lambda: True), (lambda _conn: "made-up"), verdict
    try:
        with c.websocket_connect("/sessions/tty/ws?arg=sala", **wsargs(who=None)) as w:
            said["v"] = _sp._sala.DOWN
            unanswered = after(w)
            said["v"] = _sp._sala.NO
            not_about_it = after(w)
            said["v"] = getattr(_sp._sala, "REFUSED", _sp._sala.NO)
            refused_now = after(w)
    finally:
        _sp._sala.enabled, _sp._sala.cookie_of, _sp._sala.verify = _real_sala
    check("sala not answering leaves the terminal open", unanswered == "open", unanswered)
    check("a refusal that is not about the sign-in (our key, the relay off) leaves it open", not_about_it == "open", not_about_it)
    check("sala no longer knowing the sign-in closes the terminal", refused_now == 1008, refused_now)

    # members that cannot be read, or a check that fails, say nothing about the account
    door = T / "members.json"
    listed = json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}})
    door.write_text(listed, encoding="utf-8")
    real_owner = _sp.is_owner

    def broken(*_a):
        raise OSError("made-up")
    log = io.StringIO()
    _cfg.CFG["behind_frontdoor"] = {"members_file": str(door), "board_name": "main"}
    try:
        with contextlib.redirect_stderr(log):
            with c.websocket_connect("/sessions/tty/ws?arg=half", **wsargs()) as w:
                door.write_text(listed[:20], encoding="utf-8")
                half = after(w)
                door.write_text(listed, encoding="utf-8")
                _sp.is_owner = broken
                failing = after(w)
                _sp.is_owner = real_owner
                door.write_text(json.dumps({"bea": {"boards": ["main"], "emails": [BEA]}}), encoding="utf-8")
                dropped = after(w)
    finally:
        _sp.is_owner = real_owner
        del _cfg.CFG["behind_frontdoor"]
    check("a half-written members file leaves the terminal open", half == "open", half)
    check("a check that fails leaves it open and is logged once", failing == "open" and log.getvalue().count("could not check the account") == 1, (failing, log.getvalue()[-600:]))
    check("an account dropped from the members file closes it", dropped == 1008, dropped)
    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    # an invited address whose board cookie no longer holds, let in on the sala app's cookie: the recheck judges it by that proof
    from stackshot.core import invites as _invites
    invited = json.dumps({"ada": {"boards": ["main"], "emails": [ADA], _invites.KEY: {"by": BEA, "at": "2026-01-01T00:00:00+00:00", _invites.PIN: "made-up-account"}}})
    door.write_text(invited, encoding="utf-8")
    _cfg.CFG["sessions_proxy"] = dict(WSTABLE)
    _cfg.CFG["behind_frontdoor"] = {"members_file": str(door), "board_name": "main"}
    _sp._sala.enabled, _sp._sala.cookie_of, _sp._sala.verify = (lambda: True), (lambda _conn: "made-up"), verdict
    said["v"] = _sp._sala.Verdict("ok", ADA)
    old_holds = _invites.session_holds(ADA, "")
    try:
        with c.websocket_connect("/sessions/tty/ws?arg=oldcookie", **wsargs()) as w:
            by_sala = after(w)
            said["v"] = _sp._sala.REFUSED
            by_sala_gone = after(w)
    finally:
        _sp._sala.enabled, _sp._sala.cookie_of, _sp._sala.verify = _real_sala
        del _cfg.CFG["behind_frontdoor"]
    _cfg.CFG["sessions_proxy"] = dict(TABLE)
    check("a board cookie that no longer holds, beside a good sala cookie: the terminal stays open", not old_holds and by_sala == "open", (old_holds, by_sala))
    check("... and sala's own refusal still closes it", by_sala_gone == 1008, by_sala_gone)

    # ------------------------------------------------------------ /chat and /s/<name> at the root: the switch `chat_at_root`
    d, probs = _spc.parse({"sessions_proxy": {**TABLE, "chat_at_root": "yes"}})
    check("chat_at_root is false by default, a value that is no boolean reads as false with a note", not _spc.settings().chat_at_root and not d.chat_at_root and any("chat_at_root" in n for n in probs), probs)
    check("chat_at_root = true is read", _spc.parse({"sessions_proxy": {**TABLE, "chat_at_root": True}})[0].chat_at_root)
    JSON = {"accept": "application/json", "sec-fetch-mode": "cors"}
    # off (the default): today's behaviour
    for p in ("/chat?x=1", "/s/one"):
        r, got = req("GET", p, ADA)
        check(f"off: {p} is a 302 to /sessions{p} and nothing is sent", r.status_code == 302 and r.headers["location"] == "/sessions" + p.split("?")[0] and not got, (r.status_code, r.headers.get("location"), got))
    r, got = req("GET", "/sessions/chat?x=1", ADA)
    check("off: /sessions/chat is still passed on", r.status_code == 200 and got and got[0]["path"] == "/chat?x=1", (r.status_code, got))
    r, got = req("GET", "/sessions/s/one", ADA)
    check("off: /sessions/s/one is still passed on", r.status_code == 200 and got and got[0]["path"] == "/s/one", (r.status_code, got))
    # on
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    r, got = req("GET", "/chat?x=1&y=a%20b", ADA, headers={"cookie": f"{_signin._UI_COOKIE}={COOKIE[ADA]}", "accept": "text/html"})
    h = got[0]["headers"] if got else {}
    check("on: GET /chat is passed on as /chat with its query", r.status_code == 200 and len(got) == 1 and got[0]["path"] == "/chat?x=1&y=a%20b", (r.status_code, got))
    check("on: /chat carries the owner, the key and X-Forwarded-Prefix: /sessions, and never the board's cookie", h.get("x-forwarded-user") == ADA and h.get("x-stackshot-proxy-key") == KEY1 and h.get("x-forwarded-prefix") == "/sessions" and "cookie" not in h and h.get("host") == NAME, {k: v for k, v in h.items() if k != "x-stackshot-proxy-key"})
    r, got = req("GET", "/chat", ADA, headers={"x-forwarded-prefix": "/elsewhere", "x-forwarded-user": "someone@else.test"})
    check("on: a prefix or user header the browser sends never reaches the manager", got and got[0]["headers"].get("x-forwarded-prefix") == "/sessions" and got[0]["headers"].get("x-forwarded-user") == ADA, got and got[0]["headers"])
    r, got = req("GET", "/s/one?z=2", ADA)
    check("on: GET /s/one is passed on as /s/one with its query and the same headers", r.status_code == 200 and len(got) == 1 and got[0]["path"] == "/s/one?z=2" and got[0]["headers"].get("x-forwarded-prefix") == "/sessions" and got[0]["headers"].get("x-stackshot-proxy-key") == KEY1, (r.status_code, got))
    r, got = req("HEAD", "/chat", ADA)
    check("on: HEAD /chat is passed on as HEAD", r.status_code == 200 and len(got) == 1 and got[0]["method"] == "HEAD" and got[0]["path"] == "/chat", (r.status_code, got))
    r, got = req("GET", "/chat?x=1", None)
    check("on: signed out, a browser: 302 to the sign-in that comes back to /chat", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fchat%3Fx%3D1" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/s/one", None, headers=JSON)
    check("on: signed out, a script: 401 and nothing sent", r.status_code == 401 and not got, (r.status_code, got))
    r, got = req("GET", "/chat", BEA)
    check("on: a member who is no owner: their own not-set-up chat page at /chat and nothing sent", r.status_code == 200 and "Chat is not set up yet." in r.text and not got, (r.status_code, got, r.text[-300:]))
    r, got = req("GET", "/s/one", BEA)
    check("on: a member who is no owner, a session's address: 403 and nothing sent", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("POST", "/chat", ADA, content=b"{}", headers={"origin": BOARD})
    check("on: a write to /chat is no page (405) and nothing is sent", r.status_code == 405 and not got, (r.status_code, got))
    setkey("short\n", bump=300)
    r, got = req("GET", "/chat", ADA)
    check("on: a bad key file is 403 and nothing is sent", r.status_code == 403 and not got, (r.status_code, got))
    setkey(KEY1 + "\n", bump=310)
    for p in ("/s/%2e%2e", "/s/%2E%2E", "/s/a%2fb", "/s/a%5cb", "/s/a%00b"):
        r, got = req("GET", p, ADA)
        check(f"on: the tricked address {p} is 404 and nothing is sent", r.status_code == 404 and not got, (r.status_code, got))
    for p in ("/s/a/../x", "/s/.."):
        n = len(seen)
        scope = {"type": "http", "method": "GET", "path": p, "raw_path": p.encode(), "query_string": b"", "scheme": "https", "server": ("board.example.invalid", 443),
                 "headers": [(b"host", b"board.example.invalid"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode())]}
        resp = asyncio.run(_sp.root_page(Request(scope)))
        check(f"on: the tricked address {p} is 404 and nothing is sent", resp.status_code == 404 and len(seen) == n, (resp.status_code, seen[n:]))
    for p, want in (("/sessions/chat?x=1", "/chat?x=1"), ("/sessions/chat", "/chat"), ("/sessions/s/one", "/s/one"), ("/sessions/s/one?a=b%20c", "/s/one?a=b%20c")):
        r, got = req("GET", p, ADA)
        check(f"on: {p} is a 301 to {want} and nothing is sent", r.status_code == 301 and r.headers["location"] == want and not got, (r.status_code, r.headers.get("location"), got))
    r, got = req("HEAD", "/sessions/chat", ADA)
    check("on: HEAD /sessions/chat is a 301 too", r.status_code == 301 and r.headers["location"] == "/chat" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/sessions/chat", None, headers=JSON)
    check("on: /sessions/chat signed out is still the 401, not a redirect to the page", r.status_code == 401 and not got, r.status_code)
    for p, want in (("/sessions/api/sessions", "/api/sessions"), ("/sessions/chat/", "/chat/"), ("/sessions/s/one/two", "/s/one/two"), ("/sessions/s/", "/s/"), ("/sessions/tty/", "/tty/"), ("/sessions/?arg=x", "/?arg=x")):
        r, got = req("GET", p, ADA)
        check(f"on: {p} is still passed on as {want}", r.status_code == 200 and len(got) == 1 and got[0]["path"] == want, (r.status_code, got))
    r, got = req("POST", "/sessions/chat", ADA, content=b"{}", headers={"content-type": "application/json", "origin": BOARD})
    check("on: a POST to /sessions/chat is still passed on (only a page read is moved)", r.status_code == 200 and got and got[0]["method"] == "POST", (r.status_code, got))
    r, got = req("GET", "/sessions/bounce", ADA)
    check("on: an upstream Location in its own name is still put under /sessions", r.status_code == 302 and r.headers.get("location") == "/sessions/s/one", (r.status_code, dict(r.headers)))
    _cfg.CFG["sessions_proxy"] = {"chat_at_root": True, "host": NAME, "key_file": str(KEYF)}
    r, got = req("GET", "/chat", ADA)
    check("chat_at_root = true with a broken table (no url) keeps /chat on the 302 and sends nothing", r.status_code == 302 and r.headers["location"] == "/sessions/chat" and not got, (r.status_code, r.headers.get("location"), got))
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    _orig_ro2 = _sp._ro.is_read_only; _sp._ro.is_read_only = lambda: True
    try:
        r, got = req("GET", "/chat", ADA)
        r2, got2 = req("GET", "/s/one", ADA)
    finally:
        _sp._ro.is_read_only = _orig_ro2
    check("on: /chat and /s/one answer 503 on a read-only standby copy and nothing is sent", r.status_code == 503 and r2.status_code == 503 and not got and not got2, (r.status_code, r2.status_code, got, got2))
    for p in ("/sessions/s//evil.example", "/sessions/s/", "/sessions//evil.example", "/sessions/s///evil.example"):
        r, got = req("GET", p, ADA)
        loc = r.headers.get("location", "")
        check(f"on: {p} is no 301 and no Location to another host or a protocol-relative address", r.status_code != 301 and not loc.startswith("//") and "://" not in loc, (r.status_code, loc))
    # ------------------------------------------------------------ X-Forwarded-Chat-Root: 1 on every relayed request while chat_at_root is on, never from the browser
    CR = "x-forwarded-chat-root"
    UP = {"origin": BOARD, "content-type": "application/octet-stream"}
    def chat_root_probe(label, flag, want):
        _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": flag}
        for method, p, kw in (("GET", "/chat", {}), ("GET", "/s/one", {}), ("GET", "/sessions/terminal", {}), ("GET", "/sessions/api/sessions", {}), ("GET", "/sessions/static/app.js", {}),
                              ("PUT", "/sessions/api/upload/chunked/folder1?n=1", {"content": b"abc", "headers": UP})):
            if p in ("/chat", "/s/one") and not _sp.chat_at_root():
                continue      # off: those two are the 302, nothing is relayed
            r, got = req(method, p, ADA, **{**kw, "headers": {**kw.get("headers", {}), CR: "0"}})
            check(f"{label}: {method} {p} reaches the manager with {CR} {want!r} (a browser's `0` never goes on)", len(got) == 1 and got[0]["headers"].get(CR) == want, got and got[0]["headers"].get(CR))
        r, got = req("GET", "/sessions/terminal", ADA, headers={CR: "1"})
        check(f"{label}: a browser's {CR}: 1 gives {want!r} upstream", len(got) == 1 and got[0]["headers"].get(CR) == want, got and got[0]["headers"].get(CR))
        _cfg.CFG["sessions_proxy"] = {**WSTABLE, "chat_at_root": flag}
        n0 = len(ws_seen)
        with c.websocket_connect("/sessions/tty/ws?arg=chatroot", **wsargs(extra={CR: "0"})) as w:
            w.send_text("hello"); w.receive_text()
        check(f"{label}: the terminal's socket carries {CR} {want!r}", len(ws_seen) == n0 + 1 and ws_seen[n0]["headers"].get(CR) == want, ws_seen[n0:])
    chat_root_probe("on", True, "1")
    chat_root_probe("off", False, None)
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    _cfg.CFG["sessions_proxy"] = {}
    r, got = req("GET", "/chat", ADA)
    check("on with no usable table: /chat is a 302 to /sessions/chat, as off", r.status_code == 302 and r.headers["location"] == "/sessions/chat" and not got, (r.status_code, got))
    _cfg.CFG["sessions_proxy"] = dict(TABLE)

    # ------------------------------------------------------------ chat_at_root: the other page addresses at the root, the old ones, and what `/` opens
    ROOTS = ("/overview", "/machines", "/agents", "/usage", "/new", "/side", "/find", "/harness", "/board", "/jobs", "/jobs/nightly", "/jobs/nightly/on/box-a", "/lane/one")
    _mbl.enabled = _shell_enabled      # the real answer again: this board has no members file, so `/` is its own home
    DOC = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-site": "none"}
    off = {p: req("GET", p, ADA) for p in ROOTS}
    plain, _ = req("GET", "/no-such-page", ADA)
    check("off: the new root addresses answer what an unknown address answers, and nothing is sent", all((r.status_code, r.content) == (plain.status_code, plain.content) and not got for r, got in off.values()), {p: r.status_code for p, (r, _) in off.items()})
    r, got = req("GET", "/jobs", None, headers=DOC)
    r2, _ = req("GET", "/no-such-page", None, headers=DOC)
    check("off: signed out, the same sign-in redirect an unknown address gives", r.status_code == r2.status_code and r.headers.get("location", "").replace("jobs", "no-such-page") == r2.headers.get("location", "") and not got, (r.status_code, r.headers.get("location"), r2.headers.get("location")))
    r, got = req("POST", "/jobs", ADA, headers={"origin": BOARD})
    r2, _ = req("POST", "/no-such-page", ADA, headers={"origin": BOARD})
    check("off: a write answers as to an unknown address", r.status_code == r2.status_code and not got, (r.status_code, r2.status_code))
    r, got = req("GET", "/", ADA, headers=DOC)
    check("off: / is the board for the owner", r.status_code == 200 and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/sessions/", ADA)
    check("off: /sessions/ is passed on", r.status_code == 200 and got and got[0]["path"] == "/", (r.status_code, got))
    r, got = req("GET", "/sessions/overview", ADA)
    check("off: a page under /sessions/ is passed on", r.status_code == 200 and got and got[0]["path"] == "/overview", (r.status_code, got))

    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    for p in ROOTS:
        r, got = req("GET", p + "?q=a%20b", ADA)
        check(f"on: {p} is passed on as the same path with the query, the prefix and the chat-root header", r.status_code == 200 and len(got) == 1 and got[0]["path"] == p + "?q=a%20b" and got[0]["headers"].get("x-forwarded-prefix") == "/sessions" and got[0]["headers"].get("x-forwarded-chat-root") == "1", (r.status_code, got))
        r, got = req("GET", "/sessions" + p + "?q=1", ADA)
        check(f"on: /sessions{p} is a 301 to {p}", r.status_code == 301 and r.headers["location"] == p + "?q=1" and not got, (r.status_code, r.headers.get("location"), got))
    for p, want in (("/sessions", "/chat"), ("/sessions/", "/chat"), ("/sessions/?debug=1", "/chat?debug=1"), ("/sessions/search?q=x", "/find?q=x"), ("/sessions/list", "/overview"), ("/sessions/schedules?a=1", "/jobs?a=1")):
        r, got = req("GET", p, ADA)
        check(f"on: {p} is a 301 to {want}", r.status_code == 301 and r.headers["location"] == want and not got, (r.status_code, r.headers.get("location"), got))
    for p in ("/sessions/static/app.js", "/sessions/sw.js", "/sessions/manifest.webmanifest", "/sessions/terminal", "/sessions/api/jobs"):
        r, got = req("GET", p, ADA)
        check(f"on: {p} stays under /sessions/", r.status_code == 200 and len(got) == 1 and got[0]["path"] == p[len("/sessions"):], (r.status_code, got))
    # the terminal page at /shell?arg= : the same answer as /sessions/terminal to everyone, the query kept; a bare /shell stays a person's own machine
    r, got = req("GET", "/shell?arg=a%20b&x=1", ADA)
    check("on: /shell?arg= is passed on as /shell with its query and the shell header", r.status_code == 200 and len(got) == 1 and got[0]["path"] == "/shell?arg=a%20b&x=1" and got[0]["headers"].get("x-forwarded-shell") == "1", (r.status_code, got))
    r, got = req("GET", "/sessions/terminal?arg=demo", ADA, headers={"x-forwarded-shell": "0"})
    check("on: the terminal's address of before is passed on with the shell header, never the browser's", r.status_code == 200 and len(got) == 1 and got[0]["path"] == "/terminal?arg=demo" and got[0]["headers"].get("x-forwarded-shell") == "1", (r.status_code, got))
    r, got = req("GET", "/sessions/shell?arg=demo", ADA)
    check("on: /sessions/shell?arg= is a 301 to /shell", r.status_code == 301 and r.headers["location"] == "/shell?arg=demo" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/sessions/shell", ADA)
    check("on: /sessions/shell with no arg is passed on as it is", r.status_code == 200 and got and got[0]["path"] == "/shell", (r.status_code, got))
    r, got = req("GET", "/shell", ADA)
    check("on: a bare /shell is the person's own machine's page, nothing is sent to the manager", r.status_code == 404 and not got, (r.status_code, got))
    for label, who, kw in (("a member who is no owner", BEA, {}), ("a member's browser", BEA, {"headers": DOC}), ("signed out, a script", None, {}), ("signed out, a browser", None, {"headers": DOC})):
        old, got_old = req("GET", "/sessions/terminal?arg=demo", who, **kw)
        new, got_new = req("GET", "/shell?arg=demo", who, **kw)
        check(f"on: {label}: /shell is refused as /sessions/terminal is, nothing sent", old.status_code == new.status_code and old.status_code in (401, 403, 302) and not got_old and not got_new
              and new.headers.get("location", "").replace("%2Fshell", "%2Fsessions%2Fterminal") == old.headers.get("location", ""), (old.status_code, new.status_code, old.headers.get("location"), new.headers.get("location")))
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": False}
    r, got = req("GET", "/shell?arg=demo", ADA)
    check("off: /shell?arg= is what a bare /shell is", r.status_code == 404 and not got, (r.status_code, got))
    r, got = req("GET", "/sessions/terminal?arg=demo", ADA)
    check("off: no shell header", got and "x-forwarded-shell" not in got[0]["headers"], got)
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    r, got = req("GET", "/jobs", BEA)
    check("on: a member who is no owner gets no manager page", r.status_code == 403 and not got, (r.status_code, got))
    r, got = req("GET", "/board", BEA)
    check("on: /board sends a member who is no owner to the board at /", r.status_code == 302 and r.headers["location"] == "/" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/jobs", None, headers=DOC)
    check("on: signed out, /jobs is the sign-in that comes back to it", r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fjobs" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("GET", "/chat?none", ADA)
    check("on: the manager's redirect of /chat to its root is turned to /board, so it cannot loop with /", r.status_code == 302 and r.headers["location"] == "/board", (r.status_code, r.headers.get("location")))

    for label, kw in (("a browser", DOC), ("a client that says nothing", {})):
        r, got = req("GET", "/", ADA, headers=kw)
        check(f"on: / opened by the owner ({label}) is a 302 to /chat", r.status_code == 302 and r.headers["location"] == "/chat" and r.headers.get("cache-control") == "no-store" and not got, (r.status_code, r.headers.get("location")))
    r, got = req("HEAD", "/", ADA, headers=DOC)
    check("on: HEAD / is the same redirect", r.status_code == 302 and r.headers["location"] == "/chat", (r.status_code, r.headers.get("location")))
    HERE = {**DOC, "sec-fetch-site": "same-origin"}      # a link, back link or redirect on the board's own pages
    FRAME = {**HERE, "sec-fetch-dest": "iframe"}
    SCRIPT = {"sec-fetch-mode": "cors", "sec-fetch-dest": "empty", "x-sala-shell": "1"}

    def is_board(label, path, who, kw):
        r, got = req("GET", path, who, headers=kw)
        check(f"on: {label} gets the board", r.status_code == 200 and "location" not in r.headers and not got, (path, r.status_code, r.headers.get("location")))

    def goes_to(label, path, want, kw):
        r, got = req("GET", path, ADA, headers=kw)
        check(f"on: {label}: {path} is a 302 to {want}", r.status_code == 302 and r.headers.get("location") == want and r.headers.get("cache-control") == "no-store" and not got, (r.status_code, r.headers.get("location"), got))

    goes_to("a bare link on the board's own page", "/", "/board", HERE)
    # the form the manager's /board page reads: its own "?", then the board address from its "?" or "/" on, a "%" written "%25"
    for path, want in (("/?board=main", "/board??board=main"), ("/?board=main%2Cxyz&x=a%20b", "/board??board=main%252Cxyz&x=a%2520b"), ("/?sent=ok&item=main/1", "/board??sent=ok&item=main/1"), ("/?view=board", "/board")):
        goes_to("a queried root from a board link", path, want, HERE)
        goes_to("a queried root opened from outside", path, want, DOC)
    r, got = req("GET", "/board??board=main", ADA, headers=HERE)
    check("on: /board keeps the query on its way to the manager", r.status_code == 200 and len(got) == 1 and got[0]["path"] == "/board??board=main", (r.status_code, got))
    for path in ("/", "/?view=board", "/?board=main"):
        is_board("a framed load", path, ADA, FRAME)
    is_board("a queried root from a client that sends no Sec-Fetch headers (it may be a frame)", "/?board=main", ADA, {})
    is_board("a script's read", "/", ADA, SCRIPT)
    is_board("a script's queried read", "/?board=main", ADA, SCRIPT)
    for path in ("/", "/?board=main", "/?view=board"):
        for kw in (DOC, HERE):
            is_board("a member with no chat access", path, BEA, kw)
    r, _ = req("GET", "/board", BEA, headers=HERE)
    r2, _ = req("GET", r.headers.get("location", ""), BEA, headers=HERE)
    check("on: a member with no chat access goes /board -> / and stays there", r.headers.get("location") == "/" and r2.status_code == 200 and "location" not in r2.headers, (r.headers.get("location"), r2.status_code, r2.headers.get("location")))
    r, got = req("GET", "/?board=main", None, headers=HERE)
    check("on: signed out, a queried root asks for the sign-in that comes back to it", r.status_code == 302 and r.headers.get("location") == "/ui/login?next=%2F%3Fboard%3Dmain" and not got, (r.status_code, r.headers.get("location")))

    # the manager cannot be reached (its machine is off): the board does not depend on it
    def follow(path, kw):
        hops = []
        while len(hops) < 5:
            r, _ = req("GET", path, ADA, headers=kw)
            hops.append((path, r.status_code))
            if r.status_code != 302:
                return r, hops
            path = r.headers["location"]
        return r, hops

    with socket.socket() as dead:      # bound, never listening: every connection to it is refused
        dead.bind(("127.0.0.1", 0))
        _cfg.CFG["sessions_proxy"] = {**TABLE, "url": f"https://127.0.0.1:{dead.getsockname()[1]}", "chat_at_root": True}
        for path, end in (("/board", "/?chat=down"), ("/board??board=main", "/?board=main&chat=down"), ("/board??sent=ok&item=main/1&x=a%2520b", "/?sent=ok&item=main/1&x=a%20b&chat=down"),
                          ("/", "/?chat=down"), ("/?board=main", "/?board=main&chat=down"), ("/?view=board", "/?chat=down")):
            for label, kw in (("a board link", HERE), ("a browser with no Sec-Fetch headers", {})):
                if not kw and path.startswith("/?"):      # such a client is never redirected off a queried root (checked above)
                    continue
                if path == "/" and not kw:      # and its bare root opened from outside is the chat
                    continue
                r, hops = follow(path, kw)
                check(f"down: {path} from {label} ends on the board", r.status_code == 200 and hops[-1][0] == end and "text/html" in r.headers.get("content-type", ""), hops)
        for kw in (HERE, DOC, {}):
            r, _ = req("GET", "/?chat=down", ADA, headers=kw)
            check("down: the fallback address is the board and is never redirected again", r.status_code == 200 and "location" not in r.headers, (kw, r.status_code, r.headers.get("location")))
        for label, kw in (("a script's read", SCRIPT), ("a frame", FRAME)):
            r, _ = req("GET", "/board", ADA, headers=kw)
            check(f"down: /board for {label} is still the 502", r.status_code == 502, (r.status_code, r.headers.get("location")))
        r, _ = req("GET", "/overview", ADA, headers=HERE)
        check("down: a page that is the manager's own is still the 502", r.status_code == 502, r.status_code)
        r, _ = req("GET", "/board", None, headers=HERE)
        check("down: signed out, /board still asks for the sign-in", r.status_code == 302 and r.headers.get("location") == "/ui/login?next=%2Fboard", (r.status_code, r.headers.get("location")))
        r, _ = req("GET", "/?chat=down", None, headers=HERE)
        check("down: signed out, the fallback address asks for the sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login?next="), (r.status_code, r.headers.get("location")))
        r, _ = req("GET", "/board", BEA, headers=HERE)
        check("down: a member with no chat access still goes /board -> /", r.status_code == 302 and r.headers.get("location") == "/", (r.status_code, r.headers.get("location")))
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}

    # a proxy in front of the manager answers for one that is not running: its 502, 503 or 504 on a /board page load is no answer either
    for status in (502, 503, 504):
        answer_with.append(status)
        try:
            r, got = req("GET", "/board??board=main", ADA, headers=HERE)
            check(f"down: /board answered {status} is the 302 to the board home", r.status_code == 302 and r.headers.get("location") == "/?board=main&chat=down" and len(got) == 1, (r.status_code, r.headers.get("location"), got))
            r2, _ = req("GET", r.headers.get("location", "/"), ADA, headers=HERE)
            check(f"down: and after a {status} that address draws the board", r2.status_code == 200 and "text/html" in r2.headers.get("content-type", ""), (r2.status_code, r2.headers.get("location")))
            for label, method, path, kw in (("a script's read of /board", "GET", "/board", SCRIPT), ("/board in a frame", "GET", "/board", FRAME), ("a manager's own page", "GET", "/overview", HERE),
                                            ("a tap", "POST", "/sessions/api/sessions", {"headers": {"origin": BOARD}}), ("an API read", "GET", "/sessions/api/sessions", HERE)):
                r, _ = req(method, path, ADA, **(kw if "headers" in kw else {"headers": kw}))
                check(f"down: {label} keeps the {status}", r.status_code == status and "location" not in r.headers, (r.status_code, r.headers.get("location")))
        finally:
            answer_with.clear()
    for status in (500, 404):
        answer_with.append(status)
        try:
            r, _ = req("GET", "/board", ADA, headers=HERE)
        finally:
            answer_with.clear()
        check(f"down: /board answered {status} is the manager's own answer, passed on", r.status_code == status and "location" not in r.headers, (r.status_code, r.headers.get("location")))

    # an item, a canvas, Closed or Projects opened as a whole page by the owner is drawn in the manager's /board frame, so it has the navigation; `/?item=` and `/?canvas=` too
    from stackshot.web import app as _webapp
    from stackshot.web import ui as _ui

    class _Served:      # the app as web/app.py builds it for a board with an address of its own (`install_board_address`)
        def http_app(self):
            return app
    served, _prefix = _Served(), _ui.PREFIX
    _ui.PREFIX = "/xyz"
    try:
        _webapp.install_board_address(served)
        whole = TestClient(served.http_app(), base_url=BOARD, raise_server_exceptions=False)
    finally:
        _ui.PREFIX = _prefix

    def walk(path, who=ADA, kw=DOC):
        """Follow the 302s of one page open: (the last answer, the addresses asked, what the manager got)."""
        hops, n = [], len(seen)
        for _ in range(8):
            whole.cookies.clear()
            if who:
                whole.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            r = whole.get(path, headers=kw, follow_redirects=False)
            hops.append(path)
            if r.status_code != 302:
                break
            path = r.headers["location"]
        return r, hops, seen[n:]

    def framed(hops):
        return any(h == "/board" or h.startswith("/board?") for h in hops)

    # address opened -> the manager's address that draws it
    OPENS = {"/xyz/items/1": "/board?/xyz/items/1", "/xyz/items/1/brief": "/board?/xyz/items/1/brief", "/xyz/canvas/1": "/board?/xyz/canvas/1",
             "/xyz/canvas/1/versions/20260101T000000.000000Z": "/board?/xyz/canvas/1/versions/20260101T000000.000000Z", "/closed": "/board?/xyz/closed", "/projects": "/board?/xyz/projects",
             "/closed?board=xyz%2Cother&q=a%20b": "/board?/xyz/closed?board=xyz%252Cother&q=a%2520b", "/projects?board=xyz": "/board?/xyz/projects?board=xyz", "/xyz/items/1?sent=ok": "/board?/xyz/items/1?sent=ok",
             "/?item=xyz/1": "/board??item=xyz/1", "/?board=xyz&item=xyz/1": "/board??board=xyz&item=xyz/1", "/?board=xyz&canvas=1": "/board??board=xyz&canvas=1", "/?canvas=1": "/board??canvas=1",
             "/xyz/": "/board?/xyz/", "/xyz/?sent=ok": "/board?/xyz/?sent=ok", "/index.html": "/board?/xyz/", "/xyz/index.html": "/board?/xyz/",
             "/projects/demo": "/board?/xyz/projects/demo", "/xyz/projects/demo/sub": "/board?/xyz/projects/demo/sub", "/projects/demo.html": "/board?/xyz/projects/demo.html",
             "/xyz/search?q=a": "/board?/xyz/search?q=a", "/xyz/open": "/board?/xyz/open", "/xyz/canvas": "/board?/xyz/canvas", "/xyz/runners": "/board?/xyz/runners", "/xyz/audits": "/board?/xyz/audits",
             "/xyz/items/board-tmp-box-3": "/board?/xyz/items/board-tmp-box-3",
             # a page another page draws in a frame, opened whole: the page that holds it
             "/xyz/canvas/1/raw?fit=1": "/board?/xyz/canvas/1", "/xyz/canvas/1/versions/20260101T000000.000000Z/raw": "/board?/xyz/canvas/1/versions/20260101T000000.000000Z",
             "/xyz/items/1/answer-frame?lang=ko": "/board?/xyz/items/1"}
    for path, want in OPENS.items():
        for label, kw in (("from outside", DOC), ("a new tab from a board page", HERE)):
            r, hops, got = walk(path, kw=kw)
            check(f"on: {path} opened {label} is drawn in the manager's frame", r.status_code == 200 and hops[-1] == want and [g["path"] for g in got] == [want], (r.status_code, hops, got))
        for label, who, kw in (("in a frame", ADA, FRAME), ("by a script", ADA, SCRIPT), ("by a client that sends no Sec-Fetch headers", ADA, {}), ("by a member with no chat access", BEA, DOC)):
            r, hops, got = walk(path, who=who, kw=kw)
            check(f"on: {path} {label} is not sent to the frame", not framed(hops) and not got, (r.status_code, hops, got))
    # every GET route of the server is either a page framed above or one listed here with its reason: a new page fails this until it is framed
    framed_routes = {"/", "/index.html", "/items/{key}/brief", "/items/{key}/answer-frame", "/canvas/{n}", "/canvas/{n}/versions/{id}", "/canvas/{n}/raw", "/canvas/{n}/versions/{id}/raw",
                     "/canvas", "/closed", "/projects", "/open", "/search", "/runners", "/audits", "/{name:path}"}      # the last: an item's page and a project's page, and files
    unframed = {"the manager's own pages, which have the navigation": ("/overview", "/machines", "/agents", "/usage", "/new", "/side", "/find", "/harness", "/board", "/jobs", "/jobs/{name}",
                    "/jobs/{name}/on/{machine}", "/lane/{lane}", "/chat", "/chat/{rest:path}", "/s/{name}", "/s/{name:path}", "/sessions", "/sessions/{rest:path}"),
                "signing in or out, or an invite for someone who is not in yet": ("/ui/login", "/ui/callback", "/ui/logout", "/join", "/app-signin", "/app-signin/{rest:path}", "/app-signin/start"),
                "a redirect to a page that is framed": ("/boards", "/landed", "/routing/{key:path}"),
                "the Drive opener, which only hands the tap on and refuses to be drawn in a frame": ("/drive",),
                "the not-set-up page of a member without the manager, which refuses the owner": ("/not-set-up/{row}",),
                "the owner's allow of a review rerun, a button that writes, which refuses to be drawn in a frame": ("/review-verdicts/allow",),
                "the way into a person's own shell, which posts straight on to that person's address": ("/shell",),
                "data, a file or a script's answer, not a page": ("/render-stamp", "/canvas/{n}/revision", "/items/{key}/files/{id}/{name}", "/search.json", "/open-counts.json", "/runners.json", "/fragment-routes.json",
                    "/colors/combos", "/audit/status", "/audit/now", "/answer-tokens", "/api", "/api/{rest:path}", "/app-update", "/app-update/{rest:path}", "/.well-known/assetlinks.json")}
    listed = framed_routes | {p for paths in unframed.values() for p in paths}
    served_gets = {x.path for x in app.routes if "GET" in (getattr(x, "methods", None) or ())}
    unknown = sorted(p for p in served_gets - listed if not p.startswith(("/client/", "/static/", "/door/", "/healthz", "/mcp", "/authorize", "/token", "/auth/", "/.well-known/", "/register", "/revoke", "/consent")))
    check("every GET route is framed or listed with why not", not unknown, unknown)
    r, hops, got = walk("/xyz/closed")
    check("on: /<board>/closed opened as a page ends in the frame", r.status_code == 200 and hops[-1] == "/board?/xyz/closed", (r.status_code, hops))
    r, hops, got = walk("/xyz/items/1", who=None)
    check("on: signed out, an item asks for the sign-in that comes back to it", hops[1].startswith("/ui/login?next=%2Fxyz%2Fitems%2F1") and not framed(hops) and not got, (r.status_code, hops))
    _cfg.CFG["sessions_proxy"] = dict(TABLE)
    for path in OPENS:
        r, hops, got = walk(path)
        check(f"off: {path} is not sent to the frame", not framed(hops) and not got, (r.status_code, hops, got))
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    setkey("short\n", bump=390)
    r, hops, got = walk("/xyz/items/1")
    check("on: with a bad key file an item is not sent to the frame", not framed(hops) and not got, (r.status_code, hops))
    setkey(KEY1 + "\n", bump=395)
    _orig_ro4 = _sp._ro.is_read_only; _sp._ro.is_read_only = lambda: True
    try:
        r, hops, got = walk("/xyz/items/1")
    finally:
        _sp._ro.is_read_only = _orig_ro4
    check("on: on a standby copy an item is not sent to the frame", not framed(hops) and not got, (r.status_code, hops))
    with socket.socket() as dead:      # the manager is off: the page itself, once
        dead.bind(("127.0.0.1", 0))
        _cfg.CFG["sessions_proxy"] = {**TABLE, "url": f"https://127.0.0.1:{dead.getsockname()[1]}", "chat_at_root": True}
        for path, end in (("/xyz/items/1", "/xyz/items/1?chat=down"), ("/xyz/canvas/1", "/xyz/canvas/1?chat=down"), ("/projects", "/xyz/projects?chat=down"),
                          ("/closed?board=xyz&q=a%20b", "/xyz/closed?board=xyz&q=a%20b&chat=down")):
            r, hops, got = walk(path)
            check(f"down: {path} opened as a page ends on the page itself", r.status_code != 302 and hops[-1] == end and sum(h.startswith("/board?") for h in hops) == 1, (r.status_code, hops))
        r, hops, got = walk("/?item=xyz/1")
        check("down: /?item= ends on the page itself", r.status_code != 302 and hops[-1] == "/?item=xyz/1&chat=down", (r.status_code, hops))
        for path, end in (("/xyz/", "/xyz/?chat=down"), ("/projects/demo", "/xyz/projects/demo?chat=down")):
            r, hops, got = walk(path)
            check(f"down: {path} opened as a page ends on the page itself", r.status_code != 302 and end in hops and sum(h.startswith("/board?") for h in hops) == 1, (r.status_code, hops))
        for payload in ("//evil.example", "/\\evil.example", "/xyz/items/1/../../x"):
            r, hops, got = walk("/board?" + payload)
            check(f"down: /board?{payload} sends nowhere else", len(hops) >= 2 and hops[1] == "/?chat=down", hops)
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    r, got = req("GET", "/", None, headers=DOC)
    check("on: signed out, / is not sent to /chat", r.headers.get("location") != "/chat" and not got, (r.status_code, r.headers.get("location")))
    setkey("short\n", bump=400)
    r, got = req("GET", "/", ADA, headers=DOC)
    check("on: with a bad key file / stays the board", r.status_code == 200, (r.status_code, r.headers.get("location")))
    setkey(KEY1 + "\n", bump=410)
    _orig_ro3 = _sp._ro.is_read_only; _sp._ro.is_read_only = lambda: True
    try:
        r, got = req("GET", "/", ADA, headers=DOC)
    finally:
        _sp._ro.is_read_only = _orig_ro3
    check("on: on a standby copy / stays the board", r.status_code == 200, (r.status_code, r.headers.get("location")))

    # the read-only render cookie (web/auth/render_cookie.py) is signed in as the owner but may read pages only, and /chat is none of them: / stays the board for it. The headers are tools/live_guard.py's own
    from stackshot.web.auth import render_cookie as _rc
    _home, os.environ["HOME"] = os.environ.get("HOME"), str(T / "home")      # `issue` writes the cookie under ~/.config/stackshot
    try:
        rid, _, cookie_path = _rc.issue()
    finally:
        os.environ.pop("HOME") if _home is None else os.environ.update(HOME=_home)
    LIVE = {"cookie": cookie_path.read_text(encoding="utf-8").strip(), "sec-fetch-mode": "navigate", "accept": "text/html,application/json"}
    for flag in (False, True):
        _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": flag}
        for path in ("/", "/?item=main/1", "/closed", "/projects", "/main/items/1", "/main/", "/projects/demo", "/main/search", "/main/canvas/1/raw", "/index.html"):
            r, got = req("GET", path, headers={**LIVE, "sec-fetch-dest": "document"})
            check(f"chat_at_root {'on' if flag else 'off'}: {path} with the render cookie is not sent to the frame", not r.headers.get("location", "").startswith("/board") and not got, (r.status_code, r.headers.get("location"), got))
        for method in ("GET", "HEAD"):
            r, got = req(method, "/", headers=LIVE)
            check(f"chat_at_root {'on' if flag else 'off'}: {method} / with the render cookie is the board, not a redirect", r.status_code == 200 and "location" not in r.headers and not got, (r.status_code, r.headers.get("location"), got))
    check("the render cookie used is this board's own", _rc.standing(rid, time.time()) == "", _rc.standing(rid, time.time()))

    # /shell?arg= has no way in for anyone but the instance owner, whatever the form of the address or the proof sent
    from stackshot.core import members as _members
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    for method in ("GET", "HEAD"):
        r, got = req(method, "/shell?arg=demo", headers=LIVE)
        check(f"shell: {method} with the render cookie is 403, nothing sent", r.status_code == 403 and not got, (r.status_code, got))
    FORGED_KEY = {"authorization": "Bearer made-up", "x-stackshot-agent-key": "made-up-agent-key", "x-forwarded-user": ADA, "x-stackshot-proxy-key": KEY1,
                  "x-forwarded-shell": "1", "x-forwarded-chat-root": "1", "x-forwarded-prefix": "/sessions"}
    r, got = req("GET", "/shell?arg=demo", headers=FORGED_KEY)
    check("shell: a bearer agent key with forged owner and proxy-key headers is sent to the sign-in, nothing sent",
          (r.status_code == 401 or (r.status_code == 302 and r.headers["location"].startswith("/ui/login"))) and not got, (r.status_code, got))
    FORMS = ("/shell?arg=demo", "/shell?arg=", "/shell?arg", "/shell?arg=a&arg=b", "/shell?%61rg=demo", "/shell/?arg=demo", "//shell?arg=demo", "/%73hell?arg=demo")
    named_shell = TestClient(_webapp.BoardAddress(app, "/xyz"), base_url=BOARD, raise_server_exceptions=False)
    callers = (("a member who is no owner", BEA, {}), ("signed out", None, {}), ("the render cookie", None, LIVE), ("an agent key with forged headers", None, FORGED_KEY))
    for label, who, headers in callers:
        for client, path in [(c, p) for p in FORMS] + [(named_shell, "/xyz/shell?arg=demo")]:
            client.cookies.clear()
            if who:
                client.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            n = len(seen)
            r = client.request("GET", BOARD + path if path.startswith("//") else path, headers=headers, follow_redirects=False)
            check(f"shell: {label}: {path} does not reach the manager", r.status_code != 200 and not seen[n:], (r.status_code, seen[n:]))

    def upgrade(path, **kw):
        n = len(ws_seen)
        try:
            with c.websocket_connect(path, **wsargs(**kw)) as w:
                w.send_text("hello"); w.receive_text()
            return "accepted", len(ws_seen) - n
        except Exception as e:  # noqa: BLE001  (a refusal: the client raises)
            return type(e).__name__, len(ws_seen) - n

    _cfg.CFG["sessions_proxy"] = {**WSTABLE, "chat_at_root": True}
    control = upgrade("/sessions/tty/ws?arg=demo")
    check("shell: the control: the owner's terminal socket under /sessions/tty/ is accepted", control == ("accepted", 1), control)
    for label, kw in (("the owner", {}), ("a member", {"who": BEA}), ("signed out", {"who": None}), ("an agent key with forged headers", {"who": None, "extra": FORGED_KEY})):
        said, sent = upgrade("/shell?arg=demo", **kw)
        check(f"shell: {label}: a socket upgrade on /shell?arg= is refused, nothing sent", said != "accepted" and sent == 0, (said, sent))

    # a board admin who does not run the instance
    _cfg.CFG["sessions_proxy"] = {**TABLE, "chat_at_root": True}
    was = _members.instance_admins, _members.is_admin_email
    _cfg.CFG.instance = object()
    _members.instance_admins = lambda: [type("P", (), {"emails": [ADA]})()]
    _members.is_admin_email = lambda a: str(a) in (ADA, BEA)
    try:
        check("shell: the test's board admin is an admin and no owner", _members.is_admin_email(BEA) and not _sp.is_owner(BEA))
        for method in ("GET", "HEAD"):
            r, got = req(method, "/shell?arg=demo", BEA)
            check(f"shell: {method} by a board admin who is not the owner is 403, nothing sent", r.status_code == 403 and not got, (r.status_code, got))
    finally:
        _members.instance_admins, _members.is_admin_email = was
        del _cfg.CFG.instance

    # a board that has an address of its own: /<name>/ stays its home, the pages answer under it, and with the switch off the words are other boards' names as before
    named = TestClient(_webapp.BoardAddress(app, "/xyz"), base_url=BOARD, raise_server_exceptions=False)

    def at(path, who=ADA, **kw):
        named.cookies.clear(); named.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        n = len(seen)
        return named.request("GET", path, follow_redirects=False, **kw), seen[n:]

    r, got = at("/xyz/", headers=DOC)
    check("on: /<board>/ is the board's home, not the chat", r.headers.get("location") != "/chat" and not got, (r.status_code, r.headers.get("location")))
    r, got = at("/jobs", headers=DOC)
    check("on: /jobs is the manager's page, no board's name", r.status_code == 200 and got and got[0]["path"] == "/jobs", (r.status_code, got))
    _cfg.CFG["sessions_proxy"] = dict(TABLE)
    r, got = at("/jobs", headers=DOC)
    r2, _ = at("/no-such-page", headers=DOC)
    check("off: /jobs is an unknown board's address, as before", (r.status_code, r.content) == (r2.status_code, r2.content) == (404, r2.content) and not got, (r.status_code, r2.status_code))

httpd.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
