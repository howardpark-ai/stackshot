"""Scenario test for the browser half of the sala app's sign-in (web/routes/app_signin_start.py, the pickup entry of web/routes/app_passthrough.py): the real route table, a fake sala listener
with its own certificate authority on 127.0.0.1 that answers as the contract says (start takes the key plus X-Forwarded-User with no gate cookie and answers 303 to the app's scheme), made-up
members, no real network. The live check against sala itself is not part of this test.

Covers:
  * the owner (the board's own cookie) at GET /app-signin/start reaches the listener once with the same path and query, the relay's key, X-Forwarded-User of the owner (a caller's own value never
    goes on), the caller's address, and nothing else of the caller's (cookie, authorization, Origin, door header); the listener's 303 comes back with its Location byte for byte (the app's scheme, other
    shapes of Location too), and no cookie of the listener's is passed;
  * a signed-out browser is a 302 to /ui/login?next=<start address with its query>, nothing is sent, and the next round-trips: the sign-in's own flow cookie carries the same address back;
  * a script's request (a fetch, a frame) signed out is a 401, never a redirect, and nothing is sent; a signed-in member who is no owner is a 403 and nothing is sent;
  * a lookalike of the path, another method, and a standby copy: 404 or 405 and nothing is sent; POST /app-signin/pickup goes through with the cookie __Host-sala_app passed;
  * with no `[sala_app]` table the start address is a 404; no secret in the log.

    tests/run-suite app_signin_start        -> exit 0 / 1"""
import asyncio, datetime, hashlib, http.server, io, json, logging, os, pathlib, re, secrets, ssl, sys, threading, time
from urllib.parse import unquote

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-signin-start-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
BOARD_HOST = "board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
NAME = "sala.example.test"
KEY = secrets.token_hex(24)
CK_SALA, CK_OTHER, CK_REQ = ("COOKIE-SENTINEL-" + secrets.token_hex(6) for _ in range(3))
APP_LOCATION = "salaapp://signin?code=ONE-TIME&back="
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


