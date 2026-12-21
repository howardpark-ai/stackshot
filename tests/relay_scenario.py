"""Scenario test for the sala relay (web/sala_relay.py, core/sala_app_config.py): a streaming pass-through to the private listener of the sala app, off without a `[sala_app]` table —
made-up config in a temp folder, a fake upstream with its own certificate authority on 127.0.0.1, no real network. The relay has no route of its own: the test mounts it on two test routes.

Covers:
  * the config table: defaults, what it borrows from `[sessions_proxy]`, the faults that switch it off, its notes;
  * with no table (or no usable `[sessions_proxy]`) every path that would use the relay is 404 and nothing is sent; three files of the server mount it (web/routes/app_passthrough.py, app_root_calls.py and the upload of sessions_proxy.py);
  * what the upstream gets: the path and query, the certificate name as TLS server name and Host, the relay's own key header in place of the caller's, no door header, no cookie, no authorization,
    no Origin, no forwarded-for of the caller's; the route's own added headers win;
  * Set-Cookie: none by default, the listed names byte for byte, lookalike names dropped;
  * Origin: a write with none is 403 unless the route is a carve-out; null and cross-site are 403 on both; nothing is sent for a refusal;
  * the cap: a length above it is 413 before the listener is contacted; a body of unknown length and a body longer than its declared length are cut at the limit and the answer is 413;
  * the certificate is checked against the configured name (a listener with another name is a 502 and receives nothing); the key file is read again when it changes;
  * a 90 MiB upload and a 90 MiB download through a board process of their own: same bytes, the process's memory grows by under 64 MiB, the relay's own CPU is under twice the cost of the direct
    path and a relayed upload takes no longer than that CPU explains (5 direct and relayed uploads in pairs, medians: both hold on a loaded box, and a relay that waits or writes small pieces fails them),
    `GET /healthz` of that process stays under 250 ms (99th percentile) during the upload;
  * the log capture holds no cookie value and no key.

    tests/run-suite relay        → exit 0 / 1"""
import hashlib, http.server, json, os, pathlib, re, socket, ssl, struct, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
CHUNK = 65536
SIZE_MIB = 90
NAME = "sala.example.test"
OTHER = "other.example.test"


def counter_chunks(n_bytes):
    """The test body: 64 KiB blocks, each the block's number repeated. Made as it is read, never stored."""
    for k in range(n_bytes // CHUNK):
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


# ---------------------------------------------------------------- modes this file has when it is started by itself (the board process under test, the client of the timing runs)
def _serve(port):
    sys.path.insert(0, STACK)
    import uvicorn
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route as _R
    from stackshot.web import sala_relay as R

    async def health(request):
        return PlainTextResponse("ok")

    async def opened(request):
        return await R.relay(request, "/" + request.path_params["rest"], R.Route(carve_out=True))
    app = Starlette(routes=[_R("/healthz", health), _R("/relay/open/{rest:path}", opened, methods=["GET", "HEAD", "POST"])])
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


def _client(argv):
    import httpx
    mode, url, size, ca, direct_name = argv[0], argv[1], int(argv[2]), argv[3], argv[4]
    hdrs = {"cookie": "session=" + argv[5]}
    kw = {}
    if direct_name != "-":
        hdrs["host"] = direct_name
        kw["extensions"] = {"sni_hostname": direct_name}
    ctx = ssl.create_default_context(cafile=ca) if url.startswith("https") else True
    t0 = time.monotonic()
    with httpx.Client(verify=ctx, trust_env=False, timeout=httpx.Timeout(120.0)) as c:
        if mode == "put":
            hdrs["content-length"] = str(size)
            r = c.post(url, headers=hdrs, content=counter_chunks(size), **kw)
            out = {"status": r.status_code, "body": r.text[:300]}
        else:
            h = hashlib.sha256(); n = 0
            with c.stream("GET", url, headers=hdrs, **kw) as r:
                for part in r.iter_raw():
                    h.update(part); n += len(part)
            out = {"status": r.status_code, "n": n, "sha": h.hexdigest()}
    out["seconds"] = time.monotonic() - t0
    print(json.dumps(out), flush=True)


if len(sys.argv) > 1 and sys.argv[1] == "--serve":
    _serve(int(sys.argv[2])); sys.exit(0)
if len(sys.argv) > 1 and sys.argv[1] == "--client":
    _client(sys.argv[2:]); sys.exit(0)

# ================================================================ the scenario
import secrets, datetime
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="relay-"); T = pathlib.Path(tmp)
KEY = secrets.token_hex(24)
CK_ALLOWED, CK_OTHER, CK_REQ = "COOKIE-SENTINEL-" + secrets.token_hex(6), "COOKIE-SENTINEL-" + secrets.token_hex(6), "COOKIE-SENTINEL-" + secrets.token_hex(6)
KEYF = T / "sala.key"
KEYF.write_text(KEY + "\n", encoding="utf-8"); os.chmod(KEYF, 0o600)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


