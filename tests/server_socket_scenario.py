"""Scenario test for the board server on a Unix socket (`[server] socket`, stackshot/core/local_socket.py). Nothing outside temp folders; the one server it starts is its own child.

Covers: the socket's folder is made 0700 and the socket 0600, so another account reaches neither; a folder open to others, a file that is no socket, a live socket and a path that would
need quoting are refused, a stale socket is replaced; a real server on a socket answers there and not on its port, the client on this machine, the sign-in service's HTTP client, the
front door's health check and MCP transport and the health and freshness checks all reach it, and a second server is refused; the proxy headers of the splitter are honored; with the key
empty the server answers on the port as before; a client and the front door's health check send nothing over a socket whose folders, those of each link in a chain included, another account writes or owns, and follow no redirect; the server does not listen under such a folder and makes missing parents closed; with sign-in on, /ui/login and /ui/callback call the server over its socket and a stand-in that took the freed port receives nothing;
deploy.sh's health wait, the reboot hook and the board check's route probe ask the socket; install.sh renders the anchor-hub unit and the splitter's Caddyfile for the socket and as before without it; a new board gets a socket
beside the owner's, and none when the owner has none.

    tests/run-suite server_socket        → exit 0 / 1"""
import asyncio, os, pathlib, re, shutil, socket, stat, subprocess, sys, threading, time, tomllib, types, urllib.parse, urllib.request
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)

T = pathlib.Path(_scratch.mkdtemp(prefix="srvsock-"))
RUN = pathlib.Path(_scratch.mkdtemp(prefix="srvsock-", short=True))      # the socket's folder: a socket path holds 107 bytes
SOCK = str(RUN / "run" / "board.sock")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)

with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]

def config(name, sock, *tables):
    t = _instance.apply(_instance.base_toml())
    for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "brain"), ("state", T / "state"), ("secrets", T / "secrets"),
                     ("project_touch", T / "touch"), ("fleet_names", T / "names.tsv"), ("rules", T / "RULES.md"), ("claude_credentials", T / "none.json")):
        t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
    for pat, rep in ((r"(?m)^git = true", "git = false"), (r"(?m)^latest_lookups = true", "latest_lookups = false"), (r"(?m)^port = 8020", f"port = {PORT}"),
                     (r'(?m)^socket = ""', f'socket = "{sock}"'), (r"(?m)^panel = true", "panel = false")):
        t, n = re.subn(pat, rep, t); assert n == 1, pat
    p = T / name; p.write_text(t + "".join("\n" + x + "\n" for x in tables), encoding="utf-8"); return p

