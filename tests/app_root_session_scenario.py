"""Scenario test for the board's own session given at the root to the owner whom the sala app's cookie proves (web/app_root_session.py, the `fix` mark of web/auth/signin.py, web/sala_owner.py's
`X-Auth-Request-Expires`): the real route table, a fake sala listener with its own certificate authority on 127.0.0.1 (it answers verify), made-up members and one item, no real network.

Covers:
  * `GET /` and `GET /items/<key>` with the sala cookie and no `stackshot_ui`, for an address that passes `is_admin_email`: the page is served (200) and one `stackshot_ui` is set on that answer, the
    session of a sign-in (HttpOnly, Secure, SameSite=lax, Path=/, signed by the board's key, marked `fix`), lasting min(24 hours, end of sala's cookie - now): 1 hour for an end an hour away, 24 hours for one 30 days away;
  * none of that when: the header is missing, not a whole number (several shapes), or in the past; the address is no admin; verify answers 401, 500 or too slowly; the sala cookie is a value no cookie can be; the
    request has no sala cookie; `[sala_app]` is no table; the board's sign-in is the edge's (`ui_open`): the normal answer (the sign-in) is served and nothing is set;
  * a valid `stackshot_ui` of the request always wins: nothing is set and sala is not asked; an invalid one is replaced;
  * only GET and HEAD of exactly `/` and `/items/<key>`: a POST to them, and a GET of /api/..., /client/..., /ui/login, /items/<key>/brief, the answer and write routes, sets nothing and asks sala nothing; an item
    the board lacks is a 404 with nothing set;
  * the app's cold start (app token, no Referer, GET of exactly `/`, no query, a session or the grant): a 302 to /chat with no-store, the grant's stackshot_ui on that same answer; with a Referer, a browser,
    a query, HEAD, another path, no session, the edge's sign-in or no [sala_app] it is the page or the sign-in as ever (web/app_root_session.py chat_start);
  * the answer frame, asked as the app's iframe asks it: the same session for the owner and a line for granted or refused, none for a member who is no owner, a look-alike path, a script's fetch or a POST
    with the app cookie alone; a pick sent from the frame is recorded under the owner;
  * the sidebar's other pages (/closed, /projects, a project's page, /search, /runners, /audits, /canvas/<n> and its versions), at the root address and, in the child run of this file, under the board's name
    (`/bd/...`, which asks for the grant before its own sign-in check): the same session; with no cookie, a non-admin's, a refused one, a script's fetch, a POST/PUT/DELETE, HEAD aside, or any API, data or
    machine path, none;
  * never renewed: an hour later a plain session is renewed (the control) and the new one is not; after its end it is the sign-in again;
  * the sala cookie's value is in no header and no body of any answer, and not in the log capture; one `signin` line per session names the address;
  * `GET /chat` and `GET /s/<name>`: a 302 to `/sessions/chat` and `/sessions/s/<name>`, the name quoted whole, whatever it holds; no host, no query, never an address off the board.

    tests/run-suite app_root_session       -> exit 0 / 1"""
import asyncio, datetime, http.server, io, json, logging, os, pathlib, re, secrets, ssl, subprocess, sys, threading, time
from urllib.parse import quote, unquote, urlencode

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="app-root-session-"); T = pathlib.Path(tmp)
NAME = "sala.example.test"
BOARD = "https://board.example.invalid"
BOARD_HOST = "board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
fails, ran = [], []


COUNT = [not os.environ.get("APP_ROOT_PREFIX")]      # the child run (the board under its name) counts only the pages section: a signed-in member's root `/items/<key>` is moved under the name there, as ever


def check(name, cond, got=None):
    if not COUNT[0]:
        return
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

NOW = time.time()
HOUR, DAY = 3600, 86400
verifies = []
SALA = {}       # cookie value -> (status, address, X-Auth-Request-Expires or None, seconds to wait)


def sala(label, status=200, email=ADA, expires=None, delay=0.0):
    value = f"SALA-SENTINEL-{label}-" + secrets.token_hex(6)
    SALA[value] = (status, email, None if expires is None else str(expires), delay)
    return value


class Up(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/api/prefs":      # the side panel's Advanced setting (web/sala_owner.py), asked on the same listener: no verify call
            body = b'{"v3Advanced": true}'
            self.send_response(200); self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        raw = self.headers.get("cookie") or ""
        verifies.append(raw)
        value = raw.split("=", 1)[1] if raw.startswith("__Host-sala_app=") else ""
        status, email, expires, delay = SALA.get(value, (401, "", None, 0.0))
        if self.headers.get("x-stackshot-proxy-key") != KEYF.read_text(encoding="utf-8").strip():      # the real door in front of sala answers an empty 401 to a call without its key
            status = 401
        if delay:
            time.sleep(delay)
        self.send_response(status); self.send_header("Content-Length", "0")
        if status == 200:
            self.send_header("X-Auth-Request-Email", email)
            if expires is not None:
                self.send_header("X-Auth-Request-Expires", expires)
        self.end_headers()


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
KEYF.write_text(secrets.token_hex(24) + "\n", encoding="utf-8"); os.chmod(KEYF, 0o600)

# ---------------------------------------------------------------- the board's config: two members (ada runs the board), the sign-in on (ui_open false), one item
toml = _instance.apply(_instance.base_toml())
toml = _instance.set_emails(_instance.set_person(toml, "ada"), [ADA])
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[[members]]\nname = "bea"\nemails = ["{BEA}"]\n'
PREFIX = "/bd" if os.environ.get("APP_ROOT_PREFIX") else ""      # the child run of this file serves the board under its name too: an import-time setting needs a process of its own
if PREFIX:
    toml += '\n[web]\npath_prefix = "bd"\n'
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchors", "state/audit", "state/site", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "boxmark-a", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("40")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "item a1", "description": "- A fixture item.", "status": "open", "updated": NOW - HOUR, "state_updated": NOW - HOUR,
                                              "confirmed": NOW - HOUR, "metadata": {}}))
