"""Scenario test for the front door and the sign-in service on Unix sockets (`[frontdoor] socket`, `[frontdoor_signin] socket`). Nothing outside temp folders; every process it starts is
its own child.

Covers: without the keys the splitter's upstreams are the ports as before; with them they are the sockets, and a socket path that cannot be written into the Caddyfile blocks the splitter;
the two services run on their sockets (folder 0700, socket 0600) and nothing listens on their ports; the front door's check reaches both over the sockets, a tool call included; a service
whose socket folder is open to others does not start. With a `caddy` on PATH, the rendered Caddyfile is run and reaches both over the sockets.

    tests/run-suite frontdoor_socket        → exit 0 / 1"""
import ast, http.client, json, os, pathlib, re, secrets, shutil, socket, socketserver, stat, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)

T = pathlib.Path(_scratch.mkdtemp(prefix="fdsock-"))
RUN = pathlib.Path(_scratch.mkdtemp(prefix="fdsock-", short=True))      # the sockets' folder: a socket path holds 107 bytes
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)

def free_ports(n):
    held = [socket.socket() for _ in range(n)]
    for s in held: s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in held]
    for s in held: s.close()
    return ports

BPORT, DPORT, SPORT, LPORT = free_ports(4)
DOOR, SIGNIN, BOARD = (str(RUN / "run" / n) for n in ("door.sock", "signin.sock", "board.sock"))
CADDY = shutil.which("caddy") or "/usr/bin/caddy"
for name, value in (("identity.key", secrets.token_hex(24)), ("verify.key", secrets.token_hex(24)), ("board.token", secrets.token_hex(24))):
    (T / name).write_text(value + "\n"); (T / name).chmod(0o600)
(T / "members.json").write_text(json.dumps({"person@example.com": ["south"]}))

def config(name, door="", signin="", board=""):
    t = _instance.apply(_instance.base_toml())
    for pat, rep in ((r"(?m)^port = 8020", f"port = {BPORT}"), (r'(?m)^socket = ""', f'socket = "{board}"')):
        t, n = re.subn(pat, rep, t); assert n == 1, pat
    t += (f'\n[frontdoor]\nlisten_port = {DPORT}\nsocket = "{door}"\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{T}/members.json"\n'
          f'\n[[frontdoor.backends]]\nname = "south"\nurl = "http://127.0.0.1:{BPORT}/mcp"\ntoken_file = "{T}/board.token"\n'
          f'\n[frontdoor_signin]\nlisten_port = {SPORT}\nsocket = "{signin}"\nboard_verify_url = "http://127.0.0.1:{BPORT}/frontdoor/verify"\nverify_secret_file = "{T}/verify.key"\n'
          f'\n[frontdoor_splitter]\nlisten_port = {LPORT}\ncaddy = "{CADDY}"\n')
    p = T / name; p.write_text(t, encoding="utf-8"); return p

ON = config("on.toml", DOOR, SIGNIN, BOARD)
OFF = config("off.toml")
(T / "home").mkdir()
ENV = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_URL", "BOARD_MCP_CONFIG", "CLAUDE_CODE_SESSION_ID", "VIRTUAL_ENV")}
ENV.update(HOME=str(T / "home"), STACKSHOT_CONFIG=str(ON))
os.environ.update({k: ENV[k] for k in ("HOME", "STACKSHOT_CONFIG")})

from stackshot.core import config as cfg_, local_socket as ls, frontdoor_splitter_config as sp
from stackshot.frontdoor import check as fdcheck

# check.py imports signin.py (the verify secret's probe), so an import back, inside a function too, would close a cycle: the one request both make is frontdoor/probe.py
for module in ("signin", "probe"):
    tree = ast.parse((pathlib.Path(STACK) / "stackshot/frontdoor" / f"{module}.py").read_text(encoding="utf-8"))
    back = [n.lineno for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
            and "check" in {p for x in [getattr(n, "module", "") or "", *[a.name for a in n.names]] for p in x.split(".")}]
    check(f"frontdoor/{module}.py does not import check", not back, back)

