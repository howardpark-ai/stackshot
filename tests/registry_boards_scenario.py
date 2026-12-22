"""Scenario test for the registry's boards and roles (stage 8: stackshot/registry/migrations/0003 and 0004, registry/store.py, registry/reader.py, tools/registry_boards_backfill.py, registry/exchange.py).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: the two-step migration (0003 adds `boards` and the nullable kind and role; 0004 refuses to run on a link with no kind and on a board `boards` does not hold, and says to run the backfill); the backfill's dry run (a board with
no config is `unmapped`, a personal board with two users and a user with no personal board are counted, no address and no password in the table, nothing written) and its --apply (refused unless the summary is all zeros, refused below schema 3,
then one transaction that fills `boards` and every link's kind and role: the first listed user of a shared board is its owner); then the constraints of 0004 (a second user on a personal board, a second personal board for a user,
a personal member that is no owner, a shared board with members and no owner at the commit, a board name `boards` does not hold in a link and in an address, are each refused; delete-all-then-insert in one transaction passes);
the Writer (a round trip keeps kinds and roles, a new member is a member, a new board's first listed member is its owner, the owner's removal from a shared board with other members and a second user on a personal board raise `RuleRefused`
with plain text, a board row is never deleted, a write on a database not backfilled yet and one below schema 3 work); the import and its comparison with the files stay clean and keep the roles; the reader gives kind and role and the same members
as before; the kind check warns on a difference and says nothing otherwise.

    tests/run-suite registry_boards       -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import contextlib, glob, io, json, os, pathlib, shutil, socket, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": registry boards scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry boards scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry boards scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regboards-", short=True))
DATA, SOCK, STATE = T / "data", T / "sock", T / "state"; SOCK.mkdir()
REG, BOARDS = T / "reg", T / "boards"; REG.mkdir(); BOARDS.mkdir()
MEMBERS, ADDRESSES = REG / "members.json", REG / "board-addresses.json"
CONFIG = T / "stackshot.toml"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regboards", "throwaway", "credential", "0123456789"])
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n\n[board_create]\nboards_dir = "{BOARDS}"\n\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n', encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()

from stackshot.core import config as cfgmod
from stackshot.registry import connect as rconn, db as rdb, exchange, reader as rreader, store
from stackshot.tools import registry_boards_backfill as bf

def board_config(name, kind):
    (BOARDS / name).mkdir(exist_ok=True)
    (BOARDS / name / "stackshot.toml").write_text(f'[board]\nkind = "{kind}"\n', encoding="utf-8")

def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def sql(q, *args):
    with admin("registry") as c:
        return c.execute(q, args).fetchall()
def version(): return sql("SELECT schema_version FROM registry_state")[0][0]
def kinds_roles():
    return sql("SELECT m.name, mb.board, mb.kind, mb.role FROM member_boards mb JOIN members m ON m.id = mb.member_id ORDER BY m.ord, mb.ord")
def refused(q):
    """The error the statements raise when they are run in one transaction and its deferred checks are made (SET CONSTRAINTS ALL IMMEDIATE), None when they pass. Nothing is kept: the transaction is rolled back."""
    c = psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres")
    try:
        for stmt in q if isinstance(q, list) else [q]:
            c.execute(stmt)
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    except psycopg.Error as e:
        return e
    finally:
        c.rollback(); c.close()
    return None

def run_backfill(*argv):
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

started = False
try:
    init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
    check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
    if init.returncode != 0: finish()
    (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
    st = pg_ctl("-l", str(T / "pg.log"), "-o", OPTS, "start"); started = st.returncode == 0
    check("the throwaway cluster starts", started, st.stderr[-300:])
    if not started: finish()

    # ---------------------------------------------------------------- the database as the live one is: schema 2, links with no kind
    prov = provision("--through", "2")
    check("--migrate --through 2 applies the first two migrations and stops", prov.returncode == 0 and "1, 2" in prov.stdout and "3" not in prov.stdout.split("migrations applied:")[-1] and version() == 2, (prov.stdout, prov.stderr[-300:]))
    with admin("registry") as c:
        c.execute("INSERT INTO members (name, ord) VALUES ('Ada', 0), ('Bea', 1), ('ada@example.invalid', 2)")
        ids = {n: i for i, n in c.execute("SELECT id, name FROM members").fetchall()}
        for who, board, ord_ in (("Ada", "main", 0), ("Ada", "dev", 1), ("Ada", "solo", 2), ("Bea", "dev", 0), ("Bea", "bea-home", 1), ("ada@example.invalid", "main", 0)):
            c.execute("INSERT INTO member_boards (member_id, board, ord) VALUES (%s, %s, %s)", (ids[who], board, ord_))
        c.execute("INSERT INTO member_emails (member_id, email, ord) VALUES (%s, 'ada@example.invalid', 0)", (ids["Ada"],))
        c.execute("INSERT INTO board_addresses (board, address) VALUES ('dev', 'dev-room'), ('ghost', 'ghost-room')")
        c.execute("UPDATE registry_state SET loaded = true")
    board_config("dev", "shared"); board_config("bea-home", "personal")
    pairs_now = {"Ada": {"boards": ["main", "dev", "solo"]}, "Bea": {"boards": ["dev", "bea-home"]}, "ada@example.invalid": {"boards": ["main"]}}

    with admin("registry") as c:        # the writer below schema 3 works as it did
        with c.transaction(force_rollback=True):
            store.Writer(c, 2).put_members(list(pairs_now.items()))
            check("a writer on a database below schema 3 writes the members as it did", len(c.execute("SELECT 1 FROM member_boards").fetchall()) == 6)

    # ---------------------------------------------------------------- the backfill's dry run, before 0003 and with boards that have no config
    rc, out, err = run_backfill()
    check("the dry run works below schema 3, exits 0 and says it wrote nothing", rc == 0 and "dry run: nothing was written" in out, (rc, out, err))
    check("a board with no config is unmapped (solo, ghost) and the summary says so", "unmapped 2," in out and "solo" in out and "ghost" in out.split("unmapped boards")[-1], out)
    check("a user with no personal board is counted (Ada, and the address-named member by position)", "users with other than one personal board 2" in out and "member#2" in out, out)
    check("no address and no password is in the table", "ada@example.invalid" not in out and "dev-room" not in out and PASSWORD not in out + err, out)
    check("the shared board's first listed user is its owner, the personal board's user is its owner", "Ada (owner), Bea (member)" in out and "Bea (owner)" in out, out)
    rc, out, err = run_backfill("--apply")
    check("--apply below schema 3 is refused and writes nothing", rc == 1 and "schema 3" in err and version() == 2, (rc, err))

    prov = provision("--through", "3")
    check("--migrate --through 3 applies 0003 only", prov.returncode == 0 and version() == 3, (prov.stdout, prov.stderr[-300:]))
    check("0003 leaves every existing link with no kind and the role member, and an empty boards table", sql("SELECT count(*) FROM member_boards WHERE kind IS NOT NULL")[0][0] == 0 and sql("SELECT count(*) FROM boards")[0][0] == 0)

    rc, out, err = run_backfill("--apply")
    check("--apply with unmapped boards is refused, naming them, and writes nothing", rc == 1 and "refused" in err and "unmapped boards" in out and sql("SELECT count(*) FROM boards")[0][0] == 0
          and sql("SELECT count(*) FROM member_boards WHERE kind IS NOT NULL")[0][0] == 0, (rc, out, err))
    prov = provision()
    check("0004 does not run on links with no kind and leaves the database at schema 3", prov.returncode != 0 and version() == 3 and PASSWORD not in prov.stdout + prov.stderr, (prov.returncode, prov.stderr[-400:]))
    try:
        with admin("registry") as c:
            rdb.apply_migrations(c)
        said = ""
    except psycopg.Error as e:
        said = str(e)
    check("and its refusal says to run the backfill", "registry_boards_backfill" in said and version() == 3, said)

    with admin("registry") as c:        # a write between 0003 and the backfill (links with no kind) works and records no kind
        with c.transaction(force_rollback=True):
            store.Writer(c, 3, kinds=lambda: {"bea-home": "personal"}).put_members(list(pairs_now.items()))
            got = c.execute("SELECT kind, role FROM member_boards").fetchall()
            check("a writer between 0003 and the backfill gives no link a kind or an ownership and adds no board row",
                  got == [(None, "member")] * 6 and c.execute("SELECT count(*) FROM boards").fetchone()[0] == 0, got)

    # ---------------------------------------------------------------- the backfill, clean
    board_config("solo", "personal"); board_config("ghost", "shared")
    rc, out, err = run_backfill()
    check("with a config for each board the summary is all zeros", rc == 0 and "unmapped 0, personal boards with other than one user 0, users with other than one personal board 1" in out, out)
    # users: Ada has solo, Bea has bea-home, the address-named member has none: K = 1 still refuses
    rc, out, err = run_backfill("--apply")
    check("--apply with a user that has no personal board is refused", rc == 1 and sql("SELECT count(*) FROM boards")[0][0] == 0, (rc, out, err))
    with admin("registry") as c:
        c.execute("DELETE FROM members WHERE name = 'ada@example.invalid'")        # the one user with no personal board goes
    rc, out, err = run_backfill()
    check("the dry run is now all zeros", rc == 0 and "unmapped 0, personal boards with other than one user 0, users with other than one personal board 0" in out, out)
    before = sql("SELECT * FROM member_boards ORDER BY 1, 2")
    rc, out, err = run_backfill("--apply")
    check("--apply writes the boards and every link's kind and role", rc == 0 and "applied" in out and PASSWORD not in out + err, (rc, out, err))
    check("the boards table holds each name with its kind", dict(sql("SELECT name, kind FROM boards")) == {"main": "shared", "dev": "shared", "solo": "personal", "bea-home": "personal", "ghost": "shared"}, sql("SELECT * FROM boards"))
    check("the first listed user of a shared board is its owner, a personal board's user is its owner, the rest are members",
          kinds_roles() == [("Ada", "main", "shared", "owner"), ("Ada", "dev", "shared", "owner"), ("Ada", "solo", "personal", "owner"), ("Bea", "dev", "shared", "member"), ("Bea", "bea-home", "personal", "owner")], kinds_roles())
    rc, out, err = run_backfill("--apply")
    check("a second --apply changes nothing", rc == 0 and sql("SELECT count(*) FROM boards")[0][0] == 5 and kinds_roles()[0] == ("Ada", "main", "shared", "owner"), (rc, out, err))

    # ---------------------------------------------------------------- 0004
    prov = provision("--through", "4")
    check("0004 applies after the backfill and the schema is 4", prov.returncode == 0 and version() == 4, (prov.stdout, prov.stderr[-300:]))
    check("a second --migrate changes nothing", "already current" in provision("--through", "4").stdout)

    # ---------------------------------------------------------------- the constraints
    def link(member, board, kind, role="member", ord_=9):
        return f"INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES ((SELECT id FROM members WHERE name = '{member}'), '{board}', {ord_}, '{kind}', '{role}')"
    def constraint(e): return (getattr(getattr(e, "diag", None), "constraint_name", None) or "") if e is not None else ""
    e = refused(["INSERT INTO members (name, ord) VALUES ('Zed', 5)", link("Zed", "solo", "personal", "owner")])
    check("a second user on a personal board is refused", isinstance(e, psycopg.errors.UniqueViolation) and "one_user_per_personal_board" in constraint(e), e)
    e = refused(["INSERT INTO boards (name, kind) VALUES ('other-home', 'personal')", link("Ada", "other-home", "personal", "owner")])
    check("a second personal board for a user is refused", isinstance(e, psycopg.errors.UniqueViolation) and "one_personal_per_user" in constraint(e), e)
    e = refused(["INSERT INTO boards (name, kind) VALUES ('another-home', 'personal')", "DELETE FROM member_boards WHERE board = 'bea-home'", link("Bea", "another-home", "personal", "member")])
    check("a member of a personal board who is no owner is refused", isinstance(e, psycopg.errors.CheckViolation) and "personal_owner" in constraint(e), e)
    e = refused("UPDATE member_boards SET role = 'member' WHERE board = 'dev' AND role = 'owner'")
    check("a shared board with members and no owner is refused at the commit", isinstance(e, psycopg.errors.CheckViolation) and "shared_has_owner" in constraint(e), e)
    e = refused("DELETE FROM member_boards WHERE board = 'dev' AND role = 'owner'")
    check("so is the owner's link deleted while a member stays", isinstance(e, psycopg.errors.CheckViolation) and "shared_has_owner" in constraint(e), e)
    e = refused(["DELETE FROM member_boards WHERE board = 'dev'", link("Ada", "dev", "shared", "owner", 1), link("Bea", "dev", "shared", "member", 0)])
    check("delete all, then insert in one transaction, passes when the owner is back", e is None, e)
    e = refused("DELETE FROM member_boards WHERE board = 'dev'")
    check("a shared board with no members at all needs no owner", e is None, e)
    e = refused(link("Ada", "no-such-board", "shared", "owner"))
    check("a link to a board `boards` does not hold is refused", isinstance(e, psycopg.errors.ForeignKeyViolation), e)
    e = refused(["INSERT INTO members (name, ord) VALUES ('Zed', 5)", link("Zed", "main", "personal", "owner")])
    check("a link whose kind differs from the board's kind is refused", isinstance(e, psycopg.errors.ForeignKeyViolation), e)
    e = refused("INSERT INTO board_addresses (board, address) VALUES ('no-such-board', 'x-room')")
    check("an address for a board `boards` does not hold is refused", isinstance(e, psycopg.errors.ForeignKeyViolation), e)
    check("a board name must be trimmed and not empty, and the kind is one of two words", isinstance(refused("INSERT INTO boards (name, kind) VALUES (' padded', 'shared')"), psycopg.errors.CheckViolation)
          and isinstance(refused("INSERT INTO boards (name, kind) VALUES ('x', 'both')"), psycopg.errors.CheckViolation))
    check("the board index exists", sql("SELECT count(*) FROM pg_indexes WHERE indexname = 'member_boards_board'")[0][0] == 1)
    check("nothing the refusals tried stuck", kinds_roles() == [("Ada", "main", "shared", "owner"), ("Ada", "dev", "shared", "owner"), ("Ada", "solo", "personal", "owner"), ("Bea", "dev", "shared", "member"), ("Bea", "bea-home", "personal", "owner")]
          and sql("SELECT count(*) FROM boards")[0][0] == 5, kinds_roles())

    # ---------------------------------------------------------------- the Writer
    s = rconn.settings(); assert s is not None
    def put(pairs, kinds=None):
        with store.writing(s) as w:
            if kinds is not None: w.kinds = lambda: kinds
            w.put_members(pairs)
    def read():
        with admin("registry") as c: return store.read(c)
    reg = read()
    check("the registry holds the kinds and roles the rows hold", reg.kinds["solo"] == "personal" and reg.roles[("Ada", "dev")] == "owner" and reg.roles[("Bea", "dev")] == "member", (reg.kinds, reg.roles))
    check("a member's entry is the shape it was (no kind, no role in it)", dict(reg.members)["Bea"] == {"boards": ["dev", "bea-home"]}, reg.members)
    put(list(reg.members))
    check("a round trip of the members the registry holds changes nothing", read().members == reg.members and read().roles == reg.roles and kinds_roles()[0] == ("Ada", "main", "shared", "owner"))
    put(reg.members + [("Cy", {"boards": ["dev", "cy-home"]})], kinds={"cy-home": "personal"})
    r2 = read()
    check("a new member of a shared board is a member, and a new board takes its kind from the config's answer and its only user as owner", r2.roles[("Cy", "dev")] == "member" and r2.roles[("Ada", "dev")] == "owner"
          and r2.kinds["cy-home"] == "personal" and r2.roles[("Cy", "cy-home")] == "owner", (r2.kinds, r2.roles))
    put(r2.members + [("Di", {"boards": ["club"]}), ("Ed", {"boards": ["club"]})], kinds={"club": "shared"})
    r3 = read()
    check("a new shared board is shared and its first listed member is its owner", r3.kinds["club"] == "shared" and r3.roles[("Di", "club")] == "owner" and r3.roles[("Ed", "club")] == "member", (r3.kinds, r3.roles))
    snapshot = sql("SELECT * FROM member_boards ORDER BY 1, 2")

    def refuses(pairs, word):
        try:
            put(pairs)
        except store.RuleRefused as e:
            return word in str(e) and PASSWORD not in str(e) and "psycopg" not in str(e) and "Traceback" not in str(e), str(e)
        except Exception as e:      # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"
        return False, "no error"
    no_ada = [(n, {**e, "boards": [b for b in e["boards"] if not (n == "Ada" and b == "dev")]}) for n, e in r3.members]
    ok, said = refuses(no_ada, "no owner")
    check("taking the owner off a shared board that still has members raises RuleRefused in plain words", ok, said)
    two = [(n, {**e, "boards": e["boards"] + (["solo"] if n == "Bea" else [])}) for n, e in r3.members]
    ok, said = refuses(two, "personal board")
    check("a second user on a personal board raises RuleRefused", ok, said)
    ok, said = refuses([(n, {**e, "boards": e["boards"] + (["cy-home"] if n == "Ada" else [])}) for n, e in r3.members if n != "Cy"] + [("Cy", {"boards": ["dev"]})], "personal board")
    check("a user with a second personal board raises RuleRefused", ok, said)
    check("none of the refusals wrote anything", sql("SELECT * FROM member_boards ORDER BY 1, 2") == snapshot)
    put([(n, e) for n, e in r3.members if n not in ("Di", "Ed")])
    check("when the last users of a board go the board row stays (nothing is deleted from boards)", sql("SELECT count(*) FROM boards")[0][0] == 7 and sql("SELECT count(*) FROM member_boards WHERE board = 'club'")[0][0] == 0)
    try:
        with store.writing(s) as w:
            w.conn.execute("DELETE FROM member_boards WHERE board = 'dev' AND role = 'owner'")
        said = "no error"
    except store.RuleRefused as e:
        said = str(e)
    check("a rule the writer did not foresee (the owner's link deleted by hand) is told in plain words at the commit, and nothing is kept", "no owner" in said and PASSWORD not in said and sql("SELECT count(*) FROM member_boards WHERE board = 'dev' AND role = 'owner'")[0][0] == 1, said)

    # ---------------------------------------------------------------- the import and its comparison, the reader, the check
    MEMBERS.write_text(json.dumps({"Ada": {"boards": ["main", "dev", "solo"], "emails": ["ada@example.invalid"]}, "Bea": {"boards": ["dev", "bea-home"]}}), encoding="utf-8"); MEMBERS.chmod(0o600)
    ADDRESSES.write_text(json.dumps({"dev": "dev-room", "main": "main-room"}), encoding="utf-8")
    lines: list[str] = []
    cfg = {"registry_database": {"host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}}
    rc = exchange.import_(str(MEMBERS), lines.append, write=True, replace=True, cfg=cfg)
    check("the import --replace loads the files into the boards tables", rc == 0, lines[-3:])
    lines.clear()
    rc = exchange.import_(str(MEMBERS), lines.append, cfg=cfg)
    check("the comparison with the files is clean after the load", rc == 0 and "the files and the database are the same" in "\n".join(lines), lines)
    r4 = read()
    check("the load kept the owner of the shared board and the kinds", r4.roles[("Ada", "dev")] == "owner" and r4.roles[("Bea", "dev")] == "member" and r4.kinds["main"] == "shared" and r4.roles[("Ada", "main")] == "owner", (r4.kinds, r4.roles))
    check("the addresses the import wrote have their board rows", sql("SELECT count(*) FROM boards WHERE name IN ('dev', 'main')")[0][0] == 2 and r4.addresses == {"dev": "dev-room", "main": "main-room"}, r4.addresses)
    exchange.export(str(MEMBERS), rconn.settings(cfg))
    check("the export gives the members file back as it was (no kind, no role in it)", json.loads(MEMBERS.read_text())["Bea"] == {"boards": ["dev", "bea-home"]}, MEMBERS.read_text()[:200])
    rreader.reset()
    got = rreader.read()
    check("the reader gives the members as before and now the kinds and roles", got is not None and got.state == "database" and dict(got.members)["Bea"] == {"boards": ["dev", "bea-home"]}
          and got.kinds["bea-home"] == "personal" and got.roles[("Ada", "main")] == "owner", got)
    notes = rreader.kind_notes([("dev", "shared"), ("bea-home", "shared"), ("unknown", "personal")], got.kinds)
    check("the kind check names a board whose config differs from the registry, and only that one", len(notes) == 1 and "bea-home" in notes[0] and "personal" in notes[0] and "shared" in notes[0], notes)
    check("with no registry kinds the check says nothing", rreader.kind_notes([("dev", "personal")], None) == [] and rreader.kind_notes([("dev", "personal")], {}) == [])
    check("kind_check reads the boards' configs and says nothing when they agree with the registry", rreader.kind_check() == [], rreader.kind_check())
    board_config("dev", "personal"); rreader.reset()
    check("a config that now says personal for the registry's shared board is warned about", any("'dev'" in n for n in rreader.kind_check()), rreader.kind_check())
    # ---------------------------------------------------------------- brains: a name ending in -brain is a board's brain access, not a board
    check("brain_stem names the board of a brain and no board for other names", store.brain_stem("team-brain") == "team" and store.brain_stem("dev") is None and store.brain_stem("-brain") is None)
    P = lambda *pairs: [(n, {"boards": list(b)}) for n, b in pairs]
    k1, r1 = store.plan_boards(P(("Ada", ["dev", "dev-brain"]), ("Bea", ["dev", "dev-brain"])), {}, lambda: {"dev": "shared"}, {("Bea", "dev"): "owner"}, {"dev"})
    check("a shared board's brain takes its board's kind and roles (the owner is the one the board has)", k1["dev-brain"] == "shared" and r1[("Bea", "dev-brain")] == "owner" and r1[("Ada", "dev-brain")] == "member", (k1, r1))
    k2, r2 = store.plan_boards(P(("Ada", ["home", "home-brain"]), ("Bea", ["dev"])), {}, lambda: {"home": "personal", "dev": "shared"}, {}, set())
    check("a personal board's brain is personal, its user's, and no second personal board", k2["home-brain"] == "personal" and r2[("Ada", "home-brain")] == "owner" and r2[("Ada", "home")] == "owner", (k2, r2))
    # the backfill's plan, with the real shape: two members, five names
    links = [("Ada", 0, "main"), ("Ada", 0, "team"), ("Ada", 0, "team-brain"), ("Bea", 1, "team"), ("Bea", 1, "team-brain"), ("Bea", 1, "guild"), ("Bea", 1, "guild-brain")]
    pl = bf.plan(links, {"Ada": 0, "Bea": 1}, [], {}, {"main": "shared", "team": "shared", "guild": "shared"}, "main")
    check("the plan maps a brain to its board's kind, with no unmapped name", pl.unmapped == [] and pl.boards["team-brain"].kind == "shared" and pl.boards["team-brain"].source == "brain of team"
          and pl.boards["guild-brain"].kind == "shared", {b: (x.kind, x.source) for b, x in pl.boards.items()})
    check("a brain takes its board's roles", pl.boards["team-brain"].users == pl.boards["team"].users and pl.boards["team"].users == [("Ada", 0, "owner"), ("Bea", 1, "member")], pl.boards["team-brain"].users)
    check("both lack a personal board: K is 2, and a brain counts for none", sorted(pl.bad_users) == ["Ada", "Bea"], pl.bad_users)
    pp = bf.plan([("Ada", 0, "home"), ("Ada", 0, "home-brain")], {"Ada": 0}, [], {}, {"home": "personal"}, "main")
    check("a personal board with its brain is one personal board for its user, one user for the board", pp.clean() and pp.boards["home-brain"].kind == "personal" and pp.boards["home-brain"].users == [("Ada", 0, "owner")], (pp.bad_users, pp.bad_personal, pp.unmapped))
    def said(pairs):
        try:
            store.plan_boards(pairs, {}, lambda: {"home": "personal", "dev": "shared"}, {}, set())
        except store.RuleRefused as e:
            return str(e)
        return "no error"
    for label, pairs in (("beside its user", P(("Ada", ["home", "home-brain"]), ("Bea", ["dev", "home-brain"]))), ("instead of its user", P(("Ada", ["home"]), ("Bea", ["dev", "home-brain"])))):
        check(f"the writer's plan refuses a second user holding a personal board's brain access {label}", "brain access" in said(pairs), said(pairs))
        held = [(n, {"Ada": 0, "Bea": 1}[n], b) for n, e in pairs for b in e["boards"]]
        hp = bf.plan(held, {"Ada": 0, "Bea": 1}, [], {}, {"home": "personal", "dev": "shared"}, "main")
        check(f"the backfill reports and refuses a second user holding a personal board's brain access {label}", not hp.clean() and hp.bad_personal == ["home-brain"]
              and any("brain access" in line and "home-brain" in line for line in bf.render(hp)), bf.render(hp))
    check("a brain whose board nobody knows stays unmapped", bf.plan([("Ada", 0, "x-brain")], {"Ada": 0}, [], {}, {}, "main").unmapped == ["x-brain"])
    # the database, as the live registry is: start again at schema 2
    with admin() as c:
        c.execute("DROP DATABASE registry WITH (FORCE)")
    prov = provision("--through", "2")
    check("a fresh database at schema 2 for the real shape", prov.returncode == 0 and version() == 2, (prov.stdout, prov.stderr[-300:]))
    for n in ("team", "guild"):
        board_config(n, "shared")
    board_config("ada-home", "personal")
    with admin("registry") as c:
        c.execute("INSERT INTO members (name, ord) VALUES ('Ada', 0), ('Bea', 1)")
        ids = {n: i for i, n in c.execute("SELECT id, name FROM members").fetchall()}
        for who, boards_ in (("Ada", ["main", "team", "team-brain", "ada-home"]), ("Bea", ["team", "team-brain", "guild", "guild-brain"])):
            for i, b in enumerate(boards_):
                c.execute("INSERT INTO member_boards (member_id, board, ord) VALUES (%s, %s, %s)", (ids[who], b, i))
    prov = provision("--through", "3")
    check("0003 applies to the real shape", prov.returncode == 0 and version() == 3, (prov.stdout, prov.stderr[-300:]))
    rc, out, err = run_backfill()
    check("the dry run names no brain as unmapped; only the user with no personal board remains", rc == 0 and "unmapped 0, personal boards with other than one user 0, users with other than one personal board 1" in out and "brain of team" in out, out)
    rc, out, err = run_backfill("--apply")
    check("--apply is refused while member 2 has no personal board", rc == 1 and sql("SELECT count(*) FROM boards")[0][0] == 0, (rc, out, err))
    board_config("bea-home", "personal")
    with admin("registry") as c:
        c.execute("INSERT INTO member_boards (member_id, board, ord) SELECT id, 'bea-home', 9 FROM members WHERE name = 'Bea'")
    rc, out, err = run_backfill("--apply")
    check("--apply passes once member 2 has one personal board", rc == 0 and "applied" in out, (rc, out, err))
    check("the brains hold their board's kind and role", dict(sql("SELECT name, kind FROM boards")) == {"main": "shared", "ada-home": "personal", "team": "shared", "team-brain": "shared", "guild": "shared", "guild-brain": "shared", "bea-home": "personal"}
          and [r for r in kinds_roles() if r[1] == "team-brain"] == [("Ada", "team-brain", "shared", "owner"), ("Bea", "team-brain", "shared", "member")], kinds_roles())
    prov = provision("--through", "4")
    check("0004 applies to the real shape", prov.returncode == 0 and version() == 4, (prov.stdout, prov.stderr[-300:]))
    with admin("registry") as c:
        ids = {n: i for i, n in c.execute("SELECT id, name FROM members").fetchall()}
    e = refused([f"INSERT INTO boards VALUES ('bea-home-brain', 'personal')", f"INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES ({ids['Bea']}, 'bea-home-brain', 10, 'personal', 'owner')"])
    check("a personal board's brain is no second personal board for its user at the database", e is None, e)
    brain_row = "INSERT INTO boards VALUES ('bea-home-brain', 'personal') ON CONFLICT DO NOTHING"
    held = lambda who: f"INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES ({ids[who]}, 'bea-home-brain', 11, 'personal', 'owner')"
    e = refused([brain_row, held("Bea"), held("Ada")])
    check("the database refuses a second user on a personal board's brain access", getattr(getattr(e, "diag", None), "constraint_name", None) == "member_boards_personal_brain_user", e)
    e = refused([brain_row, held("Ada")])
    check("the database refuses another user as the only holder of a personal board's brain access", getattr(getattr(e, "diag", None), "constraint_name", None) == "member_boards_personal_brain_user", e)
    e = refused([f"INSERT INTO boards VALUES ('bea-second', 'personal')", f"INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES ({ids['Bea']}, 'bea-second', 10, 'personal', 'owner')"])
    check("a real second personal board is still refused", e is not None, e)

    # ---------------------------------------------------------------- deploy, then writes under every board's config, then the backfill: the database is at schema 3 and nothing has filled it yet
    def instance(name, kind, behind):
        p = T / f"{behind}.toml"
        p.write_text(f'[paths]\nstate = "{T / ("state-" + behind)}"\n\n[board]\nkind = "{kind}"\n\n[behind_frontdoor]\nboard_name = "{behind}"\nmembers_file = "{MEMBERS}"\n\n'
                     f'[board_create]\nboards_dir = "{BOARDS}"\n\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n', encoding="utf-8")
        return name, p
    FRONT = instance("the front door", "personal", "main")
    door = f'\n[frontdoor]\nmembers_file = "{MEMBERS}"\n' + "".join(f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{9000 + i}/mcp"\n' for i, n in enumerate(("main", "team")))
    FRONT[1].write_text(FRONT[1].read_text(encoding="utf-8") + door, encoding="utf-8")
    WRITERS = [FRONT, instance("a shared board", "shared", "team"), instance("a personal board", "personal", "ada-home")]
    WRITE = """