for d in ("store/a", "state/anchor-hub", "secrets", "touch", "brain/projects", "home", "fleet/a", "bin"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "fleet/a/machine.json").write_text('{"letter": "a", "fleet": "testbox", "claude": "1.0.0"}'); (T / "fleet/a/sessions.json").write_text("{}")
ON, OFF = config("on.toml", SOCK), config("off.toml", "")
ENV = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "BOARD_MCP_CONFIG", "CLAUDE_CODE_SESSION_ID", "VIRTUAL_ENV")}
ENV.update(HOME=str(T / "home"), STACKSHOT_CONFIG=str(ON), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"))
os.environ.update({k: ENV[k] for k in ("HOME", "STACKSHOT_CONFIG", "STACKSHOT_AUTH", "STACKSHOT_FLEET_DIR")})

from stackshot.core import local_socket as ls

# ---------------------------------------------------------------- the folder and the socket
def refused(path):
    try: ls.listen(path).close()
    except ls.Refused as e: return str(e)
    return ""

first = str(RUN / "made" / "a.sock")
s1 = ls.listen(first)
check("the folder is made 0700 and the socket 0600: no other account can enter the folder or write to the socket",
      stat.S_IMODE(os.stat(RUN / "made").st_mode) == 0o700 and stat.S_IMODE(os.stat(first).st_mode) == 0o600)
check("a socket something listens on is refused as taken", "taken" in refused(first))
s1.close()
check("a stale socket file is replaced", os.path.exists(first) and refused(first) == "")
(RUN / "open").mkdir(); (RUN / "open").chmod(0o750)
check("a folder that group or others can enter is refused", "closed to group and others" in refused(str(RUN / "open" / "a.sock")) and not (RUN / "open" / "a.sock").exists())
(RUN / "made" / "file").write_text("x")
check("a file that is no socket is refused and kept", "not a socket" in refused(str(RUN / "made" / "file")) and (RUN / "made" / "file").read_text() == "x")
check("a relative path, a space, a quote, a % and a path over 107 bytes are refused",
      all(ls.problem(p) for p in ("run/a.sock", "/run/a b.sock", '/run/a".sock', "/run/%h.sock", "/" + "x" * 108)) and not ls.problem(SOCK))

# ---------------------------------------------------------------- which address has a socket
CFG = {"server": {"port": 8020, "socket": "/srv/demo/run/board.sock"}, "frontdoor": {"backends": [
    {"name": "second", "url": "http://127.0.0.1:8040/mcp", "socket": "/srv/demo/run/board-second.sock"},
    {"name": "b", "kind": "brain", "url": "http://127.0.0.1:8041/mcp", "socket": "/srv/demo/run/brain.sock"}]}}
check("the own port and another board's port have a socket", ls.of("http://localhost:8020/healthz", CFG) == "/srv/demo/run/board.sock" and ls.of("http://127.0.0.1:8040/mcp", CFG) == "/srv/demo/run/board-second.sock")
check("a brain, another host, https and another port stay on TCP",
      [ls.of(u, CFG) for u in ("http://127.0.0.1:8041/mcp", "http://example.org:8020/", "https://127.0.0.1:8020/", "http://127.0.0.1:8099/")] == ["", "", "", ""])
check("with no socket key nothing has one", ls.of("http://127.0.0.1:8020/", {"server": {"port": 8020}}) == "")

# ---------------------------------------------------------------- the proxy headers of the splitter
async def seen(headers):
    got = {}
    async def app(scope, receive, send): got.update(client=scope["client"], scheme=scope["scheme"], server=scope["server"])
    await ls.UnixPeer(app, ("127.0.0.1", 8020))({"type": "http", "scheme": "http", "client": None, "server": ("/x.sock", None), "headers": headers}, None, None)
    return got
got = asyncio.run(seen([(b"x-forwarded-for", b"203.0.113.9, 198.51.100.7"), (b"x-forwarded-proto", b"https")]))
check("X-Forwarded-For and -Proto from the proxy are honored: its last address, https", got["client"][0] == "198.51.100.7" and got["scheme"] == "https" and got["server"] == ("127.0.0.1", 8020), got)
check("with no header the caller is the loopback address", asyncio.run(seen([]))["client"] == ("127.0.0.1", 0))

# ---------------------------------------------------------------- a real server
def tcp_open():
    with socket.socket() as s: return s.connect_ex(("127.0.0.1", PORT)) == 0

def over(path):
    try:
        with ls.urlopen(f"http://127.0.0.1:{PORT}/healthz", 3, path=path) as r: return r.status
    except OSError: return 0

class Server:
    def __init__(self, conf, up):
        self.env, self.up, self.err = {**ENV, "STACKSHOT_CONFIG": str(conf)}, up, T / (conf.stem + ".err")
    def __enter__(self):
        with open(self.err, "w") as e:
            self.proc = subprocess.Popen([sys.executable, os.path.join(STACK, "stackshot/web/server.py")], stdout=subprocess.DEVNULL, stderr=e, cwd=T, env=self.env)
        end = time.time() + 90
        while time.time() < end and self.proc.poll() is None and not self.up(): time.sleep(0.3)
        return self
    def __exit__(self, *exc):
        if self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(10)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait(10)

def client(conf, *args):
    r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/fleet/client.py"), *args], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(conf)}, cwd=T)
    return r.returncode, r.stdout, r.stderr

URL = f"http://127.0.0.1:{PORT}"
rc, out, err = client(ON, "mint", socket.gethostname())
check("this box's client token is minted", rc == 0, (rc, out, err))
with Server(ON, lambda: over(SOCK) == 200) as srv:
    check("the server answers /healthz on its socket", over(SOCK) == 200, (srv.proc.poll(), srv.err.read_text()[-900:]))
    check("nothing listens on its TCP port", not tcp_open())
    check("the running server's folder is 0700 and its socket 0600", stat.S_IMODE(os.stat(RUN / "run").st_mode) == 0o700 and stat.S_IMODE(os.stat(SOCK).st_mode) == 0o600)
    rc, out, err = client(ON, "get", "brief")
    check("the client on this machine reads the board over the socket", rc == 0 and out.startswith("Board:"), (rc, out[:200], err[:400]))
    r = subprocess.run([sys.executable, os.path.join(STACK, "stackshot/web/server.py")], capture_output=True, text=True, timeout=60, env={**ENV, "STACKSHOT_CONFIG": str(ON)}, cwd=T)
    check("a second server is refused: the socket is taken, and the first one still answers", r.returncode == 1 and "taken" in r.stderr and over(SOCK) == 200, (r.returncode, r.stderr[-400:]))

    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport
    from stackshot.frontdoor import backend
    async def readers():
        async with httpx2.AsyncClient(mounts=ls.mounts([URL + "/frontdoor/verify"]), trust_env=False) as c:
            signin = (await c.get(URL + "/healthz")).status_code
        health = await backend._status_of(URL + "/healthz", 5)
        async with Client(StreamableHttpTransport(URL + "/mcp", httpx_client_factory=backend.client_factory(URL + "/mcp"))) as c:
            tools = [t.name for t in await c.list_tools()]
        return signin, health, tools
    signin, health, tools = asyncio.run(readers())
    check("the sign-in service's HTTP client reaches the board", signin == 200, signin)
    check("the front door's health check reaches the board", health == 200, health)
    check("the front door's MCP transport reaches the board", "get" in tools, tools)

    sys.path.insert(0, os.path.join(STACK, "tools"))
    import board_health
    from stackshot import cli
    from stackshot.tools import board_check, unit_freshness
    check("board_health reaches the board", board_health.answers(PORT, time.monotonic(), SOCK) is True)
    check("the unit freshness check reaches the board", bool(unit_freshness.real_fetch(unit_freshness.Unit("stackshot.service", 1.0, PORT, SOCK))))
    check("board_check reaches the board", board_check.ask_board(PORT, "GET", "/healthz", SOCK) == 200)
    check("doctor's probe reaches the board", cli.http_ok(URL + "/healthz", 3, socket_path=SOCK))

with Server(OFF, tcp_open) as srv:
    os.unlink(SOCK) if os.path.exists(SOCK) else None
    rc, out, err = client(OFF, "get", "brief")
    check("with the key empty the server answers on its port and the client reads it there", rc == 0 and out.startswith("Board:"), (rc, err[:400], srv.err.read_text()[-600:]))
    check("with the key empty no socket is made", not os.path.exists(SOCK))

# ---------------------------------------------------------------- sign-in on, and another account takes the freed port
class StandIn:
    """What another account would run on the port the server left free: it keeps what it is sent and answers as a registration would."""
    def __init__(self): self.got = []
    def __enter__(self):
        self.s = socket.socket(); self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); self.s.bind(("127.0.0.1", PORT)); self.s.listen(8); self.s.settimeout(0.2); self.stop = False
        self.t = threading.Thread(target=self.serve, daemon=True); self.t.start(); return self
    def serve(self):
        body = b'{"client_id": "stand-in", "status": "ok"}'
        while not self.stop:
            try: c, _ = self.s.accept()
            except OSError: continue
            with c:
                c.settimeout(2)
                try:
                    self.got.append(c.recv(65536))
                    c.sendall(b"HTTP/1.1 201 Created\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: %d\r\n\r\n%s" % (len(body), body))
                except OSError: pass
    def __exit__(self, *exc):
        self.stop = True; self.t.join(5); self.s.close()

