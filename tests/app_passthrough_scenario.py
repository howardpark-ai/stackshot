"""Scenario test for the sala app's sign-in and update calls at the board's address (web/routes/app_passthrough.py): what a signed-out app really sends, against the real route table, a fake
sala listener with its own certificate authority on 127.0.0.1, made-up members, no real network.

Covers:
  * the six addresses (POST nonce, google and pickup, GET signout, GET latest and apk) reach the listener with the table's path, the relay's key, the caller's address as X-Forwarded-For, and nothing else of
    the caller's (no door header, cookie, authorization, Origin); a caller's door header never arrives;
  * the board mints nothing: a signed-out call is never sent to the sign-in; `/app-signin/verify` and every other address under the two families, and the bare two, are a 404 with nothing sent;
  * lookalikes of every address (trailing slash, an extra segment, an encoded slash or dot, another case, a `;` part, a query trick, a dot segment) are a 404 and the listener is never called;
  * a wrong method on an exact address is a 405 and nothing is sent;
  * Set-Cookie: `__Host-sala_app` byte for byte, any other name dropped, on every route;
  * a write with no Origin passes, the board's own Origin passes, a cross-site or null Origin is a 403 and nothing is sent; a body over 64 KiB is a 413 and nothing is sent;
  * the limit: the 11th nonce (or google) call of an address in a minute is a 429 with Retry-After and is not sent, update calls stop at 31, another address is not held up, signout is not limited;
  * signout also deletes the board's own session cookie and never renews it; the update answer's length and bytes reach the caller whole;
  * with no `[sala_app]` table every address is a 404; a standby copy refuses a POST; a board named like the families is no address;
  * the log capture holds no cookie value and no key.

    tests/run-suite app_passthrough        → exit 0 / 1"""
