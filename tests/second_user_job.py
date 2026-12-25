"""The server code under an account that cannot read another account's home (.github/workflows/second-user.yml; not a suite: it needs a machine with a second account).

Fails when a home under /home other than this account's own is readable, or when no other account has one (then the run proves nothing). Then, from this checkout and with a new
HOME of its own: `stackshot setup`, the server on `[server] socket`, a write and a read over that socket, the front door and the sign-in service
on their sockets, `board-create` (attached to a brain URL: no database), and the new board's
server on the socket made beside the first. Every check runs and every failure is named.

    python tests/second_user_job.py        → exit 0 / 1"""
import asyncio, os, pathlib, pwd, re, secrets, signal, socket, subprocess, sys, time, tomllib, urllib.error
import _scratch

STACK = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STACK))
fails = []
# A stopped run leaves nothing: the signal raises, so the server's `with` stops its child first, and then _scratch removes the folders (its own handler would remove them under a live server).
for s in (signal.SIGTERM, signal.SIGHUP):
    signal.signal(s, lambda num, frame: sys.exit(128 + num))


def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[-2000:]}"), flush=True)
    if not cond: fails.append(name)
    return cond


def readable(folder):
    if os.access(folder, os.R_OK) or os.access(folder, os.X_OK): return True
    try: os.listdir(folder)
    except PermissionError: return False
    return True


# ---------------------------------------------------------------- this account cannot read another account's home
me, mine = os.geteuid(), pathlib.Path(pwd.getpwuid(os.geteuid()).pw_dir).resolve()
others = [p for p in pathlib.Path("/home").iterdir() if p.is_dir() and p.resolve() != mine and p.stat().st_uid not in (0, me)]
check("this machine has another account's home under /home (without one this run proves nothing)", others)
check("this account can read no other account's home", not any(readable(p) for p in others), [str(p) for p in others if readable(p)])

# ---------------------------------------------------------------- a new HOME, everything run from this checkout
HOME = pathlib.Path(_scratch.mkdtemp(prefix="second-", short=True))      # short: a socket path holds 107 bytes
for k in [k for k in os.environ if k.startswith(("STACKSHOT_", "BOARD_MCP_", "XDG_", "CLAUDE"))]:
    del os.environ[k]
os.environ["HOME"] = str(HOME)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


PORT, PORT2, DOOR_PORT, SIGNIN_PORT = free_port(), free_port(), free_port(), free_port()


def run(*args, **env):
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=180, cwd=HOME, env={**os.environ, **env})
    return r.returncode, r.stdout + r.stderr


rc, out = run(str(STACK / "bin/stackshot"), "setup", "--yes", "--no-systemd", "--owner", "Pat", "--tz", "UTC", "--emails", "pat@example.org", "--port", str(PORT))
if not check("`stackshot setup` writes an instance under this HOME", rc == 0, out):
    sys.exit(1)

from stackshot.cli import patch

CONFIG = HOME / ".config/stackshot/stackshot.toml"
text = patch(CONFIG.read_text(encoding="utf-8"), "server", "socket", '"~/run/board.sock"')
for key in ("panel", "latest_lookups"):     # no GitHub or npm reads of the server's own
    text, n = re.subn(rf"(?m)^{key} = true", f"{key} = false", text)
    check(f"setup's config has one `{key}` line to turn off", n == 1, n)
(CONFIG.parent / "members.json").write_text("{}\n", encoding="utf-8")
CONFIG.write_text(text + '\n[board_create]\nmembers_file = "~/.config/stackshot/members.json"\n', encoding="utf-8")

from stackshot.core import local_socket


class Server:
    """`stackshot server` of `config`, as this job's own child; stopped on the way out."""

    def __init__(self, config, sock, port):
        self.config, self.sock, self.port, self.log = config, sock, port, HOME / f"server-{port}.log"

    def status(self):
        try:
            with local_socket.urlopen(f"http://127.0.0.1:{self.port}/healthz", 3, path=self.sock) as r: return r.status
        except OSError: return 0

    def __enter__(self):
        with open(self.log, "w") as log:
            self.proc = subprocess.Popen([sys.executable, str(STACK / "bin/stackshot"), "server"], stdout=log, stderr=log, cwd=HOME,
                                         env={**os.environ, "STACKSHOT_CONFIG": str(self.config), "STACKSHOT_AUTH": "off"})
        end = time.time() + 90
        try:
            while time.time() < end and self.proc.poll() is None and self.status() != 200: time.sleep(0.3)
        except BaseException:      # stopped while it starts: `with` has not been entered, so nothing else would stop it
            self.__exit__(); raise
        return self

    def __exit__(self, *exc):
        self.proc.terminate()
        try: self.proc.wait(20)
        except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait(10)

    def up(self, what):
        with socket.socket() as s:
            tcp = s.connect_ex(("127.0.0.1", self.port)) == 0
        return check(f"{what} answers on its socket and not on its port", self.status() == 200 and not tcp, (self.proc.poll(), tcp, self.log.read_text(errors="replace")))