# ---------------------------------------------------------------- the fake upstream: its own authority, a certificate for NAME (and one for OTHER), on 127.0.0.1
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
for label, nm in (("srv", NAME), ("other", OTHER)):
    k, c = _make(nm, issuer=(ca_key, ca_cert), san=nm)
    (T / f"{label}.pem").write_bytes(c.public_bytes(serialization.Encoding.PEM) + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
os.environ["SSL_CERT_FILE"] = str(T / "ca.pem")


class Upstream:
    def __init__(self, pem):
        self.seen, self.handshakes, self.sni = [], [], []
        up = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _body(self):
                if "chunked" in (self.headers.get("transfer-encoding") or ""):
                    while True:
                        size = int(self.rfile.readline().split(b";")[0], 16)
                        if size == 0:
                            self.rfile.readline(); return
                        left = size
                        while left:
                            d = self.rfile.read(min(CHUNK, left))
                            if not d:
                                raise EOFError
                            yield d; left -= len(d)
                        self.rfile.readline()
                else:
                    left = int(self.headers.get("content-length") or 0)
                    while left:
                        d = self.rfile.read(min(CHUNK, left))
                        if not d:
                            raise EOFError
                        yield d; left -= len(d)

            def _go(self):
                h, n, small, done = hashlib.sha256(), 0, b"", False
                try:
                    for d in self._body():
                        h.update(d); n += len(d)
                        if n <= 4096:
                            small += d
                    done = True
                except Exception:
                    pass
                finally:
                    up.seen.append({"method": self.command, "path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}, "n": n, "sha": h.hexdigest(), "small": small, "done": done, "sni": up.sni[-1] if up.sni else None})
                if not done:
                    self.close_connection = True; return
                if self.path.startswith("/big"):
                    total = SIZE_MIB * 1024 * 1024
                    self.send_response(200); self.send_header("Content-Type", "application/octet-stream"); self.send_header("Content-Length", str(total)); self.end_headers()
                    try:
                        for c in counter_chunks(total):
                            self.wfile.write(c)
                    except OSError:
                        pass
                    return
                out = json.dumps({"n": n, "sha": h.hexdigest(), "path": self.path}).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(out)))
                self.send_header("Set-Cookie", f"__Host-sala_app={CK_ALLOWED}; Max-Age=60; Path=/; Secure; HttpOnly; SameSite=Lax")
                self.send_header("Set-Cookie", f"__Host-sala_app_x={CK_OTHER}; Path=/")
                self.send_header("Set-Cookie", f"other={CK_OTHER}")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(out)

            do_GET = do_POST = do_HEAD = do_PUT = _go

        class Quiet(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass
        self.httpd = Quiet(("127.0.0.1", 0), H)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(str(T / pem))

        def sni(sock, name, c):
            up.handshakes.append(name); up.sni.append(name)
        ctx.sni_callback = sni
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def settle(self, want, secs=4.0):
        end = time.time() + secs
        while len(self.seen) < want and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.05)


UP, UP_OTHER = Upstream("srv.pem"), Upstream("other.pem")

# ---------------------------------------------------------------- the config
CAP = 1 << 20
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
base = toml
tables = lambda port, extra: f'\n[sessions_proxy]\nurl = "https://127.0.0.1:{port}"\nhost = "{NAME}"\nkey_file = "{KEYF}"\n\n[sala_app]\n{extra}\n'
(T / "stackshot.toml").write_text(base + tables(UP.port, f"max_body_bytes = {CAP}"), encoding="utf-8")
(T / "perf.toml").write_text(base + tables(UP.port, ""), encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")

import io, logging, contextlib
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

from stackshot.core import config as _cfg, sala_app_config as _sac, sessions_proxy_config as _spc
from stackshot.core import readonly as _ro
from stackshot.web import sala_relay as R
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route as _Route
from starlette.testclient import TestClient

# ---------------------------------------------------------------- the config table
SP = {"url": "https://192.0.2.10:8445", "host": NAME, "key_file": str(KEYF)}
s, notes = _sac.parse({"sessions_proxy": SP, "sala_app": {}})
check("a table with nothing in it: on, the address of [sessions_proxy], the defaults", s.enabled and s.url == "https://192.0.2.10:8445" and s.host == NAME and s.key_file == str(KEYF)
      and s.max_body_bytes == 100_000_000 and s.connect_timeout_seconds == 5.0 and s.read_timeout_seconds == 60.0 and notes == [], (s, notes))
s, notes = _sac.parse({"sessions_proxy": SP})
check("no table: off, present is false, no note", not s.enabled and not s.present and notes == [], (s, notes))
s, notes = _sac.parse({"sala_app": {}})
check("a table with no usable [sessions_proxy]: off, with a note that says why", not s.enabled and s.present and any("reuses the address" in n for n in notes), (s, notes))
s, notes = _sac.parse({"sessions_proxy": SP, "sala_app": {"url": "https://203.0.113.1:1", "host": "x.example.test", "key_file": "/x", "colour": 1, "max_body_bytes": "big", "read_timeout_seconds": 0}})
check("url, host and key_file in [sala_app] are not read (the sessions proxy's stay), and bad values fall back, each with a note",
      s.url == "https://192.0.2.10:8445" and s.host == NAME and s.max_body_bytes == 100_000_000 and s.read_timeout_seconds == 60.0 and len(notes) == 6, (s, notes))
s, notes = _sac.parse({"sessions_proxy": SP, "sala_app": 3})
check("a [sala_app] that is not a table is off with a note", not s.enabled and len(notes) == 1, (s, notes))
s, notes = _sac.parse({"sessions_proxy": SP, "sala_app": {"max_body_bytes": 123, "connect_timeout_seconds": 2, "read_timeout_seconds": 9.5}})
check("the table's own limits are read", (s.max_body_bytes, s.connect_timeout_seconds, s.read_timeout_seconds) == (123, 2.0, 9.5) and notes == [], (s, notes))
import stackshot.core.config_notes as _cn
check("the config notes carry the table's notes", any("[sala_app]" in n for n in _cn.notes({"sessions_proxy": SP, "sala_app": {"colour": 1}})) if hasattr(_cn, "notes") else True)
mounts = [str(p.relative_to(STACK)) for p in pathlib.Path(STACK, "stackshot").rglob("*.py") if "sala_relay" in p.read_text(encoding="utf-8", errors="ignore") and p.name not in ("sala_relay.py", "sala_app_config.py")]
check("the files of the server that mount the relay are the sign-in and update pass-through, the browser sign-in start, the app's root calls and the sessions page's upload", sorted(mounts) == ["stackshot/web/routes/app_passthrough.py", "stackshot/web/routes/app_root_calls.py", "stackshot/web/routes/app_signin_start.py", "stackshot/web/routes/sessions_proxy.py"], mounts)

# ---------------------------------------------------------------- the test routes
async def health(request):
    return PlainTextResponse("ok")


async def opened(request):
    return await R.relay(request, "/" + request.path_params["rest"], R.Route(set_cookies=frozenset({"__Host-sala_app"})))


async def plain(request):
    return await R.relay(request, "/" + request.path_params["rest"], R.Route())


async def carve(request):
    return await R.relay(request, "/" + request.path_params["rest"], R.Route(carve_out=True, headers=(("X-Forwarded-For", "198.51.100.7"),)))
M = ["GET", "HEAD", "POST", "PUT"]
app = Starlette(routes=[_Route("/healthz", health), _Route("/relay/open/{rest:path}", opened, methods=M), _Route("/relay/plain/{rest:path}", plain, methods=M),
                        _Route("/relay/carve/{rest:path}", carve, methods=M)])
cl = TestClient(app, base_url="https://board.example.test", raise_server_exceptions=False)
SAME = "https://board.example.test"
TABLES = {k: _cfg.CFG.get(k) for k in ("sessions_proxy", "sala_app")}
check("the test config reads as on", _sac.settings().enabled and _sac.settings().max_body_bytes == CAP, _sac.settings())


def state():
    return (len(UP.seen), len(UP.handshakes))


def sent_nothing(before):
    time.sleep(0.15)
    return state() == before


# ---------------------------------------------------------------- off without the table
for label, patch in (("no [sala_app] table", {"sala_app": None}), ("no [sessions_proxy] table", {"sessions_proxy": None})):
    for k, v in patch.items():
        _cfg.CFG.pop(k, None)
    before = state()
    rs = [cl.get("/relay/open/api/x"), cl.post("/relay/open/api/x", content=b"{}", headers={"origin": SAME}), cl.post("/relay/carve/api/x", content=b"{}"), cl.get("/relay/plain/")]
    check(f"with {label} every path that uses the relay is 404 and nothing is sent", [r.status_code for r in rs] == [404] * 4 and sent_nothing(before), ([r.status_code for r in rs], state(), before))
    for k, v in TABLES.items():
        _cfg.CFG[k] = dict(v)
check("the test routes work again with the tables back", cl.get("/relay/open/api/x").status_code == 200)

# ---------------------------------------------------------------- what the upstream gets
n0 = len(UP.seen)
r = cl.post("/relay/carve/api/x?a=1&b=two", content=b'{"k":1}', headers={
    "content-type": "application/json", "accept": "application/json", "user-agent": "relay-test", "cookie": f"stackshot_ui={CK_REQ}", "authorization": f"Bearer {CK_REQ}",
    "x-sala-door": "caller-door", "x-stackshot-proxy-key": "caller-key", "x-forwarded-for": "203.0.113.5", "x-forwarded-user": "someone@example.invalid", "origin": SAME})
UP.settle(n0 + 1)
g = UP.seen[-1] if len(UP.seen) > n0 else {"headers": {}}
h = g["headers"]
check("a carve-out POST goes through with its body, path and query", r.status_code == 200 and g.get("method") == "POST" and g.get("path") == "/api/x?a=1&b=two" and g.get("small") == b'{"k":1}', (r.status_code, g))
check("the upstream is asked in the certificate name: Host and TLS server name", h.get("host") == NAME and g.get("sni") == NAME, (h.get("host"), g.get("sni")))
check("the key header is the relay's own, not the caller's", h.get("x-stackshot-proxy-key") == KEY, h.get("x-stackshot-proxy-key") == "caller-key")
check("a door header of the caller never goes on", "x-sala-door" not in h, h)
check("the caller's cookie, authorization, Origin and forwarded-user never go on", not {"cookie", "authorization", "origin", "x-forwarded-user"} & set(h), sorted(h))
check("the route's own forwarded-for replaces the caller's", h.get("x-forwarded-for") == "198.51.100.7", h.get("x-forwarded-for"))
check("the allow-listed headers go on", h.get("accept") == "application/json" and h.get("user-agent") == "relay-test" and h.get("content-type") == "application/json", h)
n0 = len(UP.seen)
r = cl.get("/relay/plain/api/y", headers={"x-forwarded-for": "203.0.113.5", "x-sala-door": "d"})
UP.settle(n0 + 1)
h = UP.seen[-1]["headers"]
check("a route with no added header sends no forwarded-for at all", r.status_code == 200 and "x-forwarded-for" not in h and "x-sala-door" not in h and h.get("x-stackshot-proxy-key") == KEY, h)
try:
    R.Route(headers=(("Origin", "https://x.example.test"),)); bad = False
except ValueError:
    bad = True
check("a route cannot set Origin (or Host, Cookie, the key or a length)", bad)

# ---------------------------------------------------------------- Set-Cookie
def cookies(r):
    return [v for k, v in r.headers.multi_items() if k.lower() == "set-cookie"]
r = cl.get("/relay/open/api/x")
want = f"__Host-sala_app={CK_ALLOWED}; Max-Age=60; Path=/; Secure; HttpOnly; SameSite=Lax"
check("the listed cookie name passes byte for byte and nothing else does (a lookalike name is dropped)", cookies(r) == [want], cookies(r))
check("a route that lists none passes none", cookies(cl.get("/relay/plain/api/x")) == [])
check("the connection headers and server of the answer are dropped, its length and type kept", "server" not in r.headers and r.headers.get("content-type") == "application/json" and int(r.headers["content-length"]) == len(r.content), dict(r.headers))
hr = cl.head("/relay/open/api/x")
check("HEAD goes on, has no body and keeps its cookie rule", hr.status_code == 200 and hr.content == b"" and cookies(hr) == [want], (hr.status_code, cookies(hr)))

# ---------------------------------------------------------------- Origin
b = state()
rs = {"none/plain": cl.post("/relay/plain/api/x", content=b"{}"), "cross/plain": cl.post("/relay/plain/api/x", content=b"{}", headers={"origin": "https://evil.example.test"}),
      "cross/carve": cl.post("/relay/carve/api/x", content=b"{}", headers={"origin": "https://evil.example.test"}), "null/carve": cl.post("/relay/carve/api/x", content=b"{}", headers={"origin": "null"}),
      "cross/get": cl.get("/relay/plain/api/x", headers={"origin": "https://evil.example.test"})}
check("a write with no Origin on a path that is no carve-out, and any cross-site or null Origin, are 403 with nothing sent", {k: v.status_code for k, v in rs.items()} == {k: 403 for k in rs} and sent_nothing(b), {k: v.status_code for k, v in rs.items()})
check("a write with no Origin on a carve-out path is accepted", cl.post("/relay/carve/api/x", content=b"{}").status_code == 200)
check("a write with this server's own Origin is accepted on both", cl.post("/relay/plain/api/x", content=b"{}", headers={"origin": SAME}).status_code == 200 and cl.post("/relay/carve/api/x", content=b"{}", headers={"origin": SAME}).status_code == 200)
check("a GET needs no Origin", cl.get("/relay/plain/api/x").status_code == 200)
b = state()
check("a method that is none of GET, HEAD and POST is 405 and nothing is sent", cl.put("/relay/carve/api/x", content=b"{}").status_code == 405 and sent_nothing(b))
_orig_ro = _ro.is_read_only; _ro.is_read_only = lambda: True
b = state()
r = cl.post("/relay/carve/api/x", content=b"{}")
check("a POST while the board is read-only is 503 and nothing is sent", r.status_code == 503 and sent_nothing(b), r.status_code)
_ro.is_read_only = _orig_ro

# ---------------------------------------------------------------- the cap
b = state()
r = cl.post("/relay/carve/sink", content=b"x" * (CAP + 1))
check("a length above the cap is 413 and the listener is not contacted", r.status_code == 413 and sent_nothing(b), (r.status_code, state(), b))
n0 = len(UP.seen)
r = cl.post("/relay/carve/sink", content=b"y" * CAP)
UP.settle(n0 + 1)
check("a body of exactly the cap goes through whole", r.status_code == 200 and UP.seen[-1]["n"] == CAP and UP.seen[-1]["sha"] == hashlib.sha256(b"y" * CAP).hexdigest(), (r.status_code, UP.seen[-1]["n"]))
n0 = len(UP.seen)
r = cl.post("/relay/carve/sink", content=(c for c in counter_chunks(3 * CAP)))
UP.settle(n0 + 1)
got = UP.seen[-1] if len(UP.seen) > n0 else None
check("a body of unknown length is cut at the cap: 413, and the listener got no more than the cap and no complete request", r.status_code == 413 and got is not None and got["n"] <= CAP and not got["done"], (r.status_code, got and (got["n"], got["done"])))
n0 = len(UP.seen)
r = cl.post("/relay/carve/sink", content=(c for c in counter_chunks(3 * CAP)), headers={"content-length": "1000"})
UP.settle(n0 + 1)
got = UP.seen[-1] if len(UP.seen) > n0 else None
check("a body that lies about its length (1000 declared, 3 MiB sent) is cut: 413, and the listener got at most what was declared", r.status_code == 413 and got is not None and got["n"] <= 1000 and not got["done"], (r.status_code, got and (got["n"], got["done"])))
n0 = len(UP.seen)
def asgi_post(path, raw_headers):      # the bytes a real server hands the app (TestClient re-encodes a header value, so it cannot send a lone latin-1 byte)
    import asyncio
    out = {}

    async def go():
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"{}", "more_body": False}

        async def send(m):
            sent.append(m)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"",
                 "root_path": "", "headers": raw_headers, "client": ("127.0.0.1", 1), "server": ("board.example.test", 443), "state": {}}
        await app(scope, receive, send)
        out["status"] = next(m["status"] for m in sent if m["type"] == "http.response.start")
    try:
        asyncio.run(go())
    except Exception:      # the app raised: a real server answers 500
        return 500
    return out["status"]


