"""Scenario test for the sala app's two root calls and the page's uploads (web/routes/app_root_calls.py, the upload branch of web/routes/sessions_proxy.py): the real route table, a fake sala
listener with its own certificate authority on 127.0.0.1 (it answers verify and the calls), made-up members, no real network; the 90 MiB runs go through a board process of their own.

Covers:
  * POST /api/call-record and POST /api/push/unsubscribe with the owner's sala cookie reach the listener once, with the table's path, the relay's key, `X-Forwarded-User` of the proven address and
    nothing else of the caller's (no cookie, authorization, Origin, door header, caller's forwarded-user); the body arrives whole; the listener's own answer (200, or 415 for a file that is no zip) comes back;
  * who may call: no cookie 401 (a browser's Accept: text/html too, never a redirect), a cookie sala does not know 401, an address that is no admin 403, the board's own session works too; the listener is not
    sent the call in any of those cases;
  * sala unreachable (a bad status, too slow) is 503 with the unreachable header and Retry-After, never 401, and nothing is sent;
  * Origin: none is accepted on the two calls, the board's own is accepted, a cross-site one and `null` are 403 and sala is not even asked to verify;
  * the list: every other address under /api (lookalikes included) is a 404 with nothing sent; a wrong method is a 405; the two are no address under a board's own name;
  * size: a Content-Length above the cap is 413 and nothing is sent; a body longer than it said is cut (413);
  * /sessions/api/upload (POST and GET) goes through the relay: a 2 MiB body (above the 1 MiB of the rest of /sessions/) arrives whole with the owner's address, the prefix header and the listener's own Origin
    name; a write with no Origin or a cross-site one is 403; over the relay's cap 413; every other body under /sessions/ keeps 1 MiB; with no `[sala_app]` table the upload still goes through;
  * no `[sala_app]` table: the two root calls are 404; a standby copy refuses a POST (503);
  * 90 MiB through a board process of its own, once as the call record and once as the page's attachment: same bytes, 200, the process's memory grows by under 64 MiB;
  * the log capture holds no cookie value and no key.

    tests/run-suite app_root_calls        -> exit 0 / 1"""
import asyncio, datetime, hashlib, http.server, io, json, logging, os, pathlib, re, secrets, socket, ssl, struct, subprocess, sys, threading, time
from urllib.parse import unquote

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
CHUNK = 65536
SIZE_MIB = 90
ZIP_HEAD = b"PK\x03\x04"
NAME = "sala.example.test"
BOARD = "https://board.example.invalid"
BOARD_HOST = "board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"


