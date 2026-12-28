"""Scenario test for the sala app's cookie as the owner's proof on /sessions/* (web/sala_owner.py, web/routes/sessions_proxy.py): a made-up board with a fake sala (its verify answers) and a
fake sessions manager behind one fake listener with its own certificate authority on 127.0.0.1, no real network.

Covers:
  * the owner: a request with the sala cookie alone reaches /sessions/ and /sessions/api/... as that address (the manager gets the address and the key, never the cookie); a POST needs
    the board's own Origin, as for the board's cookie;
  * who does not: a cookie sala does not know or no longer knows, a value no cookie can have, an address that is no admin (403), and the lookalike cookies (another name, no `__Host-`) are 401 or
    the sign-in as before; an app request is never sent to the sign-in page;
  * sala down (no connection, a bad status, a 200 with no address, slower than the wait) is 503 with the unreachable header and Retry-After, never 401 and never an owner, and is not kept;
  * the kept answer: a second call makes no verify call, one after 60 seconds makes one, sala's removal of an address shows within the minute, 100 calls at once make one verify call, the cache is bounded;
  * the board's own cookie wins when both are sent (a non-admin board cookie is 403 whatever the sala cookie says) and a forged board cookie falls back to sala;
  * the verify call carries the sala cookie and the listener's key and nothing else (no board cookie, no authorization, no forwarded-for, no forwarded-user);
  * the cookie opens nothing else: every other route answers what it answers without the cookie and sala is not asked; the terminal is still 404; with no `[sala_app]` table the cookie is ignored;
  * no cookie value and no key in the log capture.

    tests/run-suite sala_owner        -> exit 0 / 1"""
import asyncio, datetime, http.server, json, logging, os, pathlib, re, ssl, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="sala-owner-"); T = pathlib.Path(tmp)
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

seen = []          # one dict per request the manager got
verifies = []      # one dict per verify call sala got
SALA = {}          # cookie value -> the address sala gives for it ('-' : 200 with no address)
SALA_MODE = {"status": 0, "delay": 0.0}
gate = threading.Event()
sni_names = []


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _verify(self):
        """The fake sala: the cookie's value decides (see SALA), the mode says how it fails. Every call is recorded apart from the manager's."""
        raw = self.headers.get("cookie") or ""
        verifies.append({"headers": {k.lower(): v for k, v in self.headers.items()}, "path": self.path})
        value = raw.split("=", 1)[1] if raw.startswith("__Host-sala_app=") else ""
        if SALA_MODE["delay"]:
            time.sleep(SALA_MODE["delay"])
        email = SALA.get(value)
        code = SALA_MODE["status"] or (200 if email else 401)
        if self.headers.get("x-stackshot-proxy-key") != KEYF.read_text(encoding="utf-8").strip():      # the real door (the key listener in front of sala) answers an empty 401 to a call without its key
            code, email, mine = 401, None, False
        else:
            mine = True
        self.send_response(code); self.send_header("Content-Length", "0")
        if code == 401 and mine:
            self.send_header("Cache-Control", "no-store")      # sala's verify marks its own refusal so; the key door's does not
        if code == 200 and email != "-":
            self.send_header("X-Auth-Request-Email", email or "")
        self.end_headers()

    def _go(self):
        n = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(n) if n else b""
        if self.path == "/app-signin/verify":
            return self._verify()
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
_env.sign_in("google")
from starlette.testclient import TestClient

KEYF = T / "sala.key"


def setkey(text, mode=0o600, bump=0):
    KEYF.write_text(text, encoding="utf-8"); os.chmod(KEYF, mode)
    t = time.time() + bump; os.utime(KEYF, (t, t))


setkey(KEY1 + "\n")
TABLE = {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}
_cfg.CFG["sessions_proxy"] = dict(TABLE)

import contextlib, io, socket
from urllib.parse import urlsplit
try:
    from stackshot.web import sala_owner as S
except ImportError:
    S = None
check("the module for the sala cookie exists", S is not None)
_cfg.CFG["sala_app"] = {}
CLOCK = [1000.0]
if S:
    S._now = lambda: CLOCK[0]