# ---------------------------------------------------------------- what the splitter is rendered with
def values(path):
    c = cfg_.read(path)
    return sp.values(sp.parse(c)[0], c), sp.blocking(sp.parse(c)[0], c)

off, why_off = values(OFF)
check("no socket keys: the splitter's upstreams are the ports, as before", (off["DOOR_ADDR"], off["SIGNIN_ADDR"]) == (f"127.0.0.1:{DPORT}", f"127.0.0.1:{SPORT}") and not why_off, (off, why_off))
on, why_on = values(ON)
check("with the socket keys the splitter's upstreams are the sockets", (on["DOOR_ADDR"], on["SIGNIN_ADDR"]) == (f"unix/{DOOR}", f"unix/{SIGNIN}") and not why_on, (on, why_on))
for label, door, signin in (("[frontdoor] socket", str(RUN / "a b.sock"), SIGNIN), ("[frontdoor_signin] socket", DOOR, "relative.sock")):
    why = values(config("bad.toml", door, signin, BOARD))[1]
    check(f"an unusable {label} blocks the splitter and is named", any(w.startswith(label) for w in why), why)
why = values(config("same.toml", DOOR, DOOR, BOARD))[1]
check("one socket for two services blocks the splitter", any("socket" in w for w in why), why)

# ---------------------------------------------------------------- the two services on their sockets
def listening(port):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close(); return True
    except OSError:
        return False

