"""The members registry: its database, the invite tool's reads from it and the last-good copy of its files.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite registry_reads  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_registry_database():
    """Scenario test for the registry database (stackshot/registry/db.py, stackshot/registry/migrations/, tools/registry_provision.py), stage 2 of the registry on Postgres.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: `--dry-run` prints the statements, never the password, and connects to nothing; a password file with a group or other bit, a link, or a short password is refused (the
message never holds the password), and so is an admin DSN with a password in it; provisioning makes the `registry` database and role (login, no superuser, no create-db, no create-role,
no replication), the role owns that one database and nothing else, and a second run changes nothing (the role and database rows and the stored password hash are the same); the migration
applies once, then changes nothing (`schema_migrations`); the tables are empty, `registry_state` is one row with `loaded` false and `schema_version` 2 (the second migration adds `members.extra`); a migration that fails leaves no
trace and records nothing; a migration applied under another name is refused; the registry role cannot read or make anything in another database, and no other role can connect to the registry
database; a wrong password is refused; `uv sync --locked --extra server` brings in the driver.
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root).

    tests/run-suite registry_reads        → exit 0 / 1"""
    import glob, os, pathlib, shutil, socket, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)
    def finish():
        print(("ok" if not fails else "FAILED") + f": registry database scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
        sys.exit(1 if fails else 0)

    def pg_bin():
        for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
            if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
        return None

    PG = pg_bin()
    if PG is None:
        print("skipped: the registry database scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
    if os.geteuid() == 0:
        print("skipped: the registry database scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

    import psycopg
    sys.path.insert(0, STACK)
    from stackshot.registry import db as rdb

    T = pathlib.Path(_scratch.mkdtemp(prefix="regdb-", short=True))
    DATA = T / "data"; SOCK = T / "sock"; SOCK.mkdir()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
    ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    ENV["HOME"] = str(T / "home"); (T / "home").mkdir()
    TOOL = os.path.join(STACK, "tools", "registry_provision.py")
    ADMIN = f"host={SOCK} port={PORT} dbname=postgres user=postgres"
    PASSWORD = "Zq7-registry-test-password-0xB1"
    PWFILE = T / "registry.pw"
    fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)

    def run(*args, env=None):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, env=env or ENV, timeout=300, stdin=subprocess.DEVNULL)
    def provision(*extra): return run("--admin-dsn", ADMIN, "--password-file", str(PWFILE), *extra)
    def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
    def as_registry(dbname="registry", password=PASSWORD): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=registry password={password}", autocommit=True, connect_timeout=10)
    def leaks(*texts): return any(PASSWORD in t for t in texts)

    started = False
    try:
        # ---------------------------------------------------------------- dry run: no cluster needed
        r = run("--dry-run", "--migrate")
        check("dry run prints the role, database and migration statements", r.returncode == 0 and "CREATE ROLE registry" in r.stdout and "CREATE DATABASE registry OWNER registry" in r.stdout
              and "CREATE TABLE members" in r.stdout and "REVOKE ALL ON DATABASE registry FROM PUBLIC" in r.stdout, (r.returncode, r.stdout[:300], r.stderr[-300:]))
        r = run("--dry-run", "--password-file", str(PWFILE))
        check("dry run never prints the password and does not need a connection", r.returncode == 0 and not leaks(r.stdout, r.stderr) and "<the password in the password file>" in r.stdout, (r.returncode, r.stderr[-300:]))

        # ---------------------------------------------------------------- the password file and the DSN
        loose = T / "loose.pw"; loose.write_text(PASSWORD + "\n"); loose.chmod(0o640)
        r = run("--admin-dsn", ADMIN, "--password-file", str(loose))
        check("a password file a group can read is refused, without the password", r.returncode == 2 and "chmod 600" in r.stderr and not leaks(r.stdout, r.stderr), (r.returncode, r.stderr[-300:]))
        link = T / "link.pw"; link.symlink_to(PWFILE)
        r = run("--admin-dsn", ADMIN, "--password-file", str(link))
        check("a link to a password file is refused", r.returncode == 2 and not leaks(r.stdout, r.stderr), (r.returncode, r.stderr[-300:]))
        short = T / "short.pw"; short.write_text("tiny\n"); short.chmod(0o600)
        r = run("--admin-dsn", ADMIN, "--password-file", str(short))
        check("a short password is refused, and its text is not printed", r.returncode == 2 and "tiny" not in r.stdout + r.stderr, (r.returncode, r.stderr[-300:]))
        r = run("--admin-dsn", ADMIN + " password=hunter2hunter2hunter2", "--password-file", str(PWFILE))
        check("an admin DSN with a password in it is refused, and the password is not echoed", r.returncode == 2 and "hunter2" not in r.stdout + r.stderr, (r.returncode, r.stderr[-300:]))

        # ---------------------------------------------------------------- the throwaway cluster
        init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
        check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
        if init.returncode != 0: finish()
        hba = DATA / "pg_hba.conf"
        hba.write_text("local all postgres trust\nlocal all all scram-sha-256\n")
        opts = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"
        st = subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", "-l", str(T / "pg.log"), "-o", opts, "start"], capture_output=True, text=True, env=ENV, timeout=120)
        started = st.returncode == 0
        check("the throwaway cluster starts", started, (st.stderr[-300:], (T / "pg.log").read_text()[-400:] if (T / "pg.log").exists() else ""))
        if not started: finish()

        # ---------------------------------------------------------------- provisioning, twice
        def snapshot():
            with admin() as c:
                return (c.execute("SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolcanlogin, rolbypassrls, rolpassword FROM pg_authid WHERE rolname = 'registry'").fetchall(),
                        c.execute("SELECT d.datname, r.rolname, d.datacl::text FROM pg_database d JOIN pg_roles r ON r.oid = d.datdba WHERE d.datname = 'registry'").fetchall())
        check("before provisioning there is no registry role or database", snapshot() == ([], []))
        r1 = provision()
        check("provision (first run) succeeds and never prints the password", r1.returncode == 0 and "create the role: done" in r1.stdout and "create the database: done" in r1.stdout and not leaks(r1.stdout, r1.stderr), (r1.returncode, r1.stdout, r1.stderr[-300:]))
        s1 = snapshot()
        role = s1[0][0] if s1[0] else None
        check("the role may log in and nothing else (no superuser, create-db, create-role, replication, row-security bypass)",
              role is not None and role[1:7] == (False, False, False, False, True, False), role[:7] if role else None)
        check("the role's password is stored as a hash, not the text", role is not None and role[7].startswith("SCRAM-SHA-256$") and PASSWORD not in role[7])
        check("the database is owned by the role and closed to PUBLIC", s1[1] and s1[1][0][1] == "registry" and "=c/" not in (s1[1][0][2] or ""), s1[1])
        r2 = provision()
        check("provision (second run) says everything is already so", r2.returncode == 0 and ": done" not in r2.stdout and r2.stdout.count("already so") == 3, (r2.returncode, r2.stdout, r2.stderr[-300:]))
        check("provision (second run) changes nothing: same role row, same stored hash, same database row", snapshot() == s1)

        # ---------------------------------------------------------------- the role's reach
        with admin() as c:
            c.execute("CREATE DATABASE other")
            c.execute("CREATE ROLE bystander LOGIN PASSWORD 'bystander-pass-0123456789'")
            owned = c.execute("SELECT count(*) FROM pg_database WHERE datdba = (SELECT oid FROM pg_roles WHERE rolname = 'registry')").fetchone()[0]
            other_owned = c.execute("SELECT count(*) FROM pg_class WHERE relowner = (SELECT oid FROM pg_roles WHERE rolname = 'registry') AND relkind = 'r'").fetchone()[0]
            members_of = c.execute("SELECT count(*) FROM pg_auth_members WHERE member = (SELECT oid FROM pg_roles WHERE rolname = 'registry')").fetchone()[0]
        check("the role owns exactly one database, owns no table before the migration, and is a member of no role", (owned, other_owned, members_of) == (1, 0, 0), (owned, other_owned, members_of))
        with admin("other") as c:
            c.execute("CREATE TABLE secret (v text)"); c.execute("INSERT INTO secret VALUES ('not for the registry role')")
        try:
            with as_registry("other") as c:
                reads = reaches = None
                try: c.execute("SELECT v FROM secret").fetchall(); reads = True
                except psycopg.errors.InsufficientPrivilege: reads = False
                try: c.execute("CREATE TABLE intruder (v int)"); reaches = True
                except psycopg.errors.InsufficientPrivilege: reaches = False
                try: c.execute("DROP TABLE secret"); drops = True
                except psycopg.errors.InsufficientPrivilege: drops = False
            check("the registry role cannot read, create in or drop from another database", (reads, reaches, drops) == (False, False, False), (reads, reaches, drops))
        except psycopg.OperationalError:
            check("the registry role cannot connect to another database", True)
        try:
            as_registry("registry", "not-the-password-0123456789").close(); check("a wrong password is refused", False)
        except psycopg.OperationalError:
            check("a wrong password is refused", True)
        try:
            psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=bystander password=bystander-pass-0123456789", connect_timeout=10).close(); check("another role cannot connect to the registry database", False)
        except psycopg.OperationalError:
            check("another role cannot connect to the registry database", True)

        # ---------------------------------------------------------------- the migration, twice
        m1 = provision("--migrate")
        check("migrate applies versions 1 and 2", m1.returncode == 0 and "migrations applied: 1, 2" in m1.stdout and not leaks(m1.stdout, m1.stderr), (m1.returncode, m1.stdout, m1.stderr[-400:]))
        TABLES = ("members", "member_emails", "member_aliases", "member_boards", "board_addresses")
        def state():
            with as_registry() as c:
                return (c.execute("SELECT version, name FROM schema_migrations ORDER BY 1").fetchall(),
                        c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1").fetchall(),
                        c.execute("SELECT id, loaded, schema_version FROM registry_state").fetchall(),
                        [c.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES],
                        c.execute("SELECT string_agg(column_name, ',' ORDER BY table_name, ordinal_position) FROM information_schema.columns WHERE table_schema = 'public'").fetchone()[0],
                        c.execute("SELECT count(*) FROM pg_class c JOIN pg_roles r ON r.oid = c.relowner WHERE c.relnamespace = 'public'::regnamespace AND r.rolname <> 'registry'").fetchone()[0])
        a = state()
        check("both migrations are recorded, under their file names", a[0] == [(1, "0001_registry.sql"), (2, "0002_member_extra.sql")], a[0])
        check("the registry's tables exist", sorted(t for (t,) in a[1]) == sorted(TABLES + ("registry_state", "schema_migrations")), a[1])
        check("every registry table is empty", a[3] == [0] * len(TABLES), a[3])
        check("registry_state is one row, not loaded, at schema version 2", len(a[2]) == 1 and a[2][0][1:] == (False, 2) and a[2][0][0] == 1, a[2])
        check("the tables are owned by the registry role", a[5] == 0, a[5])
        m2 = provision("--migrate")
        check("migrate (second run) says it is already current", m2.returncode == 0 and "migrations: already current" in m2.stdout, (m2.returncode, m2.stdout, m2.stderr[-300:]))
        check("migrate (second run) changes nothing", state() == a)
        with as_registry() as c:
            c.execute("TRUNCATE schema_migrations")                      # the record lost: the same migration would then fail on its own tables, not half apply
            before = c.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'").fetchone()[0]
            try: rdb.apply_migrations(c); failed = False
            except psycopg.errors.DuplicateTable: failed = True
            after = c.execute("SELECT count(*), (SELECT count(*) FROM schema_migrations) FROM information_schema.tables WHERE table_schema = 'public'").fetchone()
            check("a migration that fails changes nothing and records nothing", failed and after == (before, 0), (failed, before, after))
            c.execute("INSERT INTO schema_migrations (version, name) VALUES (1, '0001_registry.sql')")

            d = T / "m"; d.mkdir()
            (d / "0001_registry.sql").write_text("SELECT 1;\n")
            (d / "0002_probe.sql").write_text("CREATE TABLE probe_one (a int);\nINSERT INTO probe_one VALUES (1);\nCREATE TABLE probe_two (b int REFERENCES nothing (id));\n")
            try: rdb.apply_migrations(c, d); failed = False
            except psycopg.errors.UndefinedTable: failed = True
            left = c.execute("SELECT to_regclass('probe_one')").fetchone()[0]
            check("a migration with a bad last statement is rolled back whole", failed and left is None and c.execute("SELECT count(*) FROM schema_migrations").fetchone()[0] == 1, (failed, left))
            (d / "0002_probe.sql").write_text("CREATE TABLE probe_one (a int);\n")
            done = rdb.apply_migrations(c, d)
            again = rdb.apply_migrations(c, d)
            check("a good new migration applies once and then changes nothing", done == [2] and again == [], (done, again))
            (d / "0003_other.sql").write_text("SELECT 1;\n"); (d / "0002_probe.sql").rename(d / "0002_renamed.sql")
            try: rdb.apply_migrations(c, d); refused = False
            except rdb.MigrationError: refused = True
            check("a migration applied under another name is refused", refused)
            c.execute("DROP TABLE probe_one"); c.execute("DELETE FROM schema_migrations WHERE version = 2"); c.execute("INSERT INTO schema_migrations (version, name) VALUES (2, '0002_member_extra.sql')")
        check("the registry tables are still empty and not loaded after all that", state() == a)

        # ---------------------------------------------------------------- the driver, from the lock
        if shutil.which("uv"):
            venv = T / "venv"
            env = {**ENV, "UV_PROJECT_ENVIRONMENT": str(venv), "HOME": os.environ.get("HOME", str(T / "home")), "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", os.path.expanduser("~/.cache/uv"))}
            sy = subprocess.run(["uv", "sync", "--locked", "--extra", "server", "--project", STACK], capture_output=True, text=True, env=env, timeout=900)
            check("uv sync --locked --extra server succeeds", sy.returncode == 0, sy.stderr[-500:])
            im = subprocess.run([str(venv / "bin" / "python"), "-c", "import psycopg, psycopg_binary; print(psycopg.__version__)"], capture_output=True, text=True, timeout=60)
            check("the locked server environment imports the driver", im.returncode == 0, im.stderr[-300:])
        else:
            print("skipped: uv sync --locked --extra server (no uv on PATH)", flush=True)
    finally:
        if started:
            subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
    finish()


def part_registry_invite_read():
    """Scenario test for the invite tool's reads from the registry database and the file-read counter (core/invites.py `_document`, registry/reader.py, registry/file_reads.py,
