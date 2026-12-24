"""tests/frontdoor_scenario.py: the front door (stackshot/frontdoor/), offline and hermetic.

Three stand-in boards, one stand-in brain (OAuth client credentials, a tool list that depends on the credential's scope) and the front door itself run
in this process on 127.0.0.1 ephemeral ports; the test plays the reverse proxy (it sets the identity header) and the client. Nothing leaves the machine.

    tests/run-suite frontdoor        → exit 0 / 1

Checked: the identity functions (sign/verify: tamper, expiry, a wrong secret); the config notes and the secret-file reader; the list (a board's own schemas
plus an optional `board`; only the caller's backends; no caller → empty); routing and every refusal text; 45 concurrent calls over 3 sessions (no
cross-talk, the caller's identity at the board); the caller's own credentials never at a backend; streaming progress and logs while the call runs; a
backend that is down (a warning, a call error, none answered, /healthz 503); the brain's credential-limited list and the refusal that follows from it;
a backend that accepts a connection and never answers (every wait is bounded); a board tool with a `board` property of its own; a member removed on an open session;
the composed instructions; the entry point as a subprocess. Every server and the temp folder are removed at the end, pass or fail.
"""
import asyncio, base64, gc, json, os, pathlib, socket, subprocess, sys, threading, time, urllib.error, urllib.request, warnings
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

tmp = _scratch.mkdtemp(prefix="frontdoor-"); T = pathlib.Path(tmp)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

import uvicorn
from fastmcp import Client, Context, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import NotFoundError, ToolError
from fastmcp.server.dependencies import get_http_headers
from fastmcp.server.middleware import Middleware
from starlette.responses import JSONResponse

from stackshot.core import config as cfgmod, frontdoor_config as fc
from stackshot.frontdoor import app as fdapp, backend as fdback, config as fdconf, identity as ident, instructions as fdinstr, provider as fdprov

# ------------------------------------------------------------------------------------------------ files
def secret_file(name, value, mode=0o600):
    p = T / name
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")
    os.chmod(p, mode)
    return str(p)

IDENT_SECRET = "identity-secret-0123456789"
ident_file = secret_file("identity.key", IDENT_SECRET)
BOARD_TOK = {n: f"BOARDTOK-{n}-0123456789abcdef" for n in "abc"}
board_tok_file = {n: secret_file(f"board-{n}.token", BOARD_TOK[n]) for n in "abc"}
cid_file = secret_file("brain.cid", "cid-rw"); csec_file = secret_file("brain.csec", "brain-secret-rw-0123456789")
members_path = T / "members.json"
MEMBERS = {"alice": ["a"], "bob": ["a", "b"], "carol": [], "dave": ["b", "brain"], "erin": ["a", "c"], "fred": ["brain"], "gina": ["a", "b", "c", "brain"], "zoe": []}
members_path.write_text(json.dumps(MEMBERS))
CALLER = "CALLER-"          # every credential the test's client sends to the front door starts with this: none may reach a backend

# ------------------------------------------------------------------------------------------------ in-process servers
class Server:
    """An ASGI app on 127.0.0.1:<ephemeral port>, in its own thread; stop() ends it and frees the port."""
    def __init__(self, app, sock=None):
        self.sock = sock or socket.socket();
        if sock is None: self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.srv = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=3))
        self.th = threading.Thread(target=lambda: self.srv.run(sockets=[self.sock]), daemon=True)
        self.up = False
    def start(self):
        self.th.start()
        for _ in range(200):
            if self.srv.started: self.up = True; return self
            time.sleep(0.05)
        raise RuntimeError("stand-in server did not start")
    def stop(self):
        if not self.up: return
        self.srv.should_exit = True; self.th.join(15); self.up = False
        try: self.sock.close()
        except OSError: pass
    @property
    def url(self): return f"http://127.0.0.1:{self.port}"

class Hang:
    """A listener that accepts connections and never answers: what a backend that is up but wedged looks like. stop() closes every connection and the port."""
    def __init__(self):
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.sock.listen(32)
        self.port = self.sock.getsockname()[1]; self.conns = []; self.stopping = False
        self.th = threading.Thread(target=self._run, daemon=True)
    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stopping:
            try: c, _ = self.sock.accept(); self.conns.append(c)
            except socket.timeout: continue
            except OSError: return
    def start(self): self.th.start(); return self
    def stop(self):
        self.stopping = True; self.th.join(5)
        for c in self.conns:
            try: c.close()
            except OSError: pass
        try: self.sock.close()
        except OSError: pass
    @property
    def url(self): return f"http://127.0.0.1:{self.port}"

class Drip(Hang):
    """A listener that answers by dripping: it sends `prefix` at once, then one `fill` byte every `gap` seconds for as long as the connection stays open
    (a health URL that answers a line and never finishes, or never finishes its first line). One thread per connection; stop() ends them all."""
    def __init__(self, prefix=b"", gap=0.3, fill=b"y"):
        super().__init__(); self.prefix, self.gap, self.fill = prefix, gap, fill; self.drippers = []
    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stopping:
            try: c, _ = self.sock.accept()
            except socket.timeout: continue
            except OSError: return
            self.conns.append(c); t = threading.Thread(target=self._drip, args=(c,), daemon=True); self.drippers.append(t); t.start()
    def _drip(self, c):
        try:
            if self.prefix: c.sendall(self.prefix)
            while not self.stopping: time.sleep(self.gap); c.sendall(self.fill)
        except OSError: pass
    def stop(self):
        super().stop()
        for t in self.drippers: t.join(5)

class Catch(Hang):
    """A listener that records the request bytes each connection sends (up to the blank line) in .requests and answers 200 with no body."""
    def __init__(self):
        super().__init__(); self.requests = []
    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stopping:
            try: c, _ = self.sock.accept()
            except socket.timeout: continue
            except OSError: return
            self.conns.append(c); c.settimeout(2)
            try:
                got = b""
                while b"\r\n\r\n" not in got:
                    d = c.recv(4096)
                    if not d: break
                    got += d
                self.requests.append(got)
                c.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError: pass

class Flood(Hang):
    """A listener that answers with `total` bytes of one letter and no newline, then holds the connection open."""
    def __init__(self, total):
        super().__init__(); self.total = total; self.flooders = []
    def _run(self):
        self.sock.settimeout(0.2)
        while not self.stopping:
            try: c, _ = self.sock.accept()
            except socket.timeout: continue
            except OSError: return
            self.conns.append(c); t = threading.Thread(target=self._flood, args=(c,), daemon=True); self.flooders.append(t); t.start()
    def _flood(self, c):
        c.settimeout(0.5); sent = 0
        while not self.stopping:
            try:
                if sent < self.total: sent += c.send(b"a" * min(16384, self.total - sent))
                else: time.sleep(0.1)
            except socket.timeout: continue
            except OSError: return
    def stop(self):
        super().stop()
        for t in self.flooders: t.join(5)

SERVERS = []
RECORDS = []              # one row per request that reached a stand-in's door

class Edge:
    """ASGI wrapper of a stand-in backend: records every request (header kinds, never values) and refuses what does not carry the backend's own credential."""
    def __init__(self, app, name, ok_auth, www_authenticate=None):
        self.app, self.name, self.ok_auth, self.www = app, name, ok_auth, www_authenticate
    async def __call__(self, scope, receive, send):
        if scope["type"] != "http": return await self.app(scope, receive, send)
        h = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        everything = " ".join(h.values())
        path = scope["path"]
        RECORDS.append({"backend": self.name, "path": path, "method": scope["method"], "caller_cred": CALLER in everything, "cookie": "cookie" in h, "apikey": "x-api-key" in h,
                        "identity": h.get(ident.HEADER), "auth": h.get("authorization", ""), "direct": "x-test-direct" in h})
        open_route = path == "/healthz" or path.startswith("/.well-known") or path == "/token"
        if not open_route and not self.ok_auth(h.get("authorization", "")):
            hdr = [(b"content-type", b"text/plain")] + ([(b"www-authenticate", self.www.encode())] if self.www else [])
            await send({"type": "http.response.start", "status": 401, "headers": hdr}); await send({"type": "http.response.body", "body": b"no"}); return
        await self.app(scope, receive, send)

BOARD_TEXT = {"a": "BOARD A INSTRUCTIONS: use brief first.\nSecond line with  double  spaces.", "b": "BOARD B INSTRUCTIONS: a different text.", "c": None}
BOARD_TEXT["c"] = BOARD_TEXT["a"]          # board c has board a's text: the front door shows one block for both

def make_board(marker):
    m = FastMCP("board-" + marker, instructions=BOARD_TEXT[marker])
    @m.tool
    def brief(project: str = "", limit: int = 5) -> str:
        """The brief of the board (a stand-in)."""
        return f"board-{marker} brief project={project!r} limit={limit}"
    @m.tool
    def get(id: str, fields: list[str] | None = None) -> dict:
        """One item (a stand-in)."""
        return {"board": marker, "id": id, "fields": fields or []}
    @m.tool
    def whoami() -> str:
        """What this board process sees of the caller."""
        h = get_http_headers(include_all=True)
        return json.dumps({"board": marker, "identity": h.get(ident.HEADER), "authorization": h.get("authorization", "")})
    @m.tool
    async def stream(seconds: float, interval: float, ctx: Context) -> str:
        """A long call that reports progress and logs every `interval` seconds."""
        n = max(1, int(seconds / interval))
        for i in range(n):
            await asyncio.sleep(interval)
            await ctx.report_progress(i + 1, n, f"tick {i + 1}")
            await ctx.info(f"board-{marker} tick {i + 1}/{n}")
        return f"board-{marker} streamed {n}"
    @m.tool
    def refuse() -> str:
        """Always fails with the board's own error."""
        raise ToolError("the board says no, with its own words")
    @m.custom_route("/healthz", methods=["GET"])
    async def healthz(request):
        return JSONResponse({"ok": True})
    return m

BRAIN_TEXT = "BRAIN INSTRUCTIONS: search before you answer."
ADMIN_TOOLS = ("admin_stats", "admin_drop")
OAUTH = {"requests": 0, "granted": [], "rotated_id": None}
BRAIN = {}

def token_scopes():
    a = get_http_headers(include_all=True).get("authorization", "")
    return a[len("Bearer TOK-"):].split(".") if a.startswith("Bearer TOK-") else []

class ScopeList(Middleware):
    """The stand-in brain lists what the credential's scope allows, and (as a real one does) answers an unlisted call as an unknown tool."""
    async def on_list_tools(self, context, call_next):
        tools = await call_next(context)
        return [t for t in tools if t.name not in ADMIN_TOOLS or "admin" in token_scopes()]
    async def on_call_tool(self, context, call_next):
        if context.message.name in ADMIN_TOOLS and "admin" not in token_scopes(): raise NotFoundError(f"Unknown tool: {context.message.name}")
        return await call_next(context)