def ask(path, cookie=""):
    c = ls.Connection(SOCK, "127.0.0.1", PORT, timeout=60)
    try:
        c.request("GET", path, headers={"Sec-Fetch-Mode": "navigate", **({"Cookie": cookie} if cookie else {})})
        r = c.getresponse(); r.read()
        return r.status, r.headers
    finally: c.close()

SIGNIN = config("signin.toml", SOCK)
text, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", SIGNIN.read_text()); assert n == 1 and re.search(r'(?m)^mode = "google"', text)
SIGNIN.write_text(text)
signin_env = {k: v for k, v in ENV.items() if k not in ("STACKSHOT_AUTH", "BOARD_MCP_AUTH")}
signin_env.update(STACKSHOT_CONFIG=str(SIGNIN), STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
server = Server(SIGNIN, lambda: over(SOCK) == 200); server.env = signin_env
with StandIn() as other, server as srv:
    status, head = ask("/ui/login") if over(SOCK) == 200 else (0, {})
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(head.get("Location", "")).query))
    check("with sign-in on and the socket on, /ui/login sends the browser to /authorize with the client the server registered", status == 302 and q.get("client_id") not in (None, "stand-in"),
          (status, head.get("Location"), srv.err.read_text()[-900:]))
    status, _ = ask("/ui/callback?code=a-sign-in-code&state=" + q.get("state", ""), str(head.get("Set-Cookie", "")).split(";")[0]) if q else (0, {})
    check("/ui/callback takes the code to this server's own /token, which refuses a made-up one", 200 <= status < 500, (status, srv.err.read_text()[-900:]))
    check("the stand-in on the old port received nothing: no registration, no sign-in code, no verifier", other.got == [], [g[:200] for g in other.got])

    # the other readers of the own port, while the stand-in holds it
    fn = re.search(r"(?ms)^health_ok\(\) \{.*?^\}\n", pathlib.Path(STACK, "deploy.sh").read_text()).group(0)
    wait = lambda s: subprocess.run(["bash", "-c", fn + 'health_ok "$1" "$2"', "-", str(PORT), s], capture_output=True, timeout=30, env=ENV).returncode
    other.got.clear()
    check("deploy.sh's health wait asks the socket", wait(SOCK) == 0 and other.got == [])
    (T / "rt").mkdir(); (T / "stubs").mkdir()
    (T / "stubs/systemctl").write_text("#!/bin/sh\nexit 0\n"); (T / "stubs/systemctl").chmod(0o755)
    r = subprocess.run([os.path.join(STACK, "reboot-hooks/stackshot-hook"), "status"], capture_output=True, text=True, timeout=60,
                       env={**signin_env, "PATH": f"{T}/stubs:{ENV['PATH']}", "XDG_RUNTIME_DIR": str(T / "rt")})
    check("the reboot hook's status asks the socket", r.returncode == 0 and "running and healthy" in r.stdout and other.got == [], (r.returncode, r.stdout, r.stderr[-400:]))
    from stackshot.tools import board_check as bchk
    why = bchk.probe_route(URL, "not-a-token", socket_path=SOCK)
    check("the board check's route probe asks the socket", why.startswith("answered 401") and other.got == [], why)