def status(path, url_path, method="GET"):
    c = ls.Connection(path, "127.0.0.1", 1, timeout=10)
    try:
        c.request(method, url_path, body=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        return c.getresponse().status
    finally:
        c.close()

def start(module, log):
    return subprocess.Popen([sys.executable, "-m", module], cwd=STACK, env=ENV, stdout=log, stderr=subprocess.STDOUT)

def stop(proc):
    proc.terminate()
    try: proc.wait(20)
    except subprocess.TimeoutExpired: proc.kill(); proc.wait(20)

def up(proc, path):
    end = time.monotonic() + 60
    while time.monotonic() < end and proc.poll() is None:
        try:
            status(path, "/healthz"); return True
        except OSError:
            time.sleep(0.1)
    return False

class Unix(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

def stand_in(path, name):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def address_string(self): return "unix"
        def do_GET(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            good = name == "door" or self.headers.get("Authorization") == "Bearer good"
            self.send_response(200 if good else 401)
            if name == "signin" and good: self.send_header("X-Verified-User", "person@example.com")
            body = f"{name} {self.headers.get('X-Forwarded-User') or ''}".encode()
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        do_POST = do_GET
    if os.path.exists(path): os.unlink(path)
    srv = Unix(path, H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def drop(srv):
    srv.shutdown(); srv.server_close()

(RUN / "run").mkdir(mode=0o700)
board = stand_in(BOARD, "board")      # refuses a request with no good token, as a board's token check does
for module, path, port, what, mcp_path in (("stackshot.frontdoor", DOOR, DPORT, "front door", "/mcp"), ("stackshot.frontdoor.signin", SIGNIN, SPORT, "sign-in service", "/verify")):
    with open(T / "service.log", "w+b") as log:
        proc = start(module, log)
        try:
            ok = up(proc, path)
            log.seek(0); said = log.read().decode(errors="replace")[-900:]
            check(f"{what}: answers on its socket", ok, said)
            if not ok: continue
            check(f"{what}: the folder is 0700 and the socket 0600", stat.S_IMODE(os.stat(RUN / "run").st_mode) == 0o700 and stat.S_IMODE(os.stat(path).st_mode) == 0o600)
            check(f"{what}: nothing listens on its port", not listening(port))
            code = status(path, mcp_path, "POST" if mcp_path == "/mcp" else "GET")
            check(f"{what}: a call with no identity is refused over the socket", code in (401, 403), code)
            if path == SIGNIN:
                s = fdcheck.Setup()
                try: got = fdcheck.check_signin(s, f"http://127.0.0.1:{SPORT}", None, False)
                except fdcheck.Failed as e: got = f"Failed: {e}"
                check("the front door's check reaches the sign-in service over its socket", got.startswith("/healthz 200"), got)
            else:
                try: got = fdcheck.status(f"http://127.0.0.1:{DPORT}/healthz")
                except fdcheck.Failed as e: got = f"Failed: {e}"
                check("the front door's check reaches the front door over its socket", got in (200, 503), got)
        finally:
            stop(proc)
drop(board)

# ---------------------------------------------------------------- the check's tool call, over the door's socket
TOOLSERVER = ("import sys\nfrom fastmcp import FastMCP\nfrom stackshot.core import local_socket as ls\nm = FastMCP('t')\n"
              "@m.tool\ndef sessions(board: str = '') -> str:\n    return 'ok ' + board\n"
              "m.run(transport='http', path='/mcp', show_banner=False, sockets=[ls.listen(sys.argv[1])])\n")
with open(T / "tool.log", "w+b") as log:
    proc = subprocess.Popen([sys.executable, "-c", TOOLSERVER, DOOR], cwd=STACK, env=ENV, stdout=log, stderr=subprocess.STDOUT)
    try:
        ok = up(proc, DOOR)
        try: fdcheck.tool_call(f"http://127.0.0.1:{DPORT}/mcp", {}, "south"); got = "answered"
        except fdcheck.Failed as e: got = str(e)
        check("the front door's check makes its tool call over the door's socket", ok and got == "answered", got)
    finally:
        stop(proc)

# ---------------------------------------------------------------- a folder others can enter
os.chmod(RUN / "run", 0o755)
for module, what in (("stackshot.frontdoor", "front door"), ("stackshot.frontdoor.signin", "sign-in service")):
    try:
        r = subprocess.run([sys.executable, "-m", module], cwd=STACK, env=ENV, capture_output=True, text=True, timeout=90)
        code, said = r.returncode, r.stderr
    except subprocess.TimeoutExpired:
        code, said = None, "it kept running"
    check(f"{what}: does not start on a socket whose folder is open to others, and says which", code not in (0, None) and "chmod 700" in said, (code, said[-600:]))
os.chmod(RUN / "run", 0o700)

# ---------------------------------------------------------------- the rendered Caddyfile, run
caddy = shutil.which("caddy")
if caddy:
    template = (pathlib.Path(STACK) / "units/stackshot-splitter.Caddyfile.in").read_text(encoding="utf-8")
    text = template.replace("\t\t@BOARD_ROUTES@\n", "")
    for k, v in on.items(): text = text.replace(f"@{k}@", v)
    (T / "Caddyfile").write_text(text)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(T / "home"), "XDG_CONFIG_HOME": str(T / "cc"), "XDG_DATA_HOME": str(T / "cd")}
    stands = [stand_in(p, n) for p, n in ((DOOR, "door"), (SIGNIN, "signin"), (BOARD, "board"))]
    with open(T / "caddy.log", "w+b") as log:
        proc = subprocess.Popen([caddy, "run", "--config", str(T / "Caddyfile"), "--adapter", "caddyfile"], env=env, cwd=str(T), stdout=log, stderr=subprocess.STDOUT)
        try:
            end = time.monotonic() + 30
            while time.monotonic() < end and proc.poll() is None and not listening(LPORT): time.sleep(0.05)
            def ask(**headers):
                c = http.client.HTTPConnection("127.0.0.1", LPORT, timeout=20)
                try:
                    c.request("POST", "/mcp", body=b"{}", headers=headers); r = c.getresponse(); return r.status, r.read().decode()
                finally:
                    c.close()
            got = ask()
            check("real Caddy: the sign-in check is asked over its socket", got[0] == 401, got)
            got = ask(Authorization="Bearer good")
            check("real Caddy: a checked call reaches the front door over its socket", got == (200, "door person@example.com"), got)
        finally:
            stop(proc)
            for s in stands: drop(s)
else:
    print("no caddy on PATH: the Caddy run is skipped")

print(f"frontdoor_socket: {len(ran) - len(fails)}/{len(ran)} passed" + (f"; FAILED: {fails}" if fails else ""))
sys.exit(1 if fails else 0)