def counter_chunks(n_bytes):
    """The test body: a zip's first four bytes, then 64 KiB blocks, each the block's number repeated. Made as it is read, never stored."""
    yield ZIP_HEAD + b"\0" * (CHUNK - 4)
    for k in range(1, n_bytes // CHUNK):
        yield struct.pack(">Q", k) * (CHUNK // 8)


def counter_sha(n_bytes):
    h = hashlib.sha256()
    for c in counter_chunks(n_bytes):
        h.update(c)
    return h.hexdigest()


def rss_kib(pid):
    with open(f"/proc/{pid}/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    return 0


def _board_patches():
    from stackshot.web.auth import signin as _signin
    _signin._ui_client_id = lambda: "test-client"
    import _env
    _env.sign_in("google")


# ---------------------------------------------------------------- modes this file has when it is started by itself (the board process under test, the client of the 90 MiB runs)
if len(sys.argv) > 1 and sys.argv[1] == "--serve":
    sys.path.insert(0, STACK)
    import uvicorn
    from stackshot.web import server
    _board_patches()
    uvicorn.run(server.mcp.http_app(), host="127.0.0.1", port=int(sys.argv[2]), log_level="warning", access_log=False)
    sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--client":
    import httpx
    url, size, ca, cookie, origin = sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5], sys.argv[6]
    hdrs = {"cookie": "__Host-sala_app=" + cookie, "content-length": str(size), "content-type": "application/zip"}
    if origin != "-":
        hdrs["origin"] = origin
    t0 = time.monotonic()
    with httpx.Client(trust_env=False, timeout=httpx.Timeout(120.0)) as c:
        r = c.post(url, headers=hdrs, content=counter_chunks(size))
    print(json.dumps({"status": r.status_code, "body": r.text[:300], "seconds": time.monotonic() - t0}))
    sys.exit(0)

import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-root-calls-"); T = pathlib.Path(tmp)
KEY = secrets.token_hex(24)
CK_OWNER, CK_MEMBER, CK_UNKNOWN, CK_DOWN, CK_SLOW, CK_PERF = ("COOKIE-SENTINEL-" + secrets.token_hex(6) for _ in range(6))
CK_REQ = "COOKIE-SENTINEL-" + secrets.token_hex(6)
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

seen = []          # one dict per call the listener got (verify calls apart)
verifies = []
SALA = {CK_OWNER: ADA, CK_MEMBER: BEA, CK_PERF: ADA}
MODE = {"status": 0, "delay": 0.0}


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _verify(self):
        raw = self.headers.get("cookie") or ""
        verifies.append(raw)
        value = raw.split("=", 1)[1] if raw.startswith("__Host-sala_app=") else ""
        if MODE["delay"]:
            time.sleep(MODE["delay"])
        email = SALA.get(value)
        code = MODE["status"] or (200 if email else 401)
        if self.headers.get("x-stackshot-proxy-key") != KEY:      # the real door in front of sala answers an empty 401 to a call without its key
            code = 401
        self.send_response(code); self.send_header("Content-Length", "0")
        if code == 200:
            self.send_header("X-Auth-Request-Email", email or "")
        self.end_headers()

    def _go(self):
        path = self.path.split("?", 1)[0]
        if path == "/app-signin/verify":
            return self._verify()
        n = int(self.headers.get("content-length") or 0)
        h, got, head = hashlib.sha256(), 0, b""
        rec = {"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "n": 0, "sha": "", "done": False, "forwarded": self.headers.get_all("x-forwarded-for", [])}
        seen.append(rec)
        while got < n:
            part = self.rfile.read(min(1 << 20, n - got))
            if not part:
                return
            if len(head) < 4:
                head += part[:4]
            h.update(part); got += len(part); rec["n"] = got
        rec["sha"], rec["done"] = h.hexdigest(), True
        if path == "/api/call-record" and n and head[:4] != ZIP_HEAD:
            out, code = b'{"error":"not a zip"}', 415
        else:
            out, code = json.dumps({"ok": True, "name": "x", "n": got}).encode(), 200
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out)))
        self.send_header("Set-Cookie", f"up={CK_REQ}; Path=/"); self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(out)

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