# ---------------------------------------------------------------- the fake sala listener: its own authority, one certificate for NAME, on 127.0.0.1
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
(T / "ca.pem").write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
k, c = _make(NAME, issuer=(ca_key, ca_cert), san=NAME)
(T / "srv.pem").write_bytes(c.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ["SSL_CERT_FILE"] = str(T / "ca.pem")

seen = []
SIGNOUT_COOKIE = "__Host-sala_app=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax"
SET_COOKIE = f"__Host-sala_app={CK_SALA}; Max-Age=3600; Path=/; Secure; HttpOnly; SameSite=Lax"


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body})
        path, _, query = self.path.partition("?")
        # The listener as the contract has it: start takes the owner on the key plus the identity header (no gate cookie), and answers 303 to the app's own scheme; pickup mints the app cookie.
        if path == "/app-signin/start":
            if self.headers.get("x-stackshot-proxy-key") != KEY or not self.headers.get("x-forwarded-user"):
                self.send_response(403); self.send_header("Content-Length", "0"); self.end_headers(); return
            loc = APP_LOCATION + query if not query.startswith("loc=") else unquote(query[4:])
            self.send_response(303)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.send_header("Set-Cookie", f"other={CK_OTHER}; Path=/")
            self.send_header("Set-Cookie", f"stackshot_ui={CK_OTHER}; Path=/")
            self.end_headers()
            return
        payload = json.dumps({"path": self.path, "n": len(body)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Set-Cookie", SET_COOKIE)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = do_POST = do_HEAD = _go


class Quiet(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


httpd = Quiet(("127.0.0.1", 0), Up)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(T / "srv.pem"))
httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
PORT = httpd.server_address[1]
threading.Thread(target=httpd.serve_forever, daemon=True).start()
KEYF = T / "sala.key"
KEYF.write_text(KEY + "\n", encoding="utf-8"); os.chmod(KEYF, 0o600)

# ---------------------------------------------------------------- the board's config: a member, the sign-in on (ui_open false), the two tables
toml = _instance.apply(_instance.base_toml())
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "boxmark-a", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")
(T / "state/site/versions.json").write_text(json.dumps({"packages": []}))

logbuf = io.StringIO()


class _Grab(logging.Handler):
    def emit(self, record):
        logbuf.write(record.getMessage() + "\n")


logging.getLogger().addHandler(_Grab()); logging.getLogger().setLevel(logging.INFO)


class _Tee:
    def __init__(self, other): self.other = other
    def write(self, text): logbuf.write(text); return self.other.write(text)
    def flush(self): self.other.flush()


sys.stderr = _Tee(sys.stderr)

from stackshot.core import config as _cfg, readonly as _ro
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import app_passthrough as AP
from stackshot.web import app as _webapp

_signin._ui_client_id = lambda: "test-client"
_env.sign_in("google")
TABLES = {"sessions_proxy": {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}, "sala_app": {}}
for k_, v_ in TABLES.items():
    _cfg.CFG[k_] = dict(v_)
SESSION = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
MEMBER = _signin._ui_sign(json.dumps({"email": BEA, "exp": time.time() + 3600}))
app = server.mcp.http_app()


def asgi(method, raw_path, headers=(), body=b"", client="203.0.113.9"):
    """One request as a server hands it to the app: the path decoded, the raw path as sent (so an encoded slash stays visible), the query apart. -> (status, [(name, value)], body)"""
    target, _, query = raw_path.partition("?")
    hdrs = [(b"host", BOARD_HOST.encode())] + [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers]
    if body and not any(k == b"content-length" for k, _ in hdrs):
        hdrs.append((b"content-length", str(len(body)).encode()))
    out = {"start": None, "body": b""}

    async def go():
        sent = False

        async def receive():
            nonlocal sent
            if sent:
                await asyncio.sleep(0.05)
                return {"type": "http.disconnect"}
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(m):
            if m["type"] == "http.response.start":
                out["start"] = m
            elif m["type"] == "http.response.body":
                out["body"] += m.get("body", b"")
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": unquote(target), "raw_path": target.encode(),
                 "query_string": query.encode(), "root_path": "", "headers": hdrs, "client": (client, 40000), "server": (BOARD_HOST, 443), "state": {}}
        await app(scope, receive, send)
    asyncio.run(go())
    start = out["start"]
    return start["status"], [(k.decode("latin-1"), v.decode("latin-1")) for k, v in start["headers"]], out["body"]


def cookies(headers):
    return [v for k, v in headers if k.lower() == "set-cookie"]


def header(headers, name):
    return next((v for k, v in headers if k.lower() == name), None)


def reset_limits():
    for lim in AP.LIMITS.values():
        lim.hits.clear()


def call(method, path, **kw):
    n = len(seen)
    st, hs, bd = asgi(method, path, **kw)
    time.sleep(0.05)
    return st, hs, bd, seen[n:]

# ---------------------------------------------------------------- the checks
from urllib.parse import parse_qs, quote, urlsplit
START = "/app-signin/start"
QUERY = "?state=a%20b&x=1&u=%C3%A9"
OWNER = (("cookie", f"stackshot_ui={SESSION}"),)
BROWSER = (("accept", "text/html"), ("sec-fetch-mode", "navigate"), ("sec-fetch-dest", "document"))
SCRIPT = (("accept", "*/*"), ("sec-fetch-mode", "cors"), ("sec-fetch-dest", "empty"))
check("the test config reads as on", AP._conf.settings().enabled, AP._conf.settings())

st, hs, bd, got = call("GET", START + QUERY, headers=OWNER + BROWSER + (("authorization", f"Bearer {CK_REQ}"), ("x-sala-door", "caller-door"), ("x-stackshot-proxy-key", "caller-key"),
                                                                        ("x-forwarded-for", "198.51.100.1"), ("x-forwarded-user", "someone@example.invalid"), ("origin", BOARD)))
g = got[0] if got else {"headers": {}, "path": None, "method": None}
h = g["headers"]
check("the owner's GET reaches the listener once, with the path and the query as asked", len(got) == 1 and g["method"] == "GET" and g["path"] == START + QUERY, [(x["method"], x["path"]) for x in got])
check("the key is the relay's, the identity is the owner's, the caller's address is the forwarded-for, the name is the listener's", h.get("x-stackshot-proxy-key") == KEY and h.get("x-forwarded-user") == ADA
      and h.get("x-forwarded-for") == "203.0.113.9" and h.get("host") == NAME, h)
check("no cookie, authorization or door header of the caller goes on", not ({"x-sala-door", "cookie", "authorization"} & set(h)), sorted(h))
check("the listener's 303 comes back unchanged: status and the app's scheme in Location, byte for byte", st == 303 and header(hs, "location") == APP_LOCATION + QUERY[1:], (st, header(hs, "location")))
check("no cookie of the listener's passes on this address, and the board adds none", cookies(hs) == [], cookies(hs))
for loc in ("https://" + BOARD_HOST + "/other", "http://sala.internal:8445/x", "/relative", "salaapp://signin?code=a%2Fb&back=" + BOARD, "sala-app://a?b=c#d"):
    st, hs, bd, got = call("GET", START + "?loc=" + quote(loc, safe=""), headers=OWNER + BROWSER)
    check(f"the Location {loc!r} is passed as it came, never rewritten", st == 303 and header(hs, "location") == loc, (st, header(hs, "location")))

# ---------------------------------------------------------------- signed out
n = len(seen)
st, hs, bd = asgi("GET", START + QUERY, headers=BROWSER)
nxt = parse_qs(urlsplit(header(hs, "location") or "").query).get("next", [""])[0]
check("a signed-out browser is sent to the board's sign-in, and nothing is sent to the listener", st == 302 and (header(hs, "location") or "").startswith("/ui/login?next=") and len(seen) == n, (st, header(hs, "location")))
check("the next is the start address with its query, whole", nxt == START + QUERY, nxt)
check("the sign-in accepts that next as it stands", _signin._safe_next(nxt) == START + QUERY, _signin._safe_next(nxt))
st2, hs2, _ = asgi("GET", header(hs, "location") or "/ui/login", headers=BROWSER)
flow = next((c for c in cookies(hs2) if c.startswith(_signin._UI_FLOW + "=")), "")
flow_val = flow.split("=", 1)[1].split(";", 1)[0].strip('"') if flow else ""
flow_next = json.loads(_signin._ui_unsign(flow_val) or "{}").get("next")
check("through /ui/login the flow cookie carries the same next, so the sign-in comes back to the start address with its query", st2 == 302 and flow_next == START + QUERY, (st2, flow_next))
st, hs, bd = asgi("GET", START, headers=BROWSER)
check("with no query the next is the bare start address", header(hs, "location") == "/ui/login?next=" + quote(START, safe=""), header(hs, "location"))
st, hs, bd = asgi("GET", START + QUERY, headers=(("cookie", f"stackshot_ui={CK_REQ}"),) + BROWSER)
check("a forged board cookie is the same as none: the sign-in, nothing sent", st == 302 and len(seen) == n, (st, len(seen) - n))
FIXED = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600, "fix": 1}))      # the session the board makes for the app's cookie (web/app_root_session.py)
for kind in (BROWSER, SCRIPT):
    st, hs, bd, got = call("GET", START + QUERY, headers=(("cookie", f"stackshot_ui={FIXED}; __Host-sala_app={CK_REQ}"),) + kind)
    check("the owner's session made for the sala app's cookie gets no sign-in code: 403, nothing sent", st == 403 and not got, (st, got))