(T / "state/site/versions.json").write_text(json.dumps({"packages": []}))
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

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

from starlette.requests import Request
from starlette.responses import Response
from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.web.auth import signin as _signin

_signin._ui_client_id = lambda: "test-client"
_env.sign_in("google")
_cfg.CFG["sessions_proxy"] = {"url": f"https://127.0.0.1:{PORT}", "host": NAME, "key_file": str(KEYF)}
_cfg.CFG["sala_app"] = {}
app = server.mcp.http_app()
CLOCK = [0.0]
_real_now = _signin._ui_now
_env.clock(lambda: _real_now() + CLOCK[0], "signin")
PAGE = (("accept", "text/html"), ("sec-fetch-mode", "navigate"))


def asgi(method, raw_path, headers=(), body=b""):
    """One request as a server hands it to the app. -> (status, [(name, value)], body)"""
    target, _, query = raw_path.partition("?")
    hdrs = [(b"host", BOARD_HOST.encode())] + [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers]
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
                 "query_string": query.encode(), "root_path": "", "headers": hdrs, "client": ("203.0.113.9", 40000), "server": (BOARD_HOST, 443), "state": {}}
        await app(scope, receive, send)
    asyncio.run(go())
    start = out["start"]
    return start["status"], [(k.decode("latin-1"), v.decode("latin-1")) for k, v in start["headers"]], out["body"]


EVERY = []      # every answer: (headers, body), for the leak check


def call(method, path, sala_cookie=None, board_cookie=None, extra=()):
    n = len(verifies)
    cookies = ([f"__Host-sala_app={sala_cookie}"] if sala_cookie is not None else []) + ([f"stackshot_ui={board_cookie}"] if board_cookie else [])
    hs = list(PAGE) + list(extra) + ([("cookie", "; ".join(cookies))] if cookies else [])
    st, rh, bd = asgi(method, path, headers=hs)
    EVERY.append((rh, bd))
    return st, rh, bd, verifies[n:]


def location(rh):
    return next((v for k, v in rh if k.lower() == "location"), None)


def ui_cookies(rh):
    return [v for k, v in rh if k.lower() == "set-cookie" and v.startswith("stackshot_ui=") and not v.startswith('stackshot_ui=""')]      # a deletion (sign-out) is no session


def all_cookies(rh):
    return [v for k, v in rh if k.lower() == "set-cookie"]


def parts(setcookie):
    """(value, {attribute: value or True}) of a Set-Cookie header."""
    first, *rest = [p.strip() for p in setcookie.split(";")]
    attrs = {}
    for p in rest:
        a, _, v = p.partition("=")
        attrs[a.lower()] = v or True
    return first.split("=", 1)[1], attrs


def payload(setcookie):
    return json.loads(_signin._ui_unsign(parts(setcookie)[0]))


# the control: what a normal sign-in's cookie looks like
ref = Response(); _signin._ui_set_session(ref, ADA, request=Request({"type": "http", "method": "GET", "path": "/", "headers": []}))
REF_VALUE, REF_ATTRS = parts(ref.headers["set-cookie"])
NORMAL_ATTRS = {k: v for k, v in REF_ATTRS.items() if k != "max-age"}
check("the control: a normal sign-in's cookie is HttpOnly, Secure, SameSite=lax, Path=/", NORMAL_ATTRS.get("httponly") and NORMAL_ATTRS.get("secure") and NORMAL_ATTRS.get("samesite") == "lax" and NORMAL_ATTRS.get("path") == "/", REF_ATTRS)

