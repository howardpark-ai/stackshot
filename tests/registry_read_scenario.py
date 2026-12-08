"""Scenario test for reading the registry from its database (stackshot/registry/connect.py and reader.py, the readers in core/frontdoor_files.py and core/board_addresses.py, `/healthz` of
the sign-in service), stage 3 of the registry on Postgres.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: the switch off (no table, or `read_from_database = false`): the files answer, the database is never asked, `/healthz` says source "file"; the switch on with a database that is empty or
not loaded, or loaded over no member: the files answer; loaded and up: the database answers (members, aliases, sign-in addresses, board addresses; the file's other members are not members) and
`/healthz` says "database"; the database stopped after a load: the last-good copy of the database's content answers and `/healthz` is 200 "last-good, age Ns"; that copy too old or removed: the files;
the database back: it answers again; an unreadable setup (no host, a password file that is missing, loose, or a wrong password, a port that is no number): the fallback answers, nothing crashes;
a database that accepts the connection and then stalls (a lock held on `members`, or a statement the server never ends) is "down" within a bound, falls to the last-good copy, holds no lock of the reader's, and is asked again only after the 30 s failure window;
the failure line names its cause once (no database driver for the python: how to run the tool; a password error: its message; any other error: its class);
`read_strict` (the writers' reader) is the file's whatever the database holds; a read of the database is cached for `cache_seconds` and a dead one is asked once per window; no log line, answer or
error text holds the password.

    tests/run-suite registry_read        -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import asyncio, glob, json, logging, os, pathlib, shutil, socket, subprocess, sys, threading, time, traceback
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": registry read scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry read scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry read scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import httpx, psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regread-", short=True))
DATA, SOCK, STATE = T / "data", T / "sock", T / "state"; SOCK.mkdir()
REG = T / "reg"; REG.mkdir()
MEMBERS, ADDRESSES, SECRET_FILE = REG / "members.json", REG / "board-addresses.json", T / "verify.key"
CONFIG = T / "stackshot.toml"
CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n', encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
SECRET_FILE.write_text("verify-secret-0123456789abcdef\n"); os.chmod(SECRET_FILE, 0o600)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regread", "throwaway", "credential", "0123456789"])
OTHER = "not-the-registry-password-4242"
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
BADFILE = T / "wrong.password"
fd = os.open(BADFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (OTHER + "\n").encode()); os.close(fd)
LOOSE = T / "loose.password"; LOOSE.write_text(PASSWORD + "\n"); LOOSE.chmod(0o644)

from stackshot.core import behind_door_members as behind_members, board_addresses as ba, config as cfgmod, frontdoor_files as ffiles, frontdoor_signin_config as sc, registry_snapshot as snap
from stackshot.frontdoor import signin
from stackshot.registry import connect as rconn, reader as rreader

snap.serving()      # this suite is the serving process

class Capture(logging.Handler):
    def __init__(self): super().__init__(); self.lines = []
    def emit(self, record): self.lines.append(record.getMessage() + ("" if not record.exc_info else " | " + repr(record.exc_info[1])))
LOGS = Capture(); logging.getLogger().addHandler(LOGS); logging.getLogger().setLevel(logging.DEBUG)

KNOWN, DBMAIL, STRANGER = "pat@example.invalid", "dana@example.invalid", "stranger@example.invalid"
TOKENS = {"tok-known": KNOWN, "tok-db": DBMAIL, "tok-stranger": STRANGER}

class Board:
    """A board's GET /frontdoor/verify: the bearer's address, for a token in the table, else 401."""
    def __init__(self):
        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass
            def do_GET(self):
                auth = self.headers.get("Authorization") or ""
                email = TOKENS.get(auth.split(" ", 1)[1]) if auth.lower().startswith("bearer ") else None
                body = json.dumps({"email": email, "via": "google"} if email else {"error": "invalid_token"}).encode()
                self.send_response(200 if email else 401); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H); self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/frontdoor/verify"
        self.th = threading.Thread(target=self.srv.serve_forever, daemon=True); self.th.start()
    def stop(self):
        self.srv.shutdown(); self.srv.server_close(); self.th.join(10)

def write_files():
    MEMBERS.write_text(json.dumps({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}))
    ADDRESSES.write_text(json.dumps({"main": "file-board"}))

def table(**kw):
    t = {"read_from_database": True, "host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}
    t.update(kw); return t
def switch(t):
    if t is None: cfgmod.CFG.pop("registry_database", None)
    else: cfgmod.CFG["registry_database"] = t
    rreader.reset()

def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def load_database(loaded=True, members=True):
    with admin("registry") as c, c.transaction():
        for t in ("member_boards", "member_aliases", "member_emails", "members", "board_addresses"): c.execute(f"DELETE FROM {t}")
        if members:
            mid = c.execute("INSERT INTO members (name, ord) VALUES ('dana', 0) RETURNING id").fetchone()[0]
            c.execute("UPDATE members SET extra = %s::jsonb WHERE id = %s", (json.dumps({"display_name": "Dana D", "invited": "2026-01-02"}), mid))
            c.execute("INSERT INTO member_boards (member_id, board, ord) VALUES (%s, 'main', 0), (%s, 'side', 1)", (mid, mid))
            c.execute("INSERT INTO member_aliases (member_id, alias, ord) VALUES (%s, 'DD', 0)", (mid,))
            c.execute("INSERT INTO member_emails (member_id, email, ord) VALUES (%s, %s, 0)", (mid, DBMAIL))
            c.execute("INSERT INTO board_addresses (board, address) VALUES ('main', 'db-board')")
        c.execute("UPDATE registry_state SET loaded = %s", (loaded,))

def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
OPTS = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"
def start(): return pg_ctl("-l", str(T / "pg.log"), "-o", OPTS, "start")
def stop(): return pg_ctl("-m", "fast", "stop")

def dump_logs(): return "\n".join(LOGS.lines)
def leaks(*texts): return any(PASSWORD in t or OTHER in t for t in texts)

async def go(board):
    settings = replace(sc.parse({})[0], present=True, port=1, board_verify_url=board.url, verify_secret_file=str(SECRET_FILE), members_file=str(MEMBERS), timeout_seconds=2.0, cache_seconds=0.0)
    app, svc = signin.build(settings)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid")
    mf = str(MEMBERS)
    seen = []      # every /healthz body, for the password check

    async def sign_in(token):
        r = await http.get("/verify", headers={"Authorization": f"Bearer {token}"}); seen.append(r.text)
        return r.status_code, r.headers.get("x-verified-user")
    async def health():
        r = await http.get("/healthz"); seen.append(r.text)
        return r.status_code, r.json()["status"], r.json().get("source")
    clock = [2_000_000.0]
    snap._now = lambda: clock[0]
    rclock = [5_000.0]
    rreader._now = lambda: rclock[0]      # the reader's own clock: a failure stands 30 s
    try:
        write_files()
        FILE_IDENT, DB_IDENT = (200, KNOWN), (200, "dana")      # a member's key when the address is hers; the address itself for one no list has

        # ------------------------------------------------ the switch off: the files, as before
        for label, t in (("no table", None), ("read_from_database = false", {"read_from_database": False, "host": str(SOCK), "port": PORT, "password_file": str(PWFILE)}),
                         ("read_from_database = \"true\" (not the boolean)", {"read_from_database": "true", "host": str(SOCK), "port": PORT, "password_file": str(PWFILE)})):
            switch(t)
            check(f"switch off ({label}): the reader is not asked", rreader.read() is None)
            check(f"switch off ({label}): the file answers", await sign_in("tok-known") == FILE_IDENT and await sign_in("tok-db") == (200, DBMAIL) and ba.stored(mf) == {"main": "file-board"})
            check(f"switch off ({label}): /healthz is 200 ok, source file", await health() == (200, "ok", "file"), await health())
        check("switch off: no copy of a database is kept", not any("-db-" in p.name for p in (STATE / "registry-last-good").iterdir()))

        # ------------------------------------------------ the cluster
        init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
        check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
        if init.returncode != 0: return
        (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
        st = start()
        started["on"] = st.returncode == 0
        check("the throwaway cluster starts", st.returncode == 0, (st.stderr[-300:], (T / "pg.log").read_text()[-400:] if (T / "pg.log").exists() else ""))
        if st.returncode != 0: return
        prov = subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                               "--password-file", str(PWFILE), "--migrate"], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)
        check("the stage 2 tool provisions the database and applies the migration", prov.returncode == 0 and not leaks(prov.stdout, prov.stderr), (prov.returncode, prov.stderr[-300:]))
        if prov.returncode != 0: return

        # ------------------------------------------------ switch on, database empty (not loaded)
        switch(table())
        r = rreader.read()
        check("switch on, empty database: the reader says not-loaded", r is not None and r.state == "not-loaded", r)
        check("switch on, empty database: the file answers", await sign_in("tok-known") == FILE_IDENT and ba.stored(mf) == {"main": "file-board"})
        check("switch on, empty database: /healthz is 200 ok, source file", await health() == (200, "ok", "file"), await health())
        load_database(loaded=False)
        check("switch on, filled but not loaded: still the file", await sign_in("tok-db") == (200, DBMAIL) and await sign_in("tok-known") == FILE_IDENT and ba.stored(mf) == {"main": "file-board"} and (await health())[2] == "file")
        load_database(loaded=True, members=False)
        check("switch on, loaded over no member: not a source, the file answers", rreader.read().state == "not-loaded" and await sign_in("tok-known") == FILE_IDENT and (await health())[2] == "file")
        check("not loaded: no copy of a database is kept", not any("-db-" in p.name for p in (STATE / "registry-last-good").iterdir()))

        # ------------------------------------------------ loaded, up
        load_database(loaded=True)
        check("loaded and up: the database answers for its member", await sign_in("tok-db") == DB_IDENT, await sign_in("tok-db"))
        check("loaded and up: the file's own member is no member now", await sign_in("tok-known") == (200, KNOWN) and "pat@example.invalid" not in ffiles.read_members(mf) and list(ffiles.read_members(mf)) == ["dana"])
        recs = ffiles.read_member_records(mf)
        check("loaded and up: boards, alias and address come as the database has them", list(recs) == ["dana"] and recs["dana"].boards == ("main", "side") and recs["dana"].aliases == ("DD",) and recs["dana"].emails == (DBMAIL,), recs)
        entry = dict(rreader.read().members)["dana"]
        check("loaded and up: a member's other fields (display_name, invited) come through the reader", entry.get("display_name") == "Dana D" and entry.get("invited") == "2026-01-02" and recs["dana"].display_name == "Dana D", entry)
        door_cfg = {"behind_frontdoor": {"members_file": mf, "board_name": "main"}}
        check("loaded and up: display_name_of shows the database's display_name", behind_members.display_name_of(DBMAIL, door_cfg) == "Dana D", behind_members.display_name_of(DBMAIL, door_cfg))
        check("loaded and up: the board addresses are the database's", ba.stored(mf) == {"main": "db-board"}, ba.stored(mf))
        check("loaded and up: /healthz is 200 ok, source database", await health() == (200, "ok", "database"), await health())
        check("read_strict (the writers' reader) is the file's, whatever the database holds", ba.read_strict(mf) == {"main": "file-board"})
        names = sorted(p.name.split("-")[0] + "-" + p.name.split("-")[1] for p in (STATE / "registry-last-good").iterdir())
        check("the database's content is kept as its own last-good copy, apart from the file's", sorted(n for n in names if n.endswith("-db")) == ["addresses-db", "members-db"] and any(p.name.startswith("members-") and "-db-" not in p.name for p in (STATE / "registry-last-good").iterdir()), names)

        # ------------------------------------------------ the cache
        connects = []
        real_connect = rconn.connect
        rconn.connect = lambda s: (connects.append(1), real_connect(s))[1]
        try:
            switch(table(cache_seconds=60))
            for _ in range(5): await sign_in("tok-db"); ba.stored(mf)
            check("a read of the database stands for cache_seconds: five sign-ins make one connection", len(connects) == 1, len(connects))
            switch(table(cache_seconds=0)); connects.clear()
            await sign_in("tok-db"); await sign_in("tok-db")
            check("cache_seconds = 0 asks at each read", len(connects) >= 2, len(connects))
        finally:
            rconn.connect = real_connect
        switch(table())

        # ------------------------------------------------ the database stopped after a load
        clock[0] += 3600
        sp = stop()
        check("the database is stopped", sp.returncode == 0, sp.stderr[-300:])
        started["on"] = False
        check("database down: the last-good copy of the database answers", await sign_in("tok-db") == DB_IDENT and list(ffiles.read_members(mf)) == ["dana"], await sign_in("tok-db"))
        check("database down: the board addresses are the copy's", ba.stored(mf) == {"main": "db-board"}, ba.stored(mf))
        check("database down: /healthz is 200 and names the copy and its age", await health() == (200, "last-good, age 3600s", "last-good, age 3600s"), await health())
        check("database down: read_strict is still the file's", ba.read_strict(mf) == {"main": "file-board"})
        check("the failure is logged once, as a class and no more", sum("registry database: not readable" in l for l in LOGS.lines) == 1 and not any("host=" in l or "password" in l.lower() for l in LOGS.lines if "registry database" in l), [l for l in LOGS.lines if "registry" in l])
        clock[0] += 200000
        check("database down, copy too old: the files answer", await sign_in("tok-known") == FILE_IDENT and await sign_in("tok-db") == (200, DBMAIL) and ba.stored(mf) == {"main": "file-board"})
        check("database down, copy too old: /healthz is 200, source file", await health() == (200, "ok", "file"), await health())
        clock[0] -= 200000

        # ------------------------------------------------ the database back
        st = start(); started["on"] = st.returncode == 0
        check("the database is started again", st.returncode == 0, st.stderr[-300:])
        rclock[0] += 31      # a failure stands 30 s
        check("database back: it answers again", await sign_in("tok-db") == DB_IDENT and (await health())[2] == "database")
        check("the end of the failure is logged", any("readable again" in l for l in LOGS.lines))

        # ------------------------------------------------ the database accepts the connection and stalls
        rclock[0] += 100; switch(table(cache_seconds=0))
        check("stall: before the lock, the database answers", rreader.read().state == "database")
        holder = admin("registry"); nfail = sum("registry database: not readable" in l for l in LOGS.lines)
        try:
            holder.execute("BEGIN"); holder.execute("LOCK TABLE members IN ACCESS EXCLUSIVE MODE")
            t0 = time.monotonic(); r = rreader.read(); took = time.monotonic() - t0
            check("stall (a): a lock held on members: the read ends within the bound and is down", r.state == "down" and took < 5.5, (r.state, round(took, 1)))
            t0 = time.monotonic(); who = await sign_in("tok-db"); h = await health(); took = time.monotonic() - t0
            check("stall (a): sign-in answers from the last-good copy and /healthz names it", who == DB_IDENT and h == (200, "last-good, age 0s", "last-good, age 0s") and took < 2, (who, h, round(took, 1)))
            check("stall (a): the failure is logged as a class, with no password", sum("registry database: not readable" in l for l in LOGS.lines) == nfail + 1 and not leaks(dump_logs()), nfail)
            # the server-side timeouts are out of the way: only the reader's own wall-clock bound ends this read
            real = rconn.connect
            rconn.connect = lambda s: real(s, statement_timeout=120)
            try:
                rclock[0] += 31
                t0 = time.monotonic(); r = rreader.read(); took = time.monotonic() - t0
                check("stall (a), no server-side timeout: the reader's own bound ends the read as down", r.state == "down" and 3 <= took < 7, (r.state, round(took, 1)))
                # (c) a hung read leaves no lock held: a second reader that came in meanwhile is not held past the first's bound
                rclock[0] += 31; got = {}
                def reader_at(name):
                    t = time.monotonic(); got[name] = (rreader.read().state, time.monotonic() - t)
                a = threading.Thread(target=reader_at, args=("a",)); b = threading.Thread(target=reader_at, args=("b",))
                a.start(); time.sleep(0.5); b.start(); a.join(20); b.join(20)
                check("stall (c): two concurrent reads over a hung load both end, down, within the bound", not a.is_alive() and not b.is_alive() and got["a"][0] == got["b"][0] == "down" and got["a"][1] < 7 and got["b"][1] < 7, got)
                free = rreader._lock.acquire(blocking=False)
                if free: rreader._lock.release()
                check("stall (c): the reader's lock is free after the hung read", free)
            finally:
                rconn.connect = real
            # (b) the window: the database is asked again only after 30 s
            holder.execute("ROLLBACK")
            rclock[0] += 10; connects = []
            rconn.connect = lambda s: (connects.append(1), real(s))[1]
            try:
                r = rreader.read()
                check("stall (b): the lock is released, but a failure stands for 30 s: no new connection", r.state == "down" and not connects, (r.state, len(connects)))
                rclock[0] += 25
                r = rreader.read()
                check("stall (b): after the failure window the next read returns to the database", r.state == "database" and len(connects) == 1 and (await health())[2] == "database", (r.state, len(connects)))
            finally:
                rconn.connect = real
        finally:
            try: holder.execute("ROLLBACK")
            except Exception: pass      # noqa: BLE001
            holder.close()
        rclock[0] += 100

        # ------------------------------------------------ the log line names the cause: a python with no database driver, a password, any other error
        real = rconn.connect
        def failing_with(exc):
            def boom(s): raise exc
            return boom
        def failure_lines(exc, reads=3):
            """Read `reads` times, each past the failure window, with the connection raising `exc`; the not-readable lines it logged, and the states."""
            rreader.reset(); switch(table(cache_seconds=0)); start_at = len(LOGS.lines); states = []
            rconn.connect = failing_with(exc)
            try:
                for _ in range(reads):
                    rclock[0] += 31; states.append(rreader.read().state)
            finally:
                rconn.connect = real
            return [l for l in LOGS.lines[start_at:] if "registry database: not readable" in l], states
        no_driver = "the database driver is not installed for this python"
        lines, states = failure_lines(ModuleNotFoundError("No module named 'psycopg'", name="psycopg"))
        check("no driver: the failure is logged once, in one line that says the driver is not installed", len(lines) == 1 and no_driver in lines[0], lines)
        check("no driver: the line names the driver and the way to run the tool", len(lines) == 1 and "psycopg" in lines[0] and 'uv run --project <checkout> --extra server python <tool>' in lines[0], lines)
        check("no driver: the line is no longer the bare class name", not any("(ModuleNotFoundError)" in l for l in lines), lines)
        check("no driver: the fallback is as before, the read is down", states == ["down"] * 3, states)
        lines, _ = failure_lines(ImportError("cannot import name 'x'"))
        check("an ImportError with no module name is logged once, with the same words", len(lines) == 1 and no_driver in lines[0] and "(ImportError)" not in lines[0], lines)
        lines, states = failure_lines(rconn.PasswordError("password file nope is missing"))
        check("a password error is logged once, with its own message, as before", len(lines) == 1 and "not readable (password file nope is missing)" in lines[0] and no_driver not in lines[0] and states == ["down"] * 3, (lines, states))
        lines, states = failure_lines(RuntimeError("secret host=db password=hunter2"))
        check("any other error is logged once, as its class alone, as before", len(lines) == 1 and "not readable (RuntimeError)" in lines[0] and "hunter2" not in lines[0] and no_driver not in lines[0] and states == ["down"] * 3, (lines, states))
        rreader.reset()
        rclock[0] += 100

        # ------------------------------------------------ a box with no password file is quiet unless it is the server host
        def missing_file_lines(release, password_file):
            """Read three times past the failure window with `password_file` as the setup's, and `[release]` as the config's; the not-readable lines it logged, and the states."""
            cfgmod.CFG.pop("release", None)
            if release is not None: cfgmod.CFG["release"] = release
            rreader.reset(); switch(table(cache_seconds=0, password_file=password_file)); start_at = len(LOGS.lines); states = []
            for _ in range(3):
                rclock[0] += 31; states.append(rreader.read().state)
            return [l for l in LOGS.lines[start_at:] if "registry database" in l], states
        gone = str(T / "no-such.password"); other_host = {"deploy_ssh": "another-box.example.invalid"}
        try:
            lines, states = missing_file_lines(other_host, gone)
            check("not the server host, no password file: no warning, the read is down", lines == [] and states == ["down"] * 3, (lines, states))
            lines, states = missing_file_lines(None, gone)
            check("a config that names no server host counts as the server host: the missing file is warned once", len(lines) == 1 and "cannot be opened" in lines[0] and states == ["down"] * 3, (lines, states))
            lines, states = missing_file_lines({"deploy_ssh": "localhost"}, gone)
            check("the server host, no password file: the warning is logged once, as before", len(lines) == 1 and "not readable (password file" in lines[0] and "cannot be opened" in lines[0] and states == ["down"] * 3, (lines, states))
            lines, states = missing_file_lines(other_host, str(LOOSE))
            check("not the server host, a password file a group can read: still warned once", len(lines) == 1 and "lets a group or others read it" in lines[0] and states == ["down"] * 3, (lines, states))
            real = rconn.connect
            rconn.connect = failing_with(ConnectionRefusedError("refused"))
            try:
                lines, states = missing_file_lines(other_host, str(PWFILE))
            finally:
                rconn.connect = real
            check("not the server host, a refused connection: still warned once", len(lines) == 1 and "not readable (ConnectionRefusedError)" in lines[0] and states == ["down"] * 3, (lines, states))
            # the bookkeeping stays: a quiet failure is still a failure, so the recovery line still comes
            lines, _ = missing_file_lines(other_host, gone)
            start_at = len(LOGS.lines); cfgmod.CFG["registry_database"] = table(cache_seconds=0); rclock[0] += 31; rreader.read()      # no reset: the reader's state is what is tested
            check("not the server host: the file comes back, the database is readable again, logged", any("readable again" in l for l in LOGS.lines[start_at:]), LOGS.lines[start_at:])
        finally:
            cfgmod.CFG.pop("release", None)
        rreader.reset()
        rclock[0] += 100

        # ------------------------------------------------ an unreadable setup falls back, with no crash
        cases = [("no host", table(host=None)), ("no password_file", table(password_file=None)), ("a password file that is missing", table(password_file=str(T / "nope.password"))),
                 ("a password file a group can read", table(password_file=str(LOOSE))), ("a wrong password", table(password_file=str(BADFILE))),
                 ("a port that is no number", table(port="five")), ("a socket folder that is not there", table(host=str(T / "gone")))]
        for label, t in cases:
            t = {k: v for k, v in t.items() if v is not None}
            switch(t)
            check(f"setup with {label}: the last-good copy answers, no crash", await sign_in("tok-db") == DB_IDENT and (await health())[:2] == (200, "last-good, age 0s"), await health())
        shutil.rmtree(STATE / "registry-last-good")
        for label, t in cases:
            t = {k: v for k, v in t.items() if v is not None}
            switch(t)
            check(f"setup with {label}, no copy: the files answer", await sign_in("tok-known") == FILE_IDENT and ba.stored(mf) == {"main": "file-board"} and (await health()) == (200, "ok", "file"), await health())
        check("the loose password file is refused in the log without its content", any("lets a group or others read it" in l for l in LOGS.lines))

        # ------------------------------------------------ the secret
        text = dump_logs()
        check("no log line holds a password", not leaks(text), [l for l in LOGS.lines if leaks(l)][:2])
        check("no answer holds a password", not leaks(*seen))
        switch(table(password_file=str(BADFILE)))
        try:
            rconn.connect(rconn.settings()).close(); check("a wrong password is refused by the database", False)
        except Exception as e:      # noqa: BLE001
            check("a wrong password is refused by the database, and its error text holds no password", not leaks(str(e), repr(e)), type(e).__name__)
    finally:
        await http.aclose(); await svc.aclose()

started = {"on": False}

def main():
    board = Board()
    try:
        asyncio.run(go(board))
    finally:
        board.stop()
        if started["on"]:
            subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)

if __name__ == "__main__":
    try:
        main()
    except BaseException as e:      # noqa: BLE001
        traceback.print_exc(); fails.append(f"crash: the run: {type(e).__name__}")
    finish()