`stackshot registry file-reads`), stage 5 step 1 of the registry on Postgres.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: with the registry loaded into the database and both files ABSENT, `invited`, `session_account`, `session_holds`, `has_former` and `admit` answer as they did from the file, and an
invite, a first sign-in's record and a removal go through the database (the next read sees them); none of those reads counts a file read; with `read_from_database` off the same reads need
the file, fail without it, and each counts one file read under its own name (a line in the log and in the counter file, at most one a minute per reader, the reads between them kept in the next
line); `board_addresses.stored` and `read_strict` count too, the import's read does not; `stackshot registry file-reads` prints the counts. A database below the migration that holds an entry's
other fields is no source for the invite reads.

    tests/run-suite registry_reads   -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
    import contextlib, glob, io, json, logging, os, pathlib, shutil, socket, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    fails, ran = [], []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)
    def finish():
        print(("ok" if not fails else "FAILED") + f": registry invite read scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
        sys.exit(1 if fails else 0)

    def pg_bin():
        for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
            if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
        return None

    PG = pg_bin()
    if PG is None:
        print("skipped: the registry invite read scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
    if os.geteuid() == 0:
        print("skipped: the registry invite read scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

    import psycopg

    T = pathlib.Path(_scratch.mkdtemp(prefix="reginv-", short=True))
    DATA, SOCK, STATE = T / "data", T / "sock", T / "state"; SOCK.mkdir(); STATE.mkdir()
    REG = T / "reg"; REG.mkdir()
    MEMBERS, ADDRESSES = REG / "members.json", REG / "board-addresses.json"
    CONFIG = T / "stackshot.toml"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
    ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    PASSWORD = "-".join(["reginv", "throwaway", "credential", "0123456789"])
    PWFILE = T / "registry.password"
    fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
    VERIFY = T / "verify.key"
    fd = os.open(VERIFY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, b"verify-secret-for-this-test-0002\n"); os.close(fd)
    CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\n', encoding="utf-8")
    os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()

    from stackshot import cli
    from stackshot.core import board_addresses as ba, config as cfgmod, frontdoor_files as ffiles, invites as inv
    from stackshot.registry import exchange, file_reads, reader as rreader

    class Capture(logging.Handler):
        def __init__(self): super().__init__(); self.lines = []; self.levels = set()
        def emit(self, record):
            self.lines.append(record.getMessage())
            if record.getMessage().startswith("registry: file read as source"): self.levels.add(record.levelno)
    LOGS = Capture(); logging.getLogger().addHandler(LOGS); logging.getLogger().setLevel(logging.DEBUG)
    def logged(reader): return sum(1 for l in LOGS.lines if l == f"registry: file read as source ({reader})")

    LIVE = {
        "Ada": {"boards": ["main", "side"], "emails": ["ada@example.invalid"]},
        "Invitee": {"boards": ["side"], "emails": ["inv@example.invalid"], "invited": {"by": "Ada", "at": "2027-01-02T10:00:00+09:00", "google_sub": "111", "former_subs": ["999"]}},
        "Fresh": {"boards": ["side"], "emails": ["fresh@example.invalid"], "invited": {"by": "Ada", "at": "2027-01-02T10:00:00+09:00", "google_sub": ""}},
    }
    ADDRS = {"main": "main-room"}

    def write_files():
        MEMBERS.write_text(json.dumps(LIVE, indent=2), encoding="utf-8"); MEMBERS.chmod(0o600)
        ADDRESSES.write_text(json.dumps(ADDRS), encoding="utf-8")
    def files_away():
        for p in (MEMBERS, ADDRESSES): p.unlink(missing_ok=True)

    def table(read, write):
        return {"read_from_database": read, "write_to_database": write, "host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}
    def switch(read, write):
        cfgmod.CFG["registry_database"] = table(read, write); rreader.reset()
    def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
    def pg_ctl(*args):
        return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
    OPTS = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"
    def counter_lines():
        p = STATE / file_reads.FILE
        return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
    def fresh_counter():
        (STATE / file_reads.FILE).unlink(missing_ok=True); file_reads.reset(); LOGS.lines.clear()

    started = False
    try:
        init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
        check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
        if init.returncode != 0: finish()
        (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
        st = pg_ctl("-l", str(T / "pg.log"), "-o", OPTS, "start"); started = st.returncode == 0
        check("the throwaway cluster starts", started, st.stderr[-300:])
        if not started: finish()
        prov = subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                               "--password-file", str(PWFILE), "--migrate"], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)
        check("the provisioning tool applies the migrations", prov.returncode == 0, (prov.returncode, prov.stdout, prov.stderr[-300:]))
        write_files()
        lines: list[str] = []
        rc = exchange.import_(str(MEMBERS), lines.append, write=True, cfg={"registry_database": table(False, False)})
        check("the import loads the registry", rc == 0, lines[-3:])

        cfgmod.CFG["behind_frontdoor"] = {"members_file": str(MEMBERS), "board_name": "side", "verify_secret_file": str(VERIFY)}
        M = str(MEMBERS)
        SUB = "111"

        # ---------------------------------------------------------------- the invite reads from the database, both files absent
        switch(True, True)
        files_away(); fresh_counter()
        check("invited: an invited address is, a member of no invitation and a stranger are not (no file there)",
              inv.invited(M, "inv@example.invalid") and inv.invited(M, "FRESH@example.invalid") and not inv.invited(M, "ada@example.invalid") and not inv.invited(M, "nobody@example.invalid"))
        check("session_account: the invited address keeps its account, others none", inv.session_account("inv@example.invalid", SUB) == SUB and inv.session_account("ada@example.invalid", SUB) == "")
        check("session_holds: the account the entry recorded holds, another does not, a hand entry holds with none, and an unjoined invitation does not hold",
              inv.session_holds("inv@example.invalid", SUB) and not inv.session_holds("inv@example.invalid", "222") and inv.session_holds("ada@example.invalid", "") and not inv.session_holds("fresh@example.invalid", ""))
        check("has_former: the entry that lists earlier accounts says so, the others do not",
              inv.has_former("inv@example.invalid", inv.Settings(members_file=M)) and not inv.has_former("fresh@example.invalid", inv.Settings(members_file=M)))
        check("admit: a stranger is asked nothing, the recorded account's former one is refused",
              inv.admit("nobody@example.invalid", "5", True) == "" and inv.admit("inv@example.invalid", "999", True) == "other_account")
        check("none of those reads counted a file read, in the log or in the counter file", logged("invites_invited") == 0 and not counter_lines() and file_reads.counts() == {}, (LOGS.lines, counter_lines()))
        check("the files stayed absent", not MEMBERS.exists() and not ADDRESSES.exists())
        docs = rreader.read().documents()
        check("documents: the database read gives the members file's own document, members with no aliases (all of them here) included", docs is not None and json.loads(json.dumps(dict(docs))) == LIVE, docs)
        bare = rreader.Read("database", [("Bare", {"boards": ["side"]})], {}, {})
        check("documents: a member with no aliases and no emails is read, not a KeyError, and keeps just its boards", bare.documents() == [("Bare", {"boards": ["side"]})], bare)

        # ---------------------------------------------------------------- a first sign-in's record and a removal go through the database and are read back from it
        check("admit: the first verified sign-in of an invited address records its account in the database", inv.admit("fresh@example.invalid", "777", True) == "")
        check("... and the next read, with the files rewritten from the database aside again, sees it",
              (files_away(), inv.session_holds("fresh@example.invalid", "777"))[1] and not inv.session_holds("fresh@example.invalid", "888"))
        removed = inv.remove("fresh@example.invalid", inv.Settings(members_file=M, board="side"), by="Ada")
        files_away()
        check("a removal is read back from the database: the entry keeps the account it had as a former one and holds no board", removed is not None and inv.has_former("fresh@example.invalid", inv.Settings(members_file=M))
              and inv.session_holds("fresh@example.invalid", ""), removed)
        check("the writes counted no file read either", logged("invites_change") == 0 and not counter_lines(), (LOGS.lines, counter_lines()))

        # ---------------------------------------------------------------- the file read is counted
        files_away(); switch(False, False); fresh_counter()
        try:
            inv.invited(M, "inv@example.invalid"); got = None
        except inv._files.FileError as e:
            got = str(e)
        check("with the switch off the same read needs the file: it fails with the file absent", got is not None, got)
        check("... and counts no file read, in the log or in the counter file: a missing file is not a file relied on", logged("invites_invited") == 0 and not counter_lines() and file_reads.counts() == {}, (LOGS.lines, counter_lines()))
        try:
            inv.remove("inv@example.invalid", inv.Settings(members_file=M, board="side"), by="Ada"); got = None
        except inv.InviteError as e:
            got = str(e)
        check("a change with the switch off and the file absent fails and counts no file read either", got is not None and logged("invites_change") == 0 and not counter_lines(), (got, LOGS.lines, counter_lines()))
        write_files(); fresh_counter()
        for _ in range(3): inv.invited(M, "inv@example.invalid")
        inv.session_holds("ada@example.invalid", ""); inv.has_former("inv@example.invalid", inv.Settings(members_file=M)); inv.admit("nobody@example.invalid", "1", True)
        check("each reader counts under its own name, and at most one line a minute per reader", sorted(l["reader"] for l in counter_lines()) ==
              ["invites_admit", "invites_has_former", "invites_invited", "invites_session_holds"] and logged("invites_invited") == 1 and file_reads.counts() == {
                  "invites_admit": 1, "invites_has_former": 1, "invites_invited": 1, "invites_session_holds": 1}, (counter_lines(), file_reads.counts()))
        clock = [1000.0]; file_reads._now = lambda: clock[0]; fresh_counter()
        for _ in range(3): file_reads.note("x")
        clock[0] += 61; file_reads.note("x")
        check("the reads between two lines are kept in the next line: nothing is lost", [l["reads"] for l in counter_lines()] == [1, 3] and file_reads.counts() == {"x": 4}, counter_lines())
        file_reads._now = __import__("time").time; fresh_counter()
        file_reads.note("lvl")
        check("the log line is below WARNING, so a CLI run with no logging set up never prints it on stderr", LOGS.levels == {logging.INFO}, LOGS.levels)
        fresh_counter()
        cli_run = subprocess.run([sys.executable, "-c", "from stackshot.registry import file_reads; file_reads.note('x'); file_reads.note('x')"], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": str(pathlib.Path(__file__).resolve().parent.parent)}, timeout=120)
        check("a process with no logging set up that counts a file read has an empty stderr", cli_run.returncode == 0 and cli_run.stderr == "", (cli_run.returncode, cli_run.stderr))
        fresh_counter()

        ffiles.read_member_records(M)
        ba.stored(M); ba.read_strict(M)
        check("the tolerant readers and read_strict count too", file_reads.counts() == {"addresses": 1, "addresses_strict": 1, "members": 1}, file_reads.counts())
        fresh_counter(); ba.read_strict(M, counted=False); exchange.from_files(M)
        check("the import's own read does not count", file_reads.counts() == {}, file_reads.counts())
        fresh_counter(); switch(True, True)
        ffiles.read_member_records(M); ba.stored(M)
        check("a database that answers makes those reads count nothing", file_reads.counts() == {}, file_reads.counts())

        # ---------------------------------------------------------------- a read counts only when the file is there
        fresh_counter(); switch(False, False); files_away()
        try:
            ffiles.read_member_records(M); outcome = "answered"
        except ffiles.FileError:
            outcome = "raised"
        check("members: with the switch off and no members file the read raises or the last-good copy answers, and adds no members count", outcome in ("raised", "answered") and "members" not in file_reads.counts() and not counter_lines(), (outcome, file_reads.counts(), counter_lines()))
        ba.stored(M)
        check("addresses: with the switch off and no addresses file stored() counts no addresses read", "addresses" not in file_reads.counts() and not counter_lines(), (file_reads.counts(), counter_lines()))
        write_files(); fresh_counter()
        ffiles.read_member_records(M)
        check("members: the same read with the file present adds one members count", file_reads.counts() == {"members": 1}, file_reads.counts())
        ba.stored(M)
        check("addresses: stored() with the file present adds one addresses count", file_reads.counts() == {"addresses": 1, "members": 1}, file_reads.counts())
        fresh_counter()

        # ---------------------------------------------------------------- the command
        fresh_counter(); switch(False, False); inv.invited(M, "inv@example.invalid")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.cmd_registry_file_reads(__import__("argparse").Namespace(hours=72.0))
        check("`stackshot registry file-reads` prints the count per reader and the total", rc == 0 and "invites_invited: 1 file read(s)" in buf.getvalue() and "1 file reads in the last 72 hours" in buf.getvalue(), buf.getvalue())
        fresh_counter(); buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.cmd_registry_file_reads(__import__("argparse").Namespace(hours=72.0))
        check("... and says zero when there is none", "0 file reads in the last 72 hours" in buf.getvalue(), buf.getvalue())

        # ---------------------------------------------------------------- a database below the migration that holds the other fields is no source
        with admin("registry") as c:
            c.execute("UPDATE registry_state SET schema_version = 1 WHERE id = 1")
        write_files(); switch(True, False); fresh_counter()
        check("below migration 2 the invite read falls to the file and counts it", inv.invited(M, "inv@example.invalid") and logged("invites_invited") == 1, LOGS.lines)

        check("no log line holds the password", not any(PASSWORD in l for l in LOGS.lines))
    finally:
        if started:
            subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
    finish()


def part_registry_snapshot():
    """tests/registry_snapshot_scenario.py: the last-good copy of the registry files (`stackshot/core/registry_snapshot.py`) and what stands on it.

Hermetic: one scratch folder (tests/_scratch.py) holds the config (its `paths.state` is a folder of the scratch), the members file, the board-addresses file and the verify secret;
a stand-in board on a loopback port answers `GET /frontdoor/verify` as a board does for a bearer token; the sign-in service is an ASGI app called in this process. Nothing of this
machine's own state folder is read or written.

Covers:
  * a good read of the members file, and of the addresses file, is kept as a snapshot: mode 0600, in a private folder under the state directory, with an age stamp, one file per
    registry file; the same content is not rewritten at each read;
  * the end: with the registry files removed (and with the members file made unreadable JSON) a known member's token still signs in and an unknown address is refused (never admitted
    as a member, never given a member's identity), a member the file had removed before is still gone, and the board's own address for a board is still the stored one;
  * `/healthz` is 200 "last-good, age Ns" on the fallback and 503 when the snapshot is missing, older than `[registry_snapshot] max_age_seconds`, unreadable, or the setting is 0 (snapshots off);
  * the file comes back: the sign-in reads it again (a change applies at once, a removed member is refused at once) and `/healthz` says "ok";
  * `read_strict`, the writers' reader, never falls back: a missing addresses file is {} and an unreadable one is an AddressError, whatever the snapshot holds.

    tests/run-suite registry_reads       -> exit 0 / 1"""
    import asyncio, json, os, pathlib, stat, sys, threading, traceback
    from dataclasses import replace
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    sys.path.insert(0, SCR); sys.path.insert(0, STACK)
    import _scratch

    T = pathlib.Path(_scratch.mkdtemp(prefix="regsnap-"))
    STATE, MEMBERS, ADDRESSES, SECRET_FILE = T / "state", T / "reg" / "members.json", T / "reg" / "board-addresses.json", T / "verify.key"
    MEMBERS.parent.mkdir()
    CONFIG = T / "stackshot.toml"
    CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n', encoding="utf-8")
    os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
    SECRET_FILE.write_text("verify-secret-0123456789abcdef\n"); os.chmod(SECRET_FILE, 0o600)

    import httpx
    from stackshot.core import board_addresses as ba, config as cfgmod, frontdoor_files as ffiles, frontdoor_signin_config as sc, registry_snapshot as snap
    from stackshot.frontdoor import signin

    fails, ran = [], []
    snap.serving()      # this suite is the serving process


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""), flush=True)


    KNOWN, GONE, STRANGER = "pat@example.invalid", "gone@example.invalid", "stranger@example.invalid"
    TOKENS = {"tok-known": KNOWN, "tok-gone": GONE, "tok-stranger": STRANGER}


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


    def write_members(d):
        MEMBERS.write_text(json.dumps(d))


    def write_addresses(d):
        ADDRESSES.write_text(json.dumps(d))


    async def go(board):
        settings = replace(sc.parse({})[0], present=True, port=1, board_verify_url=board.url, verify_secret_file=str(SECRET_FILE), members_file=str(MEMBERS), timeout_seconds=2.0, cache_seconds=0.0)
        app, svc = signin.build(settings)
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://signin.invalid")

        async def sign_in(token):
            r = await http.get("/verify", headers={"Authorization": f"Bearer {token}"})
            return r.status_code, r.headers.get("x-verified-user")

        async def health():
            r = await http.get("/healthz")
            return r.status_code, r.json()["status"]

        clock = [1_000_000.0]
        snap._now = lambda: clock[0]
        try:
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}, GONE: ["main"]})
            write_addresses({"main": "pat-board"})
            check("with the files in place a known member signs in", await sign_in("tok-known") == (200, KNOWN))
            check("with the files in place /healthz says ok", await health() == (200, "ok"))
            check("the addresses file is read and kept", ba.stored(str(MEMBERS)) == {"main": "pat-board"})

            files = sorted(p.name for p in (STATE / "registry-last-good").iterdir())
            check("one snapshot per registry file, none left half-written", len(files) == 2 and files[0].startswith("addresses-") and files[1].startswith("members-"), files)
            d = STATE / "registry-last-good"
            modes = {p.name: stat.S_IMODE(p.stat().st_mode) for p in d.iterdir()}
            check("each snapshot is mode 0600 and its folder is private", set(modes.values()) == {0o600} and stat.S_IMODE(d.stat().st_mode) & 0o077 == 0, (modes, oct(d.stat().st_mode)))
            m_snap = next(p for p in d.iterdir() if p.name.startswith("members-"))
            doc = json.loads(m_snap.read_text())
            check("a snapshot carries the content and an age stamp", doc["saved_at"] == clock[0] and json.loads(doc["text"]) == json.loads(MEMBERS.read_text()), doc.keys())
            ino = m_snap.stat().st_ino
            await sign_in("tok-known"); await sign_in("tok-known")
            check("the same content is not rewritten at each read", m_snap.stat().st_ino == ino)
            clock[0] += 120
            await sign_in("tok-known")
            check("an unchanged file re-stamps the snapshot after a minute", json.loads(m_snap.read_text())["saved_at"] == clock[0])

            # a member removed from the file is gone at the next read, and the snapshot is the file without her
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}})
            check("a member removed from the file is no member at once", signin_held(svc, GONE) == (GONE, False) and (await sign_in("tok-known")) == (200, KNOWN))
            check("the snapshot follows the file: the removed member is not in it", GONE not in json.loads(json.loads(m_snap.read_text())["text"]))

            # the end: the registry files are removed
            clock[0] += 3600
            MEMBERS.unlink(); ADDRESSES.unlink()
            check("files removed: a known member still signs in as herself", await sign_in("tok-known") == (200, KNOWN))
            got = await sign_in("tok-stranger")
            check("files removed: an unknown address goes on as its own address, never as a member's key", got == (200, STRANGER), got)
            check("files removed: a member the file had dropped before is still no member", signin_held(svc, GONE) == (GONE, False) and GONE not in ffiles.read_member_records(str(MEMBERS)))
            check("files removed: the stranger is a member of no board (the front door's and the board's reader)", STRANGER not in ffiles.read_members(str(MEMBERS)) and STRANGER not in ffiles.read_member_records(str(MEMBERS)))
            check("files removed: the sign-in's own member lookup says known and unknown", signin_held(svc, KNOWN) == (KNOWN, True) and signin_held(svc, STRANGER) == (STRANGER, False))
            check("files removed: /healthz is 200 and says last-good with the age", await health() == (200, "last-good, age 3600s"), await health())
            check("files removed: the stored board address is still the one the file had", ba.stored(str(MEMBERS)) == {"main": "pat-board"})
            check("read_strict never falls back: no file is {}", ba.read_strict(str(MEMBERS)) == {})

            # an unreadable members file (not JSON) stands in the same way; the strict reader refuses a bad addresses file
            MEMBERS.write_text("{broken"); ADDRESSES.write_text("{broken")
            check("a members file that is not JSON: the snapshot stands in", await sign_in("tok-known") == (200, KNOWN) and await health() == (200, "last-good, age 3600s"))
            check("an addresses file that is not JSON: stored gives the snapshot", ba.stored(str(MEMBERS)) == {"main": "pat-board"})
            try:
                ba.read_strict(str(MEMBERS)); strict = False
            except ba.AddressError:
                strict = True
            check("read_strict stays strict on a file it cannot read", strict)

            # too old, or no snapshot, or snapshots off: closed
            clock[0] += 86400 - 3600
            check("a snapshot as old as the maximum age is still used", (await health())[0] == 200, await health())
            clock[0] += 1
            h = await health()
            check("a snapshot older than the maximum age: /healthz is 503 degraded and sign-in is an outage", h == (503, "degraded") and (await sign_in("tok-known"))[0] == 503, h)
            check("a snapshot older than the maximum age: the addresses are not used", ba.stored(str(MEMBERS)) == {})
            clock[0] -= 86401 - 3600
            check("the time back inside the age: used again", (await health())[0] == 200)
            for p in d.iterdir():
                p.unlink()
            check("no snapshot: /healthz is 503 and sign-in is an outage, never an admission", await health() == (503, "degraded") and (await sign_in("tok-known"))[0] == 503 and (await sign_in("tok-stranger"))[0] == 503)
            MEMBERS.unlink(); ADDRESSES.unlink()

            # the file comes back
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); write_addresses({"main": "pat-two"})
            check("the file back: /healthz is ok and the file's content applies", await health() == (200, "ok") and ba.stored(str(MEMBERS)) == {"main": "pat-two"} and await sign_in("tok-known") == (200, KNOWN))
            write_members({"someone@example.invalid": ["main"]})
            check("the file back, KNOWN removed from it: refused as a member at once", signin_held(svc, KNOWN) == (KNOWN, False))

            # a process that does not serve writes nothing; the doctor's reading names the file as unusable even when the copy stands in
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); await health()
            before = {p.name: p.read_text() for p in d.iterdir()}
            snap._SERVING = False
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}, "newer@example.invalid": ["main"]})
            ffiles.read_members(str(MEMBERS)); clock[0] += 500; ffiles.read_members(str(MEMBERS))
            check("a process that does not serve writes no snapshot (a doctor or a dry run)", {p.name: p.read_text() for p in d.iterdir()} == before)
            snap.serving()
            MEMBERS.unlink()
            why = ffiles.members_file_fault(str(MEMBERS))
            check("the doctor's reading: the file is named unusable and the copy said to stand in", "cannot be read" in why and "last-good copy stands in" in why, why)
            write_members({KNOWN: ["main"]})
            check("the doctor's reading: a good file is no fault", ffiles.members_file_fault(str(MEMBERS)) == "")

            # the max age setting: 0 turns the snapshots off; a larger one keeps an older one
            write_members({KNOWN: {"boards": ["main"], "emails": [KNOWN]}}); await health(); MEMBERS.unlink()
            check("the last-good copy of the last read stands in again", (await health())[0] == 200)
            cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": 0}
            check("max_age_seconds = 0: no fallback, /healthz 503", snap.max_age() == 0 and await health() == (503, "degraded"))
            cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": 200000}
            clock[0] += 150000
            check("max_age_seconds = 200000: a snapshot 150000 s old is used", snap.max_age() == 200000 and (await health())[0] == 200)
            cfgmod.CFG["registry_snapshot"] = {"max_age_seconds": "soon"}
            check("a setting that is no number reads as the default", snap.max_age() == snap.DEFAULT_MAX_AGE)
        finally:
            await http.aclose(); await svc.aclose()


    def signin_held(svc, email):
        return svc.identity_of(email)


    def main():
        board = Board()
        try:
            asyncio.run(go(board))
        finally:
            board.stop()


    if __name__ == "__main__":
        try:
            main()
        except BaseException as e:      # noqa: BLE001
            traceback.print_exc(); fails.append(f"crash: the run: {type(e).__name__}")
        print(("ok" if not fails else "FAILED") + f": registry snapshot scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
        sys.exit(1 if fails else 0)


_parts.main(__file__, "registry_reads", [("registry_database", part_registry_database, []), ("registry_invite_read", part_registry_invite_read, []), ("registry_snapshot", part_registry_snapshot, [])])