# ---------------------------------------------------------------- the owner
CK_1H, CK_30D, CK_ITEM, CK_HEAD = (sala(n, expires=int(NOW + x)) for n, x in (("1h", HOUR), ("30d", 30 * DAY), ("item", 2 * HOUR), ("head", HOUR)))
issued = {}
for label, ck, want in (("an end an hour away", CK_1H, HOUR), ("an end 30 days away", CK_30D, DAY)):
    st, rh, bd, ver = call("GET", "/", ck)
    sc = ui_cookies(rh)
    check(f"GET / with the sala cookie, {label}: 200, one stackshot_ui, one verify call", st == 200 and len(sc) == 1 and len(ver) == 1, (st, rh, ver))
    if not sc:
        continue
    value, attrs = parts(sc[0]); p = payload(sc[0])
    issued[label] = sc[0]
    check(f"{label}: the cookie is signed by the board, for {ADA}, marked fix, and ends in {want} s at most {want} s from now", p.get("email") == ADA and p.get("fix") == 1
          and abs(float(attrs["max-age"]) - want) <= 10 and float(attrs["max-age"]) <= want and abs(p["exp"] - (NOW + want)) <= 10 and p["exp"] <= NOW + want + 10, (p, attrs))
    check(f"{label}: the same flags as a normal sign-in's cookie (HttpOnly, Secure, SameSite=lax, Path=/)", {k: v for k, v in attrs.items() if k != "max-age"} == NORMAL_ATTRS, attrs)
    check(f"{label}: the page is the signed-in board's (not the sign-in), and the only Set-Cookie is stackshot_ui", b"/ui/login" not in bd[:300] and len(all_cookies(rh)) == 1, (bd[:200], all_cookies(rh)))
check("an end 30 days away is capped at 24 hours", "an end 30 days away" in issued and abs(int(parts(issued["an end 30 days away"])[1]["max-age"]) - DAY) <= 10, issued.get("an end 30 days away"))

st, rh, bd, ver = call("GET", "/items/a1", CK_ITEM)
sc = ui_cookies(rh)
check("GET /items/<key> with the sala cookie: the item page (200), one stackshot_ui of about 2 hours", st == 200 and b"item a1" in bd and len(sc) == 1 and abs(int(parts(sc[0])[1]["max-age"]) - 2 * HOUR) <= 10, (st, sc, bd[:200]))
st, rh, bd, ver = call("HEAD", "/", CK_HEAD)
check("HEAD / with the sala cookie: 200 and a stackshot_ui too", st == 200 and len(ui_cookies(rh)) == 1, (st, rh))

# the issued session works alone, and a session of the board is how the owner goes on
if "an end an hour away" in issued:
    mine = parts(issued["an end an hour away"])[0]
    st, rh, bd, ver = call("GET", "/", None, mine)
    check("the issued session alone opens the board, with no verify call and no new cookie", st == 200 and not ver and not all_cookies(rh), (st, ver, all_cookies(rh)))
    st, rh, bd, ver = call("GET", "/items/a1", CK_1H, mine)
    check("a valid stackshot_ui of the request wins: nothing is set and sala is not asked", st == 200 and not ver and not all_cookies(rh), (st, ver, all_cookies(rh)))

    # a person of another board of this host: no member here, and still a sign-in that nothing but a sign-out or another sign-in ends
    other = _signin._ui_sign(json.dumps({"email": "carol@example.invalid", "exp": NOW + HOUR, "iat": NOW}))
    st, rh, bd, ver = call("GET", "/", CK_1H, other)
    check("a valid stackshot_ui of a person who is no member of this board wins too", not ver and not ui_cookies(rh), (st, ver, all_cookies(rh)))

    # never renewed
    plain = REF_VALUE      # a normal sign-in's cookie, made at the start
    CLOCK[0] = 2 * HOUR
    try:
        st, rh, bd, ver = call("GET", "/items/a1", None, plain)
        check("the control: two hours on, a normal session is renewed", st == 200 and len(ui_cookies(rh)) == 1, (st, all_cookies(rh)))
        CLOCK[0] = 30 * 60
        st, rh, bd, ver = call("GET", "/", None, mine)
        check("half an hour on, the session is served and not renewed (no Set-Cookie)", st == 200 and not all_cookies(rh), (st, all_cookies(rh)))
        CLOCK[0] = 61 * 60
        st, rh, bd, ver = call("GET", "/", None, mine)
        check("after its end (the hour is up) the answer is the sign-in and nothing is set", st == 302 and (location(rh) or "").startswith("/ui/login") and not all_cookies(rh), (st, location(rh), all_cookies(rh)))
        st, rh, bd, ver = call("GET", "/", CK_1H, mine)
        check("after its end, the sala cookie (its end is the same hour) gives no new session", st == 302 and not ui_cookies(rh), (st, all_cookies(rh)))
    finally:
        CLOCK[0] = 0.0
    CK_NEW = sala("renew", expires=int(NOW + 30 * 60 + 20))
    st, rh, bd, ver = call("GET", "/", CK_NEW)
    check("the sala cookie's own end bounds the life of a session issued later (minutes left, not 24 h)", len(ui_cookies(rh)) == 1 and int(parts(ui_cookies(rh)[0])[1]["max-age"]) <= 30 * 60 + 20, all_cookies(rh))
    # an invalid stackshot_ui is replaced
    st, rh, bd, ver = call("GET", "/", sala("replace", expires=int(NOW + HOUR)), "not-a-session")
    check("an invalid stackshot_ui is replaced by the issued one", st == 200 and len(ui_cookies(rh)) == 1, (st, all_cookies(rh)))