st, hs, bd = asgi("GET", START + QUERY, headers=SCRIPT)
check("a script signed out gets a plain 401, never a redirect, and nothing is sent", st == 401 and header(hs, "location") is None and len(seen) == n, (st, hs))
st, hs, bd = asgi("GET", START + QUERY, headers=SCRIPT + (("cookie", "__Host-sala_app=" + CK_SALA),))
check("a sala cookie alone is no owner here: a script gets 401, nothing is sent", st == 401 and len(seen) == n, st)

# ---------------------------------------------------------------- a member who is no owner
for label, hdrs in (("a browser", BROWSER), ("a script", SCRIPT)):
    st, hs, bd = asgi("GET", START + QUERY, headers=(("cookie", f"stackshot_ui={MEMBER}"),) + hdrs)
    check(f"a signed-in member who is no owner is a 403 for {label}, and nothing is sent", st == 403 and header(hs, "location") is None and len(seen) == n, (st, hs))

# ---------------------------------------------------------------- only the exact address and method
for p in (START + "/", START + "//", START + "/x", START.upper(), "/App-" + START[5:], START.replace("/start", "%2Fstart"), START.replace("start", "%73tart"), START + "%2e", START + ";x=1", "/app-signin/%2e%2e/start",
          "//app-signin/start", "/app-signin/start%00"):
    st, hs, bd = asgi("GET", p, headers=OWNER + BROWSER)
    check(f"{p!r} is a 404 and nothing is sent", st == 404 and len(seen) == n, st)