def make_brain():
    m = FastMCP("brain", instructions=BRAIN_TEXT)
    @m.tool
    def get_page(slug: str) -> str:
        """Read a page."""
        return f"page {slug}"
    @m.tool
    def put_page(slug: str, content: str) -> str:
        """Write a page."""
        return f"wrote {slug} ({len(content)} chars)"
    @m.tool
    def search(query: str) -> str:
        """Search."""
        return f"hits for {query}"
    @m.tool
    def admin_stats() -> str:
        """Admin only."""
        return "stats"
    @m.tool
    def admin_drop(slug: str) -> str:
        """Admin only."""
        return "dropped"
    m.add_middleware(ScopeList())
    @m.custom_route("/healthz", methods=["GET"])
    async def healthz(request):
        return JSONResponse({"ok": True})
    base = lambda: BRAIN["base"]
    @m.custom_route("/.well-known/oauth-protected-resource/mcp", methods=["GET"])
    async def prm(request):
        return JSONResponse({"resource": base() + "/mcp", "authorization_servers": [base()], "scopes_supported": ["read", "write", "admin"]})
    @m.custom_route("/.well-known/oauth-protected-resource", methods=["GET"])
    async def prm2(request):
        return JSONResponse({"resource": base() + "/mcp", "authorization_servers": [base()], "scopes_supported": ["read", "write", "admin"]})
    @m.custom_route("/.well-known/oauth-authorization-server", methods=["GET"])
    async def asm(request):
        return JSONResponse({"issuer": base(), "authorization_endpoint": base() + "/authorize", "token_endpoint": base() + "/token", "response_types_supported": ["code"],
                             "grant_types_supported": ["client_credentials"], "token_endpoint_auth_methods_supported": ["client_secret_basic", "client_secret_post"],
                             "scopes_supported": ["read", "write", "admin"]})
    @m.custom_route("/token", methods=["POST"])
    async def token(request):
        OAUTH["requests"] += 1
        form = {k: v for k, v in (kv.split("=", 1) for kv in (await request.body()).decode().split("&") if "=" in kv)}
        auth = request.headers.get("authorization", "")
        cid = csec = ""
        if auth.lower().startswith("basic "):
            cid, _, csec = base64.b64decode(auth[6:]).decode().partition(":")
        else:
            cid, csec = form.get("client_id", ""), form.get("client_secret", "")
        known = {"cid-rw": ("brain-secret-rw-0123456789", {"read", "write"}), "cid-admin": ("brain-secret-admin-0123456789", {"read", "write", "admin"})}
        ok = cid in known and known[cid][0] == csec
        if not ok: return JSONResponse({"error": "invalid_client"}, status_code=401)
        asked = sorted(set(form.get("scope", "").replace("+", " ").replace("%20", " ").split()))
        got = sorted(known[cid][1])          # a registered client gets what it was registered for
        OAUTH["granted"].append((cid, asked))
        return JSONResponse({"access_token": "TOK-" + ".".join(got), "token_type": "Bearer", "expires_in": 3600, "scope": " ".join(got)})
    return m

