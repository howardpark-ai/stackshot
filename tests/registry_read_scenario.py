"""Scenario test for the registry database as the one source of sign-in (stackshot/registry/connect.py and reader.py, the readers in core/frontdoor_files.py, core/board_addresses.py and
core/behind_door_members.py, `/healthz` of the sign-in service).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: a config with no `[registry_database]` table: the files are the registry, the database is never asked, `/healthz` says source "file" and one log line says the files are the registry.
A config with the table: sign-in reads the database, then its last-good copy, then refuses, and no registry file is opened for reading at any point (an audit hook watches every open).
With the database empty, not loaded, or loaded over no member and no copy: refused (503), whatever the files hold. Loaded and up, with both files ABSENT: members, aliases, sign-in addresses,
board addresses, the board server's member list and the invite read all answer. Leftover `read_from_database` / `write_to_database` lines change nothing; one that is false is said, in the log and in the config notes. A member removed
in the database is gone from sign-in and from the board server although the members file on disk still lists them and has not changed. The database stopped: the last-good copy answers up to three
days, `/healthz` is 200 "last-good, age Ns"; an older copy is refused. The database back: it answers again. Every fallback and refusal leaves a log line.
An unreadable setup (an empty table, no host, a password file that is missing, loose, or a wrong password, a port that is no number): the copy answers, and without one sign-in is refused;
a database that accepts the connection and then stalls (a lock held on `members`, or a statement the server never ends) is "down" within a bound, falls to the last-good copy, holds no lock of the
reader's, and is asked again only after the 30 s failure window; the failure line names its cause once; a read of the database is cached for `cache_seconds` and a dead one is asked once per window;
no log line, answer or error text holds the password.

    tests/run-suite registry_read        -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import asyncio, glob, json, logging, os, pathlib, shutil, socket, subprocess, sys, threading, time, traceback
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
SCR =os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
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
CONFIG.write_text(f'[paths]\nstate = "{STATE}"\nstore = "{T / "store"}"\n', encoding="utf-8")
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

from stackshot.core import behind_door_members as behind_members, board_addresses as ba, config as cfgmod, frontdoor_files as ffiles, frontdoor_signin_config as sc, invites as inv, members as mem, registry_snapshot as snap
from stackshot.frontdoor import signin
from stackshot.registry import connect as rconn, reader as rreader
from stackshot.tools import board_check
import stackshot.web
from fastmcp.exceptions import ToolError
from fastmcp.server import dependencies
from stackshot.core import behind_door, frontdoor_identity as ident
from stackshot.web.auth import oauth
from stackshot.web.routes import door_home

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
def files_away():
    for p in (MEMBERS, ADDRESSES): p.unlink(missing_ok=True)

# every open for reading of a registry file while the config has a [registry_database] table: there must be none
WATCH = {"on": False, "reads": []}
def _audit(event, args):
    if event != "open" or not WATCH["on"]: return
    path, mode, flags = args
    if not isinstance(path, str) or os.path.basename(path) not in ("members.json", "board-addresses.json"): return
    reading = ("r" in mode or "+" in mode) if isinstance(mode, str) else (flags & os.O_ACCMODE) != os.O_WRONLY
    if reading: WATCH["reads"].append("".join(traceback.format_stack(limit=5)[:-1]))
sys.addaudithook(_audit)

def table(**kw):
    """The table as a live config writes it: the two old switch lines are still there."""
    t = {"read_from_database": True, "write_to_database": True, "host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}
    t.update(kw); return t
def switch(t):
    """`t` as the config's [registry_database] table (None: no table)."""
    if t is None: cfgmod.CFG.pop("registry_database", None)
    else: cfgmod.CFG["registry_database"] = t
    WATCH["on"] = t is not None
    rreader.reset()

def copies(): return sorted((STATE / "registry-last-good").glob("*-db-*")) if (STATE / "registry-last-good").is_dir() else []