# ---------------------------------------------------------------- what install.sh renders
(T / "caddy").write_text('#!/bin/sh\n[ "$1" = version ] || exit 64\necho "v2.11.8 h1:abcdef="\n'); (T / "caddy").chmod(0o755)
for n_ in ("sudo", "loginctl", "systemctl"):
    (T / "bin" / n_).write_text("#!/bin/sh\nexit 0\n"); (T / "bin" / n_).chmod(0o755)
FRONT = (f'[frontdoor]\nlisten_port = 18030\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{T}/members.json"',
         f'[[frontdoor.backends]]\nname = "main"\nkind = "board"\nurl = "{URL}/mcp"\ntoken_file = "{T}/main.token"',
         f'[[frontdoor.backends]]\nname = "second"\nkind = "board"\nurl = "http://127.0.0.1:18040/mcp"\ntoken_file = "{T}/x.token"\nSOCKET_LINE',
         f'[frontdoor_signin]\nlisten_port = 18031\nboard_verify_url = "{URL}/frontdoor/verify"\nverify_secret_file = "{T}/verify.key"',
         f'[frontdoor_splitter]\nlisten_port = 18020\ncaddy = "{T}/caddy"')
def render(unit, sock):
    second = f'socket = "{RUN}/run/board-second.sock"' if sock else ""
    conf = config(f"render-{bool(sock)}.toml", sock, *(x.replace("SOCKET_LINE", second) for x in FRONT))
    r = subprocess.run([os.path.join(STACK, "install.sh"), "render", unit, "--config", str(conf)], capture_output=True, text=True, timeout=180,
                       env={**ENV, "STACKSHOT_CONFIG": str(conf), "PATH": f"{T}/bin:{ENV['PATH']}", "UV_PROJECT_ENVIRONMENT": str(T / "uv-env")})
    return r.returncode, r.stdout, r.stderr