def start_servers():
    out = {}
    for n in "abc":
        srv = Server(Edge(make_board(n).http_app(path="/mcp"), n, lambda a, n=n: a == "Bearer " + BOARD_TOK[n]))
        out[n] = srv; SERVERS.append(srv)
    sock = socket.socket(); sock.bind(("127.0.0.1", 0)); BRAIN["base"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
    www = f'Bearer resource_metadata="{BRAIN["base"]}/.well-known/oauth-protected-resource/mcp"'
    out["brain"] = Server(Edge(make_brain().http_app(path="/mcp"), "brain", lambda a: a.startswith("Bearer TOK-"), www), sock); SERVERS.append(out["brain"])
    for s in out.values(): s.start()
    return out

def port_free(port):
    s = socket.socket(); s.settimeout(1)
    try: return s.connect_ex(("127.0.0.1", port)) != 0
    finally: s.close()

def http_get(url, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=10) as r: return r.status, r.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()

def front_cfg(servers, **over):
    t = {"listen_port": 8999, "identity_header": "X-Forwarded-User", "identity_secret_file": ident_file, "members_file": str(members_path), "health_cache_seconds": 0,
         "preface": "TEST PREFACE: the front door.",
         "backends": [{"name": n, "kind": "board", "url": servers[n].url + "/mcp", "token_file": board_tok_file[n]} for n in "abc"]
                     + [{"name": "brain", "kind": "brain", "url": servers["brain"].url + "/mcp", "oauth": {"client_id_file": cid_file, "client_secret_file": csec_file, "scopes": ["read", "write"]}}]}
    t.update(over)
    return {"frontdoor": t}

# ------------------------------------------------------------------------------------------------ 1. identity: sign / verify (pure)
S1, S2 = b"identity-secret-0123456789", b"another-secret-0123456789"
v = ident.sign(S1, "alice@example.test", now=1000)
check("identity: a signed identity verifies to the same identity", ident.verify(S1, v, now=1010) == "alice@example.test", v)
check("identity: the value is v1.<identity>.<time>.<mac> with nothing readable but the identity", v.count(".") == 3 and v.startswith("v1.") and "alice" not in v, v)
check("identity: a wrong secret does not verify", ident.verify(S2, v, now=1010) is None)
for label, bad in (("the identity swapped", v.replace(v.split(".")[1], base64.urlsafe_b64encode(b"mallory").decode().rstrip("="))), ("the time changed", ".".join([*v.split(".")[:2], "1001", v.split(".")[3]])),
                   ("the mac cut", v[:-4]), ("one hex digit flipped", v[:-1] + ("0" if v[-1] != "0" else "1")), ("no mac", ".".join(v.split(".")[:3])), ("empty", ""), ("garbage", "not a signed value"),
                   ("another version", "v2" + v[2:]), ("extra part", v + ".x")):
    check(f"identity: tampered ({label}) does not verify", ident.verify(S1, bad, now=1010) is None, bad)
check("identity: older than max_age (300 s) does not verify, 299 s does", ident.verify(S1, v, now=1000 + 301) is None and ident.verify(S1, v, now=1000 + 299) == "alice@example.test")
check("identity: a time more than 30 s ahead of the verifier does not verify, 10 s ahead does", ident.verify(S1, v, now=1000 - 31) is None and ident.verify(S1, v, now=1000 - 10) == "alice@example.test")
import hashlib, hmac as _hmac
def forged(version):
    body = f"{version}.{v.split('.')[1]}.1000"
    return f"{body}.{_hmac.new(S1, body.encode(), hashlib.sha256).hexdigest()}"
check("identity: a value with a correct mac under the right secret verifies (the helper forges as sign does)", ident.verify(S1, forged("v1"), now=1010) == "alice@example.test")
check("identity: a correctly signed value of another version does not verify", ident.verify(S1, forged("v2"), now=1010) is None)
check("identity: max_age is the caller's to set", ident.verify(S1, v, now=1100, max_age=50) is None and ident.verify(S1, v, now=1100, max_age=500) == "alice@example.test")
check("identity: None and a non-string never verify", ident.verify(S1, None, now=1000) is None and ident.verify(S1, 5, now=1000) is None)
check("identity: an empty secret verifies nothing", ident.verify(b"", v, now=1010) is None)
check("identity: a value signed with an empty secret verifies against an empty secret no more than against any other",
      ident.verify(b"", f"v1.{v.split('.')[1]}.1000." + _hmac.new(b"", f"v1.{v.split('.')[1]}.1000".encode(), hashlib.sha256).hexdigest(), now=1010) is None)
for label, args in (("an empty secret", (b"", "alice")), ("an empty identity", (S1, "")), ("a blank identity", (S1, "  "))):
    try: ident.sign(*args); check(f"identity: sign refuses {label}", False)
    except ValueError: check(f"identity: sign refuses {label}", True)
check("identity: an identity with symbols round-trips", ident.verify(S1, ident.sign(S1, "a.b+c@example.test/x y", now=5), now=5) == "a.b+c@example.test/x y")
_empty_body = f"{ident.VERSION}.{ident._b64(b'')}.5"       # sign() refuses an empty identity, so a value validly signed for one is built by hand
check("identity: a value validly signed for an empty identity is no identity (None, never an empty caller)", ident.verify(S1, _empty_body + "." + ident._mac(S1, _empty_body), now=5) is None)
check("identity: the time defaults to the clock",ident.verify(S1, ident.sign(S1, "zed")) == "zed")
check("identity: the header name is the one the docs give", ident.HEADER == "x-stackshot-identity", ident.HEADER)

# ------------------------------------------------------------------------------------------------ 2. config: notes, the settings, the secret-file reader
good = {"identity_header": "X-Forwarded-User", "identity_secret_file": ident_file, "members_file": str(members_path),
        "backends": [{"name": "a", "url": "http://127.0.0.1:1/mcp", "token_file": board_tok_file["a"]},
                     {"name": "brain", "kind": "brain", "url": "http://127.0.0.1:2/mcp", "oauth": {"client_id_file": cid_file, "client_secret_file": csec_file, "scopes": "read write"}}]}
st, notes = fc.parse({"frontdoor": good})
check("config: a good table gives no note", notes == [], notes)
check("config: the settings read (header lower-cased, defaults, backends, scopes)", st.present and st.identity_header == "x-forwarded-user" and st.host == "127.0.0.1" and st.port == 8020 and st.health_cache_seconds == 5
      and [b.name for b in st.backends] == ["a", "brain"] and st.backends[0].health_url == "http://127.0.0.1:1/healthz" and st.backends[1].oauth and st.backends[1].scopes == "read write"
      and st.brain().name == "brain" and [b.name for b in st.boards()] == ["a"], st)
check("config: no [frontdoor] table is no note and not present", fc.parse({}) == (fc.Settings(present=False), []) and fc.notes({}) == [])
check("config: the notes are part of the config's own notes (core/config.notes)", cfgmod.frontdoor_notes({"frontdoor": {**good, "listen_port": "x"}}) != [] and cfgmod.frontdoor_notes({}) == [])
def with_(**kw): return {"frontdoor": {**good, **kw}}
def bad_backend(**kw): return {"frontdoor": {**good, "backends": [{**good["backends"][0], **kw}, good["backends"][1]]}}
CASES = [
    ("listen_port out of range", with_(listen_port=70000), "listen_port"), ("listen_port a string", with_(listen_port="80"), "listen_port"), ("listen_port a bool", with_(listen_port=True), "listen_port"),
    ("listen_host not loopback", with_(listen_host="0.0.0.0"), "not the loopback address"), ("listen_host empty", with_(listen_host=""), "listen_host"),
    ("no identity_header", {"frontdoor": {k: v for k, v in good.items() if k != "identity_header"}}, "no identity_header"),
    ("identity_header Authorization", with_(identity_header="Authorization"), "identity_header"), ("identity_header Cookie", with_(identity_header="cookie"), "identity_header"),
    ("identity_header X-Api-Key", with_(identity_header="X-API-KEY"), "identity_header"), ("identity_header with a space", with_(identity_header="x user"), "identity_header"),
    ("no members_file", {"frontdoor": {k: v for k, v in good.items() if k != "members_file"}}, "no members_file"),
    ("no identity_secret_file", {"frontdoor": {k: v for k, v in good.items() if k != "identity_secret_file"}}, "no identity_secret_file"),
    ("identity_secret_file group-readable", with_(identity_secret_file=secret_file("loose.key", "identity-secret-0123456789", 0o640)), "identity_secret_file"),
    ("health_cache_seconds negative", with_(health_cache_seconds=-1), "health_cache_seconds"), ("health_cache_seconds a string", with_(health_cache_seconds="5"), "health_cache_seconds"),
    ("health_cache_seconds infinite", with_(health_cache_seconds=float("inf")), "health_cache_seconds"), ("health_cache_seconds 100000", with_(health_cache_seconds=100000), "health_cache_seconds"),
    ("health_cache_seconds 3601", with_(health_cache_seconds=3601), "health_cache_seconds"), ("health_cache_seconds nan", with_(health_cache_seconds=float("nan")), "health_cache_seconds"),
    ("backend_timeout_seconds zero", with_(backend_timeout_seconds=0), "backend_timeout_seconds"), ("backend_timeout_seconds negative", with_(backend_timeout_seconds=-5), "backend_timeout_seconds"),
    ("backend_timeout_seconds a string", with_(backend_timeout_seconds="10"), "backend_timeout_seconds"), ("backend_timeout_seconds a bool", with_(backend_timeout_seconds=True), "backend_timeout_seconds"),
    ("backend_timeout_seconds infinite", with_(backend_timeout_seconds=float("inf")), "backend_timeout_seconds"), ("backend_timeout_seconds 301", with_(backend_timeout_seconds=301), "backend_timeout_seconds"),
    ("backend_timeout_seconds nan", with_(backend_timeout_seconds=float("nan")), "backend_timeout_seconds"),
    ("preface empty", with_(preface="  "), "preface"), ("no backends", with_(backends=[]), "no backends"), ("backends not a list", with_(backends="a"), "backends is not a list"),
    ("backend not a table", with_(backends=["a"]), "is not a table"), ("backend without a name", bad_backend(name=""), "no usable name"), ("backend name with a slash", bad_backend(name="a/b"), "no usable name"),
    ("backend kind unknown", bad_backend(kind="proxy"), "neither"), ("backend url not http", bad_backend(url="ftp://x/mcp"), "url is not an http"),
    ("backend url with a password", bad_backend(url="http://u:p@127.0.0.1/mcp"), "url is not an http"), ("backend health_url bad", bad_backend(health_url="nope"), "health_url"),
    ("backend with both credentials", bad_backend(oauth={"client_id_file": cid_file, "client_secret_file": csec_file}), "both token_file and oauth"),
    ("backend with no credential", bad_backend(token_file=None), "no token_file and no oauth"), ("backend token_file not a path", bad_backend(token_file=7), "token_file is not a path"),
    ("backend token_file loose mode", bad_backend(token_file=secret_file("loose.token", "BOARDTOK-loose-0123456789", 0o644)), "token_file"),
    ("oauth without the secret file", bad_backend(token_file=None, oauth={"client_id_file": cid_file}), "oauth needs client_id_file"), ("oauth scopes a number", bad_backend(token_file=None, oauth={"client_id_file": cid_file, "client_secret_file": csec_file, "scopes": 5}), "scopes"),
    ("a second brain of the same board", {"frontdoor": {**good, "backends": [{**good["backends"][0]}, {**good["backends"][1], "board": "shared"}, {**good["backends"][1], "name": "brain2", "board": "shared"}]}}, "already serves"),
    ("a second brain with the name as its board", {"frontdoor": {**good, "backends": [*good["backends"], {**good["backends"][1], "name": "brain2", "board": "brain"}]}}, "already serves"),
    ("a brain whose board is not a name", {"frontdoor": {**good, "backends": [good["backends"][0], {**good["backends"][1], "board": "a/b"}]}}, "not a usable board name"),
    ("a repeated name", {"frontdoor": {**good, "backends": [*good["backends"], {**good["backends"][0]}]}}, "repeats the name"),
]
for name, cfg, want in CASES:
    _, ns = fc.parse(cfg)
    check(f"config note: {name} is named", any(want in n for n in ns), ns)
    check(f"config note: {name} reaches core/config.notes", any(want in n for n in cfgmod.notes(cfg)), cfgmod.notes(cfg)[-3:] if isinstance(cfgmod.notes(cfg), list) else None)
for key, bad_values, default, edges in (("health_cache_seconds", (float("inf"), 100000, 3601, -1, float("nan"), "5", True), 5.0, (0, 0.5, 3600)),
                                       ("backend_timeout_seconds", (0, -5, float("inf"), 301, float("nan"), "10", True), 10.0, (0.5, 10, 300))):
    check(f"config: {key} that is refused reads as {default:g}", all(getattr(fc.parse(with_(**{key: b}))[0], key) == default for b in bad_values), [(b, getattr(fc.parse(with_(**{key: b}))[0], key)) for b in bad_values])
    check(f"config: {key} at its edges ({', '.join(map(str, edges))}) is taken as written, with no note", all(fc.parse(with_(**{key: e}))[1] == [] and getattr(fc.parse(with_(**{key: e}))[0], key) == float(e) for e in edges), edges)
check("config: backend_timeout_seconds defaults to 10 and health_cache_seconds to 5", fc.parse({"frontdoor": good})[0].backend_timeout_seconds == 10.0 and fc.parse({"frontdoor": good})[0].health_cache_seconds == 5.0)
st_bad, _ = fc.parse(bad_backend(name="a/b"))
check("config: a wrong backend entry is left out and the others are served", [b.name for b in st_bad.backends] == ["brain"] and fc.blocking(st_bad) == [], st_bad.backends)
check("config: no backend at all, or no identity_header, or no members_file blocks the start", all(fc.blocking(fc.parse(c)[0]) for c in (with_(backends=[]), {"frontdoor": {k: v for k, v in good.items() if k != "identity_header"}}, {"frontdoor": {k: v for k, v in good.items() if k != "members_file"}}, {})))
st_two, ns_two = fc.parse({"frontdoor": {**good, "backends": [*good["backends"], {**good["backends"][1], "name": "brain2", "board": "side"}]}})
check("config: a second brain with a board of its own is served, with no note, and the labels are the board or the name",
      ns_two == [] and [b.name for b in st_two.brains()] == ["brain", "brain2"] and [b.label for b in st_two.brains()] == ["brain", "side"], (ns_two, st_two.backends))
try: fdconf.load(with_(backends=[])); check("config: load() raises ConfigError when it cannot serve", False)
except fdconf.ConfigError as e: check("config: load() raises ConfigError when it cannot serve", "no usable backend" in str(e), str(e))
check("config: the identity-header and secret-file notes never print a secret value", all(IDENT_SECRET not in n for _, cfg, _ in CASES for n in fc.parse(cfg)[1]))

def err(fn, *a, **k):
    try: fn(*a, **k); return None
    except fdconf.FileError as e: return str(e)
check("secret file: a good file reads (first non-empty line, trimmed)", fdconf.read_secret(ident_file, "x") == IDENT_SECRET)
e = err(fdconf.read_secret, secret_file("g.key", "identity-secret-0123456789", 0o640), "identity_secret_file"); check("secret file: group-readable is refused, and the value is not in the message", e and "identity_secret_file" in e and IDENT_SECRET not in e, e)
e = err(fdconf.read_secret, secret_file("o.key", "identity-secret-0123456789", 0o604), "x"); check("secret file: other-readable is refused", bool(e), e)
e = err(fdconf.read_secret, secret_file("short.key", "short"), "x"); check("secret file: a value under 16 characters is refused", e and "shorter than 16" in e and "short\n" not in e, e)
e = err(fdconf.read_secret, secret_file("empty.key", ""), "x"); check("secret file: an empty file is refused", e and "empty" in e, e)
e = err(fdconf.read_secret, secret_file("ctl.key", "abc\x07defghijklmnopqrstu"), "x"); check("secret file: a control character is refused", e and "non-printable" in e, e)
e = err(fdconf.read_secret, str(T / "nope.key"), "x"); check("secret file: a missing file is refused", bool(e), e)
e = err(fdconf.read_secret, str(T), "x"); check("secret file: a directory is refused", bool(e), e)
big = T / "big.key"; big.write_text("x" * 70000); os.chmod(big, 0o600)
e = err(fdconf.read_secret, str(big), "x"); check("secret file: a file over 64 KiB is refused unread", e and "larger" in e, e)
fifo = T / "fifo.key"; os.mkfifo(fifo, 0o600)
t0 = time.monotonic(); e = err(fdconf.read_secret, str(fifo), "x"); check("secret file: a FIFO is refused at once as not a regular file (no wait for a writer)", e and "not a regular file" in e and time.monotonic() - t0 < 2, (e, time.monotonic() - t0))
mm = T / "m1.json"; mm.write_text(json.dumps({"alice": ["a", " b ", 5, ""], " bob ": "a", "": ["a"], "c": []}))
check("members: read as member -> [names]; a bad value is a member of nothing; a blank name is dropped", fdconf.read_members(str(mm)) == {"alice": ["a", "b"], "bob": [], "c": []}, fdconf.read_members(str(mm)))
mm.write_text("[1]"); e = err(fdconf.read_members, str(mm)); check("members: a file that is not an object is refused", e and "JSON object" in e, e)
mm.write_text("{nope"); e = err(fdconf.read_members, str(mm)); check("members: a file that is not JSON is refused", e and "not valid JSON" in e, e)
mm.write_text("{}"); os.chmod(mm, 0o644); check("members: the members file may be world-readable (it holds names, not secrets)", err(fdconf.read_members, str(mm)) is None)

# ------------------------------------------------------------------------------------------------ the rest runs against live stand-ins
servers = start_servers()
SETTINGS, NOTES = fc.parse(front_cfg(servers))
check("setup: the stand-in front door's own config has no note", NOTES == [], NOTES)
front, door = fdapp.build(SETTINGS)
fd_server = Server(fdapp.asgi_app(front, door)); SERVERS.append(fd_server); fd_server.start()
FRONT = fd_server.url
fdprov.MISS_RECHECK_SECONDS = 0

def proxy_headers(user):
    """What the reverse proxy and the client send for `user`: the identity header the proxy sets, and the client's own credentials, in the three spellings."""
    return {"X-Forwarded-User": user, "authorization": f"Bearer {CALLER}{user}", "x-api-key": CALLER + user, "cookie": f"session={CALLER}{user}"}
def fclient(user, **kw): return Client(StreamableHttpTransport(FRONT + "/mcp", headers=proxy_headers(user)), mode="legacy", **kw)
def start_door(cfg):
    """A second front door over `cfg` on its own port: (its Door, its Server, its config notes)."""
    st, notes = fc.parse(cfg)
    f, d = fdapp.build(st); srv = Server(fdapp.asgi_app(f, d)); SERVERS.append(srv); srv.start()
    return d, srv, notes
def client_to(srv, user, **kw): return Client(StreamableHttpTransport(srv.url + "/mcp", headers=proxy_headers(user)), mode="legacy", **kw)
def direct_board(n): return Client(StreamableHttpTransport(servers[n].url + "/mcp", headers={"authorization": "Bearer " + BOARD_TOK[n], "x-test-direct": "1"}), mode="legacy")
async def call(c, name, args=None): return (await c.call_tool(name, args or {})).content[0].text
async def refusal(c, name, args=None):
    try: await c.call_tool(name, args or {}); return None
    except Exception as e: return str(e)
async def list_text(user):
    try:
        async with fclient(user) as c: return None, [t.name for t in await c.list_tools()]
    except Exception as e: return str(e), None

async def main():
    # ---- 3. the list: one board's schemas plus an optional `board`
    async with direct_board("a") as c: single = {t.name: t for t in await c.list_tools()}
    async with fclient("bob") as c: front_bob = {t.name: t for t in await c.list_tools()}
    async with fclient("alice") as c: front_alice = {t.name: t for t in await c.list_tools()}
    def sans_board(t):
        s = json.loads(json.dumps(t.inputSchema)); s.get("properties", {}).pop("board", None); return s
    ann = lambda t: json.dumps(t.annotations.model_dump() if t.annotations else None, sort_keys=True)
    for who, fl in (("bob (two boards)", front_bob), ("alice (one board)", front_alice)):
        check(f"list: {who} sees exactly one board's tool names", sorted(fl) == sorted(single), (sorted(fl), sorted(single)))
        check(f"list: {who}: every schema is the board's own, apart from the `board` property", all(sans_board(fl[n]) == json.loads(json.dumps(single[n].inputSchema)) for n in single), [n for n in single if sans_board(fl[n]) != single[n].inputSchema])
        check(f"list: {who}: every tool has an optional string `board`", all((fl[n].inputSchema["properties"].get("board") or {}).get("type") == "string" and "board" not in (fl[n].inputSchema.get("required") or []) for n in fl))
        check(f"list: {who}: required lists, descriptions, titles, annotations and output schemas are the board's own",
              all((fl[n].inputSchema.get("required"), fl[n].description, fl[n].title, ann(fl[n]), json.dumps(fl[n].outputSchema, sort_keys=True)) == (single[n].inputSchema.get("required"), single[n].description, single[n].title, ann(single[n]), json.dumps(single[n].outputSchema, sort_keys=True)) for n in single))
    check("list: the `board` property is added once and the board's own properties keep their order", list(front_bob["brief"].inputSchema["properties"]) == ["project", "limit", "board"], list(front_bob["brief"].inputSchema["properties"]))
    check("list: the tool objects the board gave are not changed (a second listing has the same schema)", "board" not in single["brief"].inputSchema["properties"])
    for user, want in (("dave", set(single) | {"get_page", "put_page", "search"}), ("fred", {"get_page", "put_page", "search"}), ("gina", set(single) | {"get_page", "put_page", "search"})):
        e, names = await list_text(user)
        check(f"list: {user} sees the tools of the backends the member is on ({'board+brain' if user != 'fred' else 'brain only'})", names is not None and set(names) == want, (e, names))
    async with fclient("dave") as c: tl = {t.name: t for t in await c.list_tools()}
    check("list: a brain tool carries an optional string `board`", (tl["get_page"].inputSchema["properties"].get("board") or {}).get("type") == "string" and "board" not in (tl["get_page"].inputSchema.get("required") or []), tl["get_page"].inputSchema)
    check("list: the brain's admin tools are not in the list (the credential is read and write)", not set(ADMIN_TOOLS) & set(tl), sorted(tl))
    async with Client(StreamableHttpTransport(servers["brain"].url + "/mcp", headers={"authorization": "Bearer TOK-admin.read.write", "x-test-direct": "1"}), mode="legacy") as c: adm = [t.name for t in await c.list_tools()]
    check("list: the same brain lists its admin tools to an admin credential (so the front door's list is the credential's, not a name list)", set(ADMIN_TOOLS) <= set(adm), adm)
    e, names = await list_text("carol"); check("list: a member of no board gets the refusal text", e is not None and "you are not a member of any board." in e, (e, names))
    e, names = await list_text("mallory"); check("list: a caller the members file does not know gets the same refusal", e is not None and "you are not a member of any board." in e, (e, names))
    check("list: a name in the members file that no backend has is no membership", fdprov.Door.backends_of(door, "zed") == [])

    # ---- 3b. a board tool with a property named `board` of its own is not offered (the front door routes by that name); the board's other tools are
    clash = FastMCP("board-x")
    @clash.tool
    def plain() -> str:
        """A tool with no clash."""
        return "plain"
    @clash.tool
    def pick(board: str) -> str:
        """A tool with a `board` property of its own."""
        return "picked " + board
    @clash.custom_route("/healthz", methods=["GET"])
    async def xhealthz(request):
        return JSONResponse({"ok": True})
    xsrv = Server(Edge(clash.http_app(path="/mcp"), "x", lambda a: a == "Bearer " + BOARD_TOK["a"])); SERVERS.append(xsrv); xsrv.start()
    xdoor, xfront, xnotes = start_door(front_cfg(servers, backends=[{"name": "x", "kind": "board", "url": xsrv.url + "/mcp", "token_file": board_tok_file["a"]}]))
    members_path.write_text(json.dumps({**MEMBERS, "xin": ["x"]}))
    async with client_to(xfront, "xin") as c:
        xnames = [t.name for t in await c.list_tools()]
        check("board property: a tool whose own schema has a `board` property is left out of the list, and the board's other tools stay", xnames == ["plain"], xnames)
        e = await refusal(c, "pick", {"board": "x"})
        check("board property: a call to it is refused as not offered (the front door would route by that argument)", e == fdprov.not_offered("pick"), e)
        check("board property: the board's other tool is called as usual", await call(c, "plain") == "plain")
    check("board property: with_board refuses a schema that has the property and adds it to one that has not",
          fdprov.with_board({"type": "object", "properties": {"board": {"type": "string"}}}) is None and list(fdprov.with_board({"type": "object", "properties": {"q": {}}})["properties"]) == ["q", "board"]
          and list(fdprov.with_board({"type": "object"})["properties"]) == ["board"])
    xfront.stop(); xsrv.stop()
    members_path.write_text(json.dumps(MEMBERS))

    # ---- 3c. a tool only some of the caller's boards have: listed, called on a board that has it, refused in words for a board that has not
    ran_on = []      # the boards whose `invite` was really run
    def uneven(marker, extra):
        m = FastMCP("board-" + marker)
        @m.tool
        def shared() -> str:
            """Both boards have it."""
            return "shared " + marker
        if extra:
            @m.tool
            def invite(address: str) -> str:
                """Only the board that can invite has it."""
                ran_on.append(marker)
                return f"board-{marker} invited {address}"
            @m.tool
            def peek(item_id: str) -> str:
                """Only the second board has it, and it names an item."""
                return f"board-{marker} peeked {item_id}"
        @m.custom_route("/healthz", methods=["GET"])
        async def uhealthz(request):
            return JSONResponse({"ok": True})
        return m
    usrv = {n: Server(Edge(uneven(n, n == "second").http_app(path="/mcp"), n, lambda a: a == "Bearer " + BOARD_TOK["a"])) for n in ("first", "second")}
    for s in usrv.values(): SERVERS.append(s); s.start()
    udoor, ufront, unotes = start_door(front_cfg(servers, backends=[{"name": n, "kind": "board", "url": s.url + "/mcp", "token_file": board_tok_file["a"]} for n, s in usrv.items()]))
    members_path.write_text(json.dumps({**MEMBERS, "uboth": ["first", "second"], "ufirst": ["first"], "usecond": ["second"]}))
    async with client_to(ufront, "uboth") as c:
        unames = [t.name for t in await c.list_tools()]
        check("uneven: a member of both boards is offered every tool either has, the first board's first", unames == ["shared", "invite", "peek"], unames)
        e = await refusal(c, "invite", {"address": "x@example.test", "board": "second"})
        check("uneven: the call on the board that has the tool reaches it", e is None and await call(c, "invite", {"address": "x@example.test", "board": "second"}) == "board-second invited x@example.test", e)
        ran_on.clear()
        e = await refusal(c, "invite", {"address": "x@example.test", "board": "first"})
        check("uneven: a call naming a board without the tool is refused in words that name the board that has it",
              e == "board 'first' does not offer the tool 'invite', so the call was not made. Of your boards, it is offered by: second. To use it there, pass board=\"second\".", e)
        check("uneven: that refused call runs on no board", ran_on == [], ran_on)
        e = await refusal(c, "invite", {"address": "x@example.test"})
        check("uneven: with no board the caller of two boards is asked for one, as for any tool", e == fdprov.board_required(["first", "second"]), e)
        e = await refusal(c, "peek", {"item_id": "first#1"})
        check("uneven: a board picked from the call's item id is refused the same way when it has not the tool", e is not None and e.startswith("board 'first' does not offer the tool 'peek'"), e)
    async with client_to(ufront, "ufirst") as c:
        n1 = [t.name for t in await c.list_tools()]
        check("uneven: a member of the first board only is not offered the second board's tools", n1 == ["shared"], n1)
        e = await refusal(c, "invite", {"address": "x@example.test"})
        check("uneven: and a call of one is refused as not offered", e == fdprov.not_offered("invite"), e)
        e = await refusal(c, "invite", {"address": "x@example.test", "board": "second"})
        check("uneven: naming the board they are not on does not help", e == fdprov.not_offered("invite"), e)
    async with client_to(ufront, "usecond") as c:
        n2 = [t.name for t in await c.list_tools()]
        check("uneven: a member of the second board only is offered and reaches its tool", n2 == ["shared", "invite", "peek"] and await call(c, "invite", {"address": "y@example.test"}) == "board-second invited y@example.test", n2)
    usrv["second"].stop()
    async with client_to(ufront, "uboth") as c:
        n3 = [t.name for t in await c.list_tools()]
        e = await refusal(c, "invite", {"address": "x@example.test", "board": "second"})
        check("uneven: with the board that has the tool down, the call says that board did not answer", n3 == ["shared"] and e is not None and e.startswith("board 'second' did not answer"), (n3, e))
    ufront.stop(); usrv["first"].stop()
    members_path.write_text(json.dumps(MEMBERS))

    # ---- 4. routing and the refusal texts
    async with fclient("bob") as c:
        ra, rb = json.loads(await call(c, "whoami", {"board": "a"})), json.loads(await call(c, "whoami", {"board": "b"}))
        check("routing: board=a reaches board a, board=b reaches board b", (ra["board"], rb["board"]) == ("a", "b"), (ra, rb))
        check("routing: the other arguments are passed on and `board` is not", await call(c, "brief", {"board": "b", "project": "p", "limit": 3}) == "board-b brief project='p' limit=3")
        check("routing: a structured result comes back as the board gave it", (await c.call_tool("get", {"id": "x1", "board": "a", "fields": ["f"]})).data == {"board": "a", "id": "x1", "fields": ["f"]})
        e = await refusal(c, "whoami"); check("refusal: on two boards, no board", e == "board required: you are on 2 boards (a, b); pass board=\"a\" or \"b\" on this call.", e)
        e = await refusal(c, "whoami", {"board": "c"}); check("refusal: a board that exists but is not the caller's", e == "board 'c' is not one of your boards. You are on: a, b.", e)
        e = await refusal(c, "whoami", {"board": "zzz"}); check("refusal: an unknown board gets the same text", e == "board 'zzz' is not one of your boards. You are on: a, b.", e)
        e = await refusal(c, "whoami", {"board": ""}); check("refusal: an empty board counts as none", e == "board required: you are on 2 boards (a, b); pass board=\"a\" or \"b\" on this call.", e)
        e = await refusal(c, "whoami", {"board": 7}); check("refusal: a board that is not text is refused in words (not a crash)", e is not None and "board" in e, e)
        check("refusal: the session is still usable after a refusal", json.loads(await call(c, "whoami", {"board": "b"}))["board"] == "b")
        e = await refusal(c, "refuse", {"board": "a"}); check("a board's own tool error reaches the client as the board wrote it", e == "the board says no, with its own words", e)
    async with fclient("alice") as c:
        check("routing: a member of one board needs no `board`", json.loads(await call(c, "whoami"))["board"] == "a")
        e = await refusal(c, "whoami", {"board": "b"}); check("refusal: board=b for a member of a only", e == "board 'b' is not one of your boards. You are on: a.", e)
        e = await refusal(c, "whoami", {"board": "zzz"}); check("refusal: an unknown board for a member of a only", e == "board 'zzz' is not one of your boards. You are on: a.", e)
        e = await refusal(c, "brief", {"board": "b"}); check("refusal: the refusal holds for every board tool", e == "board 'b' is not one of your boards. You are on: a.", e)
    # a board whose address is not its id is named by its address in every sentence, and a call may name it by the address or by the id
    adoor, afront, anotes = start_door(front_cfg(servers, backends=[{"name": "a", "kind": "board", "url": servers["a"].url + "/mcp", "token_file": board_tok_file["a"], "address": "north"},
                                                                    {"name": "b", "kind": "board", "url": servers["b"].url + "/mcp", "token_file": board_tok_file["b"]}]))
    async with client_to(afront, "bob") as c:
        e = await refusal(c, "whoami"); check("address: the refusal for no board names the address, not the id", e == "board required: you are on 2 boards (north, b); pass board=\"north\" or \"b\" on this call.", e)
        e = await refusal(c, "whoami", {"board": "c"}); check("address: the refusal for a board that is not the caller's lists the addresses", e == "board 'c' is not one of your boards. You are on: north, b.", e)
        for name in ("north", "NORTH", "a"):
            check(f"address: board={name} reaches the board whose address is north", json.loads(await call(c, "whoami", {"board": name}))["board"] == "a")
        check("address: a board with no address is still reached by its id", json.loads(await call(c, "whoami", {"board": "b"}))["board"] == "b")
        check("address: the instructions name the board by its address", "You are on: board north, board b." in (c.initialize_result.instructions or ""), c.initialize_result.instructions)
    afront.stop()
    async with fclient("carol") as c:
        e = await refusal(c, "whoami"); check("refusal: a call by a member of no board", e is not None and "you are not a member of any board." in e, e)
    async with fclient("dave") as c:
        check("routing: a member of board b and the brain needs no `board` for a board tool", json.loads(await call(c, "whoami"))["board"] == "b")
        check("routing: a brain tool goes to the brain", await call(c, "search", {"query": "q"}) == "hits for q")
        check("routing: a brain tool needs no `board` on a door with one brain", await call(c, "get_page", {"slug": "s"}) == "page s")
    async with fclient("bob") as cb: await cb.list_tools()          # the first caller cached by the front door has the board tools in its list
    async with fclient("fred") as c:
        for tool in ("whoami", "brief"):
            e = await refusal(c, tool); check(f"refusal: a member of the brain only calling the board tool `{tool}` is told it is not offered (not another caller's list, not 'not a member')", e == fdprov.not_offered(tool), e)
        check("routing: a member of the brain only reaches it", await call(c, "get_page", {"slug": "s2"}) == "page s2")
    async with fclient("gina") as c:      # boards a, b and c, and the brain, which belongs to none of those boards
        no_brain = "board 'a' has no brain here for you. For its brain, use that brain's own connector, if you have one. Brain tools here answer for: brain."
        for args in ({"query": "q", "board": "a"}, {"query": "q", "board": "A"}):
            e = await refusal(c, "search", args); check(f"refusal: a brain tool naming a board of the caller's that has no brain says so ({args['board']})", e == no_brain, e)
        e = await refusal(c, "get_page", {"slug": "s", "board": "a"}); check("refusal: so does every other brain tool", e == no_brain, e)
        e = await refusal(c, "search", {"query": "q", "board": "zzz"}); check("refusal: a brain tool naming no board of the caller's keeps the not-your-board text", e == "board 'zzz' is not one of your boards. You are on: brain.", e)
    async with fclient("fred") as c:      # the brain only: board a is not his
        e = await refusal(c, "search", {"query": "q", "board": "a"}); check("refusal: and so does a brain tool naming a board the caller is not on", e == "board 'a' is not one of your boards. You are on: brain.", e)
    async with fclient("alice") as c:
        e = await refusal(c, "get_page", {"slug": "s"}); check("refusal: a brain tool for a caller who is not on the brain is not offered", e is not None and "not offered" in e or (e is not None and "not a member" in e), e)

    # ---- 5. the brain: a credential-limited list and the refusal that follows from it
    async with fclient("dave") as c:
        e = await refusal(c, "admin_stats")
        exp = "tool 'admin_stats' is not offered to this connection (its credential is limited to what the tool list shows; admin-scoped tools are not part of it)."
        check("brain: an admin tool is refused with the exact text", e == exp, e)
        e = await refusal(c, "admin_drop", {"slug": "x"}); check("brain: every admin tool is refused the same way", e == exp.replace("admin_stats", "admin_drop"), e)
        e = await refusal(c, "no_such_tool"); check("brain: a tool that does not exist at all is refused the same way", e == exp.replace("admin_stats", "no_such_tool"), e)
        check("brain: the session is usable after the refusals", await call(c, "search", {"query": "again"}) == "hits for again")
    grants = [g for g in OAUTH["granted"]]
    check("brain: the front door got its token by client credentials with the configured scopes", OAUTH["requests"] >= 1 and all(g[1] == ["read", "write"] for g in grants) and grants, (OAUTH, ))
    n_tok = OAUTH["requests"]
    async with fclient("dave") as c:
        for i in range(3): await call(c, "search", {"query": f"q{i}"})
    check("brain: the access token is kept (calls after the first ask for no new token)", OAUTH["requests"] == n_tok, (n_tok, OAUTH["requests"]))
    # the credential changes (admin client files): the next listing offers the admin tools and a call goes through: the refusal is the credential's, not a name list's
    secret_file("brain.cid", "cid-admin"); secret_file("brain.csec", "brain-secret-admin-0123456789")
    async with fclient("dave") as c:
        names = [t.name for t in await c.list_tools()]
        check("brain: a rotated credential applies at the next listing (no restart): the admin tools are now offered", set(ADMIN_TOOLS) <= set(names), names)
        check("brain: and a call of one goes through", await call(c, "admin_stats") == "stats")
    secret_file("brain.cid", "cid-rw"); secret_file("brain.csec", "brain-secret-rw-0123456789")
    async with fclient("dave") as c:
        names = [t.name for t in await c.list_tools()]
        e = await refusal(c, "admin_stats")
        check("brain: back on the read-and-write credential the admin tools are gone again and refused", not set(ADMIN_TOOLS) & set(names) and e is not None and "is not offered to this connection" in e, (names, e))

    # ---- 5b. a member removed from the members file is refused at the next call, on a session that already listed its tools
    async def board_of(c):
        try: return json.loads(await call(c, "whoami"))["board"]
        except Exception as e: return "refused: " + str(e)[:100]
    async def found(c):
        try: return await call(c, "search", {"query": "q"})
        except Exception as e: return "refused: " + str(e)[:100]
    members_path.write_text(json.dumps({**MEMBERS, "zoe": ["a", "brain"]}))
    async with fclient("zoe") as c:
        try: zl, zerr = [t.name for t in await c.list_tools()], None          # a stale members file shows here, as a failed check and not as an exception
        except Exception as e: zl, zerr = [], str(e)[:100]
        check("revocation: a member added to the members file is let in at her next request (the file is read at each request, not once and not for a while)", zerr is None and "whoami" in zl, (zerr, zl))
        check("revocation: before the change zoe reaches her board and the brain", await board_of(c) == "a" and await found(c) == "hits for q", (await board_of(c), await found(c)))
        members_path.write_text(json.dumps({**MEMBERS, "zoe": ["a"]}))
        e, bd = await refusal(c, "search", {"query": "q"}), await board_of(c)
        check("revocation: removed from the brain only, the next brain call is refused as not offered (her board still works)", e is not None and "is not offered to this connection" in e and bd == "a", (e, bd))
        members_path.write_text(json.dumps(MEMBERS))
        e1, e2 = await refusal(c, "whoami"), await refusal(c, "search", {"query": "q"})
        check("revocation: removed from everything, the next call of either kind is refused as not a member", e1 == "you are not a member of any board." and e2 == "you are not a member of any board.", (e1, e2))
    members_path.write_text(json.dumps(MEMBERS))

    # ---- 6. 45 concurrent calls over 3 sessions
    def user_of(text): return ident.verify(IDENT_SECRET.encode(), json.loads(text)["identity"])
    async def one(c, user, board, expect):
        d = json.loads(await call(c, "whoami", {"board": board} if board else {}))
        return d["board"] == expect and ident.verify(IDENT_SECRET.encode(), d["identity"]) == user and d["authorization"] == "Bearer " + BOARD_TOK[expect]
    async with fclient("bob") as cb, fclient("alice") as ca, fclient("dave") as cd:
        jobs = []
        for i in range(15):
            jobs += [one(cb, "bob", "a", "a"), one(cb, "bob", "b", "b"), one(ca, "alice", None if i % 2 else "a", "a")]
        res = await asyncio.gather(*jobs, return_exceptions=True)
        check("concurrency: 45 calls over 3 sessions each reach the right board with the caller's own identity and the board's own credential", len(res) == 45 and all(r is True for r in res), [r for r in res if r is not True][:3])
        res = await asyncio.gather(*([one(cd, "dave", None, "b") for _ in range(8)] + [one(ca, "alice", "a", "a") for _ in range(8)] + [one(cb, "bob", "b", "b") for _ in range(8)]))
        check("concurrency: three more sessions' worth in parallel stay apart", all(res), res)

    # ---- 7. the caller's own credentials never reach a backend; the identity does
    rows = [r for r in RECORDS if r["path"].startswith("/mcp") and not r["direct"]]
    check("credentials: backends saw requests (the check is not empty)", len(rows) > 100, len(rows))
    check("credentials: 0 requests at any backend's door carried the caller's bearer, X-Api-Key or Cookie", not [r for r in RECORDS if r["caller_cred"]], [r for r in RECORDS if r["caller_cred"]][:2])
    check("credentials: none carried a Cookie or an X-Api-Key at all", not [r for r in RECORDS if r["cookie"] or r["apikey"]])
    check("credentials: every board request carried the front door's own bearer, in the lower-case `authorization` key",
          all(r["auth"] == "Bearer " + BOARD_TOK[r["backend"]] for r in rows if r["backend"] in "abc"), [r for r in rows if r["backend"] in "abc" and r["auth"] != "Bearer " + BOARD_TOK[r["backend"]]][:2])
    check("credentials: every board request carried a signed identity that verifies", all(ident.verify(IDENT_SECRET.encode(), r["identity"]) in MEMBERS for r in rows if r["backend"] in "abc"), [r["identity"] for r in rows if r["backend"] in "abc"][:2])
    check("credentials: the brain was called with its OAuth access token, never a caller's", all(r["auth"].startswith("Bearer TOK-") for r in rows if r["backend"] == "brain" and r["auth"]) and any(r["auth"] for r in rows if r["backend"] == "brain"))

    # ---- 7b. the headers a backend is given, as the front door builds them; the health cache
    from stackshot.frontdoor.backend import Backends
    hdr, auth = door.backends._headers(SETTINGS.backends[0], "alice")
    check("headers: the front door's own bearer is under the lower-case `authorization` key, alone (no capitalised twin)", hdr.get("authorization") == "Bearer " + BOARD_TOK["a"] and [k for k in hdr if k.lower() == "authorization"] == ["authorization"] and auth is None, hdr.keys())
    check("headers: the caller's identity is signed under the identity header", ident.verify(IDENT_SECRET.encode(), hdr.get(ident.HEADER)) == "alice")
    check("headers: only those two headers are set (nothing of the caller's request is copied)", sorted(hdr) == sorted(["authorization", ident.HEADER]), sorted(hdr))
    hdr, auth = door.backends._headers(SETTINGS.backends[3], "alice")
    check("headers: an OAuth backend gets its provider and no static authorization header", "authorization" not in hdr and auth is not None, (sorted(hdr), auth))
    cached = Backends(fc.parse(front_cfg(servers, health_cache_seconds=60))[0])
    n0 = len([r for r in RECORDS if r["backend"] == "a" and r["path"] == "/healthz"])
    await cached.health("a"); await cached.health("a"); n1 = len([r for r in RECORDS if r["backend"] == "a" and r["path"] == "/healthz"])
    await cached.health("a", force=True); n2 = len([r for r in RECORDS if r["backend"] == "a" and r["path"] == "/healthz"])
    check("health: an answer is reused inside health_cache_seconds (one GET for two checks) and a forced check asks again", (n1 - n0, n2 - n1) == (1, 1), (n0, n1, n2))

    # a backend that answers its health URL with a 5xx is reachable and not healthy: it is down for the front door
    import dataclasses, http.server, threading
    class Sick(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503); self.send_header("Content-Length", "0"); self.end_headers()
        def log_message(self, *a): pass
    sick = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sick)
    threading.Thread(target=sick.serve_forever, daemon=True).start()
    try:
        st0 = fc.parse(front_cfg(servers))[0]
        st1 = dataclasses.replace(st0, backends=tuple(dataclasses.replace(b, health_url=f"http://127.0.0.1:{sick.server_address[1]}/healthz") if b.name == "a" else b for b in st0.backends))
        h = await Backends(st1).health("a")
        check("health: a backend that answers its health URL with 503 is not ok, and the status is reported", h["ok"] is False and h["status"] == 503, h)
    finally:
        sick.shutdown(); sick.server_close()

    # ---- 8. streaming: progress and log events reach the client while the call runs
    ev, logs = [], []
    async def prog(progress, total, message): ev.append(time.monotonic() - t0)
    async def lh(m): logs.append(time.monotonic() - t0)
    async with fclient("bob", log_handler=lh) as c:
        t0 = time.monotonic(); r = await c.call_tool("stream", {"seconds": 3.0, "interval": 0.6, "board": "b"}, progress_handler=prog); total = time.monotonic() - t0
    check("streaming: the call's result is the board's", r.content[0].text == "board-b streamed 5", r)
    check("streaming: 5 progress events arrived, the first long before the call ended and spread over its length", len(ev) == 5 and ev[0] < 1.4 and ev[-1] - ev[0] > 1.6 and ev[0] < total - 1.5, (ev, total))
    check("streaming: 5 log events arrived the same way", len(logs) == 5 and logs[0] < 1.4 and logs[-1] - logs[0] > 1.6, (logs, total))

    # ---- 9. instructions
    async with fclient("bob") as c: ins = c.initialize_result.instructions or ""
    check("instructions: the config's preface comes first", ins.startswith("TEST PREFACE: the front door."), ins[:120])
    check("instructions: each of the caller's boards' own text is in, verbatim", BOARD_TEXT["a"] in ins and BOARD_TEXT["b"] in ins, ins)
    check("instructions: a board the caller is not on is not in", "BRAIN INSTRUCTIONS" not in ins, ins)
    check("instructions: the text names the caller's backends and the board argument", "You are on: board a, board b." in ins and "`board`" in ins, ins)
    check("instructions: the block of each backend is headed with its name", "--- instructions of board a (verbatim) ---\n" + BOARD_TEXT["a"] in ins and "--- instructions of board b (verbatim) ---\n" + BOARD_TEXT["b"] in ins, ins)
    async with fclient("erin") as c: ins = c.initialize_result.instructions or ""
    check("instructions: two boards with the same text share one block, the text once", "--- instructions of boards a, c (the same text, verbatim) ---\n" + BOARD_TEXT["a"] in ins and ins.count(BOARD_TEXT["a"]) == 1, ins)
    async with fclient("gina") as c: ins = c.initialize_result.instructions or ""
    check("instructions: a caller on the brain gets its text verbatim as well", "--- instructions of brain brain (verbatim) ---\n" + BRAIN_TEXT in ins and BOARD_TEXT["b"] in ins, ins)
    async with fclient("carol") as c: ins = c.initialize_result.instructions or ""
    check("instructions: a caller on no board gets the preface alone", ins == "TEST PREFACE: the front door.", ins)
    check("instructions: kept five minutes", fdinstr.CACHE_SECONDS == 300.0)
    old = BOARD_TEXT["b"]
    async with fclient("bob") as c: ins2 = c.initialize_result.instructions or ""
    check("instructions: a second session of the caller inside the five minutes gets the stored text", old in ins2 and door.instructions._cache[("b", "bob")][1] == old, (ins2, door.instructions._cache.get(("b", "bob"))))
    door.instructions._cache[("b", "bob")] = (time.monotonic() - 301, "STALE TEXT")
    async with fclient("bob") as c: ins3 = c.initialize_result.instructions or ""
    check("instructions: after five minutes the text is read live again (the stale copy is replaced)", "STALE TEXT" not in ins3 and old in ins3, ins3)

    # ---- 10. no caller, no identity
    check("no caller: the provider lists nothing when no request is in hand (the server's own start)", await fdprov.DoorProvider(door)._list_tools() == [])
    s, body = http_get(FRONT + "/mcp"); check("no identity: a request to /mcp without the identity header is refused 401", s == 401, (s, body))
    s, body = http_get(FRONT + "/mcp", {"authorization": "Bearer CALLER-x"}); check("no identity: the caller's own credential in place of the identity header gets no more", s == 401, (s, body))
    s, body = http_get(FRONT + "/mcp", {"X-Forwarded-User": "   "}); check("no identity: a blank identity header is refused 401", s == 401, (s, body))
    s, body = http_get(FRONT + "/healthz"); check("no identity: /healthz is open", s == 200, (s, body))
    for path in ("/hfoo", "/h", "/healthzz", "/healthz/x", "/health", "/healthz.json", "/"):
        s, body = http_get(FRONT + path); check(f"no identity: {path} is not an open path (401, not 404)", s == 401, (s, body))
    s, body = http_get(FRONT + "/hfoo", {"X-Forwarded-User": "alice"}); check("no identity: with the header, a path the front door does not serve is 404 (the gate is only the gate)", s == 404, (s, body))
    s, body = http_get(FRONT + "/healthz"); h = json.loads(body)
    check("healthz: all up is 200 with an entry per backend", s == 200 and h["status"] == "ok" and set(h["backends"]) == {"a", "b", "c", "brain"} and all(v["ok"] and v["status"] == 200 for v in h["backends"].values()), (s, body))
    check("healthz: the identity header is not needed and not echoed", "X-Forwarded-User" not in body)

    # ---- 10b. a backend that accepts a connection and never answers: every wait is bounded, the caller's other boards are not held
    LIMIT = 1.0
    hang = Hang().start()
    hfront = None
    try:
        hdoor, hfront, hnotes = start_door(front_cfg(servers, backend_timeout_seconds=LIMIT, backends=[
            {"name": "a", "kind": "board", "url": servers["a"].url + "/mcp", "token_file": board_tok_file["a"]},
            {"name": "h", "kind": "board", "url": hang.url + "/mcp", "token_file": board_tok_file["b"]}]))
        check("hung backend: the stand-in door's own config has no note and reads the limit", hnotes == [] and hdoor.settings.backend_timeout_seconds == LIMIT, hnotes)
        members_path.write_text(json.dumps({**MEMBERS, "jo": ["a", "h"], "kim": ["h"]}))
        hwarn = []
        async def hw(m): hwarn.append(str(getattr(m, "data", m)))
        async def timed(coro, guard=25):
            t0 = time.monotonic()
            try: return await asyncio.wait_for(coro, guard), None, time.monotonic() - t0
            except BaseException as e: return None, e, time.monotonic() - t0
        async def connect_only():
            async with client_to(hfront, "jo", log_handler=hw) as c: return c.initialize_result.instructions or ""
        ins, e, dt = await timed(connect_only())
        check(f"hung backend: initialize of a member of a and the hung h returns within the bound ({dt:.1f} s) with a's instructions and not h's",
              e is None and dt < 4.0 and BOARD_TEXT["a"] in ins and "--- instructions of board h" not in ins and "--- instructions of board a" in ins, (e, dt, (ins or "")[:200]))
        async def list_all():
            async with client_to(hfront, "jo", log_handler=hw) as c: return [t.name for t in await c.list_tools()]
        names, e, dt = await timed(list_all())
        check(f"hung backend: initialize and tools/list together return within the bound ({dt:.1f} s) with the healthy board's tools", e is None and dt < 4.0 and sorted(names) == sorted(single), (e, dt, names))
        check("hung backend: the list names h in a warning to the client", any("board 'h'" in w and "did not list" in w and "no answer in 1 s" in w for w in hwarn), hwarn)
        check("hung backend: its instructions were not stored (it is asked again at the next request) and a's were", ("h", "jo") not in hdoor.instructions._cache and ("a", "jo") in hdoor.instructions._cache, list(hdoor.instructions._cache))
        async def call_h():
            async with client_to(hfront, "jo") as c:
                ok = json.loads(await call(c, "whoami", {"board": "a"}))["board"]
                t0 = time.monotonic(); e1 = await refusal(c, "whoami", {"board": "h"}); d1 = time.monotonic() - t0
                return ok, e1, d1, json.loads(await call(c, "whoami", {"board": "a"}))["board"]
        res, e, dt = await timed(call_h())
        check(f"hung backend: a call to h is refused as 'did not answer' within the bound ({res[2] if res else dt:.1f} s) and a still answers on the same session",
              e is None and res[0] == "a" and res[3] == "a" and res[1] == "board 'h' did not answer (unreachable). Other boards you are on are unaffected." and res[2] < 4.5, (e, res))
        async def list_kim():
            async with client_to(hfront, "kim") as c: return [t.name for t in await c.list_tools()]
        names, e, dt = await timed(list_kim())
        check(f"hung backend: a member of h only gets the none-answered text within the bound ({dt:.1f} s)", e is not None and "none of your boards answered (h). Check /healthz." in str(e) and dt < 4.0, (e, dt, names))
        t0 = time.monotonic(); s, body = await asyncio.to_thread(http_get, hfront.url + "/healthz"); dt = time.monotonic() - t0; hh = json.loads(body)
        check(f"hung backend: /healthz answers 503 within the bound ({dt:.1f} s), h not ok and a ok", s == 503 and dt < 4.0 and hh["backends"]["h"]["ok"] is False and hh["backends"]["a"]["ok"] is True, (s, dt, body))
    finally:
        if hfront is not None: hfront.stop()
        hang.stop()
    check("hung backend: the stand-in listener and the second door are gone and their ports free", port_free(hang.port) and port_free(hfront.port), (hang.port, hfront.port))
    members_path.write_text(json.dumps(MEMBERS))

    # ---- 10c. a health URL that answers a byte at a time: the health check has a total deadline, and frees what it used (no thread is held)
    LIMIT = 1.0
    slow_hang, drip = Hang().start(), Drip(prefix=b"HTTP/1.1 200", gap=0.3, fill=b"0").start()           # the first line of the answer never ends
    xslow = Drip(prefix=b"HTTP/1.1 200 OK\r\nX-Slow: ", gap=0.3).start()                                    # the first line is whole, the headers never end
    redirect = Drip(prefix=b"HTTP/1.1 301 Moved Permanently\r\nLocation: http://127.0.0.1:9/\r\n", gap=0.3).start()
    junk = Drip(prefix=b"this is not http\r\n", gap=0.3).start()
    other = Drip(prefix=b"FTP/1.1 200 OK\r\n", gap=0.3).start()
    nonum = Drip(prefix=b"HTTP/1.1 abc OK\r\n", gap=0.3).start()
    cap, flood70, flood = Catch().start(), Flood(70_000).start(), Flood(4_000_000).start()
    LISTENERS = (slow_hang, drip, xslow, redirect, junk, other, nonum, cap, flood70, flood)
    dfront = None
    try:
        async def gstatus(url, guard=8):
            """(the status, or 'ErrorName: text' when the check raised, and the seconds it took); a failure is a value here, so a broken check shows as a failed check"""
            t0 = time.monotonic()
            try: return await asyncio.wait_for(fdback._status_of(url, LIMIT), guard), time.monotonic() - t0
            except BaseException as e: return f"{type(e).__name__}: {e}"[:80], time.monotonic() - t0
        st, dt = await gstatus(xslow.url + "/healthz")
        check(f"health GET: an answer whose first line is whole is read from that line, however slowly the rest comes ({dt:.2f} s)", st == 200 and dt < LIMIT, (st, dt))
        await asyncio.sleep(1.5)                  # the loop runs the close; the stand-in's next two drips meet a closed socket
        check("health GET: and the connection is closed once the status is read (the stand-in's dripping to it ends)", not any(t_.is_alive() for t_ in xslow.drippers), len(xslow.drippers))
        st, dt = await gstatus(redirect.url + "/healthz")
        check("health GET: a redirect is not followed, its status is the answer", st == 301 and dt < LIMIT, (st, dt))
        st, dt = await gstatus(junk.url + "/healthz")
        check("health GET: an answer that is not HTTP is an error", st == "OSError: not an HTTP answer", st)
        st, dt = await gstatus(other.url + "/healthz")
        check("health GET: an answer of another protocol with a number in it is an error too", st == "OSError: not an HTTP answer", st)
        st, dt = await gstatus(nonum.url + "/healthz")
        check("health GET: an HTTP status line with no number is an error", st == "OSError: not an HTTP answer", st)
        st, dt = await gstatus(drip.url + "/healthz")
        check(f"health GET: a first line that never ends gives up at the deadline ({dt:.2f} s), as a timeout, not at the guard", str(st).startswith("TimeoutError") and LIMIT <= dt < LIMIT + 1.0, (st, dt))
        st, dt = await gstatus(slow_hang.url + "/healthz")
        check(f"health GET: a backend that accepts and says nothing gives up at the deadline too ({dt:.2f} s)", str(st).startswith("TimeoutError") and LIMIT <= dt < LIMIT + 1.0, (st, dt))
        def nfds(): return len(os.listdir("/proc/self/fd"))
        f0, c0 = nfds(), len(slow_hang.conns)
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            for _ in range(8):
                try: await fdback._status_of(slow_hang.url + "/healthz", 0.2)
                except TimeoutError: pass
            await asyncio.sleep(0.5)              # the loop runs the closes
            gc.collect()                          # a transport nobody closed says so when it is collected: a ResourceWarning
        grown = (nfds() - f0) - (len(slow_hang.conns) - c0)           # the stand-in's own side of each connection lives in this process too: not counted
        unclosed = [str(w.message)[:80] for w in seen if issubclass(w.category, ResourceWarning)]
        check(f"health GET: eight checks that time out leave no socket open ({grown} more descriptors than before) and no transport for the collector to close ({len(unclosed)} warnings)", grown <= 1 and not unclosed, (grown, unclosed[:2]))
        st, dt = await gstatus(cap.url + "/healthz?probe=1")
        req = (cap.requests[-1] if cap.requests else b"").decode("latin-1").split("\r\n")
        names_sent = sorted(l.split(":", 1)[0].lower() for l in req[1:] if ":" in l)
        check("health GET: the request is a GET of the path and query with only Host, Accept and Connection (no credential, no identity)",
              st == 200 and req[0] == "GET /healthz?probe=1 HTTP/1.1" and names_sent == ["accept", "connection", "host"], (st, req))
        st, dt = await gstatus(flood70.url + "/healthz")
        check(f"health GET: a status line of 70,000 bytes with no newline is over the 64 KiB cap and reads as down at once ({dt:.2f} s)", str(st).startswith("ValueError") and dt < LIMIT, (st, dt))
        import tracemalloc
        tracemalloc.start(); st, dt = await gstatus(flood.url + "/healthz"); peak = tracemalloc.get_traced_memory()[1]; tracemalloc.stop()
        check(f"health GET: 4 MB with no newline is an error and not a wait for the end of it ({dt:.2f} s)", str(st).startswith("ValueError") and dt < LIMIT, (st, dt))
        check(f"health GET: and memory does not grow with it (peak {peak // 1024} KiB, under 2 MiB)", peak < 2 * 1024 * 1024, peak)

        dstate = {"name": "d", "kind": "board", "url": slow_hang.url + "/mcp", "health_url": drip.url + "/healthz", "token_file": board_tok_file["b"]}
        DL = 4.0                                  # the door's own limit: long enough that a loaded box does not time the healthy board out, short enough to keep the block quick
        dcfg = lambda: front_cfg(servers, backend_timeout_seconds=DL, backends=[
            {"name": "a", "kind": "board", "url": servers["a"].url + "/mcp", "token_file": board_tok_file["a"]}, dstate,
            {"name": "e", "kind": "board", "url": slow_hang.url + "/mcp", "health_url": cap.url + "/healthz", "token_file": board_tok_file["c"]}])
        ddoor, dfront, dnotes = start_door(dcfg())
        check("dripping health: the stand-in door's own config has no note", dnotes == [], dnotes)
        members_path.write_text(json.dumps({**MEMBERS, "jo": ["a", "d"], "solo": ["a"]}))
        async def dtimed(coro, guard=30):
            t0 = time.monotonic()
            try: return await asyncio.wait_for(coro, guard), None, time.monotonic() - t0
            except BaseException as e: return None, e, time.monotonic() - t0
        async def dlist(user):
            async with client_to(dfront, user) as c: return [t.name for t in await c.list_tools()]
        names, e, dt = await dtimed(dlist("jo"))
        check(f"dripping health: a list for a member of a healthy board and the dripping backend returns within the bound ({dt:.1f} s) with the healthy board's tools",
              e is None and dt < 2 * DL + 3.0 and sorted(names) == sorted(single), (e, dt, names))
        n_before = len(cap.requests)
        t0 = time.monotonic(); s, body = await asyncio.to_thread(http_get, dfront.url + "/healthz", {"X-Forwarded-User": "alice@example.test", "Authorization": "Bearer door-level-leak-check"}); dt = time.monotonic() - t0; dh = json.loads(body)
        check(f"dripping health: /healthz answers 503 within the bound ({dt:.1f} s), d not ok (a timeout) and a ok",
              s == 503 and dt < DL + 3.0 and dh["backends"]["d"]["ok"] is False and dh["backends"]["d"].get("error") == "TimeoutError" and dh["backends"]["a"]["ok"] is True, (s, dt, body))
        got = cap.requests[n_before:]
        check("dripping health: the door's health request to a backend carries neither the caller's credentials nor the identity header",
              dh["backends"]["e"]["ok"] is True and len(got) == 1 and b"leak-check" not in got[0] and b"alice" not in got[0].lower() and b"authorization" not in got[0].lower(), got)
        t0 = time.monotonic()
        many = await asyncio.gather(*(dtimed(dlist("jo"), 60) for _ in range(40)))
        dt = time.monotonic() - t0
        check(f"dripping health: 40 concurrent lists all return ({dt:.1f} s) with the healthy board's tools", all(e is None and sorted(n) == sorted(single) for n, e, _ in many) and dt < 3 * DL + 8.0,
              (dt, [str(e)[:80] for n, e, _ in many if e is not None][:3]))
        names, e, dt = await dtimed(dlist("solo"))
        check(f"dripping health: and then a list for a member of the healthy board only still answers fast ({dt:.1f} s): nothing stayed held", e is None and dt < 2 * DL and sorted(names) == sorted(single), (e, dt, names))
    finally:
        if dfront is not None: dfront.stop()
        for s_ in LISTENERS: s_.stop()
    check("dripping health: the stand-in listeners and the door are gone and their ports free",
          all(port_free(s_.port) for s_ in LISTENERS) and port_free(dfront.port), None)
    members_path.write_text(json.dumps(MEMBERS))

    # ---- 11. a backend that is down
    logw = []
    async def lw(m): logw.append(str(getattr(m, "data", m)))
    servers["b"].stop(); check("degraded: the stopped board's port is freed", port_free(servers["b"].port))
    async with fclient("bob", log_handler=lw) as c:
        names = [t.name for t in await c.list_tools()]
    check("degraded: the list of a caller on a and b still has the tools of a", sorted(names) == sorted(single), names)
    check("degraded: the stopped board is named in a warning to the client, and it is not silent", any("board 'b'" in w and "did not list" in w for w in logw), logw)
    async with fclient("bob") as c:
        e = await refusal(c, "brief", {"board": "b"}); check("degraded: a call to the stopped board says it did not answer", e == "board 'b' did not answer (unreachable). Other boards you are on are unaffected.", e)
        check("degraded: the other board still answers on the same session", (await call(c, "brief", {"board": "a"})).startswith("board-a"))
    e, names = await list_text("dave")
    check("degraded: a caller whose boards are all down gets none answered, but the brain is up so the list holds its tools", e is None and set(names) == {"get_page", "put_page", "search"}, (e, names))
    logw.clear()
    async with fclient("dave", log_handler=lw) as c:
        await c.list_tools(); rr = await refusal(c, "brief")
    check("degraded: dave's board call says unreachable", rr == "board 'b' did not answer (unreachable). Other boards you are on are unaffected.", rr)
    s, body = http_get(FRONT + "/healthz"); h = json.loads(body)
    check("healthz: one backend down is 503 with the per-backend status", s == 503 and h["status"] == "degraded" and h["backends"]["b"]["ok"] is False and h["backends"]["a"]["ok"] and "error" in h["backends"]["b"], (s, body))
    servers["a"].stop(); servers["c"].stop()
    members_path.write_text(json.dumps({**MEMBERS, "hank": ["b"], "ivy": ["a", "b"]}))
    e, names = await list_text("hank")
    check("degraded: every board of the caller down gives the none-answered text", e is not None and "none of your boards answered (b). Check /healthz." in e, (e, names))
    e, names = await list_text("ivy")
    check("degraded: and for two boards it names both", e is not None and "none of your boards answered (a, b). Check /healthz." in e, (e, names))
    async with fclient("alice") as c:
        e = await refusal(c, "brief"); check("degraded: a call to the only board, down, says it did not answer", e is not None and "board 'a' did not answer" in e, e)
    s, body = http_get(FRONT + "/healthz"); h = json.loads(body)
    check("healthz: 503 again with three down, the brain still ok", s == 503 and [k for k, v in h["backends"].items() if v["ok"]] == ["brain"], (s, body))
    members_path.write_text("{broken"); e, names = await list_text("bob")
    check("members: a members file that cannot be read makes nobody a member (never everybody)", e is not None and "you are not a member of any board." in e, (e, names))
    members_path.write_text(json.dumps(MEMBERS))