async def write_and_read(url, sock):
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport
    from stackshot.frontdoor import backend
    async with Client(StreamableHttpTransport(url, httpx_client_factory=backend.client_factory(url))) as c:
        made = await c.call_tool("create", {"subject": SUBJECT, "description": "- Goal: an item written over the socket reads back",
                                            "project": "projects/getting-started", "sender": "second-user-job", "mover": "second-user-job",
                                            "next": "second-user-job: read it back"}, raise_on_error=False)
        made = str(made.content)
        new = re.search(r"[\w-]+#\d+|\b[a-z]\d+\b", made)
        read = await c.call_tool("get", {"item_id": new[0] if new else "?"}, raise_on_error=False)
    return made, str(read.content)


def front_services():
    """The front door and the sign-in service, each on its socket beside the board's."""
    for name in ("identity.key", "verify.key", "second.token"):
        (CONFIG.parent / name).write_text(secrets.token_hex(24) + "\n", encoding="utf-8"); (CONFIG.parent / name).chmod(0o600)
    front = CONFIG.parent / "front.toml"
    d = "~/.config/stackshot"
    front.write_text(CONFIG.read_text(encoding="utf-8")
                     + f'\n[frontdoor]\nlisten_port = {DOOR_PORT}\nsocket = "~/run/door.sock"\nidentity_header = "X-Forwarded-User"\nidentity_secret_file = "{d}/identity.key"\n'
                     + f'members_file = "{d}/members.json"\n\n[[frontdoor.backends]]\nname = "first"\nurl = "http://127.0.0.1:{PORT}/mcp"\ntoken_file = "{d}/second.token"\n'
                     + f'\n[frontdoor_signin]\nlisten_port = {SIGNIN_PORT}\nsocket = "~/run/signin.sock"\nboard_verify_url = "http://127.0.0.1:{PORT}/frontdoor/verify"\nverify_secret_file = "{d}/verify.key"\n',
                     encoding="utf-8")
    for module, what, name, port in (("stackshot.frontdoor", "the front door", "door", DOOR_PORT), ("stackshot.frontdoor.signin", "the sign-in service", "signin", SIGNIN_PORT)):
        sock, log = HOME / f"run/{name}.sock", HOME / f"{name}.log"
        with open(log, "w") as out:
            proc = subprocess.Popen([sys.executable, "-m", module], stdout=out, stderr=out, cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(front)})
        try:
            code, end = 0, time.time() + 90
            while time.time() < end and proc.poll() is None and not code:
                try:
                    with local_socket.urlopen(f"http://127.0.0.1:{port}/healthz", 10, path=str(sock)) as r: code = r.status
                except urllib.error.HTTPError as e: code = e.code      # 503: the front door says its one backend takes no such token; it answered
                except OSError: time.sleep(0.3)
            with socket.socket() as s:
                tcp = s.connect_ex(("127.0.0.1", port)) == 0
            check(f"{what} answers on its socket and not on its port", code in (200, 503) and not tcp, (code, proc.poll(), tcp, log.read_text(errors="replace")))
        finally:
            proc.terminate()
            try: proc.wait(20)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(10)


SUBJECT = "A second account keeps the board"
SOCK = str(HOME / "run/board.sock")
with Server(CONFIG, SOCK, PORT) as server:
    if server.up("the server"):
        made, read = asyncio.run(write_and_read(f"http://127.0.0.1:{PORT}/mcp", SOCK))
        check("an item written over the socket reads back", SUBJECT in read, f"made: {made[:700]} | read: {read[:700]}")
        rc, out = run(str(STACK / "stackshot/fleet/client.py"), "get", "brief")
        check("this machine's client reads the board over the socket", rc == 0 and out.startswith("Board:"), out)
        front_services()

    rc, out = run(str(STACK / "bin/stackshot"), "board-create", "second", "pat@example.org", "--port", str(PORT2), "--brain-url", "http://127.0.0.1:9/mcp", "--yes")
    board = HOME / ".config/stackshot/boards/second"
    if check("`board-create` makes a board under this HOME", rc == 0 and (board / "stackshot.toml").is_file(), out):
        made = tomllib.loads((board / "stackshot.toml").read_text(encoding="utf-8"))
        paths = {f"{t}.{k}": os.path.expanduser(v) for t, rows in made.items() if isinstance(rows, dict) for k, v in rows.items() if isinstance(v, str) and v.startswith(("/", "~"))
                 and f"{t}.{k}" not in ("server.path", "runners.gate_file")}       # a URL path, and a marker the whole machine shares
        strays = {k: v for k, v in paths.items() if not pathlib.Path(v).is_relative_to(HOME)}
        check("every path in the new board's config is under this HOME", paths and not strays, strays or "no path found")
        unit = (board / "stackshot-board-second.service").read_text(encoding="utf-8")
        check("the new board's unit runs this checkout with the new config", f"WorkingDirectory={STACK}\n" in unit and f"STACKSHOT_CONFIG={board}/stackshot.toml\n" in unit, unit)
        sock2 = str(HOME / "run/board-second.sock")
        check("its socket is beside the first board's", os.path.expanduser(made["server"]["socket"]) == sock2, made["server"]["socket"])
        with Server(board / "stackshot.toml", sock2, PORT2) as second:
            second.up("the new board's server")

print(f"second_user: {'FAILED: ' + str(fails) if fails else 'passed'}")
sys.exit(1 if fails else 0)