wait = lambda text: next((l for l in text.splitlines() if l.startswith("ExecStartPre=")), "")
rc, off, err = render("anchor-hub.service", "")
check("anchor-hub's unit without a socket waits on the port, as before", rc == 0 and f"do curl -sf -m 3 {URL}/healthz >/dev/null" in wait(off), (rc, err[-400:], wait(off)))
rc, on, err = render("anchor-hub.service", SOCK)
check("anchor-hub's unit waits on the socket, and nothing else in it differs", rc == 0 and on.replace(f"--unix-socket {SOCK} ", "") == off.replace("render-False", "render-True"), (rc, err[-400:], wait(on)))
rc, off, err = render("stackshot-splitter.Caddyfile", "")
check("the splitter without a socket proxies to ports only", rc == 0 and f"reverse_proxy 127.0.0.1:{PORT} " in off and "reverse_proxy @b_second 127.0.0.1:18040 " in off and "unix/" not in off, [l for l in off.splitlines() if "reverse_proxy" in l or "unix" in l])
rc, on, err = render("stackshot-splitter.Caddyfile", SOCK)
check("the splitter proxies to each board's socket, its front door and sign-in still on ports",
      rc == 0 and on == off.replace(f"127.0.0.1:{PORT}", f"unix/{SOCK}").replace("127.0.0.1:18040", f"unix/{RUN}/run/board-second.sock"), (rc, err[-400:]))
if shutil.which("caddy"):
    (T / "Caddyfile").write_text(on)
    v = subprocess.run(["caddy", "validate", "--config", str(T / "Caddyfile"), "--adapter", "caddyfile"], capture_output=True, text=True, timeout=120,
                       env={**ENV, "XDG_CONFIG_HOME": str(T / "cx"), "XDG_DATA_HOME": str(T / "cd")})
    check("real Caddy: validates the Caddyfile with socket upstreams", v.returncode == 0, v.stderr[-600:])
else:
    print("skipped: the real Caddy check (no caddy on PATH)", flush=True)

# ---------------------------------------------------------------- a new board
from stackshot.core import board_create as bc, frontdoor_config as fc
def made(owner_sock):
    owner = tomllib.loads((config("owner.toml", owner_sock)).read_text(encoding="utf-8"))
    plan = types.SimpleNamespace(name="second", home=T / "boards" / "second", admin="", address="")
    req = types.SimpleNamespace(base_url="", port=18040, kind="shared", brain_url="http://127.0.0.1:18041/mcp", members=["pat@example.org"], brain=18041, spend_cap=None, no_agent=False, by_job=False)
    sock = ls.beside(bc.settings_of(owner).socket, "second")
    return tomllib.loads(cli.board_files(plan, req, owner, str(T / "members.json"))[0]), bc.edge_text("second", 18040, plan.home, 18041, socket_path=sock)

