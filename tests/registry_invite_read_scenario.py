"""Scenario test for the invite tool's reads from the registry database and the file-read counter (core/invites.py `_document`, registry/reader.py, registry/file_reads.py,
`stackshot registry file-reads`), stage 5 step 1 of the registry on Postgres.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: with the registry loaded into the database and both files ABSENT, `invited`, `session_account`, `session_holds`, `has_former` and `admit` answer as they did from the file, and an
invite, a first sign-in's record and a removal go through the database (the next read sees them); none of those reads counts a file read; with `read_from_database` off the same reads need
the file, fail without it, and each counts one file read under its own name (a line in the log and in the counter file, at most one a minute per reader, the reads between them kept in the next
line); `board_addresses.stored` and `read_strict` count too, the import's read does not; `stackshot registry file-reads` prints the counts. A database below the migration that holds an entry's
other fields is no source for the invite reads.

    tests/run-suite registry_invite_read   -> exit 0 / 1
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