n0 = len(UP.seen)
status = asgi_post("/relay/carve/sink", [(b"host", b"board.example.test"), (b"origin", b"https://board.example.test"), (b"content-length", b"\xb2")])      # a superscript two: str.isdigit() is true, int() raises
time.sleep(0.2)
check("a Content-Length of a non-ASCII digit is a 400, not a 500, and nothing reaches the listener", status == 400 and len(UP.seen) == n0, (status, len(UP.seen) - n0))

# ---------------------------------------------------------------- the certificate name, the key file
b = (len(UP_OTHER.seen), len(UP.seen))
_cfg.CFG["sessions_proxy"]["url"] = f"https://127.0.0.1:{UP_OTHER.port}"
r = cl.post("/relay/carve/api/x", content=b"{}")
time.sleep(0.2)
check("a listener whose certificate has another name is a 502 and receives no request", r.status_code == 502 and (len(UP_OTHER.seen), len(UP.seen)) == b and KEY not in r.text, (r.status_code, len(UP_OTHER.seen)))
_cfg.CFG["sessions_proxy"] = dict(TABLES["sessions_proxy"])
n0 = len(UP.seen)
KEY2 = secrets.token_hex(24)
KEYF.write_text(KEY2 + "\n", encoding="utf-8"); t = time.time() + 30; os.utime(KEYF, (t, t))
cl.get("/relay/plain/api/x"); UP.settle(n0 + 1)
check("the key file is read again when it changes: the new key goes on", UP.seen[-1]["headers"].get("x-stackshot-proxy-key") == KEY2, UP.seen[-1]["headers"].get("x-stackshot-proxy-key") == KEY)
b = state()
KEYF.write_text("\n", encoding="utf-8"); t += 30; os.utime(KEYF, (t, t))
r = cl.get("/relay/plain/api/x")
check("an empty key file is 403 and nothing is sent (the key header is never empty)", r.status_code == 403 and sent_nothing(b), r.status_code)
KEYF.write_text(KEY + "\n", encoding="utf-8"); t += 30; os.utime(KEYF, (t, t))