asyncio.run(main())

# ------------------------------------------------------------------------------------------------ 12. the entry point, as a subprocess (stopped by its PID)
def toml_for(servers_, port, members):
    rows = "\n".join(f'[[frontdoor.backends]]\nname = "box-{n}"\nurl = "{servers_[n].url}/mcp"\ntoken_file = "{board_tok_file[n]}"\n' for n in "ab")
    return (f'[frontdoor]\nlisten_port = {port}\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{ident_file}"\nmembers_file = "{members}"\nhealth_cache_seconds = 0\n\n{rows}')
free = socket.socket(); free.bind(("127.0.0.1", 0)); eport = free.getsockname()[1]; free.close()
cfg_ok = T / "fd-ok.toml"; cfg_ok.write_text(toml_for(servers, eport, members_path))
cfg_bad = T / "fd-bad.toml"; cfg_bad.write_text('[frontdoor]\nidentity_header = "X-Forwarded-User"\n')
env = {**{k: v for k, v in os.environ.items() if not k.startswith("STACKSHOT_")}, "PYTHONPATH": STACK, "STACKSHOT_CONFIG": str(cfg_ok), "TMPDIR": tmp}
def run_main(*args, cfg=cfg_ok, timeout=60):
    return subprocess.run([sys.executable, "-m", "stackshot.frontdoor", *args], env={**env, "STACKSHOT_CONFIG": str(cfg)}, capture_output=True, text=True, timeout=timeout, cwd=tmp)