board, edge = made(SOCK)
want = str(RUN / "run" / "board-second.sock")
check("a new board of an owner on a socket gets one beside it, in its config", board["server"]["socket"] == want, board["server"])
entry = tomllib.loads(edge)["frontdoor"]["backends"][0]
check("its front door entry names the same socket", entry["socket"] == want and f"reverse_proxy unix/{want}" in edge and ls.of(entry["url"], {"server": {}, "frontdoor": tomllib.loads(edge)["frontdoor"]}) == want, entry)
board, edge = made("")
check("an owner with no socket makes a board on its port and writes no socket line", board["server"]["socket"] == "" and "socket" not in edge and "reverse_proxy 127.0.0.1:18040" in edge, board["server"])

# ---------------------------------------------------------------- what a client will not do over a socket
class Listener:
    """A stand-in server on a socket: it keeps each request it is sent and gives the answers in turn, the last one again."""
    def __init__(self, path, *answers): self.path, self.answers, self.got = path, list(answers), []
    def __enter__(self):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); self.s.bind(self.path); self.s.listen(8); self.s.settimeout(0.2); self.stop = False
        self.t = threading.Thread(target=self.serve, daemon=True); self.t.start(); return self
    def serve(self):
        while not self.stop:
            try: c, _ = self.s.accept()
            except OSError: continue
            with c:
                c.settimeout(2)
                try:
                    data = c.recv(65536)
                    if not data: continue
                    self.got.append(data)
                    c.sendall(self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])
                except OSError: pass
    def __exit__(self, *exc):
        self.stop = True; self.t.join(5); self.s.close(); os.unlink(self.path)

def answer(status, body=b"{}", more=b""):
    return b"HTTP/1.1 %s\r\n%sContent-Type: application/json\r\nConnection: close\r\nContent-Length: %d\r\n\r\n%s" % (status, more, len(body), body)

top = RUN / "trust"; held = top / "held"; held.mkdir(parents=True); top.chmod(0o700); held.chmod(0o700)
kept = str(held / "c.sock")
AUTH = {"Authorization": "Bearer not-a-token"}

def by_urllib(path):
    try:
        with ls.urlopen(urllib.request.Request(URL + "/x", headers=AUTH), 5, path=path) as r: return r.status
    except OSError: return 0

def by_httpx(path):
    async def ask_():
        import httpx2
        cfg_ = {"server": {"port": PORT, "socket": path}}
        async with httpx2.AsyncClient(trust_env=False, mounts=ls.mounts([URL], cfg_), headers=AUTH) as c:
            return (await c.get(URL + "/x")).status_code
    try: return asyncio.run(ask_())
    except Exception: return 0

with Listener(kept, answer(b"200 OK")) as srv:
    check("a socket in folders only this account writes is used", by_urllib(kept) == 200 and by_httpx(kept) == 200, len(srv.got))
    for what, folder, mode in (("the socket's folder is writable by another account", held, 0o770), ("a folder above it is", top, 0o707), ("the socket's folder is sticky and open, as /tmp is", held, 0o1777)):
        folder.chmod(mode); srv.got.clear()
        try: check(f"a client sends nothing when {what}", by_urllib(kept) == 0 and by_httpx(kept) == 0 and srv.got == [], srv.got[:1])
        finally: folder.chmod(0o700)
    real_uid = os.geteuid
    os.geteuid = lambda: real_uid() + 1          # to the client, the folders are now another account's
    srv.got.clear()
    try: check("a client sends nothing when the folders belong to neither it nor root", by_urllib(kept) == 0 and by_httpx(kept) == 0 and srv.got == [], srv.got[:1])
    finally: os.geteuid = real_uid

