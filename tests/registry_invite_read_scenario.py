"""Scenario test for the invite tool's reads from the registry database (core/invites.py `_document`, registry/reader.py).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: with the registry loaded into the database and both files ABSENT, `invited`, `session_account`, `session_holds`, `has_former` and `admit` answer as they did from the file, and an
invite, a first sign-in's record and a removal go through the database (the next read sees them). The database stopped: the same reads answer from the last-good copy of it, the files being
there or not; with no usable copy each of them refuses and says so in the log, and a change is refused too. A database below the migration that holds an entry's other fields is no source and
is no reason to read a file. With no `[registry_database]` table the same reads are the file's.

    tests/run-suite registry_invite_read   -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import glob, json, logging, os, pathlib, shutil, socket, subprocess, sys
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

from stackshot.core import config as cfgmod, frontdoor_files as ffiles, invites as inv, registry_snapshot as snap
from stackshot.registry import exchange, reader as rreader

snap.serving()      # this suite is the serving process: its good reads of the database are kept

class Capture(logging.Handler):
    def __init__(self): super().__init__(); self.lines = []
    def emit(self, record): self.lines.append(record.getMessage())
LOGS = Capture(); logging.getLogger().addHandler(LOGS); logging.getLogger().setLevel(logging.DEBUG)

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

def table():
    return {"host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}
def use_database():
    cfgmod.CFG["registry_database"] = table(); rreader.reset()
def use_files():
    cfgmod.CFG.pop("registry_database", None); rreader.reset()
def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
OPTS = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"
def refused(fn, *args):
    """The text of the FileError or InviteError `fn` raises; None when it answers."""
    try:
        fn(*args)
    except (inv._files.FileError, inv.InviteError) as e:
        return str(e)
    return None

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
    rc = exchange.import_(str(MEMBERS), lines.append, write=True, cfg={"registry_database": table()})
    check("the import loads the registry", rc == 0, lines[-3:])

    cfgmod.CFG["behind_frontdoor"] = {"members_file": str(MEMBERS), "board_name": "side", "verify_secret_file": str(VERIFY)}
    M = str(MEMBERS)
    SUB = "111"
    ST = inv.Settings(admins=("Ada",), board="side", members_file=M)
    ONLY_FILE = {"Onlyfile": {"boards": ["side"], "emails": ["only-file@example.invalid"], "invited": {"by": "Ada", "at": "2027-01-02T10:00:00+09:00", "google_sub": ""}}}

    # ---------------------------------------------------------------- the invite reads from the database, both files absent
    use_database()
    files_away()
    check("invited: an invited address is, a member of no invitation and a stranger are not (no file there)",
          inv.invited(M, "inv@example.invalid") and inv.invited(M, "FRESH@example.invalid") and not inv.invited(M, "ada@example.invalid") and not inv.invited(M, "nobody@example.invalid"))
    check("session_account: the invited address keeps its account, others none", inv.session_account("inv@example.invalid", SUB) == SUB and inv.session_account("ada@example.invalid", SUB) == "")
    check("session_holds: the account the entry recorded holds, another does not, a hand entry holds with none, and an unjoined invitation does not hold",
          inv.session_holds("inv@example.invalid", SUB) and not inv.session_holds("inv@example.invalid", "222") and inv.session_holds("ada@example.invalid", "") and not inv.session_holds("fresh@example.invalid", ""))
    check("has_former: the entry that lists earlier accounts says so, the others do not", inv.has_former("inv@example.invalid", ST) and not inv.has_former("fresh@example.invalid", ST))
    check("admit: a stranger is asked nothing, the recorded account's former one is refused",
          inv.admit("nobody@example.invalid", "5", True) == "" and inv.admit("inv@example.invalid", "999", True) == "other_account")
    check("the files stayed absent", not MEMBERS.exists() and not ADDRESSES.exists())

    # ---------------------------------------------------------------- a first sign-in's record and a removal go through the database and are read back from it
    check("admit: the first verified sign-in of an invited address records its account in the database", inv.admit("fresh@example.invalid", "777", True) == "")
    check("... and the next read, with the files rewritten from the database aside again, sees it",
          (files_away(), inv.session_holds("fresh@example.invalid", "777"))[1] and not inv.session_holds("fresh@example.invalid", "888"))
    removed = inv.remove("fresh@example.invalid", ST, by="Ada")
    files_away()
    check("a removal is read back from the database: the entry keeps the account it had as a former one and holds no board", removed is not None and inv.has_former("fresh@example.invalid", ST)
          and inv.session_holds("fresh@example.invalid", ""), removed)
    inv.register("late@example.invalid", "Ada", ST)      # invited, never signed in: its first sign-in needs a write
    check("an invitation is read back from the database", inv.invited(M, "late@example.invalid"))

    # ---------------------------------------------------------------- the database stopped: the last-good copy of it, whatever the files say
    MEMBERS.write_text(json.dumps(ONLY_FILE), encoding="utf-8"); MEMBERS.chmod(0o600)      # a file that disagrees: reading it would show
    stopped = pg_ctl("-m", "fast", "stop"); started = stopped.returncode != 0
    check("the database is stopped", stopped.returncode == 0, stopped.stderr[-300:])
    rreader.reset()
    check("database down: invited answers from the copy, not from the file", inv.invited(M, "inv@example.invalid") and inv.invited(M, "late@example.invalid") and not inv.invited(M, "only-file@example.invalid"))
    check("database down: session_holds, session_account and has_former answer from the copy",
          inv.session_holds("inv@example.invalid", SUB) and not inv.session_holds("inv@example.invalid", "222") and inv.session_account("inv@example.invalid", SUB) == SUB and inv.has_former("inv@example.invalid", ST))
    check("database down: a joined account is admitted and a former one refused", inv.admit("inv@example.invalid", SUB, True) == "" and inv.admit("inv@example.invalid", "999", True) == "other_account")
    check("database down: a first sign-in, which needs a write, is refused", inv.admit("late@example.invalid", "555", True) == "unrecorded")
    text = MEMBERS.read_text()
    check("database down: a change is refused and the file is as it was", refused(inv.remove, "inv@example.invalid", ST, "Ada") is not None and MEMBERS.read_text() == text)

    # ---------------------------------------------------------------- no usable copy: every read refuses, and says so
    shutil.rmtree(STATE / "registry-last-good")
    rreader.reset(); LOGS.lines.clear()
    check("no copy: invited refuses, though the file holds invitations", refused(inv.invited, M, "only-file@example.invalid") is not None)
    check("no copy: admit refuses a sign-in", inv.admit("only-file@example.invalid", "1", True) == "unreadable" and inv.admit("inv@example.invalid", SUB, True) == "unreadable")
    check("no copy: no browser session holds", not inv.session_holds("inv@example.invalid", SUB) and not inv.session_holds("ada@example.invalid", ""))
    check("no copy: has_former is false, and session_account keeps the account to be checked", not inv.has_former("inv@example.invalid", ST) and inv.session_account("ada@example.invalid", SUB) == SUB)
    check("no copy: the refusal is logged", any(l.startswith("registry: ") and "no usable last-good copy" in l for l in LOGS.lines), LOGS.lines)
    again = pg_ctl("-l", str(T / "pg.log"), "-o", OPTS, "start"); started = again.returncode == 0
    check("the database is started again", started, again.stderr[-300:])
    rreader.reset()
    check("database back: the reads answer from it", inv.invited(M, "inv@example.invalid") and inv.session_holds("inv@example.invalid", SUB))

    # ---------------------------------------------------------------- a database below the migration that holds the other fields is no source, and no file stands in
    with admin("registry") as c:
        c.execute("UPDATE registry_state SET schema_version = 1 WHERE id = 1")
    write_files(); rreader.reset(); LOGS.lines.clear()
    why = refused(inv.invited, M, "inv@example.invalid")
    check("below migration 2 the invite read refuses and names the migration", why is not None and "--migrate" in why, why)
    check("... so admit refuses and no session holds", inv.admit("inv@example.invalid", SUB, True) == "unreadable" and not inv.session_holds("inv@example.invalid", SUB))
    check("... and the refusal is logged", any(l.startswith("registry: ") and "--migrate" in l for l in LOGS.lines), LOGS.lines)
    with admin("registry") as c:
        c.execute("UPDATE registry_state SET schema_version = 2 WHERE id = 1")

    # ---------------------------------------------------------------- no [registry_database] table: the same reads are the file's
    use_files(); MEMBERS.write_text(json.dumps(ONLY_FILE), encoding="utf-8")
    check("no table: invited reads the file", inv.invited(M, "only-file@example.invalid") and not inv.invited(M, "inv@example.invalid"))
    files_away()
    check("no table: with the file absent the read fails", refused(inv.invited, M, "only-file@example.invalid") is not None)
    check("no table: and so does a change", refused(inv.remove, "only-file@example.invalid", ST, "Ada") is not None)

    check("no log line holds the password", not any(PASSWORD in l for l in LOGS.lines))
finally:
    if started:
        subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
finish()