# ---------------------------------------------------------------- no session: the normal answer, nothing set
BAD = {
    "no header": sala("nohdr"),
    "header not a number": sala("word", expires="soon"),
    "header a fraction": sala("frac", expires="12.5"),
    "header negative": sala("neg", expires="-5"),
    "header an exponent": sala("exp", expires="1e12"),
    "header empty": sala("empty", expires=""),
    "header in the past": sala("past", expires=int(NOW - 10)),
    "header an hour in the past": sala("past1h", expires=int(NOW - HOUR)),
    "no admin": sala("member", email=BEA, expires=int(NOW + HOUR)),
    "an address that is nobody's": sala("nobody", email="eve@example.invalid", expires=int(NOW + HOUR)),
    "verify 401": sala("401", status=401, expires=int(NOW + HOUR)),
    "verify 500": sala("500", status=500, expires=int(NOW + HOUR)),
    "verify too slow": sala("slow", expires=int(NOW + HOUR), delay=4.0),
    "cookie sala does not know": "SALA-SENTINEL-unknown-" + secrets.token_hex(4),
}
for label, ck in BAD.items():
    for path in ("/", "/items/a1"):
        st, rh, bd, ver = call("GET", path, ck)
        check(f"{label}, GET {path}: the sign-in (302 to /ui/login), nothing set", st == 302 and (location(rh) or "").startswith("/ui/login") and not all_cookies(rh), (st, location(rh), all_cookies(rh)))
st, rh, bd, ver = call("GET", "/", "bad value;x")
check("a value no cookie can be: the sign-in, sala not asked", st == 302 and not all_cookies(rh) and not ver, (st, ver))
st, rh, bd, ver = call("GET", "/")
check("no cookie at all (the main host's case): the sign-in as before, sala not asked", st == 302 and (location(rh) or "").startswith("/ui/login") and not all_cookies(rh) and not ver, (st, ver))
st, rh, bd, ver = call("GET", "/", None, "forged.value")
check("a forged stackshot_ui and no sala cookie: the sign-in, sala not asked", st == 302 and not all_cookies(rh) and not ver, (st, ver))
st, rh, bd, ver = call("GET", "/items/zzz-no-such", sala("noitem", expires=int(NOW + HOUR)))
check("an item the board lacks: 404 and nothing set", st == 404 and not ui_cookies(rh), (st, all_cookies(rh)))

# ---------------------------------------------------------------- only these two paths and methods
CK_ELSE = sala("else", expires=int(NOW + HOUR))
for method, path in (("POST", "/"), ("POST", "/items/a1"), ("POST", "/api/call-record"), ("POST", "/api/push/unsubscribe"), ("GET", "/api/call-record"), ("GET", "/api/anything"), ("POST", "/api/x"),
                     ("GET", "/client/items/a1"), ("GET", "/ui/login"), ("GET", "/ui/logout"), ("GET", "/ui/callback"), ("GET", "/items/a1/brief"), ("POST", "/items/a1/answer-frame"),
                     ("POST", "/items/a1/answer"), ("POST", "/items/a1/files"), ("GET", "/items/a1/"), ("GET", "/items/a1/x/y"), ("GET", "/index.html"), ("GET", "/render-stamp"),
                     ("GET", "/boards"), ("GET", "/healthz"), ("GET", "/app-signin/verify"), ("GET", "/some/page"), ("DELETE", "/"), ("PUT", "/items/a1")):
    st, rh, bd, ver = call(method, path, CK_ELSE)
    asks = path.startswith("/api/")      # the two root calls of the sala app ask sala themselves (their own proof, web/routes/app_root_calls.py): they still set no session
    check(f"{method} {path} with a good sala cookie: no stackshot_ui" + ("" if asks else ", sala not asked"), not ui_cookies(rh) and (asks or not ver), (st, all_cookies(rh), ver))

# ---------------------------------------------------------------- where the cookie is not looked at
CK_OFF = sala("off", expires=int(NOW + HOUR))
real_open = _signin._ui_open
_signin._ui_open = lambda: True
try:
    st, rh, bd, ver = call("GET", "/", CK_OFF)
    check("ui_open (the edge's sign-in, the main host's case): the page as ever, no cookie set, sala not asked", st == 200 and not all_cookies(rh) and not ver, (st, all_cookies(rh), ver))
finally:
    _signin._ui_open = real_open
saved = _cfg.CFG.pop("sala_app")
try:
    st, rh, bd, ver = call("GET", "/", CK_OFF)
    check("with no [sala_app] table the cookie is ignored: the sign-in, sala not asked", st == 302 and not all_cookies(rh) and not ver, (st, ver))
finally:
    _cfg.CFG["sala_app"] = saved