# ---------------------------------------------------------------- the board's config: two members (ada runs the board), the sign-in on (ui_open false); the tables come from CFG, and from a file for the board process
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "perf.toml").write_text(toml + f'\n[sessions_proxy]\nurl = "https://127.0.0.1:{PORT}"\nhost = "{NAME}"\nkey_file = "{KEYF}"\n\n[sala_app]\n', encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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
from stackshot.web import app as _webapp
from stackshot.web import sala_owner as _owner
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import app_root_calls as RC

_board_patches()
CAP = 5000
_cfg.CFG["sessions_proxy"] = {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}
_cfg.CFG["sala_app"] = {"max_body_bytes": CAP}
SESSION = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
app = server.mcp.http_app()


def asgi(method, raw_path, headers=(), body=b"", client="203.0.113.9"):
    """One request as a server hands it to the app. -> (status, [(name, value)], body)"""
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


def header(headers, name):
    return next((v for k, v in headers if k.lower() == name), None)


def call(method, path, cookie=None, headers=(), body=b""):
    n, v = len(seen), len(verifies)
    hs = list(headers) + ([("cookie", f"__Host-sala_app={cookie}")] if cookie else [])
    st, rh, bd = asgi(method, path, headers=hs, body=body)
    time.sleep(0.05)
    return st, rh, bd, seen[n:], verifies[v:]


ORIGIN = ("origin", BOARD)
PAGE = (("accept", "text/html"), ("sec-fetch-mode", "navigate"))
ZIP = ZIP_HEAD + b"call record " * 40
CALLS = [("/api/call-record", ZIP), ("/api/push/unsubscribe", b'{"endpoint":"x"}')]
check("the test config reads as on", RC._conf.settings().enabled, RC._conf.settings())

# ---------------------------------------------------------------- the owner
for path, body in CALLS:
    st, hs, bd, got, ver = call("POST", path, CK_OWNER, body=body, headers=(("content-type", "application/zip"), ("authorization", f"Bearer {CK_REQ}"), ("x-sala-door", "caller-door"),
                                                                           ("x-stackshot-proxy-key", "caller-key"), ("x-forwarded-user", "someone@example.invalid"), ("user-agent", "sala-app/1")))
    g = got[0] if got else {"headers": {}, "path": None, "n": -1, "sha": ""}
    h = g["headers"]
    check(f"{path}: the owner's call (no Origin) reaches the listener once, with its own path and the whole body", st == 200 and len(got) == 1 and g["path"] == path and g["n"] == len(body)
          and g["sha"] == hashlib.sha256(body).hexdigest(), (st, [(x["method"], x["path"], x["n"]) for x in got]))
    check(f"{path}: the key is the relay's, the owner's address is the forwarded-user, the host is the certificate's name", h.get("x-stackshot-proxy-key") == KEY and h.get("x-forwarded-user") == ADA and h.get("host") == NAME, h)
    check(f"{path}: no cookie, authorization, Origin or door header goes on; the content type and user agent do", not ({"cookie", "authorization", "origin", "x-sala-door"} & set(h)) and h.get("user-agent") == "sala-app/1"
          and h.get("content-type") == "application/zip", sorted(h))
    check(f"{path}: the listener's cookie is not passed on and its answer arrives", header(hs, "set-cookie") is None and json.loads(bd).get("ok") is True, (hs, bd))
    check(f"{path}: sala was asked about the cookie, and the cookie went to sala alone", len(ver) <= 1 and all(v == f"__Host-sala_app={CK_OWNER}" for v in ver), ver)
    st, hs, bd, got, _ = call("POST", path, CK_OWNER, body=body, headers=(ORIGIN,))
    check(f"{path}: the board's own Origin is accepted", st == 200 and len(got) == 1 and "origin" not in got[0]["headers"], (st, bd[:80]))
    st, hs, bd, got, ver = call("POST", path, None, body=body, headers=(("cookie", f"{_signin._UI_COOKIE}={SESSION}"),))
    check(f"{path}: the board's own sign-in proves the owner too (sala is not asked)", st == 200 and len(got) == 1 and got[0]["headers"].get("x-forwarded-user") == ADA and not ver, (st, ver))
# the listener is told where the call came from: the connection's address, never what the caller wrote
for path, body in CALLS + [("/sessions/api/upload", ZIP)]:
    st, hs, bd, got, _ = call("POST", path, CK_OWNER, body=body, headers=(ORIGIN, ("x-forwarded-for", "198.51.100.1"), ("x-forwarded-for", "198.51.100.2")))
    check(f"{path}: the caller's address is the forwarded-for, a forged one does not go on", st == 200 and len(got) == 1 and got[0]["forwarded"] == ["203.0.113.9"], (st, got and got[0].get("forwarded")))
st, hs, bd, got, _ = call("POST", "/api/call-record", CK_OWNER, body=b"not a zip at all", headers=())
check("the listener's own 415 for a file that is no zip comes back as it is", st == 415 and len(got) == 1, (st, bd))

# ---------------------------------------------------------------- who may not
for path, body in CALLS:
    for label, cookie, extra, want in (("no cookie", None, (), 401), ("no cookie, a browser's page request", None, PAGE, 401), ("a cookie sala does not know", CK_UNKNOWN, (), 401),
                                      ("an address that is no admin", CK_MEMBER, (), 403), ("a cookie no sign-in can be", "a b", (), 401)):
        st, hs, bd, got, _ = call("POST", path, cookie, headers=extra, body=body)
        check(f"{path}: {label} is {want}, never the sign-in page, and nothing is sent", st == want and header(hs, "location") is None and not got, (st, header(hs, "location"), len(got)))
    st, hs, bd, got, _ = call("POST", path, CK_UNKNOWN, headers=(ORIGIN,), body=body)
    check(f"{path}: an unsigned call with the board's Origin is 401", st == 401 and not got, st)

# ---------------------------------------------------------------- Origin
for path, body in CALLS:
    for label, origin in (("a cross-site Origin", "https://evil.example.invalid"), ("Origin null", "null"), ("a lookalike host", "https://board.example.invalid.evil.example")):
        st, hs, bd, got, ver = call("POST", path, CK_OWNER, headers=(("origin", origin),), body=body)
        check(f"{path}: {label} is 403, sala is not asked and nothing is sent", st == 403 and not got and not ver, (st, len(got), len(ver)))

# ---------------------------------------------------------------- sala unreachable: 503, never 401
for label, mode, cookie in (("a bad status", {"status": 500, "delay": 0.0}, CK_DOWN), ("a verify slower than the wait", {"status": 0, "delay": 3.6}, CK_SLOW)):
    SALA[cookie] = ADA
    MODE.update(mode)
    try:
        st, hs, bd, got, _ = call("POST", "/api/call-record", cookie, body=ZIP)
    finally:
        MODE.update({"status": 0, "delay": 0.0})
    check(f"sala unreachable ({label}): 503 with the unreachable header and Retry-After, never 401, nothing sent", st == 503 and header(hs, "x-stackshot-upstream") == "sala-unreachable" and header(hs, "retry-after") and not got, (st, hs))
time.sleep(0.5)
st, hs, bd, got, _ = call("POST", "/api/call-record", CK_DOWN, body=ZIP)
check("after sala is back the same cookie is an owner again (a failure is not kept)", st == 200 and len(got) == 1, st)

# ---------------------------------------------------------------- the list
for method, path in (("POST", "/api/other"), ("POST", "/api"), ("POST", "/api/"), ("POST", "/api/call-record/"), ("POST", "/api/call-record/x"), ("POST", "/api/CALL-record"), ("POST", "/api/call-record%2Fx"),
                     ("POST", "/api/call%2Drecord"), ("POST", "/api//call-record"), ("POST", "/API/call-record"), ("POST", "/api/call-record;x"), ("POST", "/api/push/unsubscribe/"), ("POST", "/api/push"),
                     ("POST", "/api/upload"), ("POST", "/api/../api/call-record"), ("GET", "/api/other"), ("GET", "/api"), ("GET", "/api/x/y")):
    for cookie in (CK_OWNER, None):
        st, hs, bd, got, ver = call(method, path, cookie, headers=(ORIGIN,), body=b"x" if method == "POST" else b"")
        check(f"{method} {path} ({'owner' if cookie else 'unsigned'}) is a 404 and nothing is sent", (st == 404 or (st == 405 and path == "/API/call-record")) and not got and not ver, (st, len(got)))      # another case of the family falls to the page routes, which take no POST
for path, _ in CALLS:
    for method in ("GET", "HEAD"):
        st, hs, bd, got, _ = call(method, path, CK_OWNER)
        check(f"{method} {path} is a 405 with Allow: POST and nothing is sent", st == 405 and header(hs, "allow") == "POST" and not got, (st, header(hs, "allow")))
ba = _webapp.BoardAddress(None, "/main")
check("under a board's own name /api is no address (the first segment after the name is reserved)", all(ba._address({"path": f"/main{p}", "raw_path": f"/main{p}".encode()}) == ("none", "") for p, _ in CALLS))
import stackshot.core.board_names as _bn
check("a board cannot be named api", _bn.valid("api") is not None)

# ---------------------------------------------------------------- size
st, hs, bd, got, _ = call("POST", "/api/call-record", CK_OWNER, body=ZIP_HEAD + b"y" * 100, headers=(("content-length", str(CAP + 1)),))
check("a Content-Length above the cap is 413 and nothing is sent", st == 413 and not got, (st, len(got)))
st, hs, bd, got, _ = call("POST", "/api/call-record", CK_OWNER, body=ZIP_HEAD + b"y" * (CAP + 1000), headers=(("content-length", "3000"),))
check("a body longer than it said is cut: 413, and the listener did not get all of it", st == 413 and all(not g["done"] or g["n"] <= 3000 for g in got), (st, [(g["n"], g["done"]) for g in got]))
st, hs, bd, got, _ = call("POST", "/api/call-record", CK_OWNER, body=ZIP_HEAD + b"y" * (CAP - 100))
check("a body under the cap passes", st == 200 and len(got) == 1 and got[0]["n"] == CAP - 96, (st, [g["n"] for g in got]))

# ---------------------------------------------------------------- off, standby
saved = _cfg.CFG.pop("sala_app")
_owner._cache.clear()
n = len(seen)
bad = [(p, call("POST", p, CK_OWNER, body=b)[0]) for p, b in CALLS]
check("with no [sala_app] table both root calls are a 404 and nothing is sent", all(s_ == 404 for _, s_ in bad) and len(seen) == n, bad)
_cfg.CFG["sala_app"] = {"max_body_bytes": CAP}
_orig_ro = _ro.is_read_only; _ro.is_read_only = lambda: True
try:
    n = len(seen)
    r = [call("POST", p, CK_OWNER, body=b)[0] for p, b in CALLS] + [call("POST", "/sessions/api/upload", CK_OWNER, headers=(ORIGIN,), body=b"x")[0]]
    check("a POST on a standby copy is 503 and not sent (the two calls and the upload)", r == [503, 503, 503] and len(seen) == n, (r, len(seen) - n))
finally:
    _ro.is_read_only = _orig_ro

# ---------------------------------------------------------------- the page's upload
_cfg.CFG["sala_app"] = {"max_body_bytes": 4_000_000}
two_mib = ZIP_HEAD + b"\x01" * (2 * 1024 * 1024)
want = hashlib.sha256(two_mib).hexdigest()
st, hs, bd, got, _ = call("POST", "/sessions/api/upload", CK_OWNER, body=two_mib, headers=(ORIGIN, ("content-type", "multipart/form-data; boundary=x")))
g = got[0] if got else {"headers": {}, "path": None, "n": -1, "sha": ""}
check("POST /sessions/api/upload of 2 MiB (above the 1 MiB of the rest) arrives whole, as /api/upload", st == 200 and len(got) == 1 and g["path"] == "/api/upload" and g["n"] == len(two_mib) and g["sha"] == want, (st, g["path"], g["n"]))
h = g["headers"]
check("the upload carries the key, the owner's address, the prefix header and the listener's own name as Origin; no cookie", h.get("x-stackshot-proxy-key") == KEY and h.get("x-forwarded-user") == ADA and h.get("x-forwarded-prefix") == "/sessions"
      and h.get("origin") == f"https://{NAME}" and "cookie" not in h and h.get("host") == NAME, h)
st, hs, bd, got, _ = call("GET", "/sessions/api/upload?name=a%20b", CK_OWNER)
check("GET /sessions/api/upload reaches /api/upload with its query", st == 200 and len(got) == 1 and got[0]["method"] == "GET" and got[0]["path"] == "/api/upload?name=a%20b", (st, [x["path"] for x in got]))
for label, hdrs, want_st in (("no Origin", (), 403), ("a cross-site Origin", (("origin", "https://evil.example.invalid"),), 403)):
    st, hs, bd, got, _ = call("POST", "/sessions/api/upload", CK_OWNER, body=b"x", headers=hdrs)
    check(f"the upload keeps the sessions rule: {label} is {want_st} and nothing is sent", st == want_st and not got, (st, len(got)))
st, hs, bd, got, _ = call("POST", "/sessions/api/upload", CK_OWNER, body=b"x", headers=(ORIGIN, ("content-length", "4000001")))
check("an upload above the relay's cap is 413 and nothing is sent", st == 413 and not got, (st, len(got)))
st, hs, bd, got, _ = call("POST", "/sessions/api/upload", CK_MEMBER, body=b"x", headers=(ORIGIN,))
check("a non-owner's upload is 403, an unsigned one 401, and nothing is sent", st == 403 and not got and call("POST", "/sessions/api/upload", None, body=b"x", headers=(ORIGIN, ("sec-fetch-mode", "cors")))[0] == 401, st)
for path in ("/sessions/api/send", "/sessions/api/upload/", "/sessions/api/upload2", "/sessions/api/uploads"):
    st, hs, bd, got, _ = call("POST", path, CK_OWNER, body=two_mib, headers=(ORIGIN,))
    check(f"{path}: any other body under /sessions/ keeps the 1 MiB cap (413, nothing sent)", st == 413 and not got, (st, len(got)))
saved = _cfg.CFG.pop("sala_app")
st, hs, bd, got, _ = call("POST", "/sessions/api/upload", None, body=two_mib, headers=(ORIGIN, ("cookie", f"{_signin._UI_COOKIE}={SESSION}")))      # the sala cookie is read only with the table on: the board's own sign-in here
check("with no [sala_app] table the upload still goes through the relay (2 MiB, the default limits)", st == 200 and len(got) == 1 and got[0]["sha"] == want, (st, [g_["n"] for g_ in got]))
_cfg.CFG["sala_app"] = saved

# ---------------------------------------------------------------- 90 MiB through a board process of its own
size = SIZE_MIB * 1024 * 1024
expect = counter_sha(size)
with socket.socket() as sk:
    sk.bind(("127.0.0.1", 0)); BPORT = sk.getsockname()[1]
errf = open(T / "board.err", "wb")
env = dict(os.environ, STACKSHOT_CONFIG=str(T / "perf.toml"), SSL_CERT_FILE=str(T / "ca.pem"))
board = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve", str(BPORT)], env=env, stdout=errf, stderr=errf, cwd=tmp)
board_url = f"http://127.0.0.1:{BPORT}"
import httpx
try:
    end = time.time() + 90
    while time.time() < end:
        try:
            if httpx.get(f"{board_url}/healthz", timeout=2).status_code == 200:
                break
        except Exception:
            time.sleep(0.3)
    else:
        raise SystemExit("the test board process did not start")
    for _ in range(3):      # warm up: imports, the TLS context, the connection code
        httpx.post(f"{board_url}/api/push/unsubscribe", content=b"warm" * 1000, headers={"cookie": f"__Host-sala_app={CK_PERF}"})
        httpx.post(f"{board_url}/sessions/api/upload", content=b"warm" * 1000, headers={"cookie": f"__Host-sala_app={CK_PERF}", "origin": board_url})
    idle = rss_kib(board.pid)

    def watched(path, origin):
        peak, stop = [0], threading.Event()

        def rss():
            while not stop.is_set():
                peak[0] = max(peak[0], rss_kib(board.pid)); time.sleep(0.02)
        th = threading.Thread(target=rss); th.start()
        n0 = len(seen)
        try:
            p = subprocess.run([sys.executable, os.path.abspath(__file__), "--client", board_url + path, str(size), str(T / "ca.pem"), CK_PERF, origin], capture_output=True, text=True, timeout=300)
        finally:
            stop.set(); th.join()
        deadline = time.time() + 30
        while time.time() < deadline and not (len(seen) > n0 and seen[-1]["done"]):
            time.sleep(0.1)
        return json.loads(p.stdout.strip().splitlines()[-1]), (peak[0] - idle) / 1024, seen[-1] if len(seen) > n0 else {}

    for label, path, origin, upstream in (("the call record", "/api/call-record", "-", "/api/call-record"), ("the page's attachment", "/sessions/api/upload", board_url, "/api/upload")):
        res, growth, last = watched(path, origin)
        check(f"90 MiB as {label}: 200, and the listener got {size} bytes with the sha the client made, at {upstream}", res["status"] == 200 and last.get("n") == size and last.get("sha") == expect and last.get("path") == upstream, (res, last.get("n"), last.get("path")))
        check(f"90 MiB as {label}: the board process's memory grows by under 64 MiB", growth < 64, growth)
        print(f"perf: {label}: idle {idle / 1024:.1f} MiB, peak growth {growth:.1f} MiB, {size / res['seconds'] / 1e6:.0f} MB/s", flush=True)
finally:
    board.terminate()
    try:
        board.wait(15)
    except subprocess.TimeoutExpired:
        board.kill(); board.wait()
    errf.close()

# ---------------------------------------------------------------- no secret in the log
log = logbuf.getvalue() + (T / "board.err").read_text(errors="replace")
secrets_ = (CK_OWNER, CK_MEMBER, CK_UNKNOWN, CK_DOWN, CK_SLOW, CK_PERF, CK_REQ, KEY, SESSION)
check("the log capture holds no cookie value and no key", not any(s_ in log for s_ in secrets_), [s_[:12] for s_ in secrets_ if s_ in log])

httpd.shutdown(); httpd.server_close()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