def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def load_database(loaded=True, members=True, only=None):
    with admin("registry") as c, c.transaction():
        for t in ("member_boards", "member_aliases", "member_emails", "members", "board_addresses"): c.execute(f"DELETE FROM {t}")
        c.execute("INSERT INTO boards (name, kind) VALUES ('main', 'shared'), ('side', 'shared') ON CONFLICT (name) DO NOTHING")      # stage 8: a link names a board of `boards`, with its kind and a role
        if only:      # one other member, so the database stays loaded and `dana` is removed
            mid = c.execute("INSERT INTO members (name, ord) VALUES (%s, 0) RETURNING id", (only,)).fetchone()[0]
            c.execute("INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES (%s, 'main', 0, 'shared', 'owner')", (mid,))
            c.execute("INSERT INTO member_emails (member_id, email, ord) VALUES (%s, %s, 0)", (mid, f"{only}@example.invalid"))
        elif members:
            mid = c.execute("INSERT INTO members (name, ord) VALUES ('dana', 0) RETURNING id").fetchone()[0]
            c.execute("UPDATE members SET extra = %s::jsonb WHERE id = %s", (json.dumps({"display_name": "Dana D", "invited": "2026-01-02"}), mid))
            c.execute("INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES (%s, 'main', 0, 'shared', 'owner'), (%s, 'side', 1, 'shared', 'owner')", (mid, mid))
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
def raises(kind, fn, *args):
    try:
        fn(*args)
    except kind:
        return True
    return False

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
        door_cfg = {"behind_frontdoor": {"members_file": mf, "board_name": "main"}}
        REFUSED, DOWN = (503, None), (503, "degraded", None)
        def said(*words): return [l for l in LOGS.lines if all(w in l for w in words)]
        def nobody(): return raises(ffiles.FileError, ffiles.read_members, mf)

        # ------------------------------------------------ no [registry_database] table: the files are the registry
        switch(None)
        check("no table: the database reader is not asked", rreader.read() is None)
        check("no table: sign-in answers from the files", await sign_in("tok-known") == FILE_IDENT and await sign_in("tok-db") == (200, DBMAIL) and ba.stored(mf) == {"main": "file-board"}
              and ba.read_strict(mf) == {"main": "file-board"})
        check("no table: the board server lists the file's member, and the invite read reads the file", behind_members.listed(KNOWN, door_cfg) and not inv.invited(mf, KNOWN))
        check("no table: /healthz is 200 ok, source file", await health() == (200, "ok", "file"), await health())
        check("no table: one log line says the registry files are the registry", len(said("no [registry_database] table", "registry files")) == 1, said("registry"))
        check("no table: no copy of a database is kept", not copies())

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

        # ------------------------------------------------ the table, a database that is no source, no copy: refused, with both files there
        switch(table())
        r = rreader.read()
        check("empty database: the reader says not-loaded", r is not None and r.state == "not-loaded", r)
        check("empty database, no copy: sign-in is refused, the file's member too", await sign_in("tok-known") == REFUSED and await sign_in("tok-db") == REFUSED and nobody(), await sign_in("tok-known"))
        check("empty database, no copy: /healthz is 503", await health() == DOWN, await health())
        check("empty database, no copy: no board address from the file, and the strict read refuses", ba.stored(mf) == {} and raises(ba.AddressError, ba.read_strict, mf), ba.stored(mf))
        check("empty database, no copy: the board server lists nobody and the invite read refuses", not behind_members.listed(KNOWN, door_cfg) and raises(ffiles.FileError, inv.invited, mf, KNOWN))
        check("empty database, no copy: the refusal is logged", said("registry:", "not loaded", "no usable last-good copy"), said("registry"))
        load_database(loaded=False)
        rreader.reset()
        check("filled but not loaded: still refused", await sign_in("tok-db") == REFUSED and await sign_in("tok-known") == REFUSED and (await health()) == DOWN)
        load_database(loaded=True, members=False)
        rreader.reset()
        check("loaded over no member: not a source, refused", rreader.read().state == "not-loaded" and await sign_in("tok-known") == REFUSED and (await health()) == DOWN)
        check("not loaded: no copy of a database is kept", not copies())

        # ------------------------------------------------ loaded and up, both files absent
        load_database(loaded=True)
        files_away(); rreader.reset()
        check("files absent: sign-in works, from the database", await sign_in("tok-db") == DB_IDENT, await sign_in("tok-db"))
        check("files absent: an address the database does not have is no member", await sign_in("tok-known") == (200, KNOWN) and list(ffiles.read_members(mf)) == ["dana"])
        recs = ffiles.read_member_records(mf)
        check("files absent: boards, alias and address come as the database has them", list(recs) == ["dana"] and recs["dana"].boards == ("main", "side") and recs["dana"].aliases == ("DD",) and recs["dana"].emails == (DBMAIL,), recs)
        entry = dict(rreader.read().members)["dana"]
        check("files absent: a member's other fields (display_name, invited) come through the reader", entry.get("display_name") == "Dana D" and entry.get("invited") == "2026-01-02" and recs["dana"].display_name == "Dana D", entry)
        check("files absent: the board server lists her, with the database's display_name and board address", behind_members.listed(DBMAIL, door_cfg) and behind_members.display_name_of(DBMAIL, door_cfg) == "Dana D"
              and behind_members.own_address(door_cfg) == "db-board", (behind_members.display_name_of(DBMAIL, door_cfg), behind_members.own_address(door_cfg)))
        check("files absent: the invite read answers", inv.invited(mf, DBMAIL) and not inv.invited(mf, KNOWN))
        check("files absent: the board addresses are the database's, the strict read too", ba.stored(mf) == {"main": "db-board"} and ba.read_strict(mf) == {"main": "db-board"}, ba.stored(mf))
        check("files absent: /healthz is 200 ok, source database", await health() == (200, "ok", "database"), await health())
        asked = []
        async def one(board, backend, email, member, own=""):
            asked.append((board, email, member))
            return SimpleNamespace(state="ok")
        # a stand-in for the all-boards view (the real module needs a whole board config to import); the probe runs its own event loop, so in a thread
        stand = SimpleNamespace(_one=one)
        sys.modules["stackshot.web.all_boards"] = stand; stackshot.web.all_boards = stand
        try:
            got = await asyncio.to_thread(board_check.probe_all_boards, "side", {"frontdoor": {"members_file": mf}, "registry_database": table()})
        finally:
            del sys.modules["stackshot.web.all_boards"], stackshot.web.all_boards
        check("files absent: the all-boards probe finds the board's member in the database", got == ("ok", "") and asked == [("side", DBMAIL, "dana")], (got, asked))
        check("the database's content is kept as its own last-good copy", [p.name.split("-db-")[0] for p in copies()] == ["addresses", "members"], copies())
        write_files()
        check("files there again: the database still answers, not the file", await sign_in("tok-db") == DB_IDENT and await sign_in("tok-known") == (200, KNOWN) and ba.stored(mf) == {"main": "db-board"})

        # ------------------------------------------------ the old switch lines change nothing, and one that is not true is said: that config did not ask for the database
        read, write = "read_from_database", "write_to_database"
        for label, t, off in (("both true", table(), ()),
                              ("neither line", {k: v for k, v in table().items() if k not in (read, write)}, ()),
                              ("both false", table(read_from_database=False, write_to_database=False), (read, write)),
                              ("the read line false", table(read_from_database=False), (read,)),
                              ("the write line false", table(write_to_database=False), (write,)),
                              ("the read line the text true", table(read_from_database="true"), (read,)),
                              ("the write line 1", table(write_to_database=1), (write,)),
                              ("the lines 0 and the text false", table(read_from_database=0, write_to_database="false"), (read, write))):
            snap._once.clear()      # two values of one line give the same words, which a process says once
            mark = len(LOGS.lines)
            switch(t)
            check(f"old switch lines, {label}: the database is the source", await sign_in("tok-db") == DB_IDENT and (await health())[2] == "database", await health())
            await sign_in("tok-db")
            lines = [l for l in LOGS.lines[mark:] if "not true, and ignored" in l]
            notes = [n for n in cfgmod.notes({"registry_database": t}) if "registry_database" in n]
            if not off:
                check(f"old switch lines, {label}: nothing is said about them", lines == [] and notes == [], (lines, notes))
                continue
            named = f"{' and '.join(off)} {'are' if len(off) > 1 else 'is'} not true"
            def tells(text): return named in text and "= false" not in text and (read in off or read not in text) and (write in off or write not in text) \
                and "the database is the registry" in text and "stackshot registry import" in text \
                and "remove the table; if other configs use the database, its next write overwrites what this one writes to the files" in text
            check(f"old switch lines, {label}: one log line says what happens and what to do", len(lines) == 1 and lines[0].startswith("registry: ") and tells(lines[0]), lines)
            check(f"old switch lines, {label}: a config note, which doctor shows, says the same", len(notes) == 1 and tells(notes[0]), notes)
        switch(table())

        # ------------------------------------------------ a removed member does not live on in a cache
        MEMBERS.write_text(json.dumps({"dana": {"boards": ["main"], "emails": [DBMAIL]}}))      # the mirror as it was, never rewritten again below
        old = time.time() - 3600
        os.utime(MEMBERS, (old, old))
        check("before the removal: the board server lists her", behind_members.listed(DBMAIL, door_cfg) and behind_members.listed(DBMAIL, door_cfg))
        load_database(loaded=True, only="erin")
        rreader.reset()
        check("removed in the database, the members file unchanged: the board server no longer lists her", not behind_members.listed(DBMAIL, door_cfg) and behind_members.member_key_of(DBMAIL, door_cfg) == ""
              and behind_members.listed("erin@example.invalid", door_cfg))
        check("removed: sign-in knows her no more", await sign_in("tok-db") == (200, DBMAIL) and "dana" not in ffiles.read_members(mf), await sign_in("tok-db"))
        load_database(loaded=True)
        rreader.reset()
        check("added back: listed again", behind_members.listed(DBMAIL, door_cfg) and await sign_in("tok-db") == DB_IDENT)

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
        clock[0] += 120
        await sign_in("tok-db"); ba.stored(mf)      # a good read, which stamps the copy now
        files_away()
        read_at = clock[0]
        clock[0] += 3600
        sp = stop()
        check("the database is stopped", sp.returncode == 0, sp.stderr[-300:])
        started["on"] = False
        rreader.reset()
        n = len(LOGS.lines)
        check("database down: the last-good copy of the database answers", await sign_in("tok-db") == DB_IDENT and list(ffiles.read_members(mf)) == ["dana"], await sign_in("tok-db"))
        check("database down: the board addresses are the copy's", ba.stored(mf) == {"main": "db-board"}, ba.stored(mf))
        check("database down: the board server and the invite read answer from the copy", behind_members.listed(DBMAIL, door_cfg) and inv.invited(mf, DBMAIL))
        check("database down: the strict read refuses (a write is never planned from a copy)", raises(ba.AddressError, ba.read_strict, mf))
        check("database down: /healthz is 200 and names the copy and its age", await health() == (200, "last-good, age 3600s", "last-good, age 3600s"), await health())
        await sign_in("tok-db"); ba.stored(mf)
        fell = [l for l in LOGS.lines[n:] if l.startswith("registry: ") and "come from its last-good copy" in l]
        check("database down: the fall back to the copy is logged, once for the members and once for the addresses", len(fell) == 2 and sum("members" in l for l in fell) == 1 and sum("addresses" in l for l in fell) == 1, LOGS.lines[n:])
        check("the failure is logged once, as a class and no more", sum("registry database: not readable" in l for l in LOGS.lines[n:]) == 1 and not any("host=" in l for l in LOGS.lines[n:]) and not leaks(dump_logs()), said("registry"))

        clock[0] = read_at + 3 * 86400 - 60
        check("a copy just under three days old still signs in", await sign_in("tok-db") == DB_IDENT and (await health())[0] == 200, await sign_in("tok-db"))
        write_files()      # the files are back, and must not matter
        clock[0] = read_at + 3 * 86400 + 60
        n = len(LOGS.lines)
        check("a copy older than three days: sign-in is refused", await sign_in("tok-db") == REFUSED and await sign_in("tok-known") == REFUSED and nobody(), await sign_in("tok-db"))
        check("... /healthz is 503", await health() == DOWN, await health())
        check("... the board server lists nobody, the invite read refuses and there is no board address", not behind_members.listed(DBMAIL, door_cfg) and not behind_members.listed(KNOWN, door_cfg)
              and raises(ffiles.FileError, inv.invited, mf, DBMAIL) and ba.stored(mf) == {}, ba.stored(mf))
        check("... and the refusal is logged", any(l.startswith("registry: ") and "no usable last-good copy" in l for l in LOGS.lines[n:]), LOGS.lines[n:])
        clock[0] = read_at + 3600

        # ------------------------------------------------ the database back
        st = start(); started["on"] = st.returncode == 0
        check("the database is started again", st.returncode == 0, st.stderr[-300:])
        rclock[0] += 31      # a failure stands 30 s
        n = len(LOGS.lines)
        check("database back: it answers again", await sign_in("tok-db") == DB_IDENT and (await health())[2] == "database")
        check("the end of the failure is logged", any("readable again" in l for l in LOGS.lines[n:]))
        check("database back: the return from the copy is logged", any(l.startswith("registry: ") and "from the database again" in l for l in LOGS.lines[n:]), LOGS.lines[n:])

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
        check("no driver: the read is down", states == ["down"] * 3, states)
        check("the failure line says what stands in, and names no file", len(lines) == 1 and "last-good copy" in lines[0] and "the files" not in lines[0], lines)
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

        # ------------------------------------------------ a box that does not hold the registry: quiet without the driver too, and its texts name the configured owner
        had_driver = sys.modules["psycopg"]
        try:
            sys.modules["psycopg"] = None      # a python with no database driver: `import psycopg` raises
            lines, states = missing_file_lines(other_host, gone)
            check("not the server host, no password file, no driver: no warning, the read is down", lines == [] and states == ["down"] * 3, (lines, states))
            lines, states = missing_file_lines(other_host, str(PWFILE))
            check("not the server host, a password file, no driver: still warned once", len(lines) == 1 and "driver is not installed" in lines[0], lines)
        finally:
            sys.modules["psycopg"] = had_driver
        had = {k: cfgmod.CFG.get(k) for k in ("behind_frontdoor", "instance", "release")}
        key_file = T / "identity.key"; key = "identity-secret-0123456789abcdef"
        key_file.write_text(key + "\n"); key_file.chmod(0o600)
        empty = T / "empty.password"; empty.touch(mode=0o600)
        shut = T / "shut.password"; shut.write_text(PASSWORD + "\n"); shut.chmod(0)
        def state(release=other_host, password_file=gone, owner="Robin"):
            """A board behind a front door with no last-good copy: how its text names its person, and who the lists admission reads hold."""
            for p in copies(): p.unlink()
            cfgmod.CFG.pop("release", None)
            if release is not None: cfgmod.CFG["release"] = release
            cfgmod.CFG["behind_frontdoor"] = {"members_file": str(T / "no-such" / "members.json"), "board_name": "main", "identity_secret_file": str(key_file)}
            cfgmod.CFG["instance"] = {"owner": owner, "owner_aliases": ["Rob"]} if owner else {}
            switch(table(cache_seconds=0, password_file=password_file)); rclock[0] += 31
            read_as = mem.person_of("rob")
            return cfgmod.owner(), read_as.name if read_as else None, [p.name for p in mem.members() if p.declared], mem.emails(), behind_members.members()
        async def home_rows_member(who):
            """GET /frontdoor/home-rows' check, for the identity the front door signed."""
            request = SimpleNamespace(headers={ident.HEADER: ident.sign(key.encode(), who)})
            member, refused = await door_home.member_of(SimpleNamespace(auth=None), request)
            return member, None if refused is None else (refused.status_code, bytes(refused.body))
        def tool_caller(who):
            """A tool call's check (oauth._who), for the identity the door guard put on the request."""
            real = dependencies.get_http_request
            dependencies.get_http_request = lambda: SimpleNamespace(scope={behind_door.SCOPE_KEY: who})
            try:
                return oauth._who()
            except ToolError as e:
                return str(e)
            finally:
                dependencies.get_http_request = real
        try:
            got = state()
            check("a box without the registry and with no copy of it: its text names the configured owner, and no list admission reads holds anyone", got == ("Robin", "Robin", [], [], ()), got)
            got = await home_rows_member("Robin")
            check("that box: the owner's signed identity is refused home rows", got == ("", (403, b'{"error":"not_member"}')), got)
            got = tool_caller("Robin")
            check("that box: the owner's signed identity is refused a tool call", got == "Refused: Robin is not allowed on this board", got)
            for label, kw in (("the server host", {"release": None}), ("a box whose password file is there", {"password_file": str(BADFILE)}), ("a box whose password file is empty", {"password_file": str(empty)}),
                              ("a box whose password file cannot be read", {"password_file": str(shut)}), ("a config with no owner", {"owner": ""})):
                got = state(**kw)
                elsewhere = behind_members.registry_elsewhere()
                check(f"{label}, nothing to read and no copy: nobody is named", got == (mem.PLACEHOLDER, None, [], [], ()) and elsewhere is (label == "a config with no owner"), (got, elsewhere))
        finally:
            for k, v in had.items():
                if v is None: cfgmod.CFG.pop(k, None)
                else: cfgmod.CFG[k] = v
        rreader.reset()
        rclock[0] += 100

        # ------------------------------------------------ an unreadable setup: the copy, then refused, with no crash
        switch(table()); await sign_in("tok-db"); ba.stored(mf)
        write_files()
        cases = [("an empty table", {}), ("no host", table(host=None)), ("no password_file", table(password_file=None)), ("a password file that is missing", table(password_file=str(T / "nope.password"))),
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
            check(f"setup with {label}, no copy: refused, though the files are there", await sign_in("tok-known") == REFUSED and await sign_in("tok-db") == REFUSED and ba.stored(mf) == {} and (await health()) == DOWN, await health())
        check("the loose password file is refused in the log without its content", any("lets a group or others read it" in l for l in LOGS.lines))
        check("with a [registry_database] table no registry file was opened for reading, in any state of the database", not WATCH["reads"], WATCH["reads"][:2])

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