# ---------------------------------------------------------------- the app's cold start: the root with the app token and no Referer goes to the chat page
APP_UA = ("user-agent", "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/AP1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.0.0 Mobile Safari/537.36 salaapp/0.5.9")
WEB_UA = ("user-agent", "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
REF = ("referer", f"{BOARD}/items/a1")
MINE = parts(issued["an end an hour away"])[0] if "an end an hour away" in issued else "no-session"


def header(rh, name):
    return next((v for k, v in rh if k.lower() == name), None)


st, rh, bd, ver = call("GET", "/", None, MINE, extra=[APP_UA])
check("cold start (app token, no Referer, a session): 302 to /chat with Cache-Control no-store, no new cookie", st == 302 and location(rh) == "/chat" and header(rh, "cache-control") == "no-store"
      and not all_cookies(rh) and not ver, (st, location(rh), rh))
CK_COLD = sala("cold", expires=int(NOW + HOUR))
st, rh, bd, ver = call("GET", "/", CK_COLD, None, extra=[APP_UA])
check("cold start with only the sala cookie (no board session yet): 302 to /chat, no-store, and the same answer sets stackshot_ui", st == 302 and location(rh) == "/chat"
      and header(rh, "cache-control") == "no-store" and len(ui_cookies(rh)) == 1 and len(ver) == 1, (st, location(rh), rh))
if ui_cookies(rh):
    check("that stackshot_ui is the session of a fix grant for the owner", payload(ui_cookies(rh)[0]).get("email") == ADA and payload(ui_cookies(rh)[0]).get("fix") == 1, ui_cookies(rh))
    st, rh, bd, ver = call("GET", "/chat", None, parts(ui_cookies(rh)[0])[0], extra=[APP_UA])
    check("the redirect's cookie opens the board: /chat is no sign-in redirect", st != 302 or not (location(rh) or "").startswith("/ui/login"), (st, location(rh)))
st, rh, bd, ver = call("GET", "/chat", None, MINE, extra=[APP_UA])
check("the existing GET /chat still answers: 302 to /sessions/chat, no-store (the target of the cold start resolves)", st == 302 and location(rh) == "/sessions/chat" and header(rh, "cache-control") == "no-store", (st, location(rh), rh))
st, rh, bd, ver = call("GET", "/", None, MINE, extra=[APP_UA, REF])
check("app token with a Referer (a click on the home's own logo): the board home, 200", st == 200 and location(rh) is None and b"item a1" in bd, (st, location(rh)))
st, rh, bd, ver = call("GET", "/", None, MINE, extra=[WEB_UA])
check("a browser with no Referer and a session: the board home, 200", st == 200 and location(rh) is None and b"item a1" in bd, (st, location(rh)))
st, rh, bd, ver = call("GET", "/", None, MINE, extra=[])
check("no User-Agent at all and a session: the board home, 200", st == 200 and location(rh) is None, (st, location(rh)))
st, rh, bd, ver = call("GET", "/?item=a1", None, MINE, extra=[APP_UA])
st2, rh2, bd2, ver2 = call("GET", "/?item=a1", None, MINE, extra=[WEB_UA])
check("app token with a query string: answered as for a browser, no redirect to the chat page", location(rh) != "/chat" and (st, location(rh), bd) == (st2, location(rh2), bd2), (st, location(rh), st2, location(rh2)))
st, rh, bd, ver = call("GET", "/", None, None, extra=[APP_UA])
check("app token, no session, no sala cookie: the sign-in redirect as before", st == 302 and (location(rh) or "").startswith("/ui/login") and not all_cookies(rh), (st, location(rh)))
st, rh, bd, ver = call("GET", "/", BAD["verify 401"], None, extra=[APP_UA])
check("app token, a sala cookie sala refuses, no session: the sign-in redirect as before", st == 302 and (location(rh) or "").startswith("/ui/login") and not all_cookies(rh), (st, location(rh)))
st, rh, bd, ver = call("HEAD", "/", None, MINE, extra=[APP_UA])
check("HEAD / with the app token and a session: unchanged (200, no redirect)", st == 200 and location(rh) is None, (st, location(rh)))
st, rh, bd, ver = call("GET", "/items/a1", None, MINE, extra=[APP_UA])
check("any other path with the app token and no Referer: unchanged (the item page, 200)", st == 200 and b"item a1" in bd, (st, location(rh)))
_signin._ui_open = lambda: True
try:
    st, rh, bd, ver = call("GET", "/", None, MINE, extra=[APP_UA])
    check("the address whose sign-in is the edge's (ui_open): the board home as ever, 200", st == 200 and location(rh) is None, (st, location(rh)))
finally:
    _signin._ui_open = real_open
saved = _cfg.CFG.pop("sala_app")
try:
    st, rh, bd, ver = call("GET", "/", None, MINE, extra=[APP_UA])
    check("with no [sala_app] table: the board home as ever, 200", st == 200 and location(rh) is None, (st, location(rh)))
finally:
    _cfg.CFG["sala_app"] = saved

# ---------------------------------------------------------------- /chat and /s/<name>
st, rh, bd, ver = call("GET", "/chat")
check("GET /chat: 302 to /sessions/chat", st == 302 and location(rh) == "/sessions/chat" and not all_cookies(rh) and not ver, (st, location(rh)))
st, rh, bd, ver = call("HEAD", "/chat")
check("HEAD /chat: 302 to /sessions/chat", st == 302 and location(rh) == "/sessions/chat", (st, location(rh)))
st, rh, bd, ver = call("GET", "/s/alpha-build")
check("GET /s/<name>: 302 to /sessions/s/<name>", st == 302 and location(rh) == "/sessions/s/alpha-build", (st, location(rh)))
for raw, want in (("/s/a%20b", "/sessions/s/a%20b"), ("/s/caf%C3%A9", "/sessions/s/caf%C3%A9"), ("/s/x%0d%0aSet-Cookie:%20a=b", "/sessions/s/x%0D%0ASet-Cookie%3A%20a%3Db"),
                  ("/s/%5C%5Cevil.example", "/sessions/s/%5C%5Cevil.example"), ("/s/a%3Fb%3D1%23c", "/sessions/s/a%3Fb%3D1%23c"), ("/s/%3A%2F%2Fevil.example", None),
                  ("/s/a;b,c", "/sessions/s/a%3Bb%2Cc"), ("/s/a?next=//evil.example", "/sessions/s/a"), ("/s/%E2%80%AEx", "/sessions/s/%E2%80%AEx")):
    st, rh, bd, ver = call("GET", raw)
    loc = location(rh) or ""
    if want is None:
        check(f"GET {raw}: no redirect off the board", not (300 <= st < 400) or loc.startswith(("/sessions/s/", "/ui/login?")), (st, loc))
        continue
    check(f"GET {raw}: 302 to {want}", st == 302 and loc == want, (st, loc))
    check(f"GET {raw}: the Location is a path under /sessions/s/ with no host, scheme, backslash or control character", loc.startswith("/sessions/s/") and "//" not in loc and "\\" not in loc and "://" not in loc
          and not re.search(r"[\x00-\x20\x7f]", loc), loc)
for raw in ("/s/..", "/s/.", "/s", "/s/", "/chat/x", "/s/a/b", "/s/a%2Fb", "/s//evil.example"):
    st, rh, bd, ver = call("GET", raw)
    check(f"GET {raw}: no redirect to anywhere but a /sessions/ path or the board's own sign-in", not (300 <= st < 400) or (location(rh) or "").startswith(("/sessions/", "/ui/login?")), (st, location(rh)))
    check(f"GET {raw}: not the /s/<name> redirect (no one-segment name)", location(rh) != "/sessions/s/" and not (location(rh) or "").startswith(("/sessions/s/..", "/sessions/s/.")), (st, location(rh)))
for method in ("POST", "PUT", "DELETE"):
    st, rh, bd, ver = call(method, "/chat")
    check(f"{method} /chat is no redirect", not (300 <= st < 400), (st, location(rh)))
st, rh, bd, ver = call("GET", "/chat", CK_ELSE)
check("GET /chat with a sala cookie: a plain redirect, no session, sala not asked", st == 302 and not all_cookies(rh) and not ver, (st, all_cookies(rh), ver))


# ---------------------------------------------------------------- the sidebar's other pages: the same session, at the root address and (child run) under the board's name
COUNT[0] = True


def nav_call(method, path, sala_cookie=None, mode="navigate"):
    """Like `call`, with the browser's Sec-Fetch-Mode of choice (a script's fetch says `cors`)."""
    n = len(verifies)
    hs = [("accept", "text/html"), ("sec-fetch-mode", mode)] + ([("cookie", f"__Host-sala_app={sala_cookie}")] if sala_cookie is not None else [])
    st, rh, bd = asgi(method, path, headers=hs)
    EVERY.append((rh, bd))
    return st, rh, bd, verifies[n:]


def is_login(st, rh):
    return st == 302 and (location(rh) or "").startswith(("/ui/login", f"{PREFIX}/ui/login"))


PAGES_NEW = ["/closed", "/projects", "/projects/some-page", "/projects/some-page/sub", "/search?q=item", "/runners", "/audits", "/canvas/7", "/canvas/7/versions/20260101T000000.000000Z"]
FORMS = [""] + ([PREFIX] if PREFIX else [])
def fresh(**kw):      # sala's answers are kept 60 seconds per cookie: one cookie per request, so each call to sala is seen
    return sala("pages", **({"expires": int(NOW + HOUR)} | kw))



for form in FORMS:
    where = f"under {form}" if form else "at the root"
    for page in PAGES_NEW:
        path = form + page
        st, rh, bd, ver = nav_call("GET", path, fresh())
        sc = ui_cookies(rh)
        check(f"GET {path} ({where}) with the sala cookie: not the sign-in, sala asked once", not is_login(st, rh) and len(ver) == 1, (st, location(rh), ver))
        if page.startswith(("/closed", "/search", "/runners", "/audits", "/projects")) and not page.startswith("/projects/"):
            check(f"GET {path} ({where}) with the sala cookie: the page (200; the old root address under a name is moved under it) and one stackshot_ui of a sign-in, marked fix", (st == 200 or (PREFIX and not form and st == 302 and (location(rh) or "").startswith(PREFIX + "/"))) and len(sc) == 1 and payload(sc[0]).get("email") == ADA and payload(sc[0]).get("fix") == 1, (st, all_cookies(rh)))
        check(f"GET {path} ({where}): a cookie is set only on an answer that is no error", (not sc) or st < 400, (st, sc))
        st, rh, bd, ver = nav_call("GET", path)
        check(f"GET {path} ({where}) with no cookie: the sign-in as before, nothing set, sala not asked", is_login(st, rh) and not all_cookies(rh) and not ver, (st, location(rh), ver))
        st, rh, bd, ver = nav_call("GET", path, fresh(email=BEA))
        check(f"GET {path} ({where}) with the sala cookie of a non-admin: the sign-in, nothing set", is_login(st, rh) and not ui_cookies(rh), (st, location(rh), all_cookies(rh)))
        st, rh, bd, ver = nav_call("GET", path, fresh(status=401))
        check(f"GET {path} ({where}) with a sala cookie sala refuses: the sign-in, nothing set", is_login(st, rh) and not ui_cookies(rh), (st, location(rh)))
        st, rh, bd, ver = nav_call("GET", path, fresh(), mode="cors")
        check(f"GET {path} ({where}) as a script's fetch with the sala cookie: no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver, all_cookies(rh)))
        for method in ("POST", "PUT", "DELETE"):
            st, rh, bd, ver = nav_call(method, path, fresh())
            check(f"{method} {path} ({where}) with the sala cookie: no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver, all_cookies(rh)))
        st, rh, bd, ver = nav_call("HEAD", path, fresh())
        check(f"HEAD {path} ({where}) with the sala cookie: sala asked once, not the sign-in", not is_login(st, rh) and len(ver) == 1, (st, location(rh), ver))
    for other in ("/runners.json", "/landed", "/routing/a1", "/audit/status", "/client/items/a1", "/client/canvases/7", "/api/x", "/keys/x", "/app-signin/start", "/canvas/7/raw", "/canvas/7/revision",
                  "/projects/some-page.html", "/projects/", "/projects/x.json", "/projects/x.md", "/projects//x", "/items/a1/brief", "/closed/x", "/ui/logout", "/prefs/lang"):
        st, rh, bd, ver = nav_call("GET", form + other, fresh())
        check(f"GET {form + other} ({where}) with the sala cookie: no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver, all_cookies(rh)))
    if form:      # the board's home under its name and an item, through the same check
        for page in ("/", "/items/a1"):
            st, rh, bd, ver = nav_call("GET", form + page, fresh())
            check(f"GET {form + page} with the sala cookie: the page (200) and one stackshot_ui", st == 200 and len(ui_cookies(rh)) == 1 and len(ver) == 1, (st, location(rh), all_cookies(rh)))
        st, rh, bd, ver = nav_call("GET", form + "/items/a1")
        check(f"GET {form}/items/a1 with no cookie: the sign-in, nothing set", is_login(st, rh) and not all_cookies(rh), (st, location(rh)))

if PREFIX:
    mine = parts(ui_cookies(nav_call("GET", PREFIX + "/closed", fresh())[1])[0])[0]
    n = len(verifies)
    st, rh, bd = asgi("GET", PREFIX + "/closed", headers=[("accept", "text/html"), ("sec-fetch-mode", "navigate"), ("cookie", f"__Host-sala_app={fresh()}; stackshot_ui={mine}")])
    check("under the board's name, a valid stackshot_ui wins: sala not asked, no new cookie", st == 200 and len(verifies) == n and not all_cookies(rh), (st, all_cookies(rh)))
    st, rh, bd, ver = nav_call("GET", "/zz/closed", fresh())
    check("another board's name with the sala cookie: no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver))
else:
    child = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "APP_ROOT_PREFIX": "1"}, capture_output=True, text=True, timeout=900)
    out = (child.stdout + child.stderr).strip().splitlines()
    check("the same file run again with the board served under its name passes", child.returncode == 0, "\n".join([l for l in out if l.startswith("FAIL") or "Error" in l][:12] + out[-2:]))

# ---------------------------------------------------------------- the answer frame: the iframe a page of the app holds (web/routes/answer_frame.py)
from stackshot.core import members as _members
from stackshot.web import uiprefs as _uiprefs
from stackshot.web.answers import _answer_token

_uiprefs.set_frame_origins(ADA, [BOARD]); _uiprefs.set_frame_origins(BEA, [BOARD])      # the frame exists only for a person with origins of their own
for i, who, word in ((2, "bea", "BEAWORD"), (3, "ada", "ADAWORD")):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"item a{i}", "description": "- A fixture item.", "status": "open", "updated": NOW - HOUR, "state_updated": NOW - HOUR,
        "confirmed": NOW - HOUR, "metadata": {"mover": who, "needs": ["decision"], "ask": f"Decide: ship {word} · Recommend: yes · Stakes: low · By: Fri",
                                              "options": [{"label": "Ship it", "line": "Ship it.", "recommended": True}, {"label": "Hold it", "line": "Wait.", "recommended": False}]}}))