GOOD, GOOD2, ADMINLESS, NOADDR, STALE = "ck-owner-" + "a" * 20, "ck-owner2-" + "b" * 20, "ck-member-" + "c" * 20, "ck-noaddr-" + "d" * 20, "ck-removed-" + "e" * 20
SALA.update({GOOD: ADA, GOOD2: ADA, ADMINLESS: BEA, NOADDR: "-"})
SECRETS = [GOOD, GOOD2, ADMINLESS, NOADDR, STALE, "forged-" + "f" * 20, KEY1]
COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
FORGED_UI = COOKIE[ADA][:-4] + ("AAAA" if not COOKIE[ADA].endswith("AAAA") else "BBBB")
SALA_COOKIE = "__Host-sala_app"
cap = io.StringIO()
records = []


class _H(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())


logging.disable(logging.NOTSET); logging.getLogger().addHandler(_H()); logging.getLogger().setLevel(logging.DEBUG)
app = server.mcp.http_app()
with contextlib.redirect_stderr(cap), TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, cookie=None, ui=None, extra_cookies="", **kw):
        c.cookies.clear()
        headers = dict(kw.pop("headers", {}))
        parts = [p for p in (f"{SALA_COOKIE}={cookie}" if cookie is not None else "", f"{_signin._UI_COOKIE}={ui}" if ui else "", extra_cookies) if p]
        if parts:
            headers["cookie"] = "; ".join(parts)
        n, v = len(seen), len(verifies)
        r = c.request(method, path, follow_redirects=False, headers=headers, **kw)
        return r, seen[n:], verifies[v:]

    def clear():
        if S:
            S._cache.clear()

    # ------------------------------------------------------------ the owner
    clear()
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD, headers={"accept": "application/json", "sec-fetch-mode": "cors"})
    check("the sala cookie alone reaches /sessions/api/ (200, the manager's answer)", r.status_code == 200 and r.json() == {"path": "/api/sessions"} and len(got) == 1, (r.status_code, r.text, got))
    h = got[0]["headers"] if got else {}
    check("the manager gets the verified address and the key, as for the board's own sign-in", h.get("x-forwarded-user") == ADA and h.get("x-stackshot-proxy-key") == KEY1, {k: v for k, v in h.items() if k != "x-stackshot-proxy-key"})
    check("the cookie never reaches the manager", "cookie" not in h and not any(GOOD in v for v in h.values()), sorted(h))
    check("one verify call, GET /app-signin/verify with the cookie and the certificate name as Host", len(ver) == 1 and ver[0]["path"] == "/app-signin/verify" and ver[0]["headers"].get("host") == NAME, ver)
    vh = ver[0]["headers"] if ver else {}
    check("the verify call carries the cookie and the listener's key and nothing else of the board's: no authorization, no board cookie", vh.get("cookie") == f"{SALA_COOKIE}={GOOD}" and vh.get("x-stackshot-proxy-key") == KEY1 and not any(k in vh for k in ("authorization", "x-forwarded-for", "x-forwarded-user")), {k: v for k, v in vh.items() if k != "x-stackshot-proxy-key"})
    r, got, ver = req("GET", "/sessions/", GOOD)
    check("/sessions/ opens for a browser's navigation (200 and the manager's /)", r.status_code == 200 and got and got[0]["path"] == "/" and not ver, (r.status_code, got, ver))
    r, got, ver = req("POST", "/sessions/api/push/subscribe", GOOD, headers={"origin": BOARD, "content-type": "application/json"}, content=b'{"endpoint":"x"}')
    check("a POST with the board's own Origin goes on with its body", r.status_code == 200 and got and got[0]["body"] == b'{"endpoint":"x"}', (r.status_code, got))
    r, got, _ = req("POST", "/sessions/api/push/subscribe", GOOD, content=b"{}")
    check("a POST with no Origin is still 403 on /sessions/", r.status_code == 403 and not got, (r.status_code, got))
    r, got, _ = req("POST", "/sessions/api/push/subscribe", GOOD, headers={"origin": "https://evil.example.invalid"}, content=b"{}")
    check("a cross-site POST is 403", r.status_code == 403 and not got, (r.status_code, got))

    # ------------------------------------------------------------ the app's sign-in code is asked for by a browser's sign-in alone
    fixed = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600, "fix": 1}))      # the session the board makes for the app's cookie (web/app_root_session.py)
    for p in ("/sessions/app-signin/start", "/sessions/app-signin/start/", "/sessions/app-signin/start?c=x&s=y", "/sessions/app%2Dsignin/%73tart", "/sessions/%61pp-signin/start"):
        for method in ("GET", "HEAD"):
            for label, cookie, ui in (("the sala cookie", GOOD, None), ("the session made for the sala cookie", None, fixed), ("that session beside the sala cookie", GOOD, fixed), ("a forged board cookie and the sala cookie", GOOD, FORGED_UI)):
                clear()
                mark = len(cap.getvalue())
                r, got, _ = req(method, p, cookie, ui=ui)
                check(f"{method} {p} with {label}: 403, nothing reaches the manager", r.status_code == 403 and not got, (r.status_code, got))
                said = [x.split(" time=")[0] for x in cap.getvalue()[mark:].splitlines() if x.startswith("sign-in refused:")]
                check(f"{method} {p} with {label}: the refusal is one log line", said == ["sign-in refused: reason=app_cookie_refused route=/sessions/app-signin"], said)
        for label, cookie in (("alone", None), ("beside the sala cookie", GOOD)):
            r, got, _ = req("GET", p, cookie, ui=COOKIE[ADA])
            check(f"GET {p} with a browser's sign-in {label} is passed on", r.status_code == 200 and len(got) == 1, (r.status_code, got))
    r, got, _ = req("GET", "/sessions/api/sessions", ui=fixed)
    check("the session made for the sala cookie still reaches the other addresses", r.status_code == 200 and len(got) == 1, (r.status_code, got))

    # ------------------------------------------------------------ who does not
    clear()
    r, got, ver = req("GET", "/sessions/", "ck-unknown-" + "z" * 20)
    check("a cookie sala does not know is 401, not the sign-in page, and nothing reaches the manager", r.status_code == 401 and "location" not in r.headers and not got and len(ver) == 1, (r.status_code, r.headers, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", STALE, headers={"sec-fetch-mode": "cors"})
    check("a cookie sala no longer knows (expired or removed) is 401", r.status_code == 401 and not got, (r.status_code, got))
    for bad in ("two words", "x" * 5000, "\\"):
        r, got, ver = req("GET", "/sessions/", None, extra_cookies="", headers={"cookie": f'{SALA_COOKIE}={bad}'})
        check(f"a value no cookie can have ({bad[:8]!r}) is 401 and sala is not asked", r.status_code == 401 and not got and not ver, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/", "")
    check("an empty cookie is 401 and sala is not asked", r.status_code == 401 and not ver and not got, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", ADMINLESS)
    check("an address that is no admin is 403 and nothing reaches the manager", r.status_code == 403 and not got, (r.status_code, r.text, got))
    r, got, ver = req("GET", "/sessions/api/sessions", NOADDR)
    check("a 200 from sala with no address is 503 (sala is not trusted to have said who), not an owner", r.status_code == 503 and not got, (r.status_code, got))
    for name, extra in (("another name", "__Host-sala_app_x=%s" % GOOD), ("no prefix", "sala_app=%s" % GOOD), ("lower-case", "__host-sala_app=%s" % GOOD), ("the prefix only", "Host-sala_app=%s" % GOOD)):
        r, got, ver = req("GET", "/sessions/api/sessions", None, headers={"accept": "application/json", "sec-fetch-mode": "cors", "cookie": extra})
        check(f"a lookalike cookie ({name}) is the plain signed-out 401 and sala is not asked", r.status_code == 401 and not got and not ver, (r.status_code, ver))
        r, got, ver = req("GET", "/sessions/", None, headers={"cookie": extra})
        check(f"a lookalike cookie ({name}) on a navigation is the sign-in as before", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), (r.status_code, r.headers))
    r, got, ver = req("GET", "/sessions/")
    check("no cookie at all is the sign-in as before", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not ver, (r.status_code, ver))

    # ------------------------------------------------------------ sala does not answer
    clear()
    probe = socket.socket(); probe.bind(("127.0.0.1", 0)); dead = probe.getsockname()[1]; probe.close()
    _cfg.CFG["sessions_proxy"] = {**TABLE, "url": f"https://127.0.0.1:{dead}"}
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD, headers={"sec-fetch-mode": "cors"})
    check("sala's listener down: 503 with the unreachable header and Retry-After, not 401", r.status_code == 503 and r.headers.get("x-stackshot-upstream") == "sala-unreachable" and r.headers.get("retry-after", "").isdigit(), (r.status_code, r.headers))
    r2, got2, _ = req("GET", "/sessions/", GOOD)
    check("down is 503 for a navigation too (no redirect to the sign-in)", r2.status_code == 503 and "location" not in r2.headers, (r2.status_code, r2.headers))
    _cfg.CFG["sessions_proxy"] = dict(TABLE)
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD)
    check("the failure was not kept: with sala back the same cookie is in", r.status_code == 200 and len(ver) == 1, (r.status_code, ver))
    clear()
    SALA_MODE["status"] = 500
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD)
    check("a 500 from sala is 503 with the header, not 401, and the manager is not reached", r.status_code == 503 and r.headers.get("x-stackshot-upstream") == "sala-unreachable" and not got, (r.status_code, got))
    SALA_MODE["status"] = 0
    clear()
    SALA_MODE["delay"] = 1.5
    if S:
        S.TIMEOUT_SECONDS = 0.5
    t0 = time.monotonic()
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD)
    took = time.monotonic() - t0
    SALA_MODE["delay"] = 0.0
    if S:
        S.TIMEOUT_SECONDS = 3.0
    check("a sala slower than the wait is 503 at the wait, not an owner", r.status_code == 503 and took < 1.4 and not got, (r.status_code, took))
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD)
    check("the slow answer was not kept", r.status_code == 200 and len(ver) == 1, (r.status_code, ver))
    clear()
    setkey("", bump=5)      # a key file that holds nothing: sala is not asked at all (without the key its door would only say 401), and the answer is "down", never "no"
    n = len(verifies)
    v = asyncio.run(S.verify(GOOD)) if S else None
    check("no usable key file: verify is down, nothing is sent to sala, and the cookie is not kept", v is None or (v.kind == "down" and len(verifies) == n), (v, len(verifies) - n))
    setkey(KEY1 + "\n", bump=10)

    good_key = KEYF.read_text(encoding="utf-8")
    refused = asyncio.run(S.verify("ck-refused-" + "r" * 20)) if S else None
    setkey("another-key-" + "k" * 30 + "\n", bump=15)
    door = Up._verify
    def mismatched(self):
        self.headers.replace_header("x-stackshot-proxy-key", "not-the-key")
        door(self)
    Up._verify = mismatched
    try:
        other = asyncio.run(S.verify("ck-mismatch-" + "m" * 20)) if S else None
    finally:
        Up._verify = door
        setkey(good_key, bump=20)
    off = asyncio.run(S.verify(GOOD, S._conf.Settings(present=False))) if S else None
    check("sala's own refusal of a cookie is a 'no' about the cookie", refused is None or (refused.kind, refused.about_cookie) == ("no", True), refused)
    check("the key door's refusal and the relay being off are a 'no' that is not about the cookie", other is None or (other.kind, other.about_cookie, off.about_cookie) == ("no", False, False), (other, off))

    # ------------------------------------------------------------ the kept answer
    clear(); CLOCK[0] = 2000.0
    SALA[STALE] = ADA
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("first call: one verify call", r.status_code == 200 and len(ver) == 1, (r.status_code, ver))
    del SALA[STALE]
    CLOCK[0] += 30
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("30 s later: served from the kept answer, no verify call", r.status_code == 200 and not ver, (r.status_code, ver))
    CLOCK[0] += 29
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("59 s after the first: still the kept answer", r.status_code == 200 and not ver, (r.status_code, ver))
    CLOCK[0] += 2
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("61 s after: sala is asked again and its removal shows (401)", r.status_code == 401 and len(ver) == 1 and not got, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("a 401 is kept as well", r.status_code == 401 and not ver, (r.status_code, ver))
    SALA[STALE] = BEA
    clear()
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("an address is mapped through the admin check on every call (a kept non-admin answer stays 403)", r.status_code == 403 and len(ver) == 1, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", STALE)
    check("...and from the kept answer too", r.status_code == 403 and not ver, (r.status_code, ver))
    if S:
        S.forget(GOOD)
        r, got, ver = req("GET", "/sessions/api/sessions", GOOD)
        check("forget() drops one entry: the next call asks sala", r.status_code == 200 and len(ver) == 1, (r.status_code, ver))
        keys = list(S._cache)
        check("the kept answers are keyed by a hash, never by the cookie", keys and all(len(k) == 64 and not any(s in k for s in SECRETS) for k in keys), keys)
        S.MAX_ENTRIES = 4
        for i in range(10):
            SALA[f"ck-bulk-{i}"] = ADA
            req("GET", "/sessions/api/sessions", f"ck-bulk-{i}")
        check("the cache is bounded", len(S._cache) <= 4, len(S._cache))
        S.MAX_ENTRIES = 512

        async def many():
            clear(); SALA_MODE["delay"] = 0.4
            n = len(verifies)
            out = await asyncio.gather(*[S.verify(GOOD2) for _ in range(100)])
            SALA_MODE["delay"] = 0.0
            return out, len(verifies) - n
        out, calls = asyncio.run(many())
        check("100 calls at once on one cookie make one verify call, all of them the owner", calls == 1 and all(v.kind == "ok" and v.email == ADA for v in out), (calls, out[:2]))
        check("no flight is left behind", not S._flights, S._flights)

    # ------------------------------------------------------------ which cookie wins
    clear()
    r, got, ver = req("GET", "/sessions/api/sessions", "forged-" + "f" * 20, ui=COOKIE[ADA])
    check("the board's own cookie wins: a bad sala cookie beside it changes nothing, sala is not asked", r.status_code == 200 and not ver, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD, ui=COOKIE[BEA])
    check("the board's own cookie wins the other way: a non-admin board cookie is 403 whatever the sala cookie says", r.status_code == 403 and not ver and not got, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD, ui=FORGED_UI)
    check("a forged board cookie falls back to sala", r.status_code == 200 and len(ver) == 1, (r.status_code, ver))
    check("...and the verify call has no board cookie in it", ver and "stackshot_ui" not in json.dumps(ver[0]["headers"]) and FORGED_UI not in json.dumps(ver[0]["headers"]), ver)
    r, got, ver = req("GET", "/sessions/api/sessions", None, ui=COOKIE[ADA])
    check("the board's own cookie alone still works unchanged", r.status_code == 200 and not ver, (r.status_code, ver))

    # ------------------------------------------------------------ the short list only
    clear()
    for p in ("/sessions//api", "/sessions/a%2fb"):
        r, got, ver = req("GET", p, GOOD)
        check(f"{p} is still 404 and nothing reaches the manager", r.status_code == 404 and not got, (r.status_code, got))
    # (the board pages the app opens, / and /items/<key> and the sidebar's others, are no longer here: they ask sala for a session at the root, tests/app_root_session_scenario.py)
    outside = [("GET", "/runners.json"), ("GET", "/healthz"), ("GET", "/ui/login"), ("GET", "/api/call-record"),
               ("POST", "/api/upload"), ("GET", "/mcp"), ("POST", "/mcp"), ("GET", "/mcp/"), ("GET", "/app-signin/verify"), ("POST", "/app-signin/nonce"), ("GET", "/app-update/latest"),
               ("GET", "/sessionsx/"), ("GET", "/session/"), ("GET", "/api/sessions"), ("GET", "/i/1"), ("GET", "/ui/logout")]
    for method, p in outside:
        kw = {"content": b"{}", "headers": {"origin": BOARD, "content-type": "application/json"}} if method == "POST" else {}
        base_r, base_got, _ = req(method, p, None, **kw)
        clear()
        r, got, ver = req(method, p, GOOD, **kw)
        r2, got2, ver2 = req(method, p, GOOD, ui=None, headers={**kw.get("headers", {}), "accept": "application/json"}, **{k: v for k, v in kw.items() if k != "headers"})
        check(f"{method} {p}: the sala cookie changes nothing ({base_r.status_code} without it) and sala is not asked", r.status_code == base_r.status_code and urlsplit(r.headers.get("location", "")).path == urlsplit(base_r.headers.get("location", "")).path and not ver and not ver2 and len(got) == len(base_got), (method, p, base_r.status_code, r.status_code, ver))
        check(f"{method} {p}: the cookie is not a way in (never 2xx for it when the board says no)", base_r.status_code >= 300 or r.status_code == base_r.status_code, (base_r.status_code, r.status_code))
    _cfg.CFG.pop("sala_app", None)
    r, got, ver = req("GET", "/sessions/api/sessions", GOOD, headers={"sec-fetch-mode": "cors"})
    check("with no [sala_app] table the cookie is ignored: the plain 401, sala is not asked", r.status_code == 401 and not got and not ver, (r.status_code, ver))
    r, got, ver = req("GET", "/sessions/", GOOD)
    check("...and a navigation is the sign-in as before", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not ver, (r.status_code, ver))
    _cfg.CFG["sala_app"] = {}

# ---------------------------------------------------------------- the log capture
whole = cap.getvalue() + "\n".join(records)
check("no cookie value and no key in anything written to the logs", not any(s in whole for s in SECRETS), [s for s in SECRETS if s in whole])
check("a failure leaves a line naming the class only", "sala_owner:" in whole, whole[-300:])

httpd.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed", flush=True)
sys.exit(1 if fails else 0)