r = run_main("--check")
check("entry point: --check on a good config exits 0 and names the backends", r.returncode == 0 and "board box-a" in r.stdout and "board box-b" in r.stdout and f":{eport}" in r.stdout, (r.returncode, r.stdout, r.stderr[-300:]))
# --check reads what a request would read: a secret, a token file or the members file that cannot be used is exit 2, each one named
def unusable(label, changes, *want):
    text = cfg_ok.read_text()
    for a, b in changes:
        assert text.count(a) == 1, (label, a); text = text.replace(a, b)
    p = T / "fd-unusable.toml"; p.write_text(text)
    r = run_main("--check", cfg=p)
    said = r.stdout + r.stderr
    check(f"entry point: --check with {label} exits 2, names it, prints no secret and says nothing would run", r.returncode == 2 and "the front door cannot work as set: " in r.stderr and all(w in r.stderr for w in want)
          and r.stdout == "" and not any(v in said for v in (IDENT_SECRET, *BOARD_TOK.values())), (r.returncode, r.stdout[-200:], r.stderr[-500:]))
    return p
gone = T / "not-there"
unusable("no identity secret file", [(str(ident_file), f"{gone}.identity")], "identity_secret_file", f"{gone}.identity")
unusable("no members file", [(str(members_path), f"{gone}.members")], f"{gone}.members")
unusable("no token file", [(str(board_tok_file["a"]), f"{gone}.token")], "backend box-a: ", f"{gone}.token")
open_token = secret_file("open-board.token", BOARD_TOK["a"], 0o644)
unusable("a token file others can read", [(str(board_tok_file["a"]), str(open_token))], "backend box-a: ", "open-board.token")
short_token = secret_file("short-board.token", "tiny")
unusable("a token that is too short", [(str(board_tok_file["b"]), str(short_token))], "backend box-b: ", "short-board.token")
broken = T / "broken-members.json"; broken.write_text("{broken")
unusable("a members file that does not read", [(str(members_path), str(broken))], "broken-members.json")
p = unusable("several at once", [(str(ident_file), f"{gone}.identity"), (str(members_path), f"{gone}.members"), (str(board_tok_file["a"]), f"{gone}.a"), (str(board_tok_file["b"]), f"{gone}.b")],
             f"{gone}.identity", f"{gone}.members", "backend box-a: ", "backend box-b: ")