import asyncio, datetime, hashlib, http.server, io, json, logging, os, pathlib, re, secrets, ssl, sys, threading, time
from urllib.parse import unquote

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-passthrough-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
BOARD_HOST = "board.example.invalid"
ADA = "ada@example.invalid"
NAME = "sala.example.test"
KEY = secrets.token_hex(24)
CK_SALA, CK_OTHER, CK_REQ = ("COOKIE-SENTINEL-" + secrets.token_hex(6) for _ in range(3))
APK = bytes(range(256)) * 4096      # 1 MiB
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
        path = self.path.split("?", 1)[0]
        payload = APK if path == "/app-update/apk" else json.dumps({"path": self.path, "n": len(body)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.android.package-archive" if path == "/app-update/apk" else "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Set-Cookie", SIGNOUT_COOKIE if path == "/app-signin/signout" else SET_COOKIE)
        self.send_header("Set-Cookie", f"__Host-sala_app_x={CK_OTHER}; Path=/")
        self.send_header("Set-Cookie", f"stackshot_ui={CK_OTHER}; Path=/")
        self.send_header("Set-Cookie", f"other={CK_OTHER}")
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

_env.client_id()
_env.sign_in("google")
TABLES = {"sessions_proxy": {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}, "sala_app": {}}
for k_, v_ in TABLES.items():
    _cfg.CFG[k_] = dict(v_)
SESSION = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
app = server.mcp.http_app()


def asgi(method, raw_path, headers=(), body=b"", client="203.0.113.9", host=BOARD_HOST):
    """One request as a server hands it to the app: the path decoded, the raw path as sent (so an encoded slash stays visible), the query apart. -> (status, [(name, value)], body)"""
    target, _, query = raw_path.partition("?")
    hdrs = [(b"host", host.encode())] + [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers]
    if body and not any(k == b"content-length" for k, _ in hdrs):
        hdrs.append((b"content-length", str(len(body)).encode()))
    out = {"start": None, "body": b""}

    async def go():
        sent = False

        async def receive():
            nonlocal sent
            if sent:
                await asyncio.sleep(30)      # the client stays until the answer ends (which cancels this): one that left after 50 ms cut the update file short when the machine was busy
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


ORIGIN = ("origin", BOARD)
SIGNED_OUT_PAGE = (("accept", "text/html"),)      # a browser opening a page: the sign-in would redirect it, were the address behind it

# ---------------------------------------------------------------- the six exact addresses
EXACT = [("POST", "/app-signin/nonce"), ("POST", "/app-signin/google"), ("POST", "/app-signin/pickup"), ("GET", "/app-signin/signout"), ("GET", "/app-update/latest"), ("GET", "/app-update/apk")]
check("the test config reads as on", AP._conf.settings().enabled, AP._conf.settings())
for method, path in EXACT:
    reset_limits()
    st, hs, bd, got = call(method, path, body=b'{"idToken":"x"}' if method == "POST" else b"",
                           headers=(("cookie", f"stackshot_ui={CK_REQ}; __Host-sala_app=old"), ("authorization", f"Bearer {CK_REQ}"), ("x-sala-door", "caller-door"), ("x-stackshot-proxy-key", "caller-key"),
                                    ("x-forwarded-for", "198.51.100.1"), ("x-forwarded-user", "someone@example.invalid"), ("content-type", "application/json"), ("user-agent", "sala-app/1")))
    g = got[0] if got else {"headers": {}, "path": None, "method": None}
    h = g["headers"]
    check(f"{method} {path} reaches the listener, once, with its own path", st == 200 and len(got) == 1 and g["method"] == method and g["path"] == path, (st, [(x["method"], x["path"]) for x in got]))
    check(f"{path}: the key is the relay's and the caller's address is the forwarded-for", h.get("x-stackshot-proxy-key") == KEY and h.get("x-forwarded-for") == "203.0.113.9" and h.get("host") == NAME, h)
    check(f"{path}: no door header, cookie, authorization, Origin or forwarded-user goes on", not ({"x-sala-door", "cookie", "authorization", "origin", "x-forwarded-user"} & set(h)), sorted(h))
    check(f"{path}: the app's content type and user agent go on", h.get("user-agent") == "sala-app/1" and (method == "GET" or h.get("content-type") == "application/json"), h)
    cs = cookies(hs)
    want = SIGNOUT_COOKIE if path == "/app-signin/signout" else SET_COOKIE
    check(f"{path}: the cookie __Host-sala_app passes byte for byte and no other name does", want in cs and not any(c.startswith(("__Host-sala_app_x", "other=")) or CK_OTHER in c for c in cs if "stackshot_ui" not in c)
          and not any(c.startswith("stackshot_ui=" + CK_OTHER) for c in cs), cs)
    if path == "/app-signin/signout":
        pass
    else:
        check(f"{path}: the board adds no cookie of its own", len(cs) == 1, cs)
st, hs, bd, got = call("POST", "/app-signin/nonce", body=b"{}", headers=(("x-forwarded-for", "198.51.100.1"),), client="not-an-address")
check("a caller with no usable address sends no forwarded-for at all (the caller's own value never goes on)", st == 200 and "x-forwarded-for" not in got[0]["headers"], got and got[0]["headers"])

# ---------------------------------------------------------------- the update bytes
reset_limits()
st, hs, bd, got = call("GET", "/app-update/apk")
check("the update file arrives whole, with its length", st == 200 and bd == APK and header(hs, "content-length") == str(len(APK)) and hashlib.sha256(bd).digest() == hashlib.sha256(APK).digest(), (st, len(bd), header(hs, "content-length")))
st, hs, bd, got = call("HEAD", "/app-update/latest")
check("HEAD of the update check goes on and has no body", st == 200 and bd == b"" and len(got) == 1 and got[0]["method"] == "HEAD", (st, len(bd), len(got)))
st, hs, bd, got = call("GET", "/app-update/latest?channel=beta")
check("a query on an exact address goes on with the table's path", st == 200 and got and got[0]["path"] == "/app-update/latest?channel=beta", got)

# ---------------------------------------------------------------- the rest of the families and every lookalike: 404, nothing sent, signed out or not
OTHERS = ["/app-signin/verify", "/app-signin/", "/app-signin/pickup/x", "/app-signin", "/app-update", "/app-update/", "/app-update/other", "/app-update/latest/x", "/app-signin/nonce/x/y"]
LOOK = []
for _, p in EXACT:
    fam, leaf = p[1:].split("/")
    LOOK += [p + "/", p + "//", p + "/x", p + "/..", p.upper(), "/App-" + p[5:], p.replace("/" + leaf, "%2F" + leaf), p.replace("-", "%2D"), p[:-1] + "%" + format(ord(p[-1]), "02X"), p + "%2e", p + "%2E%2E",
             p + "%2Fx", p + "%5Cx", p + "%00", p + ";x=1", p + "%3Fx=1", p + "%23", p.replace("/" + leaf, "/./" + leaf), p.replace("/" + leaf, "/x/..%2F" + leaf), "/%2e%2e" + p, p.replace("/" + leaf, "//" + leaf),
             "/app-signin/verify?x=" + p, "/app-signin/verify?" + p, p.replace(leaf, "verify") + "?next=" + p]
LOOK = [x for x in dict.fromkeys(LOOK) if x not in {q for _, q in EXACT}]
for sign in ("signed out", "signed in"):
    reset_limits()
    hdrs = SIGNED_OUT_PAGE + ((("cookie", f"{_signin._UI_COOKIE}={SESSION}"),) if sign == "signed in" else ())
    for method in ("GET", "POST", "HEAD"):
        bad = []
        for p in OTHERS + LOOK:
            if p.startswith("//") or p.startswith("/%2e%2e"):
                continue      # not under a family: another route's answer (the page routes'), checked below
            n = len(seen)
            st, hs, bd = asgi(method, p, headers=hdrs + (ORIGIN,), body=b"{}" if method == "POST" else b"")
            other_case = p.split("?")[0] != p.split("?")[0].lower() and "%" not in p
            if (st != 404 and not (other_case and method == "POST" and st == 405)) or len(seen) != n:      # a POST at another case reaches no route that takes POST: the 405 of any unknown address
                bad.append((p, st, len(seen) - n))
        check(f"{sign}, {method}: every other address under the two families and every lookalike is a 404 and the listener is never called ({len(OTHERS + LOOK)} paths)", bad == [], bad[:8])
time.sleep(0.1)
check("nothing was sent for any of them (the listener's log has only the exact calls so far)", all(x["path"].split("?")[0] in {q for _, q in EXACT} for x in seen), [x["path"] for x in seen if x["path"].split("?")[0] not in {q for _, q in EXACT}][:5])
n = len(seen)
odd = [asgi("GET", p, headers=SIGNED_OUT_PAGE) for p in ("//app-signin/nonce", "/%2e%2e/app-signin/nonce", "/app-signin%2Fnonce%2F")]
check("a path that starts elsewhere (a doubled slash, a dot segment first) is never sent to the listener", len(seen) == n and all(s_[0] != 200 for s_ in odd), [s_[0] for s_ in odd])
n = len(seen)
st, hs, bd = asgi("GET", "/app-signin/verify", headers=SIGNED_OUT_PAGE)
check("a signed-out browser at /app-signin/verify gets a 404, not the sign-in redirect (the board has no such address)", st == 404 and header(hs, "location") is None and len(seen) == n, (st, hs))

# ---------------------------------------------------------------- the method
reset_limits()
bad = []
for method, p in (("GET", "/app-signin/nonce"), ("GET", "/app-signin/google"), ("POST", "/app-signin/signout"), ("POST", "/app-update/latest"), ("POST", "/app-update/apk"), ("PUT", "/app-signin/nonce"), ("DELETE", "/app-update/apk")):
    n = len(seen)
    st, hs, bd = asgi(method, p, headers=(ORIGIN,), body=b"{}" if method in ("POST", "PUT") else b"")
    if st not in (404, 405) or len(seen) != n:
        bad.append((method, p, st))
check("a method the address does not take is refused (404 or 405) and never sent", bad == [], bad)

# ---------------------------------------------------------------- Origin and the body cap
reset_limits()
st, hs, bd, got = call("POST", "/app-signin/nonce", body=b"{}")
check("a POST with no Origin (what the app sends) is passed", st == 200 and len(got) == 1, st)
st, hs, bd, got = call("POST", "/app-signin/google", body=b"{}", headers=(ORIGIN,))
check("a POST with the board's own Origin is passed, and the Origin does not go on", st == 200 and len(got) == 1 and "origin" not in got[0]["headers"], st)
bad = []
for p in ("/app-signin/nonce", "/app-signin/google"):
    for o in ("https://evil.example.test", "null", "https://board.example.invalid.evil.example.test"):
        n = len(seen)
        st, hs, bd = asgi("POST", p, headers=(("origin", o),), body=b"{}")
        if st != 403 or len(seen) != n:
            bad.append((p, o, st))
check("a cross-site or null Origin is a 403 and nothing is sent", bad == [], bad)
bad = []
for host in (BOARD_HOST, "app.example.test", "evil.example.test"):
    for p in ("/app-signin/nonce", "/app-signin/google"):
        n = len(seen)
        st, hs, bd = asgi("POST", p, headers=(("origin", "https://bogus.example.test"),), body=b"{}", host=host)
        if st != 403 or len(seen) != n:
            bad.append((p, host, st))
check("a bogus Origin is a 403 and nothing is sent, whatever Host the request carries", bad == [], bad)
n = len(seen)
st, hs, bd = asgi("GET", "/app-update/latest", headers=(("origin", "https://evil.example.test"),))
check("a present cross-site Origin on a read is refused too", st == 403 and len(seen) == n, st)
reset_limits()
n = len(seen)
st, hs, bd = asgi("POST", "/app-signin/nonce", body=b"x" * (AP.POST_BODY_CAP + 1))
check("a sign-in body over 64 KiB is a 413 and nothing is sent", st == 413 and len(seen) == n, (st, len(seen) - n))
st, hs, bd, got = call("POST", "/app-signin/google", body=b"x" * AP.POST_BODY_CAP)
check("a body of exactly 64 KiB goes through whole", st == 200 and got and len(got[0]["body"]) == AP.POST_BODY_CAP, st)

# ---------------------------------------------------------------- the limit
reset_limits()
codes = [call("POST", "/app-signin/nonce", body=b"{}")[0] for _ in range(11)]
n = len(seen)
check("the 11th nonce call of an address in a minute is the first 429, the ten before it were sent", codes == [200] * 10 + [429] and sum(1 for x in seen[-10:] if x["path"] == "/app-signin/nonce") == 10, codes)
st, hs, bd = asgi("POST", "/app-signin/nonce", body=b"{}")
check("a limited call carries Retry-After, is not cached and is not sent", st == 429 and header(hs, "retry-after") and int(header(hs, "retry-after")) >= 1 and header(hs, "cache-control") == "no-store" and len(seen) == n, (st, hs))
st, hs, bd, got = call("POST", "/app-signin/nonce", body=b"{}", client="203.0.113.77")
check("another address is not held up by it", st == 200 and len(got) == 1, st)
st, hs, bd, got = call("POST", "/app-signin/google", body=b"{}")
check("google has a limit of its own: it still answers while nonce is spent", st == 200, st)
codes = [call("POST", "/app-signin/google", body=b"{}")[0] for _ in range(10)]
check("the 11th google call is a 429 too", codes[-1] == 429 and codes[:8] == [200] * 8, codes)
reset_limits()
codes = [call("GET", "/app-update/latest" if i % 2 else "/app-update/apk")[0] for i in range(31)]
check("update calls (check and file together) stop at the 31st in a minute", codes == [200] * 30 + [429], codes)
reset_limits()
codes = [call("GET", "/app-signin/signout")[0] for _ in range(15)]
check("signout is not limited", codes == [200] * 15, codes)
reset_limits()
n = len(seen)
for _ in range(15):
    asgi("GET", "/app-signin/verify")
    asgi("POST", "/app-signin/other", body=b"{}")
st, hs, bd, got = call("POST", "/app-signin/nonce", body=b"{}")
check("404 calls count against nothing", st == 200 and len(got) == 1, st)

# ---------------------------------------------------------------- signout also ends the board's own session
reset_limits()
from stackshot.web import kept_rows as _kept
for who in (ADA, "bo@example.invalid"):
    _kept.put(who, "barn", "en 11", "as-read", {"v": 0})
mine_rows, other_rows = _kept._path(ADA, "barn", "en 11"), _kept._path("bo@example.invalid", "barn", "en 11")
check("two accounts have rows kept before the sign-out", mine_rows.is_file() and other_rows.is_file(), (mine_rows.is_file(), other_rows.is_file()))
st, hs, bd, got = call("GET", "/app-signin/signout", headers=(("cookie", f"{_signin._UI_COOKIE}={SESSION}; __Host-sala_app=old"), ("sec-fetch-mode", "navigate"), ("sec-fetch-dest", "document")))
cs = cookies(hs)
mine = [c for c in cs if c.startswith(_signin._UI_COOKIE + "=")]
check("signout: the listener's own cookie line passes and the board's session cookie is deleted once", SIGNOUT_COOKIE in cs and len(mine) == 1 and ("Max-Age=0" in mine[0] or "expires" in mine[0].lower()) and SESSION not in mine[0], cs)
check("signout of a page-opening, signed-in caller is never renewed with a fresh session", not any(c.startswith(_signin._UI_COOKIE + "=") and "Max-Age=0" not in c and "1970" not in c for c in cs), cs)
check("the signed-in caller's session never goes to the listener", "cookie" not in got[0]["headers"] and SESSION not in json.dumps(got[0]["headers"]), got[0]["headers"].keys())
check("the app's sign-out deletes the signed-out account's kept rows and no other's", not mine_rows.exists() and other_rows.is_file(), (mine_rows.exists(), other_rows.exists()))
st, hs, bd, got = call("GET", "/app-update/latest", headers=(("cookie", f"{_signin._UI_COOKIE}={SESSION}"),))
check("a signed-in caller's update check carries no board session cookie either way", st == 200 and not [c for c in cookies(hs) if c.startswith(_signin._UI_COOKIE + "=")], cookies(hs))

reset_limits()
own = (("cookie", f"{_signin._UI_COOKIE}={SESSION}"),)
for method in ("GET", "HEAD"):
    for label, more in (("another site's link", (("sec-fetch-site", "cross-site"), ("sec-fetch-dest", "document"))), ("a sister origin's link", (("sec-fetch-site", "same-site"), ("sec-fetch-dest", "document"))),
                        ("another site's image", (("sec-fetch-site", "cross-site"), ("sec-fetch-dest", "image"))), ("a frame of this origin", (("sec-fetch-site", "same-origin"), ("sec-fetch-dest", "iframe")))):
        st, hs, bd, got = call(method, "/app-signin/signout", headers=own + more)
        check(f"{method} signout from {label}: 403, no cookie touched, nothing sent", st == 403 and not cookies(hs) and not got, (st, cookies(hs), len(got)))
    for label, more in (("the app's menu link", (("sec-fetch-site", "same-origin"), ("sec-fetch-dest", "document"))), ("a typed address", (("sec-fetch-site", "none"), ("sec-fetch-dest", "document"))), ("a client that says nothing", ())):
        st, hs, bd, got = call(method, "/app-signin/signout", headers=own + more)
        check(f"{method} signout from {label} signs out", st == 200 and len(got) == 1 and any(c.startswith(_signin._UI_COOKIE + "=") for c in cookies(hs)), (st, cookies(hs), len(got)))

# ---------------------------------------------------------------- the app link's landing page: answered here, to anybody, and only at its exact address
DONE = "/app-signin/done"
n = len(seen)
for sign, hdrs in (("signed out", SIGNED_OUT_PAGE), ("signed in", SIGNED_OUT_PAGE + (("cookie", f"{_signin._UI_COOKIE}={SESSION}"),))):
    st, hs, bd = asgi("GET", DONE, headers=hdrs)
    check(f"{sign}: GET {DONE} is 200, no redirect, no cookie", st == 200 and header(hs, "location") is None and not cookies(hs), (st, hs))
    check(f"{sign}: {DONE} is HTML, no-store, no referrer, nothing may load", header(hs, "content-type").startswith("text/html") and header(hs, "cache-control") == "no-store"
          and header(hs, "referrer-policy") == "no-referrer" and "default-src 'none'" in str(hs), hs)
    rest = re.sub(rb'<link rel="icon" href="/favicon\.svg\?v=[0-9a-f]+" type="image/svg\+xml">', b"", bd, count=1)      # the site's icon, the one address a page of the site holds (web/page_title.py)
    check(f"{sign}: {DONE} holds no script, link or address but the site's icon", rest != bd and not re.search(rb"(?i)<script|<a[ >]|<link|<img|<iframe|src=|href=|https?:", rest) and b"start the sign-in again" in bd, bd)
check("HEAD of the landing page answers 200", asgi("HEAD", DONE, headers=SIGNED_OUT_PAGE)[0] == 200)
check("a query changes nothing on the page", asgi("GET", DONE + "?code=abc", headers=SIGNED_OUT_PAGE)[2] == asgi("GET", DONE, headers=SIGNED_OUT_PAGE)[2])
for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
    st, hs, bd = asgi(method, DONE, headers=SIGNED_OUT_PAGE + (ORIGIN,), body=b"{}")
    check(f"{method} {DONE} is refused", st in (404, 405) and b"start the sign-in again" not in bd, st)
for p in (DONE + "/", DONE + "//", DONE + "/x", DONE + "/..", DONE.upper(), "/App-signin/done", "/app-signin%2Fdone", "/app%2Dsignin/done", "/app-signin/%64one", DONE + "%2e", DONE + "%2F", DONE + "%00", DONE + ";x=1",
          DONE + "%3Fx=1", "/app-signin/./done", "/app-signin//done", "//app-signin/done", "/%2e%2e/app-signin/done", "/main/app-signin/done"):
    st, hs, bd = asgi("GET", p, headers=SIGNED_OUT_PAGE)
    check(f"{p!r} is not the landing page", st != 200 and b"start the sign-in again" not in bd, (st, hs))
check("the landing page sends nothing to the listener", len(seen) == n, seen[n:])

# ---------------------------------------------------------------- off, standby
saved = _cfg.CFG.pop("sala_app")
n = len(seen)
bad = [(m, p, asgi(m, p, headers=(ORIGIN,), body=b"{}" if m == "POST" else b"")[0]) for m, p in EXACT]
check("with no [sala_app] table the landing page is a 404 too", asgi("GET", "/app-signin/done")[0] == 404)
check("with no [sala_app] table all six are a 404 and nothing is sent", all(b[2] == 404 for b in bad) and len(seen) == n, bad)
_cfg.CFG["sala_app"] = saved
reset_limits()
_ro._reload_for_test(True)
try:
    n = len(seen)
    st, hs, bd = asgi("POST", "/app-signin/nonce", body=b"{}")
    check("a POST on a standby copy is refused (503) and not sent", st == 503 and len(seen) == n, st)
finally:
    _ro._reload_for_test(False)

# ---------------------------------------------------------------- the board's own address never takes the families
ba = _webapp.BoardAddress(None, "/main")
check("under a board's own name the two families are no address (the first segment after the name is reserved)", ba._address({"path": "/main/app-signin/nonce", "raw_path": b"/main/app-signin/nonce"}) == ("none", "")
      and ba._address({"path": "/main/app-update/apk", "raw_path": b"/main/app-update/apk"}) == ("none", ""), (ba._address({"path": "/main/app-signin/nonce", "raw_path": b"/main/app-signin/nonce"})))
import stackshot.core.board_names as _bn
check("a board cannot be named like either family", _bn.valid("app-signin") is not None and _bn.valid("app-update") is not None)

# ---------------------------------------------------------------- no secret in the log
log = logbuf.getvalue()
check("the log capture holds no cookie value and no key", not any(s_ in log for s_ in (CK_SALA, CK_OTHER, CK_REQ, KEY, SESSION)), [s_ for s_ in (CK_SALA, CK_OTHER, CK_REQ, KEY, SESSION) if s_ in log])

httpd.shutdown(); httpd.server_close()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
