"""Scenario test for the sessions page proxy (web/routes/sessions_proxy.py, core/sessions_proxy_config.py): `/sessions/...` for the board's owner, passed on to a private HTTPS listener —
made-up members, a temp folder, a fake upstream with its own certificate authority on 127.0.0.1, no real network.

Covers:
  * the config table: parse, defaults, the faults that disable it (an address that is no https origin, an IP as the certificate name), its notes;
  * who may: signed out is the sign-in (302 for a browser, 401 for a script), a signed-in member who is no owner is 403 and nothing reaches the upstream, the owner is let in; with no table the path is 404;
  * what the upstream gets: the path without `/sessions`, the query, the owner's address and the key as the two trusted headers, `Host` and the TLS server name as the certificate name, a POST's body, the Origin
    put in the upstream's own name; never the board's cookie or authorization; a cross-site POST is 403 and never sent;
  * the key file: missing, empty, too weak, or of a loose mode is 403 for every request and nothing is sent; it is read again when its modification time changes (no restart);
  * the terminal and tricked addresses are 404 and not sent; bare `/sessions` goes to `/sessions/`; the answer's Set-Cookie is dropped and its Location is put under `/sessions`;
  * the event stream's first chunk is handed on while the upstream is still holding the rest;
  * the Sessions link is on the owner's page and nobody else's.

    tests/run-suite sessions_proxy        → exit 0 / 1"""
import asyncio, datetime, http.server, json, logging, os, pathlib, re, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="sessions-proxy-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
NAME = "sessions.example.test"
KEY1, KEY2 = "k1-" + "a" * 29, "k2-" + "b" * 29
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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
sni_names = []


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body, "sni": sni_names[-1] if sni_names else None})
        if self.path.startswith("/stream"):
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.send_header("Transfer-Encoding", "chunked"); self.end_headers()
            for part in (b"data: one\n\n", None, b"data: two\n\n"):
                if part is None:
                    gate.wait(15); continue
                self.wfile.write(f"{len(part):x}\r\n".encode() + part + b"\r\n"); self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n"); self.wfile.flush(); return
        if self.path.startswith("/bounce"):
            self.send_response(302); self.send_header("Location", f"https://{NAME}/s/one"); self.send_header("Set-Cookie", "up=1"); self.send_header("Content-Length", "0"); self.end_headers(); return
        out = json.dumps({"path": self.path}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Set-Cookie", "up=1"); self.send_header("Content-Length", str(len(out))); self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(out)

    do_GET = do_POST = do_HEAD = _go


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

_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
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
with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who:
            c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        n = len(seen)
        r = c.request(method, path, follow_redirects=False, **kw)
        return r, seen[n:]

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
    for p in ("/sessions/tty", "/sessions/tty/", "/sessions/tty/abc", "/sessions/TTY/x", "/sessions/terminal", "/sessions/terminal/x", "/sessions/%74ty/x"):
        r, got = req("GET", p, ADA)
        check(f"{p} is 404 and nothing is sent", r.status_code == 404 and not got, (r.status_code, got))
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
    r, got = req("GET", "/sessions/s/one", ADA)
    check("a page address goes through", r.status_code == 200 and got and got[0]["path"] == "/s/one", (r.status_code, got))
    r, got = req("GET", "/sessions/bounce", ADA)
    check("an upstream's own-name Location is put under /sessions", r.status_code == 302 and r.headers.get("location") == "/sessions/s/one", (r.status_code, dict(r.headers)))
    r, got = req("DELETE", "/sessions/api/sessions", ADA)
    check("a method that is none of GET, HEAD and POST is refused (405 or 404 from the route table) and nothing is sent", r.status_code in (404, 405) and not got, r.status_code)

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
    _mbl.enabled = lambda: True      # the shell (the header's icon group) is drawn: it needs the front door's members file, which this suite has no use for
    _board_home_drop()
    adm, mem, out = req("GET", "/closed", ADA)[0].text, req("GET", "/closed", BEA)[0].text, req("GET", "/closed")[0]
    check("the owner's page has the Sessions link, with no marker left", 'href="/sessions/"' in adm and "\x00sess\x00" not in adm, ('href="/sessions/"' in adm, "\x00sess\x00" in adm, adm[:300]))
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

httpd.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
