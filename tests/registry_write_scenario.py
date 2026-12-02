"""Scenario test for the registry import and the database writers (stackshot/registry/store.py and exchange.py, `stackshot registry import`, core/invites.py `_change`, core/board_addresses.py
`_under_lock`, core/config_notes.py), stage 4 step A of the registry on Postgres: everything is built, nothing is switched on.
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: the import's dry run (one line per member and per board, no sign-in address and no board address in it, nothing written); `--write` loads the files in one transaction and sets
`registry_state.loaded` as its last statement (a failure on the way leaves the tables empty and the state not loaded); after the load the database read gives `read_member_records` of a live-shaped file
(aliases, names that fold to one, an entry on no board, the older list form, the file's order) and the same board addresses; a second import changes nothing; a loaded database that differs from the
files is not overwritten without `--replace`; with `write_to_database` on, an invite, a join, a first sign-in record, a removal and a board rename write the database first and leave the database and both
exported files equal; a failed export does not fail the write, is logged by its class only and is caught up by the next write; a database that is not loaded refuses the write and changes nothing;
with the switch off a write changes the files only, as before; the two switches set apart are told in `config_notes`; no log line or answer holds the password.

    tests/run-suite registry_write        -> exit 0 / 1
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
    print(("ok" if not fails else "FAILED") + f": registry write scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry write scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry write scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regwrite-", short=True))
DATA, SOCK, STATE = T / "data", T / "sock", T / "state"; SOCK.mkdir()
REG = T / "reg"; REG.mkdir()
MEMBERS, ADDRESSES = REG / "members.json", REG / "board-addresses.json"
CONFIG = T / "stackshot.toml"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regwrite", "throwaway", "credential", "0123456789"])
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
CONFIG.write_text(f'[paths]\nstate = "{STATE}"\n\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\n', encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(CONFIG)
os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()

from stackshot import cli
from stackshot.core import board_addresses as ba, config as cfgmod, config_notes, frontdoor_files as ffiles, invites as inv, registry_snapshot as snap
from stackshot.registry import connect as rconn, exchange, reader as rreader, store

snap.serving()

class Capture(logging.Handler):
    def __init__(self): super().__init__(); self.lines = []
    def emit(self, record): self.lines.append(record.getMessage() + ("" if not record.exc_info else " | " + repr(record.exc_info[1])))
LOGS = Capture(); logging.getLogger().addHandler(LOGS); logging.getLogger().setLevel(logging.DEBUG)

LIVE = {
    "Ada": {"boards": ["main", "stackshot-dev", "stackshot-dev-brain"], "aliases": ["HP", "Ada Park"], "emails": ["ada@example.invalid"]},
    "Ada test": {"boards": ["stackshot-dev", "stackshot-dev-brain"], "emails": ["test-one@example.invalid", "Test-Two@Example.Invalid"]},
    "Idle": {"boards": [], "aliases": ["Idler"], "emails": ["idle@example.invalid"]},                  # a member on no board, in the middle of the file
    "trial-admin@example.invalid": {"boards": ["trial-brain", "trial-brain-brain"]},                   # the key is its address
    "ADA": {"boards": ["main"], "emails": ["dup@example.invalid"]},                                 # folds to Ada: not a member
    "Pat": {"boards": ["side"], "aliases": ["hp"], "emails": ["pat@example.invalid"]},                 # its alias folds to Ada's HP: dropped from Pat
    "old@example.invalid": ["main"],                                                                   # the older list form
    "Invitee": {"boards": ["side"], "emails": ["inv@example.invalid"],
                "invited": {"by": "Ada", "at": "2027-01-02T10:00:00+09:00", "google_sub": "", "removed_from": ["gone"]}},
}
ADDRS = {"main": "main-room", "stackshot-dev": "dev-room"}
HIDDEN = ["ada@example.invalid", "test-one@example.invalid", "test-two@example.invalid", "idle@example.invalid", "pat@example.invalid", "inv@example.invalid", "dup@example.invalid",
          "main-room", "dev-room"]       # sign-in addresses and board addresses: no line of the import says one (a member's key is a name, and may look like an address)

def write_files():
    MEMBERS.write_text(json.dumps(LIVE, indent=2), encoding="utf-8"); MEMBERS.chmod(0o600)
    ADDRESSES.write_text(json.dumps(ADDRS), encoding="utf-8")

def table(read, write):
    return {"read_from_database": read, "write_to_database": write, "host": str(SOCK), "port": PORT, "password_file": str(PWFILE), "cache_seconds": 0}
def switch(read, write):
    cfgmod.CFG["registry_database"] = table(read, write); rreader.reset()

def admin(dbname="postgres"): return psycopg.connect(f"host={SOCK} port={PORT} dbname={dbname} user=postgres", autocommit=True)
def dump():
    """Every row of the registry, ids included: equal dumps mean nothing was written."""
    with admin("registry") as c:
        return [c.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in ("members", "member_boards", "member_aliases", "member_emails", "board_addresses", "registry_state")]
def db_registry():
    with admin("registry") as c:
        return store.read(c)
def files_equal_database():
    reg = db_registry()
    try:
        return reg.members == list(json.loads(MEMBERS.read_text()).items()) and reg.addresses == json.loads(ADDRESSES.read_text())
    except (OSError, ValueError):
        return False

def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
OPTS = f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none"

def run_import(*, write=False, replace=False, read=False, writes=False, members=None):
    """The import through `exchange.import_` with the config of the suite: (exit status, the text said)."""
    lines: list[str] = []
    rc = exchange.import_(str(members or MEMBERS), lines.append, write=write, replace=replace, cfg={"registry_database": table(read, writes)})
    return rc, "\n".join(lines)

def run_cli(**ns):
    import argparse
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        rc = cli.cmd_registry_import(argparse.Namespace(**ns))
    return rc, buf.getvalue()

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
    check("the provisioning tool applies the migrations (the second adds members.extra)", prov.returncode == 0 and "1, 2" in prov.stdout, (prov.returncode, prov.stdout, prov.stderr[-300:]))
    write_files()
    pristine = dump()

    # ---------------------------------------------------------------- the dry run
    rc, out = run_import()
    check("the dry run exits 0 and writes nothing", rc == 0 and dump() == pristine and "dry run: nothing was written" in out, (rc, out[-400:]))
    check("it says one line per member and per board, new, with counts", "member Ada: new (3 boards, 2 aliases, 1 addresses)" in out and "member Idle: new (0 boards, 1 aliases, 1 addresses)" in out
          and "board main: new" in out and "board stackshot-dev: new" in out, out)
    check("a name that folds to another is not a member line, and the notes are counted, not told", "member ADA" not in out and "entries of the files are read with a change" in out, out)
    check("it names the older list form and the invited entry as members, and the invited entry's other field", "member old@example.invalid: new (1 boards, 0 aliases, 1 addresses)" in out
          and "member Invitee: new (1 boards, 0 aliases, 1 addresses, 1 other fields)" in out, out)
    check("no sign-in address and no board address is in the dry run", not [h for h in HIDDEN if h in out.lower()], [h for h in HIDDEN if h in out.lower()])
    check("registry_state.loaded is said to be false", "registry_state.loaded: false" in out, out)
    rc, out = run_cli(write=False, replace=False, members_file=str(MEMBERS))
    check("the command (`stackshot registry import`) is the same dry run, the config's table", rc == 0 and "member Ada: new" in out and dump() == pristine, (rc, out[-300:]))
    rc, out = run_cli(write=False, replace=True, members_file=str(MEMBERS))
    check("--replace without --write is a usage error", rc == 2 and dump() == pristine, (rc, out))

    # ---------------------------------------------------------------- the load is one transaction, loaded last
    real_mark = store.Writer.mark_loaded
    def failing(self): raise RuntimeError("the last statement fails")
    store.Writer.mark_loaded = failing
    try:
        rc, out = run_import(write=True)
    finally:
        store.Writer.mark_loaded = real_mark
    check("a load that fails on the way (after the rows, at the loaded flag) leaves every table empty and the state not loaded", rc == 2 and dump() == pristine, (rc, out))

    # ---------------------------------------------------------------- the load
    switch(False, False)
    expect_records = ffiles.read_member_records(str(MEMBERS))
    expect_addresses = ba.read_strict(str(MEMBERS))
    rc, out = run_import(write=True)
    after = dump()
    check("--write loads in one transaction and says so", rc == 0 and "loaded 7 members and 2 board addresses in one transaction" in out, (rc, out[-400:]))
    check("registry_state.loaded is true after the load", after[5][0][1] is True, after[5])
    check("the tables hold 7 members, in the file's order", [r[1] for r in sorted(after[0], key=lambda r: r[2])] ==
          ["Ada", "Ada test", "Idle", "trial-admin@example.invalid", "Pat", "old@example.invalid", "Invitee"], after[0])
    switch(True, False)
    got_records = ffiles.read_member_records(str(MEMBERS))
    check("the database read gives what read_member_records gave of the file: aliases, folded names, a member on no board, the order",
          got_records == expect_records and list(got_records) == list(expect_records) and ffiles.members_source(str(MEMBERS)) == ("database", None), (list(got_records), list(expect_records)))
    check("the alias that folds to another member's is dropped from Pat in the database read too, and Idle keeps its alias and no board", got_records["Pat"].aliases == () and got_records["Idle"].aliases == ("Idler",) and got_records["Idle"].boards == ())
    check("the board addresses read from the database are the file's", ba.stored(str(MEMBERS)) == expect_addresses == ADDRS, ba.stored(str(MEMBERS)))
    switch(False, False)

    # ---------------------------------------------------------------- a second import changes nothing
    rc, out = run_import(write=True)
    check("a second import with --write changes nothing (the same rows, the same ids)", rc == 0 and "nothing to change" in out and dump() == after, (rc, out[-300:]))
    rc, out = run_import()
    check("a dry run after the load says every member and board is the same", rc == 0 and out.count(": same") == 9 and ": new" not in out and "the files and the database are the same" in out, out)

    # ---------------------------------------------------------------- a loaded database that differs is not overwritten
    kept = {k: v for k, v in list(LIVE.items())[:3]}
    short = REG / "short.json"; short.write_text(json.dumps(kept), encoding="utf-8")
    rc, out = run_import(members=short)
    check("a dry run against a file that dropped members says they are only in the database", rc == 0 and "member Pat: database only" in out and "the files and the database differ" in out, out)
    rc, out = run_import(write=True, members=short)
    check("--write on a loaded database that differs is refused, and nothing changes", rc == 1 and "not overwritten" in out and dump() == after, (rc, out[-300:]))
    short.unlink()

    # ---------------------------------------------------------------- the writers, switches on
    switch(True, True)
    st_main = inv.Settings(admins=("Ada",), board="main", members_file=str(MEMBERS))
    changed, joined = inv.register("new@example.invalid", "Ada", st_main)
    reg = db_registry()
    names = [n for n, _e in reg.members]
    check("register writes the database (a new member at the end) and the file is rewritten from it", (changed, joined) == (True, False) and names[-1] == "new@example.invalid" and files_equal_database(), names)
    entry = dict(reg.members)["new@example.invalid"]
    check("the entry carries its invited object in the database and in the file", entry["invited"]["by"] == "Ada" and entry["invited"]["google_sub"] == ""
          and json.loads(MEMBERS.read_text())["new@example.invalid"]["invited"]["by"] == "Ada", entry)
    check("the exported file keeps the invited entry of the load whole", json.loads(MEMBERS.read_text())["Invitee"]["invited"]["removed_from"] == ["gone"])
    check("a reader sees the new member through the database at once", ffiles.member_of_address(ffiles.read_member_records(str(MEMBERS)), "new@example.invalid") == "new@example.invalid")
    check("the file's other entries are written in the canonical form (the older list form is an object now)", json.loads(MEMBERS.read_text())["old@example.invalid"] == {"boards": ["main"], "emails": ["old@example.invalid"]})

    def pin(doc):
        doc["new@example.invalid"]["invited"]["google_sub"] = "account-1"
        return "", True
    inv._change(str(MEMBERS), pin, "invite_accepted", "new@example.invalid", "new@example.invalid", "main")
    check("a first sign-in's record of the Google account is written to the database first", dict(db_registry().members)["new@example.invalid"]["invited"]["google_sub"] == "account-1" and files_equal_database())

    check("join adds a board to a member, in the database and the file", inv.join("Pat", ("main",), str(MEMBERS), "Ada") is True and dict(db_registry().members)["Pat"]["boards"] == ["side", "main"] and files_equal_database())
    before = dump()
    check("a join that adds nothing writes nothing", inv.join("Pat", ("main",), str(MEMBERS), "Ada") is False and dump() == before)
    left, listed = inv.remove("new@example.invalid", st_main, "Ada")
    check("remove takes the board off; an entry whose account joined stays on no board with its id kept as a former account",
          left == () and not listed and dict(db_registry().members)["new@example.invalid"]["boards"] == [] and dict(db_registry().members)["new@example.invalid"]["invited"]["former_subs"] == ["account-1"] and files_equal_database())
    inv.register("second@example.invalid", "Ada", st_main)
    inv.remove("second@example.invalid", st_main, "Ada")
    check("remove deletes an entry that no one joined from the database and the file", "second@example.invalid" not in dict(db_registry().members) and "second@example.invalid" not in json.loads(MEMBERS.read_text()) and files_equal_database())
    try:
        inv.register("ada@example.invalid", "Ada", st_main); check("a registration over an entry written by hand is refused", False)
    except inv.InviteError:
        check("a registration over an entry written by hand is refused as before", True)

    got = ba.rename(str(MEMBERS), "stackshot-dev", "Dev-Lab", boards=("main", "stackshot-dev"), other_ids=frozenset(), declared={})
    check("a board rename writes the database and the addresses file is rewritten from it", got == "dev-lab" and db_registry().addresses == {"main": "main-room", "stackshot-dev": "dev-lab"} and files_equal_database()
          and json.loads(ADDRESSES.read_text()) == {"main": "main-room", "stackshot-dev": "dev-lab"})
    try:
        ba.rename(str(MEMBERS), "main", "dev-lab", boards=("main", "stackshot-dev"), other_ids=frozenset(), declared={}); check("a taken name is refused", False)
    except ba.AddressError:
        check("a taken name is refused by the writer on the database's addresses, and the database is as it was", db_registry().addresses["main"] == "main-room")

    # ---------------------------------------------------------------- a failed export does not fail the write
    LOGS.lines.clear()
    os.chmod(REG, 0o500)
    try:
        did = inv.register("third@example.invalid", "Ada", st_main)
        stale = "third@example.invalid" not in json.loads(MEMBERS.read_text())
    finally:
        os.chmod(REG, 0o700)
    check("a write whose export fails still succeeds and is in the database", did == (True, False) and "third@example.invalid" in dict(db_registry().members) and stale, did)
    failed = [l for l in LOGS.lines if "registry export failed" in l]
    check("the failed export is logged once, by its class, with no path, address or password", len(failed) == 1 and "PermissionError" in failed[0] and str(REG) not in failed[0]
          and "example.invalid" not in failed[0] and PASSWORD not in failed[0], failed)
    check("the files are as they were while the export failed", not files_equal_database())
    inv.register("fourth@example.invalid", "Ada", st_main)
    check("the next write's export catches the files up", files_equal_database() and "third@example.invalid" in json.loads(MEMBERS.read_text()))

    # ---------------------------------------------------------------- a database that is not loaded takes no write
    with admin("registry") as c: c.execute("UPDATE registry_state SET loaded = false")
    before, text = dump(), MEMBERS.read_text()
    try:
        inv.register("fifth@example.invalid", "Ada", st_main); said = ""
    except inv.InviteError as e:
        said = str(e)
    check("a write with the database not loaded is refused, says to import first, and changes neither the database nor the file", "not loaded" in said and "registry import" in said and dump() == before and MEMBERS.read_text() == text, said)
    try:
        ba.rename(str(MEMBERS), "main", "main-two", boards=("main",), other_ids=frozenset(), declared={}); said = ""
    except ba.AddressError as e:
        said = str(e)
    check("an address change with the database not loaded is refused the same way", "not loaded" in said and dump() == before, said)
    with admin("registry") as c: c.execute("UPDATE registry_state SET loaded = true")

    # ---------------------------------------------------------------- the switch off: the files only, as before
    switch(False, False)
    before = dump()
    inv.register("sixth@example.invalid", "Ada", st_main)
    ba.rename(str(MEMBERS), "main", "main-three", boards=("main", "stackshot-dev"), other_ids=frozenset(), declared={})
    check("with write_to_database off a write changes the files and not the database", "sixth@example.invalid" in json.loads(MEMBERS.read_text()) and json.loads(ADDRESSES.read_text())["main"] == "main-three" and dump() == before)
    cfgmod.CFG.pop("registry_database", None); rreader.reset()
    inv.register("seventh@example.invalid", "Ada", st_main)
    check("with no [registry_database] table a write is the file's, as before", "seventh@example.invalid" in json.loads(MEMBERS.read_text()) and dump() == before)

    # ---------------------------------------------------------------- the import over a changed file, replaced
    rc, out = run_import(write=True)
    check("--write on a loaded database that the files have moved past is refused", rc == 1 and "not overwritten" in out and dump() == before, (rc, out[-300:]))
    rc, out = run_import(write=True, replace=True)
    check("--write --replace loads the files over it, and then the database equals the files", rc == 0 and "loaded" in out and run_import()[1].count(": new") == 0 and ": differs" not in run_import()[1]
          and ": database only" not in run_import()[1], (rc, out[-300:]))

    # ---------------------------------------------------------------- the two switches go together
    both, only_read, only_write, none = (table(True, True), table(True, False), table(False, True), table(False, False))
    notes = {k: config_notes._registry_switch_notes({"registry_database": t}) for k, t in (("both", both), ("read", only_read), ("write", only_write), ("none", none))}
    check("both switches on, or both off, or no table: no note", notes["both"] == [] and notes["none"] == [] and config_notes._registry_switch_notes({}) == [], notes)
    check("only the read switch on is told as an error naming both keys", len(notes["read"]) == 1 and "ERROR" in notes["read"][0] and "read_from_database is true and write_to_database is not" in notes["read"][0], notes["read"])
    check("only the write switch on is told as an error naming both keys", len(notes["write"]) == 1 and "ERROR" in notes["write"][0] and "write_to_database is true and read_from_database is not" in notes["write"][0], notes["write"])
    check("the notes of the whole config carry it", any("drift" in n for n in cfgmod.notes({"registry_database": only_read})))

    # ---------------------------------------------------------------- the secret
    check("no log line holds the password", not any(PASSWORD in l for l in LOGS.lines), [l for l in LOGS.lines if PASSWORD in l][:2])
    check("no answer of the import holds the password", PASSWORD not in out and PASSWORD not in run_import()[1])
finally:
    with contextlib.suppress(OSError):
        os.chmod(REG, 0o700)
    if started:
        subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
finish()