# every folder a chain of links passes through is checked, the middle link's included
ends = RUN / "trust" / "ends"; middle = RUN / "trust" / "middle"; start_ = RUN / "trust" / "start"
for d in (ends, middle, start_): d.mkdir(); d.chmod(0o700)
(middle / "hop").symlink_to(ends / "c.sock"); (start_ / "first").symlink_to(middle / "hop"); (start_ / "dir").symlink_to(middle / "hopdir"); (middle / "hopdir").symlink_to(ends)
two = [str(start_ / "first"), str(start_ / "dir" / "c.sock")]
with Listener(str(ends / "c.sock"), answer(b"200 OK")) as srv:
    check("a chain of two links whose folders are this account's is used", [by_urllib(x) for x in two] == [200, 200], [ls.distrust(x) for x in two])
    middle.chmod(0o770); srv.got.clear()
    try: check("a client sends nothing when the folder of a middle link is writable by another account", [by_urllib(x) for x in two] == [0, 0] and srv.got == [], [ls.distrust(x) for x in two])
    finally: middle.chmod(0o700)

deep = RUN / "umask"
old = os.umask(0o002)
try: check("missing folders above the socket's are made closed to the group, whatever the umask", refused(str(deep / "a" / "run" / "a.sock")) == "" and not stat.S_IMODE((deep / "a").stat().st_mode) & 0o022)
finally: os.umask(old)
(deep / "a").chmod(0o770)
try: check("the server does not listen under a folder another account writes", "writable by other accounts" in refused(str(deep / "a" / "run" / "a.sock")))
finally: (deep / "a").chmod(0o700)

# the front door's health check and MCP transport
from stackshot.frontdoor import backend
os.environ["STACKSHOT_CONFIG"] = str(ON)
real_of = backend._local.of
backend._local.of = lambda url, cfg=None: kept
moved_on = answer(b"307 Temporary Redirect", more=b"Location: " + URL.encode() + b"/elsewhere\r\n")
def health():
    try: return asyncio.run(backend._status_of(URL + "/healthz", 5))
    except OSError: return 0
async def by_mcp_client():
    async with backend.client_factory(URL + "/mcp")(follow_redirects=True) as c:
        return (await c.get(URL + "/mcp")).status_code
try:
    with Listener(kept, moved_on, answer(b"200 OK")) as srv:
        got = asyncio.run(by_mcp_client())
        check("the front door's MCP client follows no redirect over the socket, though the library asks it to", got == 307 and len(srv.got) == 1, (got, len(srv.got)))
    with Listener(kept, answer(b"200 OK")) as srv:
        held.chmod(0o770)
        try: check("the front door's health check sends nothing over a socket whose folder another account writes", health() == 0 and srv.got == [], srv.got[:1])
        finally: held.chmod(0o700)
finally:
    backend._local.of = real_of

from stackshot.tools import board_check as bchk, unit_freshness as uf
moved = answer(b"302 Found", more=b"Location: " + URL.encode() + b"/elsewhere\r\n")
good = answer(b"200 OK", b'{"machine": "x", "running_commit": "abcd"}')
with Listener(kept, moved, good) as srv:
    why = bchk.probe_route(URL, "not-a-token", socket_path=kept)
    check("over the socket the route probe takes a 3xx for a failure and carries the token nowhere", why.startswith("answered 302") and len(srv.got) == 1, (why, srv.got))
with Listener(kept, moved, good) as srv:
    try: got = uf.real_fetch(uf.Unit("u", 1.0, PORT, kept))
    except OSError as e: got = getattr(e, "code", e)
    check("over the socket the freshness check takes a 3xx for a failure", got == 302 and len(srv.got) == 1, (got, len(srv.got)))

print(f"server_socket: {len(ran) - len(fails)}/{len(ran)} passed" + (f"; FAILED: {fails}" if fails else ""))
sys.exit(1 if fails else 0)
