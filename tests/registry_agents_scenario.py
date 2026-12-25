"""Scenario test for the registry's agents table (stackshot/registry/migrations/0005, tools/registry_agents_backfill.py).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: a dry run below 0005 lists the rows and writes nothing, and --apply is refused there; migration 0005 and its checks (a board `boards` does not hold, a name that differs only in case, a padded name, a project that is no id);
a dry run, --apply and a second dry run with nothing left to do and no changed cell;
migration 0006: every project gets a board, an agent on another board's project is refused by the database and by agent-add, a project in two records is left and refused; an archived project's agents get no row; a moved, a renamed and a removed agent are updated, inserted and deleted, a row of a board that was not read is left;
--apply is refused, with nothing written, for a board with no `boards` row, a name on two boards, an agent on two projects, a record that cannot be read and a run under another board's config; the registry writer works beside the table.
A publish of the roster reads the table: the roster and roles take board and project from it, a difference or a failed read is one line, and the record answers without a usable copy.
A project-less agent: --add and --remove write and delete its row, a record save and the backfill keep it, and the next publish lists it. The reader writes a difference once across a failed read, starts once for publishes at once,
says nothing of a board with no record file and cuts a connection the server stopped answering on.

    tests/run-suite registry_agents       -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import contextlib, glob, io, json, os, pathlib, shutil, socket, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": registry agents scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry agents scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry agents scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regagents-", short=True))
DATA, SOCK = T / "data", T / "sock"; SOCK.mkdir()
BOARDS = T / "boards"; BOARDS.mkdir()
CONFIG = T / "stackshot.toml"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regagents", "throwaway", "credential", "0123456789"])
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)

def config_text(store, state, kind):
    repo = pathlib.Path(store).parent        # the cross-board move needs the page paths set
    return (f'[paths]\nstore = "{store}"\nstate = "{state}"\nrepo = "{repo}"\nbrain = "{repo / "pages"}"\nmarkdown = "{repo / "board.md"}"\nrules = "{repo / "RULES.md"}"\nproject_touch = "{repo / "touch"}"\nsecrets = "{repo / "secrets"}"\n\n[board]\nkind = "{kind}"\n\n[board_create]\nboards_dir = "{BOARDS}"\n\n'
            f'[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n')

HOME_STORE = T / "home-store"
for d in (HOME_STORE, T / "home-state", T / "home"):
    d.mkdir()
CONFIG.write_text(config_text(HOME_STORE, T / "home-state", "personal") + "\n[frontdoor]\n", encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
os.environ["HOME"] = str(T / "home")

from stackshot.registry import db as rdb, store
from stackshot.tools import backfill_step_proof, compare_pair_reads, registry_agents_backfill as bf

def board(name):
    """A board folder with its own config, store and state."""
    d = BOARDS / name
    (d / "store").mkdir(parents=True); (d / "state").mkdir()
    (d / "stackshot.toml").write_text(config_text(d / "store", d / "state", "shared"), encoding="utf-8")
    return d / "store"

def project(agents, status="active", page=""):
    return {"name": "p", "title": "P", "status": status, "agents": agents, **({"page": page} if page else {})}

def record(store_dir, projects):
    (store_dir / "project-record.json").write_text(json.dumps({"schema": 1, "projects_schema": 1, "projects": projects}), encoding="utf-8")

ALPHA, BETA, GONE, DEV, EXTRA = ("prj_" + "0000000" + c for c in "abcde")    # in pieces: an id-shaped literal reads as a real one
HOME_RECORD = {ALPHA: project({"alpha-main": {"role": "front", "keeper": True}, "alpha-builder": {"role": "builder"}}, page="projects/alpha"),
               BETA: project({"beta-helper": {}}),
               GONE: project({"gone-main": {"role": "front"}}, status="archived")}
DEV_RECORD = {DEV: project({"dev-main": {"role": "front"}, "dev-lead": {"role": "lead"}}, page="projects/dev")}

def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def as_registry(): return psycopg.connect(host=str(SOCK), port=PORT, dbname="registry", user="registry", password=PASSWORD, autocommit=True)
def sql(q, *args):
    with admin("registry") as c:
        return c.execute(q, args).fetchall()
def rows(): return sql("SELECT name, board, project FROM agents ORDER BY name")
def refused(q):
    """The error the statement raises, None when it passes; rolled back either way."""
    c = psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres")
    try:
        c.execute(q)
    except psycopg.Error as e:
        return e
    finally:
        c.rollback(); c.close()
    return None

def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = bf.main(list(argv))
    return rc, out.getvalue(), err.getvalue()

def provision(*extra):
    return subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                           "--password-file", str(PWFILE), "--migrate", *extra], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)

def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
OPTS = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"

# one record save in a process under a board's config, as the server makes it (project_registry.update); "raw" writes the file through write_atomic, as a restore does
SAVE = """import json, sys, time
from stackshot.projects import project_registry as pr, projects as prj
new, how = json.loads(sys.argv[1]), sys.argv[2]
t = time.monotonic()
if how == "raw":
    prj.write_atomic(pr.record_path(), json.dumps({"schema": 1, "projects_schema": 1, "projects": new}))
elif how == "bare":
    prj.write_atomic(pr.record_path(), json.dumps({"schema": 1, "ids": {}}))
else:
    pr.update(lambda e: (e.clear(), e.update(new)))