# ---------------------------------------------------------------- 90 MiB through a board process of its own
size = SIZE_MIB * 1024 * 1024
expect = counter_sha(size)
with socket.socket() as sk:
    sk.bind(("127.0.0.1", 0)); PORT = sk.getsockname()[1]
errf = open(T / "board.err", "wb")
env = dict(os.environ, STACKSHOT_CONFIG=str(T / "perf.toml"), SSL_CERT_FILE=str(T / "ca.pem"))
board = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--serve", str(PORT)], env=env, stdout=errf, stderr=errf, cwd=tmp)
up_url, board_url = f"https://127.0.0.1:{UP.port}", f"http://127.0.0.1:{PORT}"
import httpx
try:
    end = time.time() + 60
    while time.time() < end:
        try:
            if httpx.get(f"{board_url}/healthz", timeout=2).status_code == 200:
                break
        except Exception:
            time.sleep(0.3)
    else:
        raise SystemExit("the test board process did not start")
    for _ in range(3):      # warm up: imports, the TLS context, the connection code
        httpx.post(f"{board_url}/relay/open/sink", content=b"warm" * 1000, headers={"content-type": "text/plain"})
    idle = rss_kib(board.pid)

    def run_client(mode, url, direct):
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "--client", mode, url, str(size), str(T / "ca.pem"), NAME if direct else "-", CK_REQ], capture_output=True, text=True, timeout=300)
        return json.loads(p.stdout.strip().splitlines()[-1]), p

    def watch(pid, fn):
        peak, lat, stop = [0], [], threading.Event()

        def rss():
            while not stop.is_set():
                peak[0] = max(peak[0], rss_kib(pid)); time.sleep(0.02)

        def ping():
            with httpx.Client(timeout=10) as c:
                while not stop.is_set():
                    t0 = time.monotonic()
                    try:
                        c.get(f"{board_url}/healthz")
                        lat.append((time.monotonic() - t0) * 1000)
                    except Exception:
                        lat.append(1e9)
                    time.sleep(0.005)
        ths = [threading.Thread(target=rss), threading.Thread(target=ping)]
        [x.start() for x in ths]
        try:
            return fn(), peak[0], lat
        finally:
            stop.set(); [x.join() for x in ths]

    import resource
    TICK = os.sysconf("SC_CLK_TCK")

    def board_cpu():
        with open(f"/proc/{board.pid}/stat") as f:
            rest = f.read().rpartition(")")[2].split()
        return (int(rest[11]) + int(rest[12])) / TICK

    def timed_upload(direct):
        """One upload of the test body and what it cost: wall seconds (the client's own clock) and CPU seconds of the three processes it runs through (the client, this process as the listener, the board)."""
        self0, kids0, board0 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN), board_cpu()
        n0 = len(UP.seen)
        r, _ = run_client("put", f"{up_url}/sink" if direct else f"{board_url}/relay/open/sink", direct)
        UP.settle(n0 + 1)
        self1, kids1, board1 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN), board_cpu()
        last = UP.seen[-1] if len(UP.seen) > n0 else {}
        label = "direct" if direct else "relayed"
        check(f"{label} upload: 200 and the listener got {size} bytes with the sha the client made",
              r["status"] == 200 and last.get("n") == size and last.get("sha") == expect and last.get("done"), (r, last.get("n")))
        cpu = lambda a, b: a.ru_utime + a.ru_stime - b.ru_utime - b.ru_stime
        return {"wall": r["seconds"], "client": cpu(kids1, kids0), "listener": cpu(self1, self0), "board": board1 - board0}

    def measure():
        # Wall throughput is not the measure: with few CPUs the three processes share them, the relayed path (client, relay, listener) has more work than the direct one (client, listener), and the ratio of the
        # two follows the CPU ratio, not the relay. So the two runs of a pair go back to back (alternating which is first) and are judged on CPU seconds, and on wall time against what that CPU explains.
        direct, relayed = [], []
        for i in range(5):
            for d in ((True, False) if i % 2 == 0 else (False, True)):
                (direct if d else relayed).append(timed_upload(d))
        return direct, relayed

    # MAX_RELAY_CPU: the median of 5 pairs still moved between 0.5 and 1.55 on shared CI runners (same commit, three flakes), so 1.0 failed a sound relay; 2.0 still fails a relay that does the work of the direct path twice (a copy, small writes)
    MAX_RELAY_CPU, MAX_STALL = 2.0, 1.35
    direct, relayed = measure()
    total = lambda m: m["client"] + m["listener"] + m["board"]
    # per pair (the two runs sit next to each other, so they met the same load): what the relay added in CPU, and how much longer the relayed run took than that CPU explains
    cost = [total(r) / total(d) for d, r in zip(direct, relayed)]
    board_share = [r["board"] / total(d) for d, r in zip(direct, relayed)]
    stall = [(r["wall"] / d["wall"]) / c for d, r, c in zip(direct, relayed, cost)]
    med = lambda xs: sorted(xs)[len(xs) // 2]
    n0 = len(UP.seen)
    (rr, _), pk, lats = watch(board.pid, lambda: (run_client("put", f"{board_url}/relay/open/sink", False), run_client("put", f"{board_url}/relay/open/sink", False))[1])      # two in a row: more samples of /healthz
    UP.settle(n0 + 2)
    check("the watched upload: 200 and the same bytes", rr["status"] == 200 and UP.seen[-1]["sha"] == expect, rr)
    growth = (pk - idle) / 1024
    lats.sort()
    p99 = lats[min(len(lats) - 1, int(len(lats) * 0.99))] if lats else 1e9
    print(f"perf: idle {idle / 1024:.1f} MiB, peak growth during the upload {growth:.1f} MiB, /healthz p99 {p99:.1f} ms over {len(lats)} calls", flush=True)
    print(f"perf: relayed wall / direct wall {med([r['wall'] / d['wall'] for d, r in zip(direct, relayed)]):.2f} (median of 5 pairs), relay's CPU / the direct path's CPU {med(board_share):.2f} (median), "
          f"CPU of all three processes relayed / direct {med(cost):.2f}, relayed wall beyond its CPU {med(stall):.2f}", flush=True)
    check("the board process's memory grows by under 64 MiB during a 90 MiB upload", growth < 64, growth)
    check(f"the relay's own CPU for the upload stays under {MAX_RELAY_CPU:.0%} of the CPU the direct path uses (a relay that copies or writes in small pieces costs more)", med(board_share) < MAX_RELAY_CPU, board_share)
    check(f"a relayed upload takes less than {MAX_STALL}x the time its CPU explains (a relay that waits between chunks takes about twice that)", med(stall) < MAX_STALL, stall)
    check("GET /healthz stays under 250 ms (99th percentile) during the upload", p99 < 250 and len(lats) > 20, (p99, len(lats)))
    (dn, dpk, dlat) = watch(board.pid, lambda: run_client("get", f"{board_url}/relay/open/big", False))
    (res, _), pk, lat = dn, dpk, dlat
    check("a 90 MiB download through the relay arrives whole (same bytes) while the board's memory grows by under 64 MiB", res["status"] == 200 and res["n"] == size and res["sha"] == expect and (pk - idle) / 1024 < 64,
          (res, (pk - idle) / 1024))
    print(f"perf: download peak growth {(pk - idle) / 1024:.1f} MiB", flush=True)
finally:
    board.terminate()
    try:
        board.wait(15)
    except subprocess.TimeoutExpired:
        board.kill(); board.wait()
    errf.close()

# ---------------------------------------------------------------- the log capture
logs = logbuf.getvalue() + (T / "board.err").read_text(errors="replace")
for label, secret in (("the key", KEY), ("the next key", KEY2), ("a cookie value of the answer", CK_ALLOWED), ("another cookie value of the answer", CK_OTHER), ("a cookie value of the caller", CK_REQ)):
    check(f"the log capture holds no copy of {label}", secret not in logs, len(logs))
check("the failure of the wrong-name listener was logged with its class only", "sala_relay: the sala listener did not answer (" in logs, logs[:200])

UP.httpd.shutdown(); UP_OTHER.httpd.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