served = subprocess.Popen([sys.executable, "-m", "stackshot.frontdoor"], env={**env, "STACKSHOT_CONFIG": str(p)}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=tmp)
try:
    code = None
    for _ in range(100):
        if served.poll() is not None: break
        try: code, _body = http_get(f"http://127.0.0.1:{eport}/healthz"); break
        except (urllib.error.URLError, ConnectionError, OSError): time.sleep(0.2)
    check("entry point: serving does not wait for those files: with them missing it still serves and says degraded", code == 503 and served.poll() is None, (code, served.poll()))
finally:
    served.terminate()
    try: served.wait(20)
    except subprocess.TimeoutExpired: served.kill(); served.wait(10)
check("entry point: ... and its port is free again", port_free(eport), eport)
r = run_main("--check", cfg=cfg_bad)
check("entry point: a config that cannot start exits 2 and says why, with no secret in it", r.returncode == 2 and "does not start" in r.stderr and IDENT_SECRET not in r.stderr + r.stdout, (r.returncode, r.stderr[-400:]))
r = run_main("--serve-now")
check("entry point: an argument it does not know exits 2 with the usage", r.returncode == 2 and "usage" in r.stderr, (r.returncode, r.stderr))
proc = subprocess.Popen([sys.executable, "-m", "stackshot.frontdoor"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, cwd=tmp)
try:
    code = body = None
    for _ in range(100):
        if proc.poll() is not None: break
        try: code, body = http_get(f"http://127.0.0.1:{eport}/healthz"); break
        except (urllib.error.URLError, ConnectionError, OSError): time.sleep(0.2)
    check("entry point: `python -m stackshot.frontdoor` serves /healthz on its configured port (a is down, so 503; b is up)", code == 503 and json.loads(body)["backends"]["box-b"]["ok"] is False, (code, body, proc.poll()))
    code2, _ = http_get(f"http://127.0.0.1:{eport}/mcp") if proc.poll() is None else (None, None)
    check("entry point: and /mcp without the identity header is 401", code2 == 401, code2)
finally:
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(15)
        except subprocess.TimeoutExpired: proc.kill(); proc.wait(15)
check("entry point: the process ended when stopped by its PID and its port is free", proc.poll() is not None and port_free(eport), proc.poll())

# ------------------------------------------------------------------------------------------------ the end: every server stopped, every port freed
for s in SERVERS: s.stop()
check("cleanup: every stand-in port is freed", all(port_free(s.port) for s in SERVERS), [s.port for s in SERVERS if not port_free(s.port)])
check("cleanup: the stand-ins' threads ended", not [s for s in SERVERS if s.th.is_alive()])
print(("ok" if not fails else "FAILED") + f": front door scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