print(time.monotonic() - t)
"""

def save(config, projects, how="update"):
    """(exit code, seconds the save took, stderr)."""
    done = subprocess.run([sys.executable, "-c", SAVE, json.dumps(projects), how], capture_output=True, text=True, cwd=STACK,
                          env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}, timeout=120, stdin=subprocess.DEVNULL)
    return done.returncode, float(done.stdout.split()[-1]) if done.returncode == 0 else -1.0, done.stderr

def said(err):
    return [x for x in err.splitlines() if "registry agents" in x]

def stored(store_dir):
    return json.loads((store_dir / "project-record.json").read_text(encoding="utf-8"))["projects"]

def with_agents(base, pid, agents, **more):
    out = json.loads(json.dumps(base))
    out[pid] = {**out[pid], "agents": agents, **more}
    return out

FIRST = [("alpha-builder", "main", ALPHA), ("alpha-main", "main", ALPHA), ("beta-helper", "main", BETA), ("dev-lead", "dev", DEV), ("dev-main", "dev", DEV)]

started = False
try:
    init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
    check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
    if init.returncode != 0: finish()
    (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
    st = pg_ctl("-l", str(T / "pg.log"), "-o", OPTS, "start"); started = st.returncode == 0
    check("the throwaway cluster starts", started, st.stderr[-300:])
    if not started: finish()

    dev_store = board("dev")
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    prov = provision("--through", "4")
    check("--migrate --through 4 applies", prov.returncode == 0, prov.stderr[-300:])
    with admin("registry") as c:
        c.execute("INSERT INTO boards (name, kind) VALUES ('main', 'personal'), ('dev', 'shared'), ('elsewhere', 'shared')")

    # ---------------------------------------------------------------- before 0005
    rc, out, err = run()
    check("the dry run works with no agents table, lists every row and says the table is missing", rc == 0 and "insert 5, update 0, delete 0, changed cells 0, refusals 0" in out
          and "no agents table" in out and "gone-main" not in out, (rc, out, err))
    check("no password is printed", PASSWORD not in out + err)
    rc, out, err = run("--apply")
    check("--apply with no agents table is refused", rc == 1 and "no agents table" in err, (rc, err))

    newer = with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}})
    rc, took, err = save(CONFIG, newer)
    check("at schema 4 a record save writes the record and says nothing about the registry", rc == 0 and "beta-new" in stored(HOME_STORE)[BETA]["agents"] and said(err) == []
          and sql("SELECT to_regclass('public.agents') IS NULL, schema_version FROM registry_state") == [(True, 4)], (rc, err))
    record(HOME_STORE, HOME_RECORD)

    # ---------------------------------------------------------------- 0005
    prov = provision("--through", "5")
    check("--migrate applies 0005 and the schema is 5", prov.returncode == 0 and sql("SELECT schema_version FROM registry_state") == [(5,)], (prov.stdout, prov.stderr[-300:]))
    ins = "INSERT INTO agents (name, board, project) VALUES "
    check("a board `boards` does not hold is refused", isinstance(refused(ins + "('a', 'nowhere', NULL)"), psycopg.errors.ForeignKeyViolation))
    check("a board is required", isinstance(refused(ins + "('a', NULL, NULL)"), psycopg.errors.NotNullViolation))
    check("two names that differ in case are refused", isinstance(refused(ins + "('a', 'main', NULL), ('A', 'dev', NULL)"), psycopg.errors.UniqueViolation))
    check("a padded name is refused", isinstance(refused(ins + "(' a', 'main', NULL)"), psycopg.errors.CheckViolation))
    check("a project that is no id is refused", isinstance(refused(ins + "('a', 'main', 'projects/a')"), psycopg.errors.CheckViolation))
    check("an agent with no project passes", refused(ins + "('a', 'main', NULL)") is None)

    rc, out, err = run()
    check("the dry run writes nothing", rc == 0 and "insert 5, update 0, delete 0, changed cells 0, refusals 0" in out and rows() == [], (rc, out, err))
    rc, out, err = run("--apply")
    check("--apply writes the rows of both boards and none for the archived project", rc == 0 and "applied: 5 inserted" in out and rows() == FIRST, (rc, out, err, rows()))
    rc, out, err = run()
    check("a second dry run has nothing to do", rc == 0 and "insert 0, update 0, delete 0, changed cells 0, refusals 0" in out, (rc, out, err))

    # ---------------------------------------------------------------- 0006: every project has a board
    def projects_rows(): return sql("SELECT id, board FROM projects ORDER BY id")
    def schema(): return sql("SELECT schema_version FROM registry_state")[0][0]
    with admin("registry") as c:
        c.execute("INSERT INTO agents (name, board, project) VALUES ('split', 'elsewhere', %s)", (ALPHA,))
    prov = provision("--through", "6")
    check("0006 fails as a whole when one project has agents on two boards", prov.returncode != 0 and schema() == 5 and sql("SELECT to_regclass('public.projects') IS NULL") == [(True,)], (prov.stdout, prov.stderr[-300:]))
    with admin("registry") as c:
        c.execute("DELETE FROM agents WHERE name = 'split'")
    prov = provision("--through", "6")
    check("0006 applies and gives each project with an agent its board", prov.returncode == 0 and schema() == 6 and projects_rows() == [(ALPHA, "main"), (BETA, "main"), (DEV, "dev")], (prov.stderr[-300:], projects_rows()))
    check("an agent on a project of another board is refused", isinstance(refused(ins + f"('a', 'dev', '{ALPHA}')"), psycopg.errors.ForeignKeyViolation))
    check("and an update to one", isinstance(refused(f"UPDATE agents SET board = 'dev' WHERE name = 'alpha-main'"), psycopg.errors.ForeignKeyViolation))
    check("a project that is on no board is refused", isinstance(refused(ins + f"('a', 'main', '{EXTRA}')"), psycopg.errors.ForeignKeyViolation))
    check("a project is on one board", isinstance(refused(f"INSERT INTO projects (id, board) VALUES ('{ALPHA}', 'dev')"), psycopg.errors.UniqueViolation))
    check("an agent on its own board's project, or on none, passes", refused(ins + f"('a', 'main', '{ALPHA}'), ('b', 'dev', NULL)") is None)
    rc, out, err = run()
    check("the dry run lists the project that has no row, an archived one", rc == 0 and f"project {GONE}: main" in out and "projects to write 1, to drop 0" in out and len(projects_rows()) == 3, (rc, out, err))
    rc, out, err = run("--apply")
    every = [(ALPHA, "main"), (BETA, "main"), (GONE, "main"), (DEV, "dev")]
    check("--apply gives every project its board", rc == 0 and projects_rows() == every and rows() == FIRST, (rc, out, err, projects_rows()))
    rc, _took, err = save(CONFIG, {**HOME_RECORD, EXTRA: project({})})
    check("a save gives a new project its board", rc == 0 and said(err) == [] and (EXTRA, "main") in projects_rows(), (rc, err, projects_rows()))
    rc, _took, err = save(CONFIG, HOME_RECORD)
    check("and a project that leaves the record loses its row", rc == 0 and said(err) == [] and projects_rows() == every, (rc, err, projects_rows()))
    rc, _took, err = save(CONFIG, {**HOME_RECORD, DEV: project({"wrong-board": {}})})
    check("a save that lists another board's project leaves it and its agent, and says so", rc == 0 and len(said(err)) == 1 and f"project {DEV} is on board dev" in said(err)[0]
          and rows() == FIRST and projects_rows() == every, (rc, err, rows()))
    record(HOME_STORE, {**HOME_RECORD, DEV: project({})})
    rc, out, err = run("--apply")
    check("and the backfill refuses a project in two records", rc == 1 and f"a project on two boards: {DEV} on dev, main" in out and projects_rows() == every, (rc, out, err))
    save(CONFIG, HOME_RECORD)

    # ---------------------------------------------------------------- the records change
    with admin("registry") as c:
        c.execute("INSERT INTO projects (id, board) VALUES (%s, 'elsewhere')", (EXTRA,))
        c.execute("INSERT INTO agents (name, board, project) VALUES ('far-main', 'elsewhere', %s)", (EXTRA,))
    moved = json.loads(json.dumps(HOME_RECORD))
    moved[BETA]["agents"] = {"Alpha-Builder": {"role": "builder"}}
    del moved[ALPHA]["agents"]["alpha-builder"]
    record(HOME_STORE, moved)
    rc, out, err = run("--apply")
    check("a renamed, a moved and a removed agent are written; a row of a board not read is left", rc == 0 and "left as it is, its board was not read: far-main" in out
          and rows() == sorted([("Alpha-Builder", "main", BETA), ("alpha-main", "main", ALPHA), ("dev-lead", "dev", DEV), ("dev-main", "dev", DEV), ("far-main", "elsewhere", EXTRA)]), (rc, out, err, rows()))
    record(HOME_STORE, HOME_RECORD)
    rc, out, err = run("--apply")
    check("and back", rc == 0 and [r for r in rows() if r[0] != "far-main"] == FIRST, (rc, out, err, rows()))
    kept = rows()

    # ---------------------------------------------------------------- refusals
    def restore():
        record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
        run("--apply")

    def refuses(name, want, changed=None):
        rc, out, err = run("--apply")
        said = out + err
        check(f"{name}: --apply is refused and writes nothing", rc == 1 and want in said and rows() == kept and (changed is None or (changed in out)), (rc, out, err))

    record(dev_store, {DEV: project({**DEV_RECORD[DEV]["agents"], "Alpha-Main": {"role": "front"}})})
    refuses("a name on two boards", "a name on two boards", changed="changed: dev: Alpha-Main")
    record(dev_store, DEV_RECORD)
    two = json.loads(json.dumps(HOME_RECORD)); two[BETA]["agents"]["alpha-builder"] = {}
    record(HOME_STORE, two)
    refuses("an agent on two projects", "an agent on two projects", changed="alpha-builder: roster project")
    record(HOME_STORE, HOME_RECORD)
    record(board("extra"), {EXTRA: project({"extra-main": {"role": "front"}})})
    refuses("a board with no boards row", "board 'extra' has agents and no row")
    shutil.rmtree(BOARDS / "extra")
    (dev_store / "project-record.json").write_text("{", encoding="utf-8")
    refuses("a record that cannot be read", "cannot be read")
    record(dev_store, DEV_RECORD)
    (dev_store / "project-record.json").unlink()
    refuses("a missing record", "has no project record")
    restore()
    record(HOME_STORE, {**HOME_RECORD, BETA: project({"beta-helper": {}, "Far-Main": {}})})
    refuses("a name that differs only in case from the row of a board that was not read", "of board 'elsewhere', which was not read")
    restore()
    os.rename(dev_store, dev_store.with_name("away"))
    refuses("a board that cannot be read", "a board cannot be read")
    os.rename(dev_store.with_name("away"), dev_store)
    def under(path, *argv):
        return subprocess.run([sys.executable, "-m", "stackshot.tools.registry_agents_backfill", *argv], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(path)}, timeout=300, stdin=subprocess.DEVNULL)

    done = under(BOARDS / "dev" / "stackshot.toml")
    check("a dry run under a board's own config, which names no main_state, is refused", done.returncode == 1 and "front door's config" in done.stderr and "delete " not in done.stdout,
          (done.returncode, done.stdout, done.stderr))
    other = T / "other.toml"
    other.write_text(config_text(dev_store, BOARDS / "dev" / "state", "shared").replace("[board_create]\n", f'[board_create]\nmain_state = "{T / "home-state"}"\n') + "\n[frontdoor]\n", encoding="utf-8")
    done = under(other, "--apply")
    check("a run under a config that names another board's main_state is refused", done.returncode == 1 and "front door's config" in done.stderr and rows() == kept, (done.returncode, done.stderr))

    # ---------------------------------------------------------------- what runs today, beside the table
    with as_registry() as c:
        with c.transaction():
            store.Writer(c, 5).put_members([("Ada", {"boards": ["main", "dev"]})])
            store.Writer(c, 5).put_addresses({"dev": "dev-room"})
        check("the registry writer works beside the table", rows() == kept and c.execute("SELECT count(*) FROM member_boards").fetchone()[0] == 2)
        check("applying the migrations again changes nothing", rdb.apply_migrations(c, through=6) == [])

    # ---------------------------------------------------------------- each record save keeps its board's rows
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    run("--apply")
    dev_config = T / "dev-save.toml"
    dev_config.write_text((BOARDS / "dev" / "stackshot.toml").read_text(encoding="utf-8") + '\n[behind_frontdoor]\nboard_name = "dev"\n', encoding="utf-8")
    others = [r for r in rows() if r[1] != "main"]
    def main_rows(): return [r for r in rows() if r[1] == "main"]
    def saved(what, config, projects, want, how="update"):
        rc, _took, err = save(config, projects, how)
        check(what, rc == 0 and said(err) == [] and main_rows() == want and [r for r in rows() if r[1] != "main"] == others, (rc, err, rows()))

    base = [r for r in FIRST if r[1] == "main"]
    added = with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}})
    saved("an added agent gets its row, the other boards' rows stay", CONFIG, added, sorted(base + [("beta-new", "main", BETA)]))
    moved = with_agents(with_agents(added, BETA, {"beta-helper": {}}), ALPHA, {**HOME_RECORD[ALPHA]["agents"], "beta-new": {}})
    saved("a moved agent's row is changed", CONFIG, moved, sorted(base + [("beta-new", "main", ALPHA)]))
    saved("a removed agent's row goes", CONFIG, HOME_RECORD, base)
    saved("an archived project's agents lose their rows", CONFIG, with_agents(HOME_RECORD, BETA, {"beta-helper": {}}, status="archived"), [r for r in base if r[0] != "beta-helper"])
    saved("a save that writes the file directly is mirrored too", CONFIG, HOME_RECORD, base, how="raw")
    rc, out, err = run()
    check("after the saves the backfill has nothing to do", rc == 0 and "insert 0, update 0, delete 0" in out, (rc, out, err))

    mine = main_rows()
    rc, _took, err = save(dev_config, with_agents(DEV_RECORD, DEV, {"dev-main": {"role": "front"}}))
    check("another board's save changes its own rows only", rc == 0 and said(err) == [] and main_rows() == mine and ("far-main", "elsewhere", EXTRA) in rows()
          and [r[0] for r in rows() if r[1] == "dev"] == ["dev-main"], (rc, err, rows()))
    kept = rows()

    rc, _took, err = save(dev_config, with_agents(DEV_RECORD, DEV, {"dev-main": {"role": "front"}, "Alpha-Main": {}, "dev-two": {}}))
    check("a name another board holds is left as it is and named in one line, the rest are written", rc == 0 and len(said(err)) == 1 and "Alpha-Main" in said(err)[0]
          and main_rows() == mine and [r[0] for r in rows() if r[1] == "dev"] == ["dev-main", "dev-two"], (rc, err, rows()))
    twice = with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "alpha-main": {}})
    rc, _took, err = save(CONFIG, twice)
    check("an agent on two projects keeps the row it had", rc == 0 and len(said(err)) == 1 and "alpha-main" in said(err)[0] and main_rows() == mine, (rc, err, rows()))
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    run("--apply")
    kept = rows()

    # ---------------------------------------------------------------- a name that leaves one board after another lists it
    def move(config, *argv):
        return subprocess.run([sys.executable, "-m", "stackshot.tools.project", "--board", str(config), "--json", "agent-move", *argv], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}, timeout=300, stdin=subprocess.DEVNULL)

    def row(name):
        return [r for r in rows() if r[0].lower() == name]

    named = BOARDS / "dev" / "stackshot.toml"
    plain = named.read_text(encoding="utf-8")
    for label, board_name in (("a board that sets board_name", '\n[behind_frontdoor]\nboard_name = "dev"\n'), ("a board named by its folder", "")):
        named.write_text(plain + board_name, encoding="utf-8")
        record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
        run("--apply")
        done = move(CONFIG, "beta-helper", "--from", BETA, "--to", DEV, "--to-board", str(named))
        check(f"{label}: agent-move to another board leaves one row, on the target", done.returncode == 0 and row("beta-helper") == [("beta-helper", "dev", DEV)], (done.returncode, done.stderr, rows()))
        done = move(named, "beta-helper", "--from", DEV, "--to", BETA, "--to-board", str(CONFIG))
        check(f"{label}: and back to the first board", done.returncode == 0 and row("beta-helper") == [("beta-helper", "main", BETA)], (done.returncode, done.stderr, rows()))
    named.write_text(plain, encoding="utf-8")
    save(CONFIG, with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "shared-one": {}}))
    save(named, with_agents(DEV_RECORD, DEV, {**DEV_RECORD[DEV]["agents"], "Shared-One": {}}))
    check("a name two boards list stays where it was", row("shared-one") == [("shared-one", "main", BETA)], rows())
    save(CONFIG, with_agents(HOME_RECORD, BETA, {"beta-helper": {}}, status="archived"))
    check("when the first board's project is archived the row goes to the other board that lists the name", row("shared-one") == [("Shared-One", "dev", DEV)], rows())

    # one naming rule: the backfill and a record save give a board the same name, where it is not its folder's too
    named.write_text(plain + '\n[behind_frontdoor]\nboard_name = "elsewhere"\n', encoding="utf-8")
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    before = rows()
    rc, out, err = run("--apply")
    check("a project is not moved while a row of an unread board is on it", rc != 0 and f"a project on two boards: {DEV} on dev, elsewhere" in out + err and rows() == before, (rc, out, err, rows()))
    named.write_text(plain, encoding="utf-8")
    save(named, with_agents(DEV_RECORD, DEV, {**DEV_RECORD[DEV]["agents"], "Shared-One": {}}))
    save(named, DEV_RECORD)
    named.write_text(plain + '\n[behind_frontdoor]\nboard_name = "elsewhere"\n', encoding="utf-8")
    rc, out, err = run("--apply")
    check("the backfill names a board by its board_name", rc == 0 and row("dev-main") == [("dev-main", "elsewhere", DEV)], (rc, out, err, rows()))
    named.write_text(plain, encoding="utf-8")
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    run("--apply")
    kept = rows()

    # ---------------------------------------------------------------- a record without its project section, and a scratch config
    for label, how, projects in (("an empty project section", "raw", {}), ("no project section", "bare", {})):
        rc, _took, err = save(CONFIG, projects, how)
        check(f"a record saved with {label} deletes no row and says so in one line", rc == 0 and len(said(err)) == 1 and "no project entries" in said(err)[0] and rows() == kept, (rc, err, rows()))
        record(HOME_STORE, HOME_RECORD)

    newer = with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}})
    live = CONFIG.read_text(encoding="utf-8")
    scratch = T / "scratch.toml"
    for label, text in (("backfill_step_proof.throwaway_config", backfill_step_proof.throwaway_config(live, T / "scratch", HOME_STORE)),
                        ("compare_pair_reads.scratch_config", compare_pair_reads.scratch_config(live, T / "scratch"))):
        scratch.write_text(text, encoding="utf-8")
        rc, _took, err = save(scratch, newer)
        check(f"a save under the config of {label} leaves the live rows alone", rc == 0 and said(err) == [] and rows() == kept, (rc, err, rows()))
        record(HOME_STORE, HOME_RECORD)

    # ---------------------------------------------------------------- a failed mirror is written down
    def access_lines(state):
        return [json.loads(x) for f in sorted((state / "access").glob("*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]

    unlisted = T / "unlisted.toml"
    unlisted.write_text(CONFIG.read_text(encoding="utf-8") + '[behind_frontdoor]\nboard_name = "unlisted"\n', encoding="utf-8")
    before = len(access_lines(T / "home-state"))
    save(unlisted, with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}}))
    got = [r for r in access_lines(T / "home-state")[before:] if r["event"] == "registry_agents_mirror"]
    check("a failed mirror leaves a line in the access log", [(r["outcome"], r["board"]) for r in got] == [("error", "unlisted")] and PASSWORD not in json.dumps(got), got)
    record(HOME_STORE, HOME_RECORD)

    # ---------------------------------------------------------------- a save never depends on the database
    def harmless(what, config, lines, word=""):
        rc, took, err = save(config, added)
        check(f"{what}: the record is saved, the save is bounded, {lines} log line(s)", rc == 0 and 0 <= took < 4.5 and "beta-new" in stored(HOME_STORE)[BETA]["agents"]
              and len(said(err)) == lines and all(word in x for x in said(err)) and PASSWORD not in err and rows() == kept, (rc, took, err, rows()))
        record(HOME_STORE, HOME_RECORD)

    broken = T / "broken.toml"
    text = CONFIG.read_text(encoding="utf-8")
    broken.write_text(text.replace(f'host = "{SOCK}"', f'host = "{T / "no-socket"}"'), encoding="utf-8")
    harmless("a database that is unreachable", broken, 1, "failed (OperationalError)")
    with socket.socket() as stall:          # accepts the connection and never answers
        stall.bind(("127.0.0.1", 0)); stall.listen(8)
        broken.write_text(text.replace(f'host = "{SOCK}"', 'host = "127.0.0.1"').replace(f"port = {PORT}", f"port = {stall.getsockname()[1]}"), encoding="utf-8")
        harmless("a database that never answers", broken, 1, "failed (")
    with admin("registry") as c, c.transaction():
        c.execute("SELECT 1 FROM registry_state WHERE id = 1 FOR UPDATE")
        harmless("a database whose lock is held", CONFIG, 1, "failed (")
    broken.write_text(text.split("[registry_database]")[0] + "[frontdoor]\n", encoding="utf-8")
    harmless("no [registry_database] table", broken, 0)
    broken.write_text(text.replace("[frontdoor]\n", ""), encoding="utf-8")
    harmless("a config that names no board", broken, 1, "names no board")
    broken.write_text(text + '[behind_frontdoor]\nboard_name = "unlisted"\n', encoding="utf-8")
    harmless("a board with no `boards` row", broken, 1, "no row in `boards`")

    # ---------------------------------------------------------------- the publish of the roster reads the table
    PUBLISH = ("import sys\nfrom stackshot.projects import project_registry as pr\nfrom stackshot.registry import agents\n"
               "for n in range(int(sys.argv[1])):\n    pr._roster_sync()\n    if agents._reader: agents._reader.join(30)\n")

    def publish(config, passes):
        """The log lines of `passes` publishes, the access-log lines they added and the agents the published roster lists for the board."""
        before = len(access_lines(T / "home-state"))
        done = subprocess.run([sys.executable, "-c", PUBLISH, str(passes)], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}, timeout=120, stdin=subprocess.DEVNULL)
        check("the publish passes run", done.returncode == 0, done.stderr[-600:])
        got = [(r["outcome"], r["reason"]) for r in access_lines(T / "home-state")[before:] if r["event"] == "registry_agents_check"]
        doc = json.loads((T / "home-state" / "roster.json").read_text(encoding="utf-8"))
        return said(done.stderr), got, sorted(n for n, a in doc["agents"].items() if a["board"] == doc["board"])

    save(CONFIG, HOME_RECORD)
    mine = ["alpha-builder", "alpha-main", "beta-helper"]
    lines, got, listed = publish(CONFIG, 3)
    check("a table that agrees with the record says nothing", (lines, got, listed) == ([], [], mine), (lines, got, listed))
    with admin("registry") as c:
        c.execute("DELETE FROM agents WHERE name = 'beta-helper'")
        c.execute("INSERT INTO agents (name, board, project) VALUES ('stale-ghost', 'main', %s)", (BETA,))
    lines, got, listed = publish(CONFIG, 1)
    check("one pass that finds a difference is not written down yet", (lines, got) == ([], []), (lines, got))
    lines, got, listed = publish(CONFIG, 3)
    table = sorted([*mine, "stale-ghost"])
    check("a difference two passes find is one line, the table answers and a recorded agent with no row stays", len(lines) == 1 and "beta-helper: record main/" in lines[0] and "table no row" in lines[0]
          and "stale-ghost: record does not list it" in lines[0] and got == [("refused", "differs")] and listed == table, (lines, got, listed))
    broken.write_text(text.replace(f'host = "{SOCK}"', f'host = "{T / "no-socket"}"'), encoding="utf-8")
    lines, got, listed = publish(broken, 3)
    check("an unreadable table is one line, and its last copy answers", len(lines) == 1 and "not read (OperationalError)" in lines[0] and got == [("error", "failed")]
          and listed == table and PASSWORD not in lines[0], (lines, got, listed))
    copy_file = T / "home-state" / "registry-agents.json"
    copy = json.loads(copy_file.read_text(encoding="utf-8"))
    copy_file.write_text(json.dumps({**copy, "saved_at": copy["saved_at"] - 4 * 86400}), encoding="utf-8")
    lines, got, listed = publish(broken, 1)
    check("a copy older than the maximum age is not used: the record answers", listed == mine, (lines, listed))
    copy_file.write_text(json.dumps(copy), encoding="utf-8")
    broken.write_text(text.split("[registry_database]")[0] + "[frontdoor]\n", encoding="utf-8")
    lines, got, listed = publish(broken, 3)
    check("with no [registry_database] table nothing is read, and the record answers", (lines, got, listed) == ([], [], mine), (lines, got, listed))

    # ---------------------------------------------------------------- a save and the copy
    BUILT = ("import json\nfrom stackshot.anchors import anchors\nfrom stackshot.projects import project_registry as pr\n"
             "ros = pr.roster_build(others={}, renames={})\nroles = anchors.file_roles(None, None, {}, ros)\n"
             "print(json.dumps([{n: [m.id for m in e.projects] for n, e in ros.entries.items()}, {n: r['project'] for n, r in roles.items()}]))\n")

    def built():
        """({agent: project ids} of the roster, {agent: project key} of roles.json) as the next publish would build them."""
        done = subprocess.run([sys.executable, "-c", BUILT], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(CONFIG), "PYTHONPATH": STACK}, timeout=120, stdin=subprocess.DEVNULL)
        check("the roster and roles are built", done.returncode == 0, done.stderr[-600:])
        return json.loads(done.stdout.splitlines()[-1])

    save(CONFIG, with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}}))
    save(CONFIG, HOME_RECORD)                       # a save that changes nothing writes nothing, so the rows are repaired through one that does
    ros, roles = built()
    check("a save that writes the rows is read at once", sorted(roles) == mine and ros["beta-helper"] == [BETA], (ros, roles))
    keys = dict(roles)
    with admin("registry") as c:
        c.execute("UPDATE agents SET project = %s WHERE name = 'beta-helper'", (ALPHA,))
    publish(CONFIG, 1)
    ros, roles = built()
    check("the roster and roles take an agent's project from the table", ros["beta-helper"] == [ALPHA] and roles["beta-helper"] == keys["alpha-main"], (ros, roles))
    with admin("registry") as c:
        c.execute("DELETE FROM agents WHERE name = 'beta-helper'")
    publish(CONFIG, 1)
    ros, roles = built()
    check("a recorded agent whose row is lost keeps the record's answer in both", ros.get("beta-helper") == [BETA] and roles.get("beta-helper") == keys["beta-helper"], (ros, roles))
    with admin("registry") as c:
        c.execute("INSERT INTO agents (name, board, project) VALUES ('beta-helper', 'elsewhere', NULL)")
    publish(CONFIG, 1)
    ros, roles = built()
    check("an agent the table places on another board is not on this one", "beta-helper" not in ros and "beta-helper" not in roles, (ros, roles))

    added = with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "beta-new": {}})
    broken.write_text(text.replace(f'host = "{SOCK}"', f'host = "{T / "no-socket"}"'), encoding="utf-8")
    save(broken, added)
    lines, got, listed = publish(broken, 1)
    check("after a save that could not write the rows the record answers", listed == sorted([*mine, "beta-new"]), (lines, listed))
    lines, got, listed = publish(CONFIG, 1)
    check("and goes on answering while the table differs", listed == sorted([*mine, "beta-new"]), (lines, listed))
    with admin("registry") as c:
        c.execute("UPDATE agents SET board = 'main', project = %s WHERE name = 'beta-helper'", (BETA,))
        c.execute("INSERT INTO agents (name, board, project) VALUES ('beta-new', 'main', %s)", (BETA,))
    publish(CONFIG, 1)
    check("until a publish finds them the same", "behind" not in json.loads(copy_file.read_text(encoding="utf-8")), copy_file.read_text(encoding="utf-8"))
    with admin("registry") as c:
        c.execute("DELETE FROM agents WHERE board = 'main'")
    lines, got, listed = publish(CONFIG, 1)
    check("a board with no row in the table keeps the record's agents", listed == sorted([*mine, "beta-new"]), (lines, listed))

    # ---------------------------------------------------------------- a project-less agent
    broken.write_text(text.replace(f'host = "{SOCK}"', f'host = "{T / "no-socket"}"'), encoding="utf-8")
    save(CONFIG, HOME_RECORD); run("--apply")
    before = rows()
    rc, out, err = run("--add", "loose-one", "--board", "main")
    check("--add without --apply writes nothing", rc == 0 and "dry run" in out and rows() == before, (rc, out, err))
    for label, name, on, want in (("a name a record lists", "Beta-Helper", "main", "a record lists"), ("a board with no `boards` row", "loose-one", "nowhere", "no row in `boards`"),
                                  ("a padded name", " loose", "main", "no agent name")):
        rc, out, err = run("--add", name, "--board", on, "--apply")
        check(f"--add refuses {label}", rc == 1 and want in err and rows() == before, (rc, out, err))
    rc, out, err = run("--add", "loose-one", "--board", "main", "--apply")
    loose_row = ("loose-one", "main", None)
    check("--add --apply writes the row with no project", rc == 0 and rows() == sorted([*before, loose_row]), (rc, out, err, rows()))
    rc, out, err = run("--add", "Loose-One", "--board", "dev", "--apply")
    check("--add refuses a name that has a row", rc == 1 and "already has a row" in err, (rc, err))
    rc, out, err = run("--remove", "alpha-main", "--apply")
    check("--remove refuses the row of an agent on a project", rc == 1 and "no project-less row" in err and ("alpha-main", "main", ALPHA) in rows(), (rc, err))

    lines, got, listed = publish(CONFIG, 3)
    check("the publish after a read lists the project-less agent, and it is no difference", (lines, got) == ([], []) and listed == sorted([*mine, "loose-one"]), (lines, got, listed))
    entry = json.loads((T / "home-state" / "roster.json").read_text(encoding="utf-8"))["agents"]["loose-one"]
    check("it is a background agent on no project", (entry["front"], entry["kind"], entry["projects"]) == (False, "project", []), entry)
    lines, got, listed = publish(broken, 3)
    check("a failed read leaves the project-less agent listed", "loose-one" in listed, (lines, got, listed))

    rc, took, err = save(CONFIG, with_agents(HOME_RECORD, BETA, {"beta-helper": {}, "Loose-One": {}}))
    check("a record save keeps the row, one that lists its name too", rc == 0 and loose_row in rows() and not any(r[0] == "Loose-One" for r in rows()) and "project-less row" in err, (rc, err, rows()))
    rc, out, err = run("--apply")
    check("so does the backfill", rc == 0 and "a project-less row holds the name: Loose-One" in out and loose_row in rows(), (rc, out, err, rows()))
    save(CONFIG, HOME_RECORD)
    rc, out, err = run("--apply")
    check("and the backfill of a record that does not list it", rc == 0 and "applied: 0 inserted, 0 updated, 0 deleted" in out and loose_row in rows(), (rc, out, err, rows()))

    rc, out, err = run("--remove", "loose-one", "--apply")
    lines, got, listed = publish(CONFIG, 3)
    check("--remove deletes the row and the publish after a read drops the agent", rc == 0 and loose_row not in rows() and listed == mine, (rc, err, lines, listed))

    run("--add", "loose-two", "--board", "dev", "--apply")
    publish(CONFIG, 1)
    def list_on_beta(name):
        return subprocess.run([sys.executable, "-m", "stackshot.tools.project", "--board", str(CONFIG), "--json", "agent-add", BETA, name, "--back", "--mandate", "helps"], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(CONFIG), "PYTHONPATH": STACK}, timeout=300, stdin=subprocess.DEVNULL)
    done = list_on_beta("Loose-Two")
    check("agent-add refuses an agent that another board holds with no project", done.returncode != 0 and "an agent of the board dev with no project" in done.stdout + done.stderr
          and "Loose-Two" not in stored(HOME_STORE)[BETA]["agents"], (done.returncode, done.stdout, done.stderr))
    run("--remove", "loose-two", "--apply")
    publish(CONFIG, 1)
    done = list_on_beta("Loose-Two")
    check("and lists it once that row is gone", done.returncode == 0 and ("Loose-Two", "main", BETA) in rows(), (done.returncode, done.stdout, done.stderr, rows()))
    save(CONFIG, HOME_RECORD)

    # ---------------------------------------------------------------- the reader's four faults, one process each
    READER = """import json, os, pathlib, socket, sys, threading, time