for method in ("POST", "PUT", "DELETE"):
    st, hs, bd = asgi(method, START, headers=OWNER + BROWSER + (("origin", BOARD),), body=b"{}")
    check(f"{method} {START} is no address: nothing is sent", st in (404, 405) and len(seen) == n, st)

# ---------------------------------------------------------------- pickup passes through
st, hs, bd, got = call("POST", "/app-signin/pickup", body=b'{"code":"ONE-TIME"}', headers=(("content-type", "application/json"), ("cookie", f"stackshot_ui={CK_REQ}"), ("x-forwarded-user", "someone@example.invalid")))
g = got[0] if got else {"headers": {}, "path": None, "method": None, "body": b""}
check("POST pickup with no board sign-in reaches the listener with its own path and body, the key, no cookie and no identity", st == 200 and len(got) == 1 and g["path"] == "/app-signin/pickup" and g["body"] == b'{"code":"ONE-TIME"}'
      and g["headers"].get("x-stackshot-proxy-key") == KEY and not ({"cookie", "x-forwarded-user"} & set(g["headers"])), (st, g))
check("pickup's cookie __Host-sala_app passes byte for byte and no other name does", cookies(hs) == [SET_COOKIE], cookies(hs))
st, hs, bd = asgi("GET", "/app-signin/pickup", headers=OWNER + BROWSER)
check("GET pickup is a 405", st == 405, st)

# ---------------------------------------------------------------- off, and a standby copy
saved = _cfg.CFG.pop("sala_app")
n = len(seen)
st, hs, bd = asgi("GET", START, headers=OWNER + BROWSER); st2, hs2, bd2 = asgi("GET", START, headers=BROWSER)
check("with no [sala_app] table the start address is a 404 for everyone, and nothing is sent", st == 404 and st2 == 404 and len(seen) == n, (st, st2))
_cfg.CFG["sala_app"] = saved
_ro._reload_for_test(True)
try:
    st, hs, bd, got = call("GET", START + QUERY, headers=OWNER + BROWSER)
    check("a standby copy still passes the sign-in's GET (it writes nothing)", st == 303 and len(got) == 1, (st, len(got)))
finally:
    _ro._reload_for_test(False)

# ---------------------------------------------------------------- no secret in the log
log = logbuf.getvalue()
refusals = [x for x in log.splitlines() if x.startswith("sign-in refused:")]
check("each refusal is one line with the reason, the route and the time, nothing of the caller", {x.split(" time=")[0] for x in refusals} == {f"sign-in refused: reason={r} route=/app-signin/start" for r in ("signed_out", "not_owner", "app_cookie_refused")}
      and all(re.fullmatch(r"sign-in refused: reason=[a-z_]+ route=/app-signin/start time=\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \S+", x) for x in refusals), refusals)
check("the log capture holds no cookie value and no key", not any(s_ in log for s_ in (CK_SALA, CK_OTHER, CK_REQ, KEY, SESSION, MEMBER)), [s_ for s_ in (CK_SALA, CK_OTHER, CK_REQ, KEY, SESSION, MEMBER) if s_ in log])

httpd.shutdown(); httpd.server_close()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
