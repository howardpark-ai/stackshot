"""Scenario test for the registry database (stackshot/registry/db.py, stackshot/registry/migrations/, tools/registry_provision.py), stage 2 of the registry on Postgres.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: `--dry-run` prints the statements, never the password, and connects to nothing; a password file with a group or other bit, a link, or a short password is refused (the
message never holds the password), and so is an admin DSN with a password in it; provisioning makes the `registry` database and role (login, no superuser, no create-db, no create-role,
no replication), the role owns that one database and nothing else, and a second run changes nothing (the role and database rows and the stored password hash are the same); the migration
applies once, then changes nothing (`schema_migrations`); the tables are empty, `registry_state` is one row with `loaded` false and `schema_version` 2 (the second migration adds `members.extra`); a migration that fails leaves no
trace and records nothing; a migration applied under another name is refused; the registry role cannot read or make anything in another database, and no other role can connect to the registry
database; a wrong password is refused; `uv sync --locked --extra server` brings in the driver.
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root).

    tests/run-suite registry_database        → exit 0 / 1"""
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