from stackshot.registry import agents
T = pathlib.Path(sys.argv[2])
def pass_(read, record=T / "absent.json"):
    t = agents.check(record, read)
    t.join(30)
    return t.is_alive()
"""

    def reader(config, body):
        """(the access-log lines `body` added, what it printed last) from a process of its own under `config`."""
        before = len(access_lines(T / "home-state"))
        done = subprocess.run([sys.executable, "-c", READER + body, "-", str(T)], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK}, timeout=120, stdin=subprocess.DEVNULL)
        check("the reader's process runs", done.returncode == 0, done.stderr[-900:])
        got = [r["reason"] for r in access_lines(T / "home-state")[before:] if r["event"] == "registry_agents_check"]
        return got, done.stdout.strip()

    got, _out = reader(CONFIG, """
def bad(f): raise ValueError("unreadable")
def empty(f): return {}
for read in (empty, empty, bad, empty, empty, bad, bad, bad, empty):
    pass_(read)
""")
    check("a failed read between two passes does not write a difference down again", got == ["differs", "failed"], got)

    got, out = reader(CONFIG, """
made = threading.Thread.__init__
def slow(self, *a, **k):
    time.sleep(0.3 if k.get("name") == "registry-agents-check" else 0)
    made(self, *a, **k)
gate = threading.Event()
def held(f): gate.wait(20); return {}
callers, started = [], []
callers = [threading.Thread(target=lambda: started.append(agents.check(T / "absent.json", held))) for _ in range(4)]
threading.Thread.__init__ = slow
for c in callers: c.start()
for c in callers: c.join(30)
gate.set()
print(sum(t is not None for t in started), len(started))
""")
    check("four publishes at once start one reader", out == "1 4", out)

    bare = T / "bare.toml"
    bare.write_text(text + '[behind_frontdoor]\nboard_name = "bare"\n', encoding="utf-8")
    got, _out = reader(bare, """