import json, sys
from stackshot.registry import store
op = json.loads(sys.argv[1])
try:
    with store.writing() as w:
        if op.get("members") is not None: w.put_members([tuple(p) for p in op["members"]])
        if op.get("addresses") is not None: w.put_addresses(op["addresses"])
except store.RuleRefused as e:
    print("refused: " + str(e))
else:
    print("ok")
"""
    def write(config, members=None, addresses=None):
        r = subprocess.run([sys.executable, "-c", WRITE, json.dumps({"members": members, "addresses": addresses})], capture_output=True, text=True, timeout=120,
                           env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK})
        return r.stdout.strip() or "crashed: " + r.stderr[-500:]
    def front_backfill(*argv):       # the backfill asks the front door's config what kind the home instance is, as at release
        r = subprocess.run([sys.executable, "-m", "stackshot.tools.registry_boards_backfill", *argv], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(FRONT[1]), "PYTHONPATH": STACK})
        return r.returncode, r.stdout, r.stderr
    def record(*argv):       # as at release: on the front door's machine, under its config
        r = subprocess.run([sys.executable, "-m", "stackshot.cli", "board-personal", "--record", *argv], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(FRONT[1]), "PYTHONPATH": STACK})
        return r.returncode, r.stdout + r.stderr
    SHOWN = """