IFRAME = [("accept", "text/html"), ("sec-fetch-mode", "navigate"), ("sec-fetch-dest", "iframe"), ("sec-fetch-site", "same-origin"), ("referer", f"{BOARD}{PREFIX}/chat"), APP_UA]


def frame_get(path, sala_cookie):
    """The app's iframe request; under a board's name the old root address moves once, and the browser follows with the cookie that answer set."""
    st, rh, bd = asgi("GET", path, IFRAME + [("cookie", f"__Host-sala_app={sala_cookie}")])
    EVERY.append((rh, bd)); first = ui_cookies(rh)
    if st == 302 and (location(rh) or "").startswith(PREFIX + "/items/") and first:
        st, rh, bd = asgi("GET", location(rh), IFRAME + [("cookie", f"__Host-sala_app={sala_cookie}; stackshot_ui={parts(first[0])[0]}")])
        EVERY.append((rh, bd))
    return st, rh, bd, first


def lines_of(text):
    return logbuf.getvalue().count(text)


def answers(i):
    return json.loads((T / f"store/a/{i}.json").read_text(encoding="utf-8"))["metadata"].get("answers") or []


GRANTED, REFUSED = "app_root_session: answer frame session granted", "app_root_session: answer frame session refused"
for form in FORMS:
    where = f"under {form}" if form else "at the root"
    g, r, o = lines_of(GRANTED), lines_of(REFUSED), lines_of("item=a3 state=open")
    st, rh, bd, first = frame_get(form + "/items/a3/answer-frame", fresh())
    check(f"the app's iframe request ({where}): the frame, with the question and one fix session for the owner", st == 200 and b"ADAWORD" in bd and len(first) == 1 and payload(first[0]).get("email") == ADA
          and payload(first[0]).get("fix") == 1, (st, location(rh), first, bd[:200]))
    check(f"a granted frame request ({where}) leaves a line for the grant and one for the frame", lines_of(GRANTED) > g and lines_of("item=a3 state=open") > o and lines_of(REFUSED) == r)
    st, rh, bd, first = frame_get(form + "/items/a2/answer-frame", fresh())
    check(f"an item that asks another member ({where}): the owner gets the closed frame and none of the question", st == 200 and b"BEAWORD" not in bd and b'data-state="closed"' in bd, (st, bd[:600]))
    for label, ck in (("a member who is no owner", fresh(email=BEA)), ("a cookie sala refuses", fresh(status=401))):
        for key in ("a2", "a3"):
            g, r = lines_of(GRANTED), lines_of(REFUSED)
            st, rh, bd, first = frame_get(form + f"/items/{key}/answer-frame", ck)
            check(f"{label}, {key} ({where}): no session, nothing of the item, a refused line", not first and not ui_cookies(rh) and b"WORD" not in bd and lines_of(REFUSED) > r and lines_of(GRANTED) == g,
                  (st, location(rh), all_cookies(rh), bd[:200]))
    for look in ("/items/a3/answer-framz", "/items/a3/answer-frame/", "/items/a3/answer-frame.json", "/items/a3/x/answer-frame", "/items//answer-frame", "/items/answer-frame/x/y", "/item/a3/answer-frame"):
        st, rh, bd, ver = nav_call("GET", form + look, fresh())
        check(f"a path that only looks like the frame's, {form + look}: no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver, all_cookies(rh)))
    st, rh, bd, ver = nav_call("GET", form + "/items/a3/answer-frame", fresh(), mode="cors")
    check(f"the frame as a script's fetch ({where}): no session, sala not asked", not ui_cookies(rh) and not ver, (st, ver))
    for method, path in (("POST", "/items/a3/answer-frame"), ("POST", "/items/a3/answer"), ("POST", "/client/answer")):
        before = answers(3)
        body = urlencode({"token": _answer_token(ADA, "a3"), "choice": "Ship it"}).encode()
        st, rh, bd = asgi(method, form + path, [("cookie", f"__Host-sala_app={fresh()}"), ("origin", BOARD), ("content-type", "application/x-www-form-urlencoded")], body)
        check(f"{method} {form + path} with the app cookie alone: no session and nothing recorded", not ui_cookies(rh) and answers(3) == before, (st, all_cookies(rh)))

# the answer itself: sent from the frame, under the session the frame request was given
st, rh, bd, first = frame_get(PREFIX + "/items/a3/answer-frame", fresh())
html = bd.decode()
field = lambda name: (re.search(rf'name="{name}" value="([^"]*)"', html) or [None, ""])[1]
action = (re.search(r'action="([^"]*/items/a3/answer)"', html) or [None, ""])[1]
check("the frame's form posts to the item's answer route with a token", action and field("token"), (action, html[:400]))
if first and action:
    st, rh, bd = asgi("POST", action, [("cookie", f"stackshot_ui={parts(first[0])[0]}"), ("origin", BOARD), ("content-type", "application/x-www-form-urlencoded")],
                      urlencode({"token": field("token"), "ref": field("ref"), "choice": "Ship it"}).encode())
    check("the pick sent from the frame is recorded under the owner", len(answers(3)) == 1 and _members.recorded_by(answers(3)[0]) == "ada" and answers(3)[0].get("choice") == "Ship it", (st, location(rh), answers(3), bd[:200]))

# ---------------------------------------------------------------- the log, and no cookie value anywhere
time.sleep(0.2)
log = logbuf.getvalue()
lines = [l for l in log.splitlines() if l.startswith("access ") and '"event":"signin"' in l.replace(" ", "") and "sala_app" in l]
check("one signin line per session issued, each names the address and the way", len(lines) >= 5 and all(ADA in l for l in lines), (len(lines), lines[:2]))
leaked = [v for v in SALA if v in log or any(v in " ".join(f"{k}: {x}" for k, x in rh) or v.encode() in bd for rh, bd in EVERY)]
check("no sala cookie value in any header or body of any answer, nor in the log capture", not leaked, [v[:20] for v in leaked])
check("no stackshot_ui value in the log capture", not any(parts(v)[0] in log for v in issued.values()), None)

httpd.shutdown(); httpd.server_close()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