def read(f): return json.loads(f.read_text())
pass_(read); pass_(read); pass_(read)
""")
    check("a board with no record file and no rows says nothing", got == [], got)

    # a server that answers the sign-in and then stops: a relay that drops everything the server says once a query names the table
    RELAY = T / "relay"; RELAY.mkdir()
    stalls = T / "stalls.toml"
    stalls.write_text(text.replace(f'host = "{SOCK}"', f'host = "{RELAY}"'), encoding="utf-8")
    got, out = reader(stalls, f"""
server = socket.socket(socket.AF_UNIX)
server.bind({str(RELAY / f".s.PGSQL.{PORT}")!r}); server.listen(8)
def relay(client):
    up = socket.socket(socket.AF_UNIX); up.connect({str(SOCK / f".s.PGSQL.{PORT}")!r})
    mute = threading.Event()
    def pipe(a, b, asks):
        try:
            while data := a.recv(65536):
                if asks and b"agents" in data: mute.set()
                if asks or not mute.is_set(): b.sendall(data)
        except OSError:
            pass
    threading.Thread(target=pipe, args=(up, client, False), daemon=True).start()
    pipe(client, up, True)
def serve():
    while True:
        threading.Thread(target=relay, args=(server.accept()[0],), daemon=True).start()
threading.Thread(target=serve, daemon=True).start()
agents.READ_SECONDS = 1.0
def empty(f): return {{}}
print(pass_(empty), pass_(empty))
""")
    check("a connection the server stopped answering on is cut, and the next publish reads again", out == "False False" and got == ["failed"], (got, out))
    (RELAY / f".s.PGSQL.{PORT}").unlink()

    # ---------------------------------------------------------------- 0007: role, keeper flag and kept pages on the row
    def facts(): return {r[0]: r[1:] for r in sql("SELECT name, role, keeper, keeper_pages FROM agents")}
    record(HOME_STORE, HOME_RECORD); record(dev_store, DEV_RECORD)
    run("--apply")
    rc, out, err = run()
    check("at schema 6 the backfill says the columns are missing and writes no fact", rc == 0 and "migration 0007" in out and "insert 0, update 0, delete 0, changed cells 0, refusals 0" in out, (rc, out, err))
    prov = provision("--through", "7")
    check("0007 applies, and no row has a written fact", prov.returncode == 0 and schema() == 7 and list(facts().values()) == [(None, None, [])] * len(facts()), (prov.stderr[-300:], facts()))
    check("a role that is none of the three is refused", isinstance(refused("UPDATE agents SET role = 'boss', keeper = false WHERE name = 'alpha-main'"), psycopg.errors.CheckViolation))
    check("a role or a page on a row with no written flag is refused", isinstance(refused("UPDATE agents SET role = 'front' WHERE name = 'alpha-main'"), psycopg.errors.CheckViolation)
          and isinstance(refused("UPDATE agents SET keeper_pages = '{projects/alpha/notes}' WHERE name = 'alpha-main'"), psycopg.errors.CheckViolation))
    check("an earlier release's insert still passes", refused(ins + "('old-style', 'main', NULL)") is None)
    rc, out, err = run()
    check("the dry run lists the facts, changes no cell and writes nothing", rc == 0 and "facts alpha-main: role front, keeper yes, pages none" in out and "agent facts to write 5" in out
          and "changed cells 0" in out and list(facts().values()) == [(None, None, [])] * len(facts()), (rc, out, err))
    rc, out, err = run("--apply")
    written = {"alpha-main": ("front", True, []), "alpha-builder": ("builder", False, []), "beta-helper": (None, False, []), "dev-main": ("front", False, []), "dev-lead": ("lead", False, [])}
    check("--apply writes each listed agent's facts", rc == 0 and "facts of 5 written" in out and facts() == written, (rc, out, err, facts()))
    rc, out, err = run()
    check("and has nothing left to write", rc == 0 and "agent facts to write 0" in out, (rc, out, err))

    notes, plan_page = "projects/alpha/notes", "projects/alpha/plan"
    swapped = with_agents(HOME_RECORD, ALPHA, {"alpha-main": {"role": "front"}, "alpha-builder": {"role": "lead", "keeper": True}}, page_keepers={notes: "alpha-builder", plan_page: ""})
    rc, _took, err = save(CONFIG, swapped)
    after = {**written, "alpha-main": ("front", False, []), "alpha-builder": ("lead", True, [notes])}
    check("a save writes a changed role, flag and page", rc == 0 and said(err) == [] and facts() == after, (rc, err, facts()))
    moved = with_agents(swapped, ALPHA, swapped[ALPHA]["agents"], page_keepers={notes: "alpha-main"})
    rc, _took, err = save(CONFIG, moved)
    check("and moves a page from one row to the other", rc == 0 and said(err) == [] and (facts()["alpha-builder"][2], facts()["alpha-main"][2]) == ([], [notes]), (rc, err, facts()))
    save(CONFIG, swapped)

    FACTS = ("import json\nfrom stackshot.projects import project_registry as pr\n"
             "ros = pr.roster_build(others={}, renames={})\n"
             f"reg = pr.apply({{k: {{}} for k in ('projects/alpha', {notes!r}, {plan_page!r})}})\n"
             "print(json.dumps([{n: [e.front, sorted({r for m in e.projects for r in m.roles})] for n, e in ros.entries.items() if n.startswith('alpha-')},\n"
             f"                  [reg[k].get('session', '') for k in ({notes!r}, {plan_page!r})]]))\n")

    def read_facts():
        done = subprocess.run([sys.executable, "-c", FACTS], capture_output=True, text=True, cwd=STACK,
                              env={**ENV, "STACKSHOT_CONFIG": str(CONFIG), "PYTHONPATH": STACK}, timeout=120, stdin=subprocess.DEVNULL)
        check("the roster and the registry are read", done.returncode == 0, done.stderr[-600:])
        return json.loads(done.stdout.splitlines()[-1])

    publish(CONFIG, 1)
    recorded = [{"alpha-main": [True, []], "alpha-builder": [False, ["keeper", "lead"]]}, ["alpha-builder", "alpha-builder"]]      # the handed-back page inherits the project keeper
    check("an agreeing table reads as the record does", read_facts() == recorded, read_facts())
    with admin("registry") as c:
        c.execute("UPDATE agents SET role = 'builder', keeper = true, keeper_pages = %s WHERE name = 'alpha-main'", ([notes, plan_page],))
        c.execute("UPDATE agents SET role = 'front', keeper = false, keeper_pages = '{}' WHERE name = 'alpha-builder'")
    lines, got, _listed = publish(CONFIG, 3)
    check("a fact that differs is one line", len(lines) == 1 and "alpha-builder: record role lead, keeper yes" in lines[0] and got == [("refused", "differs")], (lines, got))
    held = [{"alpha-main": [False, ["builder", "keeper"]], "alpha-builder": [True, []]}, ["alpha-main", "alpha-main"]]
    check("the roster takes role, front and keeper from the table, and the registry the kept pages", read_facts() == held, read_facts())
    copy = json.loads(copy_file.read_text(encoding="utf-8"))
    copy_file.write_text(json.dumps({**copy, "behind": 1}), encoding="utf-8")
    check("a copy marked behind leaves them to the record", read_facts() == recorded, read_facts())
    copy_file.write_text(json.dumps(copy), encoding="utf-8")
    with admin("registry") as c:
        c.execute("UPDATE agents SET role = NULL, keeper = NULL, keeper_pages = '{}' WHERE board = 'main'")
    publish(CONFIG, 1)
    check("and so does a row no writer has written", read_facts() == recorded, read_facts())
    record(HOME_STORE, HOME_RECORD)
    run("--apply")

    # ---------------------------------------------------------------- 0008: front or back on the row, one front on a personal board
    def sides(): return dict(sql("SELECT name, side FROM agents"))
    def front(name, on=True): return f"UPDATE agents SET role = '{'front' if on else 'back'}', keeper = false WHERE name = '{name}'".replace("'back'", "'builder'")
    check("the rows the personal board starts from: one front", sql("SELECT name FROM agents WHERE board = 'main' AND role = 'front'") == [("alpha-main",)])
    with admin("registry") as c:
        c.execute(front("beta-helper"))
    prov = provision("--through", "8")
    check("0008 stops whole on a personal board with two fronts", prov.returncode != 0 and "one front" in prov.stderr and schema() == 7
          and sql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'agents' AND column_name = 'side'") == [(0,)], (prov.stdout, prov.stderr[-300:]))
    with admin("registry") as c:
        c.execute("UPDATE agents SET role = NULL, keeper = NULL WHERE name = 'beta-helper'")
        c.execute("UPDATE registry_state SET schema_version = 9 WHERE id = 1")      # as if a higher-numbered migration had applied first
    prov = provision("--through", "8")
    check("0008 does not lower a higher schema version", prov.returncode == 0 and schema() == 9, (schema(), prov.stderr[-300:]))
    with admin("registry") as c:
        c.execute("UPDATE registry_state SET schema_version = 8 WHERE id = 1")
    check("0008 applies, and each row says front or back by its role", prov.returncode == 0 and schema() == 8
          and {n for n, v in sides().items() if v == "front"} == {n for n, f in facts().items() if f[0] == "front"} and set(sides().values()) == {"front", "back"}, (prov.stderr[-300:], sides()))
    why = refused(front("alpha-builder") + "; SET CONSTRAINTS ALL IMMEDIATE")
    check("a second front on a personal board is refused", isinstance(why, psycopg.errors.UniqueViolation) and "one front: main would have alpha-builder, alpha-main" in str(why), why)
    why = refused("INSERT INTO agents (name, board, project, role, keeper) VALUES ('second', 'main', NULL, 'front', false); SET CONSTRAINTS ALL IMMEDIATE")
    check("and so is a new row that is one", isinstance(why, psycopg.errors.UniqueViolation), why)
    check("one transaction moves the front from one agent to another", refused(front("alpha-builder") + "; " + front("alpha-main", False) + "; SET CONSTRAINTS ALL IMMEDIATE") is None)
    check("a shared board may have two", refused(front("dev-lead") + "; SET CONSTRAINTS ALL IMMEDIATE") is None)
    # a board's members carry its kind, so their links go first
    why = refused(front("dev-lead") + "; DELETE FROM member_boards WHERE board = 'dev'; UPDATE boards SET kind = 'personal' WHERE name = 'dev'; SET CONSTRAINTS ALL IMMEDIATE")
    check("a board with two does not turn personal", isinstance(why, psycopg.errors.UniqueViolation), why)

    # ---------------------------------------------------------------- the documented way back
    part = (pathlib.Path(STACK) / "docs/front-door/130-the-registry-database.md").read_text(encoding="utf-8")
    def documented(head):
        block = part.split(head, 1)[1].split("\n**", 1)[0]      # up to the next part's bold opening
        return "".join(x.split("```", 1)[0] for x in block.split("```sql\n")[1:]) or "SELECT 1"      # every block of the part, in the page's order
    prov = provision("--through", "9")
    check("0009 applies on top, for the way back to start from it", prov.returncode == 0 and schema() == 9, (schema(), prov.stderr[-300:]))
    with as_registry() as c:
        c.execute(documented("**Front or back, and one front.**"))
    check("with 0009 applied the documented SQL drops the jobs record first", sql("SELECT to_regclass('public.jobs') IS NULL AND to_regclass('public.job_machines') IS NULL") == [(True,)]
          and sql("SELECT count(*) FROM schema_migrations WHERE version = 9") == [(0,)])
    check("the documented SQL takes the database back to schema 7", schema() == 7 and sql("SELECT count(*) FROM schema_migrations WHERE version = 8") == [(0,)]
          and sql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'agents' AND column_name = 'side'") == [(0,)]
          and sql("SELECT count(*) FROM pg_proc WHERE proname = 'agents_one_front'") == [(0,)])
    with as_registry() as c:
        c.execute(documented("**Role, keeper flag and kept pages.**"))
    check("the documented SQL takes the database back to schema 6", schema() == 6 and sql("SELECT count(*) FROM schema_migrations WHERE version = 7") == [(0,)]
          and sql("SELECT count(*) FROM information_schema.columns WHERE table_name = 'agents' AND column_name IN ('role', 'keeper', 'keeper_pages')") == [(0,)])
    with as_registry() as c:
        c.execute(documented("**The projects table.**"))
    check("the documented SQL takes the database back to schema 5", sql("SELECT to_regclass('public.projects') IS NULL, schema_version FROM registry_state") == [(True, 5)]
          and sql("SELECT count(*) FROM schema_migrations WHERE version = 6") == [(0,)])
    with as_registry() as c:
        c.execute(documented("**The agents table.**"))
    check("the documented SQL takes the database back to schema 4", sql("SELECT to_regclass('public.agents') IS NULL, schema_version FROM registry_state") == [(True, 4)]
          and sql("SELECT count(*) FROM schema_migrations WHERE version = 5") == [(0,)])
    prov = provision("--through", "5")
    check("and --migrate applies 0005 again", prov.returncode == 0 and sql("SELECT schema_version FROM registry_state") == [(5,)] and rows() == [], (prov.stdout, prov.stderr[-300:]))
except SystemExit:
    raise
except Exception as e:      # noqa: BLE001
    import traceback
    traceback.print_exc()
    check("the scenario ran to its end", False, repr(e))
finally:
    if started:
        pg_ctl("-m", "immediate", "stop")
    shutil.rmtree(T, ignore_errors=True)
finish()