import json
from stackshot.core import behind_door_members as m, config as cfg, frontdoor_config as fc, frontdoor_files as files, personal_boards as pb, board_create as bc
from stackshot.frontdoor.provider import Door
s = bc.settings_of(cfg.CFG)
pairs = files.member_pairs(""" + repr(str(MEMBERS)) + """)
out = {"listed": [i for i, _n in m.board_ids_of("bea@example.invalid") if not i.endswith("-brain")], "due": [k for k, _a in pb.missing(pairs, pb.kinds_in(""" + repr(str(BOARDS)) + """, cfg.CFG)) if k == "Bea"]}
door = fc.parse(cfg.CFG)[0]
out["door"] = Door(door).boards_of("Bea") if door.backends else ["team"]
print(json.dumps(out))
"""
    def shown(config):
        r = subprocess.run([sys.executable, "-c", SHOWN], capture_output=True, text=True, timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(config), "PYTHONPATH": STACK})
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {"listed": r.stderr[-800:], "door": None, "due": None}
    def held():
        return (kinds_roles(), sql("SELECT name, kind FROM boards ORDER BY name"), sql("SELECT board, address FROM board_addresses ORDER BY board"))
    def members_now():
        with admin("registry") as c:
            return [[n, e] for n, e in store.read(c).members]
    def with_boards(pairs, who, add=(), drop=()):
        return [[n, {**e, "boards": [b for b in e["boards"] if not (n == who and b in drop)] + (list(add) if n == who else [])}] for n, e in pairs]
    def as_at_deploy():
        with admin() as c:
            c.execute("DROP DATABASE registry WITH (FORCE)")
        check("a database for the deploy sequence, at schema 2", provision("--through", "2").returncode == 0)
        with admin("registry") as c:
            c.execute("INSERT INTO members (name, ord) VALUES ('Ada', 0), ('Bea', 1)")
            ids = {n: i for i, n in c.execute("SELECT id, name FROM members").fetchall()}
            c.execute("INSERT INTO member_emails (member_id, email, ord) VALUES (%s, 'bea@example.invalid', 0)", (ids["Bea"],))
            for who, boards_ in (("Ada", ["main", "team", "team-brain", "guild", "guild-brain"]), ("Bea", ["team", "team-brain"])):
                for i, b in enumerate(boards_):
                    c.execute("INSERT INTO member_boards (member_id, board, ord) VALUES (%s, %s, %s)", (ids[who], b, i))
            c.execute("INSERT INTO board_addresses (board, address) VALUES ('main', 'main-room')")
            c.execute("UPDATE registry_state SET loaded = true")
        check("0003 applies and nothing is backfilled", provision("--through", "3").returncode == 0 and version() == 3 and sql("SELECT count(*) FROM boards")[0][0] == 0)

    MEMBERS.write_text(json.dumps({"Ada": {"boards": ["main"]}, "Bea": {"boards": ["team"]}}), encoding="utf-8")
    shutil.rmtree(BOARDS); BOARDS.mkdir()
    for n, k in (("team", "shared"), ("guild", "shared"), ("ada-home", "personal")):
        board_config(n, k)

    as_at_deploy()
    start, start_members = held(), members_now()
    for who, config in WRITERS:
        said = write(config, start_members, {"main": "main-room", "team": "team-room"})
        check(f"before the backfill a write under {who}'s config records no kind, no role and no board row", said == "ok" and held()[:2] == start[:2], (said, held()))
        write(config, addresses={"main": "main-room"})
    for who, config in WRITERS:
        for label, pairs in (("the first user is removed", [p for p in start_members if p[0] != "Ada"]), ("a shared board is taken from the first user", with_boards(start_members, "Ada", drop=("team", "team-brain"))),
                             ("a second member is added to main", with_boards(start_members, "Bea", add=("main",)))):
            said = write(config, pairs)
            check(f"before the backfill {label} under {who}'s config", said == "ok", said)
            check(f"and the members are put back ({who})", write(config, start_members) == "ok" and held() == start, held())

    for variant in ("registry-only record", "hosted board"):
        as_at_deploy()
        if variant == "registry-only record":
            second = "bea"      # the member's name as a slug: board-personal's own naming
            rows = held()
            rc, out = record()
            check("the record is a dry run without --yes", rc == 0 and "personal board bea would be recorded" in out and held() == rows and "@" not in out, (rc, out))
            rc, out = record("--yes")
            check("the board is recorded for the one member who lacks a personal board", rc == 0 and "member Bea: personal board bea recorded, not hosted" in out and "member Ada" not in out and "@" not in out, (rc, out))
            check("its boards row and its one link are written", ("bea", "personal") in held()[1] and ("Bea", "bea", "personal", "owner") in kinds_roles() and held()[2] == rows[2], held())
            rc, out = record("--yes")
            check("a second record finds nothing to do", rc == 0 and "no member lacks" in out, (rc, out))
        else:
            second = "bea-home"
            board_config(second, "personal")
            said = write(WRITERS[1][1], with_boards(members_now(), "Bea", add=(second,)))
            check("the second user joins a hosted personal board before the backfill", said == "ok", said)
        pairs = members_now()
        results = []
        for who, config in WRITERS:
            said = write(config, pairs, {"main": "main-room", "team": "team-room"})
            results.append((said, held()))
        check(f"{variant}: every config's write gives the same rows before the backfill", results[0][0] == "ok" and all(r == results[0] for r in results), results)
        if variant == "registry-only record":
            for who, config in WRITERS:
                seen = shown(config)
                check(f"the recorded board is on no list under {who}'s config, after every config's write too", seen["listed"] == ["team"] and seen["door"] == ["team"] and seen["due"] == [], seen)
        rc, out, err = front_backfill()
        check(f"{variant}: the dry run is all zeros after those writes", rc == 0 and "unmapped 0, personal boards with other than one user 0, users with other than one personal board 0" in out, (rc, out, err))
        rc, out, err = front_backfill("--apply")
        check(f"{variant}: the backfill applies", rc == 0, (rc, out, err))
        want = {("Ada", "main", "personal", "owner"), ("Ada", "team", "shared", "owner"), ("Bea", "team", "shared", "member"), ("Bea", second, "personal", "owner")}
        check(f"{variant}: kinds and roles are the ones expected", want <= set(kinds_roles()), kinds_roles())
        for stage in ("schema 3", "schema 4"):
            if stage == "schema 4":
                check(f"{variant}: 0004 applies", provision("--through", "4").returncode == 0 and version() == 4)
            before = held()
            for label, changed in (("a second member on main", with_boards(pairs, "Bea", add=("main",))), ("a board no config and no row says the kind of", with_boards(pairs, "Bea", add=("nowhere",)))):
                said = [write(config, changed) for _who, config in WRITERS]
                check(f"{variant}, {stage}: {label} is refused the same way under every config", said[0].startswith("refused: ") and len(set(said)) == 1 and held() == before, said)
            said = [write(config, addresses={"main": "main-room", "nowhere": "nowhere-room"}) for _who, config in WRITERS]
            check(f"{variant}, {stage}: an address for such a board is refused too", said[0].startswith("refused: ") and len(set(said)) == 1 and held() == before, said)
            results = []
            for who, config in WRITERS:
                said = write(config, pairs, {"main": "main-room", "team": "team-room"})
                results.append((said, held()))
            check(f"{variant}, {stage}: every config's write gives the same rows", results[0][0] == "ok" and all(r == results[0] for r in results), results)
        if variant == "registry-only record":
            seen = shown(WRITERS[1][1])
            check("the recorded board stays off the list after the backfill", seen["listed"] == ["team"], seen)
            board_config("bea", "personal")
            r = subprocess.run([sys.executable, "-c", "from stackshot.core import invites; print(invites.join('Bea', ('bea', 'bea-brain'), " + repr(str(MEMBERS)) + "))"], capture_output=True, text=True,
                               timeout=120, env={**ENV, "STACKSHOT_CONFIG": str(FRONT[1]), "PYTHONPATH": STACK})
            check("board-create's join hosts it later under the same name", r.stdout.strip() == "True" and ("Bea", "bea", "personal", "owner") in kinds_roles(), (r.stdout, r.stderr[-500:], kinds_roles()))
            seen = shown(WRITERS[1][1])
            check("and then the list shows it", sorted(seen["listed"]) == ["bea", "team"], seen)
finally:
    rreader.reset()
    if started:
        subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
finish()
