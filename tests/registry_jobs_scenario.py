"""Scenario test for the jobs record (stackshot/registry/migrations/0009, registry/jobs.py, service/jobs.py) and the drift check (fleet/job_drift.py, `client.py post job`, `get jobs`, `get job-drift`).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to, and no unit is
installed or started: the timers are files in a scratch folder.

Covers: below 0009 both routes answer 503 with the command to run; the table's own constraints for each class and for a repeating job; the writer's rules (what a new job needs, the board, author, member,
runs_as and sign-in rules, a later put changing only what it names, a change of class, archive); one job on two machines (its rows, a switch, a detach, a remove that takes both); the names a job may have; a renamed member and a member who is gone; which jobs each token reads; a member who left and an agent
that moved are reported by a read; a table of caller, job and action (the admin, a board's owner, a job's member, a colleague, the operations mark on a member who is no admin, a member of another board); a member or agent rewrite is not stopped by a job; the client's verbs through the server's two dispatchers; the installed timers read from disk (package, snap and template
timers left out, a drop-in applied, a link to nothing kept) and each kind of drift with its exit code; a second person invited to a board, the jobs they see and are refused, and the record after
that invite is removed.

    tests/run-suite registry_jobs   -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import asyncio, contextlib, getpass, glob, io, json, os, pathlib, re, shutil, signal, socket, subprocess, sys, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": registry jobs scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry jobs scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry jobs scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regjobs-", short=True))
DATA, SOCK = T / "data", T / "sock"; SOCK.mkdir()
CONFIG = T / "stackshot.toml"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regjobs", "throwaway", "credential", "0123456789"])
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
for d in ("store", "state", "home", "fleet"):
    (T / d).mkdir()
toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Ann")      # the config's one person is the instance's admin
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "pages"), ("state", T / "state"), ("secrets", T / "secrets"), ("project_touch", T / "touch"), ("rules", T / "RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
assert not re.search(r"(?m)^\[registry_database\]", toml)
CONFIG.write_text(toml + f'\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n\n[board_create]\nmembers_file = "{T / "members.json"}"\n', encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=str(CONFIG), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet")); os.environ.pop("STACKSHOT_URL", None)
os.environ["HOME"] = str(T / "home")

from stackshot.fleet import client, job_drift
from stackshot.registry import jobs
from stackshot.service import jobs as svc
from stackshot.web.routes import client_api

def provision(*extra):
    return subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                           "--password-file", str(PWFILE), "--migrate", *extra], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)

def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)

def sql(q, *args):
    with psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres", autocommit=True) as c:
        cur = c.execute(q, args)
        return cur.fetchall() if cur.description else []

# the client tokens' record: what `mint --member [--operations]` writes. A call names its token; the default is Ann's operations token.
svc._CLIENTS = T / "clients.json"
def tokens(**more):
    svc._CLIENTS.write_text(json.dumps({"box": {"member": "Ann", "operations": True}, "ann": {"member": "ann"}, "bo": {"member": "Bo"}, "bo-ops": {"member": "bo", "operations": True},
                                        "cy": {"member": "Cy"}, "di": {"member": "Di"}, "di-ops": {"member": "Di", "operations": True}, "bare": {}, "ops-only": {"operations": True}, "stranger": {"member": "dee"}, **more}))
tokens()
def post(token="box", /, **body): return svc.post(token, body)
def listed(machine="", token="box"):
    status, _, text = svc.listing({"machine": machine}, token)
    return status, (json.loads(text)["jobs"] if status == 200 else text)

# the client's two server calls, answered by the server's own dispatchers in this process
def via_post(what, body, timeout=20.0, raw=None): return client_api._client_post("box", what, body)
def via_get(what, key="", timeout=10.0, **extra):
    return read(what, "box", {**({"key": key} if key else {}), **extra})
def read(what, token, params):      # the route's own read, under the token's name
    resp = asyncio.run(client_api._client_api_read(types.SimpleNamespace(query_params=params), token, what))
    return resp.status_code, resp.body.decode()

def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = client.main(["client.py", *argv])
    return rc, out.getvalue(), err.getvalue()

HERE = {"machine": "box", "account": "dev"}
NEW = {"name": "nightly", "class": "user", "trigger": "repeating", "board": "team", "author": "ann", "runs_as": "team-builder", "schedule": ["daily"], "description": "the nightly export", "here": HERE}
KOREAN = "".join(chr(c) for c in (0xBC31, 0xC5C5))

# the table's own rules, past the writer: each row is (what, the columns that differ from a good row of its class)
GOOD = {"user": {"class": "user", "board": "team", "member": "Ann", "runs_as": "team-builder"}, "operations": {"class": "operations", "board": "team"}, "server": {"class": "server"}}
BAD_ROWS = (("user with no board", "user", {"board": None}), ("user with no member", "user", {"member": None}), ("user with no runs_as", "user", {"runs_as": None}),
            ("operations with no board", "operations", {"board": None}), ("operations with a member", "operations", {"member": "Ann"}),
            ("server with a board", "server", {"board": "team"}), ("server with a member", "server", {"member": "Ann"}), ("server with runs_as", "server", {"runs_as": "team-builder"}),
            ("an unknown class", "server", {"class": "guest"}), ("an unknown trigger", "server", {"trigger": "sometimes"}),
            ("a repeating job with no schedule", "server", {"trigger": "repeating"}), ("a repeating job with an empty schedule", "server", {"trigger": "repeating", "schedule": []}))

def insert(name, cls, **change):
    """Whether the table takes the row."""
    row = {"name": name, "description": "d", "trigger": "on-demand", "author": "Ann", **GOOD[cls], **change}
    try:
        sql(f"INSERT INTO jobs ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", *row.values())
        return True
    except (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation):
        return False

started = False
try:
    init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
    check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
    if init.returncode != 0: finish()
    (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
    st = pg_ctl("-l", str(T / "pg.log"), "-o", f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none", "start"); started = st.returncode == 0
    check("the throwaway cluster starts", started, st.stderr[-300:])
    if not started: finish()
    prov = provision("--through", "7")
    check("--migrate --through 7 applies", prov.returncode == 0, prov.stderr[-300:])
    sql("UPDATE registry_state SET loaded = true")
    status, d = post(action="put", **NEW)
    check("below 0009 a write is 503 and names the command", status == 503 and "registry_provision.py --migrate" in d["error"], (status, d))
    status, text = listed()
    check("below 0009 a read is 503 and names the command", status == 503 and "registry_provision.py --migrate" in text, (status, text))
    prov = provision("--through", "9")
    check("--migrate applies 9", prov.returncode == 0 and "9" in prov.stdout, (prov.stdout, prov.stderr[-300:]))
    check("the schema version is 9", sql("SELECT schema_version FROM registry_state") == [(9,)])

    sql("INSERT INTO boards (name, kind) VALUES ('ann', 'personal'), ('team', 'shared')")
    for i, name in enumerate(("Ann", "Bo", "Cy")):
        sql("INSERT INTO members (name, ord) VALUES (%s, %s)", name, i)
    sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'bobby', 0 FROM members WHERE name = 'Bo'")
    with psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres") as c:
        for name, board, kind, role in (("Ann", "ann", "personal", "owner"), ("Ann", "team", "shared", "owner"), ("Bo", "team", "shared", "member")):
            c.execute("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, %s, 0, %s, %s FROM members WHERE name = %s", (board, kind, role, name))
    sql("INSERT INTO agents (name, board) VALUES ('team-builder', 'team'), ('ann-helper', 'ann')")
    sql("INSERT INTO members (name, ord) VALUES ('Di', 10)")      # on the team, no owner and no admin
    sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, 'team', 0, 'shared', 'member' FROM members WHERE name = 'Di'")

    # ---------------------------------------------------------------- the table's own rules
    for cls in GOOD:
        check(f"the table takes a good {cls} row", insert(f"good-{cls}", cls))
    for what, cls, change in BAD_ROWS:
        check(f"the table refuses {what}", not insert("bad", cls, **change))
    check("the table takes an operations row with runs_as", insert("ops-run", "operations", runs_as="team-builder"))
    sql("DELETE FROM jobs")

    # ---------------------------------------------------------------- caller x job x action
    sql("DELETE FROM jobs")
    sql("INSERT INTO boards (name, kind) VALUES ('crew', 'shared')")
    for name, board, role in (("Cy", "crew", "owner"), ("Bo", "crew", "member"), ("Di", "crew", "member")):
        sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, %s, 1, 'shared', %s FROM members WHERE name = %s", board, role, name)
    sql("INSERT INTO agents (name, board) VALUES ('crew-agent', 'crew'), ('crew-other', 'crew')")
    JOBS = {"user": ("u-job", {"class": "user", "board": "crew", "member": "Bo", "runs_as": "crew-agent"}), "operations": ("o-job", {"class": "operations", "board": "crew"}),
            "server": ("s-job", {"class": "server"})}
    def fresh():
        sql("DELETE FROM jobs")
        for name, more in JOBS.values():
            insert(name, more["class"], **{k: v for k, v in more.items() if k != "class"})
            sql("INSERT INTO job_machines (job, machine, account, enabled) VALUES (%s, 'box', 'dev', true)", name)
    def stored():
        return sql("SELECT * FROM jobs ORDER BY name"), sql("SELECT * FROM job_machines ORDER BY job, machine")
    def can(token, action, name):
        if action == "read":
            status, rows = listed(token=token)
            return status == 200 and name in [r["name"] for r in rows]
        body = {"switch": {"action": "put", "enabled": False, "here": HERE}, "change": {"action": "put", "description": "changed"}, "remove": {"action": "remove"}}[action]
        status, d = post(token, name=name, **body)
        return status == 200
    # r = read, s = switch, c = change, x = remove. Ann is the admin and not on the board; Cy owns it; Bo is the user job's member; Di is a colleague; `di-ops` is Di's token with the operations mark
    WANT = {"box": {"user": "rx", "operations": "rscx", "server": "rscx"},
            "cy": {"user": "rsc", "operations": "rs", "server": ""},
            "bo": {"user": "rscx", "operations": "r", "server": ""},
            "di": {"user": "", "operations": "r", "server": ""},
            "di-ops": {"user": "", "operations": "r", "server": ""},
            "ann": {"user": "", "operations": "", "server": ""}}
    for token, by_class in WANT.items():
        for cls, want in by_class.items():
            for letter, action in (("r", "read"), ("s", "switch"), ("c", "change"), ("x", "remove")):
                fresh()
                before = stored()
                got = can(token, action, JOBS[cls][0])
                check(f"{token} {'may' if letter in want else 'may not'} {action} a {cls} job", got == (letter in want) and (got or stored() == before), got)

    # ---------------------------------------------------------------- the walls whose sign-ins a person registers (registry/jobs.py `walls`), by the address they sign in with
    sql("DELETE FROM jobs")
    sql("DELETE FROM member_emails")
    for who in ("Ann", "Bo", "Cy", "Di"):
        sql("INSERT INTO member_emails (member_id, email, ord) SELECT id, %s, 0 FROM members WHERE name = %s", f"{who.lower()}@example.invalid", who)
    for name, cls, change, machines in (
            ("w-bo", "user", {"member": "Bo", "sign_ins": ["mail", "gh"]}, ("box", "lab")),
            ("w-bo-off", "user", {"member": "Bo", "sign_ins": ["drive"]}, ("box",)),
            ("w-bo-old", "user", {"member": "Bo", "sign_ins": ["old"]}, ("box",)),
            ("w-bare", "user", {"member": "Di", "sign_ins": []}, ("box",)),
            ("w-left", "user", {"member": "Ann", "sign_ins": ["left"]}, ("box",)),
            ("w-ops", "operations", {"sign_ins": ["deploy"]}, ("box",)),
            ("w-server", "server", {"sign_ins": ["host"]}, ("box",))):
        insert(name, cls, **({} if cls == "server" else {"board": "crew"}), **({"runs_as": "crew-agent"} if cls == "user" else {}), **change)
        for machine in machines:
            sql("INSERT INTO job_machines (job, machine, account, enabled) VALUES (%s, %s, 'dev', %s)", name, machine, name != "w-bo-off")
    sql("UPDATE jobs SET archived = now() WHERE name = 'w-bo-old'")
    def walls(address):
        with psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres", autocommit=True) as c:
            return [(w["machine"], w["board"], w["member"], w["sign_ins"]) for w in jobs.walls(c, address)]
    for who, address, want in (
            ("a member gets their own wall on each machine, with the names of switched-off jobs and not of archived ones", "bo@example.invalid",
             [("box", "crew", "Bo", ["drive", "gh", "mail"]), ("lab", "crew", "Bo", ["gh", "mail"])]),
            ("an address is matched whatever its case", "BO@Example.invalid", [("box", "crew", "Bo", ["drive", "gh", "mail"]), ("lab", "crew", "Bo", ["gh", "mail"])]),
            ("a board's owner gets the operations wall and no member's", "cy@example.invalid", [("box", "crew", None, ["deploy"])]),
            ("a member whose jobs name no sign-in gets no wall", "di@example.invalid", []),
            ("the admin gets no wall of another's, and none for a job left in their name on a board they are not on", "ann@example.invalid", []),
            ("an address no member has gets none", "nobody@example.invalid", [])):
        got = walls(address)
        check(f"walls: {who}", got == want, got)
    # an earlier member lists a later member's name as an alias: each still gets their own walls alone
    insert("w-di", "user", board="crew", member="Di", runs_as="crew-agent", sign_ins=["notes"])
    sql("INSERT INTO job_machines (job, machine, account, enabled) VALUES ('w-di', 'box', 'dev', true)")
    sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'Di', 1 FROM members WHERE name = 'Bo'")
    for who, address, want in (
            ("the later member gets their own wall, not that of the one who lists their name", "di@example.invalid", [("box", "crew", "Di", ["notes"])]),
            ("the one who lists the name gets none of that member's", "bo@example.invalid", [("box", "crew", "Bo", ["drive", "gh", "mail"]), ("lab", "crew", "Bo", ["gh", "mail"])])):
        got = walls(address)
        check(f"walls: {who}", got == want, got)
    sql("DELETE FROM jobs WHERE name = 'w-di'")
    sql("DELETE FROM member_aliases WHERE alias = 'Di'")
    sql("UPDATE members SET name = 'Robert' WHERE name = 'Bo'")
    sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'Bo', 1 FROM members WHERE name = 'Robert'")
    got = walls("bo@example.invalid")
    check("walls: a renamed member keeps the walls of the jobs under their old name", [w[:3] for w in got] == [("box", "crew", "Bo"), ("lab", "crew", "Bo")], got)
    sql("DELETE FROM member_aliases WHERE alias = 'Bo'")
    sql("UPDATE members SET name = 'Bo' WHERE name = 'Robert'")

    fresh()
    before = stored()
    for what, token, body, why in (
            ("a new operations job by a board's owner", "cy", {"name": "new-ops", "class": "operations", "board": "crew"}, "admin alone"),
            ("a new operations job by the operations mark of a member who is no admin", "di-ops", {"name": "new-ops", "class": "operations", "board": "crew"}, "admin alone"),
            ("a new server job by the operations mark of a member who is no admin", "di-ops", {"name": "new-srv", "class": "server"}, "admin alone"),
            ("a move of a member's job to a board its owner does not own", "cy", {"name": "u-job", "board": "team", "runs_as": "team-builder"}, "may not switch or change"),
            ("a new machine row on an operations job by the board's owner", "cy", {"name": "o-job", "machine": "second"}, "admin alone"),
            ("a switch with a new account by the board's owner", "cy", {"name": "o-job", "enabled": False, "account": "root"}, "admin alone"),
            ("a switch with an edit by the board's owner", "cy", {"name": "o-job", "enabled": False, "description": "mine now"}, "admin alone"),
            ("an archive of an operations job by the board's owner", "cy", {"name": "o-job", "archived": True}, "admin alone"),
            ("a change of a user job's member by the board's owner", "cy", {"name": "u-job", "member": "cy"}, "never changes")):
        new = {"trigger": "on-demand", "description": "d"} if body["name"].startswith("new-") else {}
        status, d = post(token, **{"action": "put", "here": HERE, **new, **body})
        check(f"{what} is refused", status == 400 and why in d.get("error", ""), (status, d))
    for token, name in (("di", "u-job"), ("di", "s-job"), ("di-ops", "s-job")):
        status, d = post(token, action="put", name=name, description="x")
        status2, d2 = post(token, action="remove", name=name)
        check(f"the refusal {token} gets on {name} tells nothing of the record", status == 400 and status2 == 400 and d["error"] == d2["error"] == getattr(jobs, "HIDDEN", None), (d, d2))
    check("no refusal changed a record", before == stored())
    status, d = post("cy", action="put", name="o-job", enabled=False, switched_by="cy", here=HERE)
    check("the board's owner switches an operations job and is named on it", status == 200 and [(m["enabled"], m["switched_by"]) for m in d["job"]["machines"]] == [(False, "Cy")], (status, d))
    status, d = post("cy", action="put", name="u-job", runs_as="crew-other")
    check("the board's owner changes a member's job, which stays the member's", status == 200 and (d["job"]["member"], d["job"]["runs_as"]) == ("Bo", "crew-other"), (status, d))
    sql("DELETE FROM jobs")
    sql("DELETE FROM member_boards WHERE board = 'crew'")
    sql("DELETE FROM agents WHERE board = 'crew'")
    sql("DELETE FROM boards WHERE name = 'crew'")

    # ---------------------------------------------------------------- the writer's rules
    for missing in ("class", "trigger", "board", "runs_as", "schedule", "description"):
        status, d = post(action="put", **{k: v for k, v in NEW.items() if k != missing})
        check(f"a new job without {missing} is refused", status == 400 and missing in d["error"], (status, d))
    status, d = post(action="put", **{k: v for k, v in NEW.items() if k != "here"})
    check("a new job on no machine is refused", status == 400 and "machine" in d["error"], (status, d))
    for what, change in (("an unknown board", {"board": "nowhere"}), ("another member as author", {"author": "bo"}), ("a member off the board", {"member": "cy"}),
                         ("an agent of another board", {"runs_as": "ann-helper"}), ("a second line in the description", {"description": "a\nb"}), ("an unknown class", {"class": "guest"}),
                         ("an unknown trigger", {"trigger": "sometimes"}), ("an unknown timer key", {"schedule": ["OnNever=daily"]}), ("a schedule that is no list", {"schedule": "daily"}),
                         ("a machine with a dot", {"machine": "box.local"}), ("a switched_by nobody knows", {"enabled": False, "switched_by": "dee"}), ("enabled as a word", {"enabled": "no"}),
                         ("a member on an operations job", {"class": "operations", "member": "ann"}), ("a board on a server job", {"class": "server", "runs_as": ""})):
        status, d = post(action="put", **{**NEW, **change})
        check(f"{what} is refused", status == 400 and d.get("error"), (status, d))
    pasted = "Pasted" + "Value123"
    status, d = post(action="put", **NEW, sign_ins=[pasted])
    check("a sign-in that is no name is refused without repeating it", status == 400 and "names" in d["error"] and pasted not in d["error"], (status, d))
    check("nothing was written by a refusal", sql("SELECT (SELECT count(*) FROM jobs), (SELECT count(*) FROM job_machines)") == [(0, 0)])

    # a board's web name (core/boards.py address_of) is read as its id, and grants nothing the id does not
    sql("INSERT INTO board_addresses (board, address) VALUES ('team', 'squad')")
    by_id, by_name = post("cy", action="put", **{**NEW, "author": "cy"}), post("cy", action="put", **{**NEW, "author": "cy", "board": "squad"})
    check("a caller off the board is refused by its web name as by its id", by_name == by_id and by_name[0] == 400 and "no member of the board team" in by_name[1].get("error", ""), (by_id, by_name))
    status, d = post("ann", action="put", **{**NEW, "name": "ops-web", "class": "operations", "board": "squad"})
    check("an operations job by the board's web name is still the admin's alone", status == 400 and "admin alone" in d.get("error", ""), (status, d))
    check("and neither refusal wrote a thing", sql("SELECT count(*) FROM jobs") == [(0,)])
    status, d = post("bo", action="put", **{**NEW, "author": "bo", "board": "Squad"})
    check("a put with the board's web name records its id", status == 200 and d["job"]["board"] == "team", (status, d))
    updated = sql("SELECT updated FROM jobs")
    status, d = post("bo", action="put", name="nightly", board="squad")
    check("a later put with the web name changes nothing", status == 200 and d["job"]["board"] == "team" and sql("SELECT updated FROM jobs") == updated, (status, d))
    sql("DELETE FROM jobs")
    sql("DELETE FROM board_addresses")

    status, d = post("bo", action="put", **{**NEW, "author": "bobby", "runs_as": "Team-Builder", "schedule": ["daily", "OnBootSec=5min"], "description_ko": KOREAN, "sign_ins": ["github", "mail-box", "github"],
                                            "here": {"machine": "BOX", "account": "dev"}})
    job = d.get("job") or {}
    check("a put records names as the registry writes them", status == 200 and d["created"] and (job["author"], job["member"], job["runs_as"]) == ("Bo", "Bo", "team-builder"), (status, d))
    check("a new job is on the caller's machine, switched on and never switched", job.get("machines") == [{"machine": "box", "account": "dev", "enabled": True, "switched_by": None, "switched_at": None}], job)
    check("a bare expression is an OnCalendar line, and sign-ins are kept once", job.get("schedule") == ["OnCalendar=daily", "OnBootSec=5min"] and job.get("sign_ins") == ["github", "mail-box"], job)
    check("the other description is kept as written", job.get("description_ko") == KOREAN, job)
    status, d = post("cy", action="put", **{**NEW, "name": "for-another", "author": "cy"})
    check("a member off the board records no job on it", status == 400 and "no member of the board" in d["error"], (status, d))

    # who writes: the token's record alone
    before = sql("SELECT * FROM jobs ORDER BY name"), sql("SELECT * FROM job_machines ORDER BY job, machine")
    mine = {k: v for k, v in NEW.items() if k not in ("author", "name")}
    for what, token, body, why in (
            ("a token with no member", "bare", {"action": "put", **NEW}, "no member's"),
            ("an operations mark with no member", "ops-only", {"action": "put", **NEW}, "no member's"),
            ("a token of no known member", "stranger", {"action": "put", **NEW}, "no member's"),
            ("a token with no record", "gone", {"action": "put", **NEW}, "no member's"),
            ("a remove by a token with no member", "bare", {"action": "remove", "name": "nightly"}, "no member's"),
            ("a put on a colleague's record", "di", {"action": "put", "name": "nightly", "description": "taken"}, "neither see nor write"),
            ("a put on a colleague's record with the operations mark", "di-ops", {"action": "put", "name": "nightly", "script": "/x"}, "neither see nor write"),
            ("a remove of a colleague's record", "di", {"action": "remove", "name": "nightly"}, "neither see nor write"),
            ("a remove of a member's record by the board's owner", "ann", {"action": "remove", "name": "nightly"}, "removed by the admin"),
            ("a remove of a member's machine row by the board's owner", "ann", {"action": "remove", "name": "nightly", "machine": "box"}, "removed by the admin"),
            ("a switch of a colleague's record", "di", {"action": "put", "name": "nightly", "enabled": False, "here": HERE}, "neither see nor write"),
            ("a change of member", "bo", {"action": "put", "name": "nightly", "member": "ann"}, "never changes"),
            ("a new record naming another member", "ann", {"action": "put", "name": "theirs", **mine, "member": "bo"}, "token's member"),
            ("another member as switched_by", "bo", {"action": "put", "name": "nightly", "enabled": False, "switched_by": "ann", "here": HERE}, "never another member"),
            ("a new operations job from a member token", "ann", {"action": "put", "name": "ops", **mine, "class": "operations"}, "admin alone"),
            ("a padded class word from a member token", "ann", {"action": "put", "name": "ops", **mine, "class": " operations "}, "admin alone"),
            ("a new server job from a member token", "ann", {"action": "put", "name": "srv", **mine, "class": "server", "board": "", "runs_as": ""}, "admin alone"),
            ("a user job turned into an operations job", "bo-ops", {"action": "put", "name": "nightly", "class": "operations"}, "into or out of class user")):
        status, d = post(token, **body)
        check(f"{what} is refused", status == 400 and why in d.get("error", ""), (status, d))
    status, d = post(action="put", **{**mine, "name": "ops", "class": "operations"})
    check("an operations token records an operations job, with no member", status == 200 and d["job"]["member"] is None and d["job"]["author"] == "Ann", (status, d))
    for what, body, why in (("put", {"action": "put", "name": "ops", "description": "taken"}, "admin alone"), ("remove", {"action": "remove", "name": "ops"}, "removed by the admin")):
        status, d = post("ann", **body)
        check(f"the board owner's {what} of an operations job is refused", status == 400 and why in d["error"], (status, d))
    status, d = post(action="put", name="ops", **{"class": "user"}, runs_as="team-builder")
    check("an operations job is not turned into a user job", status == 400 and "into or out of class user" in d["error"], (status, d))
    post(action="remove", name="ops")
    check("no refusal changed a record", before == (sql("SELECT * FROM jobs ORDER BY name"), sql("SELECT * FROM job_machines ORDER BY job, machine")))

    status, d = post("bo", action="put", name="nightly", member="bobby", here=HERE, description="the nightly export")
    check("a later put by the member keeps the member and the author", status == 200 and not d["created"] and d["job"]["member"] == "Bo" and d["job"]["author"] == "Bo", (status, d))
    status, d = post("bo", action="put", name="nightly", author="ann")
    check("the author is never changed, and the answer says so", status == 200 and d["job"]["author"] == "Bo" and d["notes"], (status, d))

    # one job on two machines
    status, d = post("bo", action="put", name="nightly", machine="second", here=HERE)
    check("naming another machine adds its row, under the caller's account", status == 200 and [(m["machine"], m["account"]) for m in d["job"]["machines"]] == [("box", "dev"), ("second", "dev")], (status, d))
    status, d = post("bo", action="put", name="nightly", machine="second", account="root", enabled=False, switched_by="bobby", here=HERE)
    rows_by = {m["machine"]: m for m in d["job"]["machines"]} if status == 200 else {}
    check("a switch is one machine's, and says who and when", status == 200 and rows_by["second"]["enabled"] is False and rows_by["second"]["account"] == "root" and rows_by["second"]["switched_by"] == "Bo"
          and rows_by["second"]["switched_at"] and rows_by["box"]["enabled"] is True and rows_by["box"]["switched_at"] is None, (status, d))
    status, rows = listed("Second")
    check("a read of one machine holds that machine's row alone", status == 200 and [r["name"] for r in rows] == ["nightly"] and [m["machine"] for m in rows[0]["machines"]] == ["second"], (status, rows))
    status, rows = listed()
    check("a read of all holds both rows", status == 200 and [len(r["machines"]) for r in rows] == [2], (status, rows))
    status, d = post("bo", action="remove", name="nightly", machine="second")
    status2, d2 = post("bo", action="remove", name="nightly", machine="box")
    check("a remove with a machine takes that row, and never the last", (status, d) == (200, {"removed": True}) and status2 == 400 and "only machine" in d2["error"], (d, d2))
    post("bo", action="put", name="nightly", machine="second", here=HERE)

    # an empty machine name is never "every machine", and nothing is switched off where the job is not
    status, d = post("bo", action="remove", name="nightly", machine="")
    status2, d2 = post("bo", action="put", name="nightly", machine="", here=HERE)
    check("an empty machine is refused, for a remove and for a put", status == 400 and status2 == 400 and "machine" in d["error"] and "machine" in d2["error"], (d, d2))
    status, d = post("bo", action="put", name="nightly", machine="third", enabled=False, here=HERE)
    check("switching off a machine the job is not on is refused", status == 400 and "not on third" in d["error"], (status, d))
    check("and neither wrote a thing", sql("SELECT machine FROM job_machines ORDER BY machine") == [("box",), ("second",)])

    # a job's name is a unit file's name
    for bad in ("../nightly", "a/b", "-x", "a..b", ".hidden"):
        status, d = post("bo", action="put", **{**mine, "name": bad})
        status2, d2 = post("bo", action="remove", name=bad)
        check(f"the name {bad!r} is refused", status == 400 and status2 == 400 and "unit file" in d["error"], (d, d2))
    status, d = post("bo", action="put", **{**mine, "name": "backup@nas.daily:x_1"})
    check("a unit file's name with `@`, `.` and `:` is taken", status == 200, (status, d))
    post("bo", action="remove", name="backup@nas.daily:x_1")
    status, d = post("bo", action="put", **{**mine, "name": "Nightly Backup Task"})
    check("a task name with spaces, as Windows has, is taken", status == 200 and d["job"]["name"] == "Nightly Backup Task", (status, d))
    post("bo", action="remove", name="Nightly Backup Task")
    status, d = post("bo", action="put", **{**mine, "name": "Photo Import (on connect)"})
    check("a task name with parentheses is taken", status == 200 and d["job"]["name"] == "Photo Import (on connect)", (status, d))
    post("bo", action="remove", name="Photo Import (on connect)")

    # a schedule line that is no calendar expression is refused, never stored as one: a Windows trigger is no timer line
    for bad in ("AtLogOn", "AtStartup", "LogonTrigger", "ONLOGON", "At log on", "OnCalendar=AtLogOn",
                "daily AtLogOn", "0 AtStartup", "OnBootSec=AtLogOn", "09:00 AtLogOn", "OnUnitActiveSec=5min AtStartup", "Mon AtStartup", "*-*-* 02:00 logon"):
        status, d = post("bo", action="put", **{**mine, "name": "windows-task", "schedule": [bad]})
        check(f"the schedule line {bad!r} is refused", status == 400 and "logon or startup trigger" in d["error"], (status, d))
    good = ["weekly", "Mon..Fri 09:00", "Saturday", "*-*-* 02:00", "09:00", "OnCalendar=Daily Asia/Seoul",
            "*-*-* *:00,15,30,45:00 Asia/Seoul", "Sun *-*-* 05:17:00 UTC", "*-*-03/3 08:40:00", "*:0/10", "OnBootSec=20s", "OnUnitActiveSec=1h 30min", "OnUnitActiveSec=3d"]
    status, d = post("bo", action="put", **{**mine, "name": "calendars", "schedule": good})
    check("calendar expressions are still taken", status == 200 and len(d["job"]["schedule"]) == len(good), (status, d))
    post("bo", action="remove", name="calendars")

    # a bad value is refused at once, whatever its shape: any member's token sends one, and it is checked inside the write
    def refused_in_time(line):
        def late(*_): raise TimeoutError
        old = signal.signal(signal.SIGALRM, late)
        signal.setitimer(signal.ITIMER_REAL, 1.0)
        try:
            jobs.schedule_of([line])
        except jobs.Refused:
            return True
        except TimeoutError:
            return False
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)
        return False
    for key in jobs.TIMER_KEYS:
        slow = [unit for unit in ("1", "1 ", "1     ", "1.1", "1s", "1m ", "*", "1-", "1:", "1,", "mon,", "mon-", "monday", "a/", "a_") if not refused_in_time((f"{key}=" + unit * 200)[:199] + "!")]
        check(f"a 200-character bad {key} value is refused within a second", not slow, slow)
    check("a date joined to its time with `T` is refused, as systemd refuses it", refused_in_time("OnCalendar=2026-01-01T02:00"))

    # a renamed member is the same member; the operations mark removes any job
    post("bo", action="put", **{**mine, "name": "renamed"})
    post("bo", action="put", **{**mine, "name": "renamed-too"})
    sql("UPDATE members SET name = 'Robert' WHERE name = 'Bo'")
    sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'Bo', 1 FROM members WHERE name = 'Robert'")
    status, d = post("bo", action="put", name="renamed", description="after the rename")
    check("a renamed member still changes their job, which takes the new name", status == 200 and d["job"]["member"] == "Robert", (status, d))
    status, d = post("bo", action="remove", name="renamed-too")
    check("a renamed member still removes their job", (status, d) == (200, {"removed": True}), (status, d))
    post("bo", action="remove", name="renamed")
    sql("DELETE FROM member_aliases WHERE alias = 'Bo'")
    sql("UPDATE members SET name = 'Bo' WHERE name = 'Robert'")
    sql("INSERT INTO members (name, ord) VALUES ('Dee', 3)")
    sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, 'team', 0, 'shared', 'member' FROM members WHERE name = 'Dee'")
    post("stranger", action="put", **{**mine, "name": "orphan"})
    sql("DELETE FROM member_boards WHERE member_id = (SELECT id FROM members WHERE name = 'Dee')")
    sql("DELETE FROM members WHERE name = 'Dee'")
    status, d = post("ann", action="remove", name="orphan")
    check("the board's owner does not remove a job whose member is gone", status == 400 and "removed by the admin" in d["error"], (status, d))
    status, d = post(action="remove", name="orphan")
    check("the admin removes a job whose member is gone", (status, d) == (200, {"removed": True}), (status, d))
    post("bo", action="put", **{**mine, "name": "squat"})
    status, d = post(action="remove", name="squat")
    check("the admin removes another member's job", (status, d) == (200, {"removed": True}), (status, d))

    # which jobs a token reads
    post("ann", action="put", **{**mine, "name": "private", "board": "ann", "runs_as": "ann-helper", "args": "--mine"})
    post(action="put", **{**mine, "name": "duty", "class": "operations"})
    post(action="put", name="srv", **{"class": "server"}, trigger="on-demand", description="a server job", here=HERE)
    for token, want in (("box", ["duty", "nightly", "private", "srv"]), ("bo-ops", ["duty", "nightly"]), ("ann", ["duty", "nightly", "private"]), ("bo", ["duty", "nightly"]), ("cy", [])):
        status, rows = listed(token=token)
        check(f"the {token} token reads {want}", status == 200 and [r["name"] for r in rows] == want, (status, rows))
    for token in ("bare", "ops-only", "gone"):
        status, text = listed(token=token)
        check(f"the {token} token reads nothing", status == 400 and "no member's" in text, (status, text))
    status, text = read("jobs", "bo", {"machine": "box", "member": "ann", "operations": "1"})
    check("the route reads by the token, never by the request's words", status == 200 and [r["name"] for r in json.loads(text)["jobs"]] == ["duty", "nightly"], (status, text))
    for name in ("private", "duty", "srv"):
        post(action="remove", name=name)

    # class, board and archive
    status, d = post("bo", action="put", name="nightly", board="ann", runs_as="ann-helper")
    check("a move to a board the member is not on is refused, and the member stays", status == 400 and "no member of the board" in d["error"] and sql("SELECT member, board FROM jobs WHERE name = 'nightly'") == [("Bo", "team")], (status, d))
    status, d = post(action="put", **{**mine, "name": "duty", "class": "operations", "board": "ann", "runs_as": "team-builder"})
    check("an operations job takes only an agent of its board", status == 400 and "runs_as" in d["error"], (status, d))
    post(action="put", **{**mine, "name": "duty", "class": "operations"})
    status, d = post(action="put", name="duty", **{"class": "server"})
    check("a change to server takes the board and the agent off and says so", status == 200 and (d["job"]["board"], d["job"]["runs_as"]) == (None, None) and d["notes"], (status, d))
    post(action="remove", name="duty")
    status, d = post("bo", action="put", name="nightly", trigger="one-off", schedule=[""])
    check("a one-off may have no schedule", status == 200 and d["job"]["schedule"] is None, (status, d))
    status, d = post("bo", action="put", name="nightly", archived=True)
    check("an archived job keeps its row and says when", status == 200 and d["job"]["archived"] and len(d["job"]["machines"]) == 2, (status, d))
    status, d = post("bo", action="put", name="nightly", archived=False)
    check("an archived job can be brought back", status == 200 and d["job"]["archived"] is None, (status, d))
    status, d = post("bo", action="put", name="nightly", trigger="repeating", schedule=["daily"], lane="bedrock", project="projects/x")
    status, d = post("bo", action="put", name="nightly", lane="")
    check("an empty value clears an optional field", status == 200 and d["job"]["lane"] is None and d["job"]["project"] == "projects/x", (status, d))
    status, d = post("bo", action="put", name="nightly", description="")
    check("an empty value of a needed field is refused", status == 400, (status, d))

    sql("DELETE FROM member_boards WHERE board = 'team' AND member_id = (SELECT id FROM members WHERE name = 'Bo')")
    sql("UPDATE agents SET board = 'ann' WHERE name = 'team-builder'")
    status, rows = listed("Box")
    one = next((r for r in rows if r["name"] == "nightly"), {}) if status == 200 else {}
    check("a read reports a member who left, and who gets the failures", one.get("member") == "Bo" and one.get("member_left") is True and one.get("member_now") == "Ann", (status, rows))
    check("a read reports a runs_as that left the board", one.get("runs_as_gone") is True, one)
    status, d = post("bo", action="put", name="nightly", description="taken back")
    status2, rows = listed(token="bo")
    check("a member who left the board neither writes nor reads their job there", status == 400 and "neither see nor write" in d["error"] and status2 == 200 and rows == [], (d, rows))
    status, d = post("ann", action="put", name="nightly", description="the nightly export, again")
    check("a record that no longer holds can still be edited, by the board's owner", status == 200, (status, d))
    sql("DELETE FROM agents")
    sql("DELETE FROM members")
    check("a rewrite of members and agents is not stopped by a job", sql("SELECT count(*) FROM jobs") == [(1,)])
    status, d = post("bo", action="remove", name="nightly")
    check("a member who is gone writes no more", status == 400 and "no member's" in d["error"], (status, d))
    sql("INSERT INTO members (name, ord) VALUES ('Bo', 9)")
    sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, 'team', 0, 'shared', 'owner' FROM members")
    status, d = post("bo", action="remove", name="nightly")
    status2, d2 = post("bo", action="remove", name="nightly")
    check("remove deletes once", (status, d, status2, d2) == (200, {"removed": True}, 200, {"removed": False}), (d, d2))
    check("and takes every machine's row", sql("SELECT count(*) FROM job_machines WHERE job = 'nightly'") == [(0,)])
    sql("DELETE FROM member_boards")
    check("another action is refused", post("bo", action="drop", name="nightly")[0] == 400)
    sql("DELETE FROM jobs")

    # ---------------------------------------------------------------- the client's verbs
    sql("INSERT INTO members (name, ord) VALUES ('Ann', 0)")
    sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, 'team', 0, 'shared', 'owner' FROM members")
    sql("INSERT INTO agents (name, board) VALUES ('team-builder', 'team')")
    tokens()
    client.post, client.get = via_post, via_get
    me, host = getpass.getuser(), client._this_host()
    USER = ("--class", "user", "--trigger", "repeating", "--job-board", "team", "--author", "ann", "--runs-as", "team-builder")
    rc, out, err = cli("post", "job", "put", "nightly", *USER, "--schedule", "daily", "--schedule", "OnBootSec=5min", "--sign-in", "github",
                       "--description", "the nightly export", "--project", "projects/x", "--args", "--fast --board team")
    check("post job put records it for this host and account", rc == 0 and out.startswith(f"recorded nightly: class user, board team, member Ann, runs as team-builder, on {host}/{me}"), (rc, out, err))
    check("an --args value that begins with -- is kept as typed", sql("SELECT args, sign_ins FROM jobs") == [("--fast --board team", ["github"])])
    rc, out, err = cli("post", "job", "put", "sys", "--class", "server", "--trigger", "repeating", "--author", "ann", "--scope", "system", "--schedule", "hourly", "--description", "a system timer")
    check("--scope system is the account root", rc == 0 and f"class server, on {host}/root" in out, (rc, out, err))
    for what, argv in (("no name", ["put"]), ("a flag with no value", ["put", "x", "--member"]), ("an unknown flag", ["put", "x", "--nope", "y"]), ("put's flag on remove", ["remove", "x", "--member", "y"]),
                       ("both --scope and --account", ["put", "x", "--scope", "system", "--account", "dev"]), ("--enabled that is neither", ["put", "x", "--enabled", "maybe"]),
                       ("--switched-by with no switch", ["put", "x", "--switched-by", "ann"])):
        rc, out, err = cli("post", "job", *argv)
        check(f"post job with {what} is a usage error", rc == 1 and "usage:" in err, (rc, out, err))
    rc, out, err = cli("post", "job", "put", "x", "--job-board", "team")
    check("a refusal is exit 1 with the reason", rc == 1 and "a new job needs" in err, (rc, out, err))
    cli("post", "job", "put", "nightly", "--machine", "second")
    cli("post", "job", "put", "nightly", "--machine", "second", "--enabled", "no", "--switched-by", "team-builder")
    rc, out, err = cli("get", "jobs")
    check("get jobs lists this host's rows", rc == 0 and len(out.splitlines()) == 2 and f"{host}\t{me}\tnightly\tuser\trepeating\tteam\tAnn\tteam-builder" in out and f"{host}\troot\tsys\tserver\trepeating\t-\t-\t-" in out, (rc, out, err))
    rc, out, err = cli("get", "jobs", "--json")
    got = {r["name"]: r for r in json.loads(out)["jobs"]} if rc == 0 and out.startswith("{") else {}
    night = got.get("nightly") or {}
    check("get jobs --json prints this host's records with every field of each, a member's name in lower case",
          sorted(got) == ["nightly", "sys"] and [night.get(k) for k in ("class", "board", "member", "args", "sign_ins", "schedule", "archived")]
          == ["user", "team", "ann", "--fast --board team", ["github"], ["OnCalendar=daily", "OnBootSec=5min"], None]
          and [(m["machine"], m["account"], m["enabled"]) for m in night["machines"]] == [(host, me, True)], (rc, out, err))
    rc, out, err = cli("get", "jobs", "--json", "--machine", "second")
    check("get jobs --json takes --machine, in either order", rc == 0 and [(r["name"], [m["machine"] for m in r["machines"]]) for r in json.loads(out)["jobs"]] == [("nightly", ["second"])], (rc, out, err))
    rc, out, err = cli("get", "jobs", "--all")
    check("get jobs --all has a line for each machine of a job", rc == 0 and len(out.splitlines()) == 3 and f"second\t{me}\tnightly" in out and "\tdisabled\t" in out, (rc, out, err))
    rc, out, err = cli("post", "job", "remove", "nightly", "--machine", "")
    check("post job remove with an empty --machine is refused, and the job stays", rc == 1 and "--machine is empty" in err and sql("SELECT count(*) FROM job_machines WHERE job = 'nightly'") == [(2,)], (rc, out, err))
    rc, out, err = cli("post", "job", "remove", "nightly", "--machine", "second")
    check("post job remove --machine takes that row", rc == 0 and out.strip() == "removed nightly from second", (rc, out, err))
    rc, out, err = cli("get", "jobs", "--machine", "second")
    check("get jobs of a machine with none says so", rc == 0 and "no job is recorded" in out, (rc, out, err))
    rc, out, err = cli("get", "jobs", "--machine", "second", "--json")
    check("get jobs --json of a machine with none is an empty list", rc == 0 and json.loads(out) == {"jobs": []}, (rc, out, err))

    # ---------------------------------------------------------------- the timers on disk and the drift
    user, system = T / "user", T / "system"
    user.mkdir(); system.mkdir(); (T / "repo").mkdir()
    job_drift.USER_DIR, job_drift.SYSTEM_DIR = str(user), str(system)
    job_drift.windows_host = lambda: False      # the box that runs this suite may itself be a Windows one
    (T / "repo" / "nightly.timer").write_text("[Unit]\nDescription=x\n[Timer]\nOnCalendar=daily\nOnBootSec=5min\nPersistent=true\n")
    (user / "nightly.timer").symlink_to(T / "repo" / "nightly.timer")
    (system / "sys.timer").write_text("[Timer]\nOnCalendar=hourly\n")
    (user / "snap.thing.timer").write_text("[Timer]\nOnCalendar=daily\n")
    (user / "each@.timer").write_text("[Timer]\nOnCalendar=daily\n")
    (system / "package.timer").symlink_to("/usr/lib/systemd/system/package.timer")
    (system / "masked.timer").symlink_to("/dev/null")
    rc, out, err = cli("get", "job-drift")
    check("timers that match their records are no drift, package, snap, template and masked ones left out", rc == 0 and out.strip() == f"2 timers on {host}, 0 drift", (rc, out, err))
    # a system unit that runs as a user of its own (User=): its record names that account, or root as before
    for name in ("walled", "moved"):
        cli("post", "job", "put", name, "--class", "server", "--trigger", "repeating", "--author", "ann", "--account", "job-" + name, "--schedule", "daily", "--description", "its own user")
    (system / "walled.timer").write_text("[Timer]\nOnCalendar=daily\n")
    (system / "walled.service").write_text("[Unit]\nDescription=x\n[Service]\nUser=job-walled\nExecStart=/bin/true\n")
    (system / "moved.timer").write_text("[Timer]\nOnCalendar=daily\nUnit=other.service\n")
    (system / "other.service").write_text("[Service]\nUser=nobody\n")
    (system / "other.service.d").mkdir()
    (system / "other.service.d" / "user.conf").write_text("[Service]\nUser=\nUser=job-moved\n")
    (system / "sys.service").write_text("[Service]\nUser=" + me + "\n")
    rc, out, err = cli("get", "job-drift", "--json")
    got = json.loads(out)
    check("a system timer is matched by its service's User=, by Unit= and drop-ins too; a record that says root still matches",
          rc == 0 and got["drift"] == [] and got["not_checked"] == [] and got["timers"] == 4, (rc, out, err))
    (system / "walled.service").write_text("[Service]\nUser=job-else\n")
    rc, out, err = cli("get", "job-drift", "--json")
    got = json.loads(out)
    check("a unit that runs as another user than its record names is still drift",
          rc == 3 and [(x["kind"], x["account"], x["name"]) for x in got["drift"]] == [("unrecorded", "root", "walled")] and got["not_checked"] == ["job-walled"], (rc, out, err))
    for name in ("walled", "moved"):
        cli("post", "job", "remove", name)
    for f in ("walled.timer", "walled.service", "moved.timer", "other.service", "sys.service"):
        (system / f).unlink()
    shutil.rmtree(system / "other.service.d")
    (user / "nightly.timer.d").mkdir()
    (user / "nightly.timer.d" / "later.conf").write_text("[Timer]\nOnCalendar=\nOnCalendar=weekly\n")
    check("a drop-in's empty line clears what came before", job_drift.installed(str(user), str(system), me)[(me, "nightly")] == ["OnCalendar=weekly"])
    (user / "by-hand.timer").write_text("[Timer]\nOnCalendar=daily\n")
    (user / "dangling.timer").symlink_to(T / "repo" / "gone.timer")
    (system / "sys.timer").unlink()
    rc, out, err = cli("get", "job-drift")
    lines = [x.split("\t")[:2] for x in out.splitlines()[:-1]]
    check("a hand-made timer, a dangling link, a changed schedule and a missing timer are drift",
          rc == 3 and sorted(lines) == sorted([["unrecorded", f"{me}/by-hand"], ["unrecorded", f"{me}/dangling"], ["schedule", f"{me}/nightly"], ["missing", "root/sys"]]), (rc, out, err))
    job_drift.windows_host = lambda: True
    rc, out, err = cli("get", "job-drift")
    lines = [x.split("\t")[:2] for x in out.splitlines()[:-1]]
    check("on a Windows machine a repeating job with no timer is shown as not checked, never as missing",
          rc == 3 and ["not-checked", "root/sys"] in lines and not any(x[0] == "missing" for x in lines) and out.strip().endswith("3 drift, 1 not checked"), (rc, out, err))
    rc, out, err = cli("get", "job-drift", "--json")
    got = json.loads(out)
    check("--json lists them apart from the drift", got["unread"] == [{"account": "root", "name": "sys"}] and "missing" not in {x["kind"] for x in got["drift"]}, (rc, out, err))
    for f in ("by-hand.timer", "dangling.timer"):
        (user / f).rename(T / f)
    (user / "nightly.timer.d" / "later.conf").rename(T / "later.conf")
    rc, out, err = cli("get", "job-drift")
    check("jobs not checked are not drift: exit 0", rc == 0 and out.strip().endswith("0 drift, 1 not checked"), (rc, out, err))
    for f in ("by-hand.timer", "dangling.timer"):
        (T / f).rename(user / f)
    (T / "later.conf").rename(user / "nightly.timer.d" / "later.conf")
    job_drift.windows_host = lambda: False
    cli("post", "job", "put", "asked", "--class", "operations", "--trigger", "on-demand", "--job-board", "team", "--author", "ann", "--description", "run when asked")
    rc, out, err = cli("get", "job-drift")
    check("an on-demand job with no timer is no drift", "asked" not in out, (rc, out, err))
    cli("post", "job", "put", "by-hand", "--class", "server", "--trigger", "one-off", "--author", "ann", "--description", "done", "--archived", "yes")
    rc, out, err = cli("get", "job-drift")
    check("a timer of an archived job is drift", f"archived\t{me}/by-hand" in out, (rc, out, err))
    cli("post", "job", "put", "elsewhere", "--class", "server", "--trigger", "repeating", "--author", "ann", "--account", "other", "--schedule", "daily", "--description", "another account")
    sql("DELETE FROM agents")
    rc, out, err = cli("get", "job-drift", "--json")
    got = json.loads(out)
    check("--json says each drift, the record's own included, and which accounts were not checked",
          rc == 3 and got["not_checked"] == ["other"] and {"runs-as-gone", "unrecorded", "missing", "schedule", "archived"} == {x["kind"] for x in got["drift"]}, (rc, out, err))
    rc, out, err = cli("post", "job", "remove", "sys")
    check("post job remove deletes the job", rc == 0 and out.strip() == "removed sys", (rc, out, err))
    # the token's record is written by mint, on the server box
    svc._CLIENTS = client.CLIENTS
    rc, out, err = cli("mint", "laptop-ann", "--member", "Ann")
    check("mint --member records whose token it is, with no operations mark", rc == 0 and svc._rights("laptop-ann") == ("Ann", False), (rc, out, err))
    cli("mint", "laptop-ann", "--rotate", "--member", "Ann", "--operations")
    check("mint --operations records the mark", svc._rights("laptop-ann") == ("Ann", True))
    rc, out, err = cli("mint", "laptop-ann")
    check("a second mint without --rotate is refused and keeps the record", rc == 1 and "--rotate" in out and svc._rights("laptop-ann") == ("Ann", True), (rc, out, err))
    rc, out, err = cli("mint", "laptop-ann", "--rotate")
    check("a --rotate that would drop the member is refused and keeps the record", rc == 1 and "--member" in out and svc._rights("laptop-ann") == ("Ann", True), (rc, out, err))
    for argv in (("--operations",), ("--member",), ("--nope", "x")):
        rc, out, err = cli("mint", "laptop-bo", *argv)
        check(f"mint {' '.join(argv)} is refused and mints nothing", rc == 1 and svc._rights("laptop-bo") == ("", False) and "laptop-bo" not in pathlib.Path(client.CLIENTS).read_text(), (rc, out, err))
    # a jobs-only token opens the two jobs routes and the decision-time read and nothing else, and no later mint widens it
    client_api._CLIENTS = client.CLIENTS
    rc, out, err = cli("mint", "box-jobs", "--member", "Ann", "--operations", "--jobs-only")
    made = pathlib.Path(client.TOKENS) / "box-jobs.token"
    bearer = "Bearer " + (made.read_text().strip() if made.is_file() else "")
    def request(what):
        return types.SimpleNamespace(headers={"authorization": bearer}, path_params={"what": what} if what else {}, query_params={}, scope={})
    check("mint --jobs-only mints a token with its member and mark", rc == 0 and svc._rights("box-jobs") == ("Ann", True), (rc, out, err))
    for what in ("job", "jobs", "decision-time"):
        check(f"a jobs-only token opens /client/{what}", client_api._client_machine(bearer, request(what)) == "box-jobs")
    for what in ("message", "whoami", "poll", "job-gap", ""):
        check(f"a jobs-only token opens no other route ({what or 'one with no verb'})", client_api._client_machine(bearer, request(what)) == "")
    check("a jobs-only token is no machine's where no request is given", client_api._client_machine(bearer) == "")
    for name, call, what in (("write", client_api.client_write, "message"), ("read", client_api.client_api, "whoami"), ("item read", client_api.client_item, "")):
        status = asyncio.run(call(request(what))).status_code
        check(f"the {name} route answers a jobs-only token 401", status == 401, status)
    before = pathlib.Path(client.CLIENTS).read_text(), made.read_text()
    for argv in ((), ("--member", "Ann", "--operations")):
        rc, out, err = cli("mint", "box-jobs", *argv)
        check(f"a re-mint without --jobs-only is refused and changes nothing ({len(argv)} flags)", rc == 1 and "--jobs-only" in out and (pathlib.Path(client.CLIENTS).read_text(), made.read_text()) == before, (rc, out, err))
    rc, out, err = cli("mint", "box-jobs", "--rotate", "--member", "Ann", "--operations", "--jobs-only")
    check("a re-mint with --jobs-only replaces the token and stays jobs-only", rc == 0 and made.read_text() != before[1] and json.loads(pathlib.Path(client.CLIENTS).read_text())["box-jobs"].get("jobs_only") is True, (rc, out, err))
    own = socket.gethostname()
    rc, out, err = cli("mint", own, "--member", "Ann", "--jobs-only")
    check("the server box's own name takes no jobs-only token: its puller's token would open nothing", rc == 1 and own not in json.loads(pathlib.Path(client.CLIENTS).read_text()), (rc, out, err))

    # ---------------------------------------------------------------- a second person, from their invite to its removal
    from stackshot.core import invites
    from stackshot.web.tools import invite as invite_tool
    GUEST = "guest@example.com"      # an invited person's member name is their address
    INVITES = invites.Settings(on=True, admins=("Ann",), link="https://board.example.com/setup", mcp_url="https://board.example.com/mcp", board="team", members_file=str(T / "members.json"))
    def boards_of(name):
        return [r[0] for r in sql("SELECT mb.board FROM member_boards mb JOIN members m ON m.id = mb.member_id WHERE m.name = %s ORDER BY mb.board", name)]
    for table in ("jobs", "agents", "member_boards", "members"):
        sql(f"DELETE FROM {table}")
    sql("INSERT INTO members (name, ord) VALUES ('Ann', 0)")
    for board, kind in (("team", "shared"), ("ann", "personal")):
        sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, %s, 0, %s, 'owner' FROM members", board, kind)
    sql("INSERT INTO agents (name, board) VALUES ('team-builder', 'team'), ('ann-helper', 'ann')")
    invites.register(GUEST, "Ann", INVITES)
    check("an invite puts the second person on the board and no other", boards_of(GUEST) == ["team"], boards_of(GUEST))
    cli("mint", "admin-box", "--member", "Ann", "--operations")
    cli("mint", "guest-box", "--member", GUEST)

    job = {"action": "put", "class": "user", "trigger": "repeating", "board": "team", "runs_as": "team-builder", "schedule": ["daily"], "description": "a nightly job", "here": HERE}
    for token, name, more in (("guest-box", "guest-job", {"author": GUEST}), ("admin-box", "ann-job", {"author": "Ann"}), ("admin-box", "ann-own", {"author": "Ann", "board": "ann", "runs_as": "ann-helper"}),
                              ("admin-box", "team-duty", {"author": "Ann", "class": "operations"})):
        status, d = post(token, name=name, **{**job, **more})
        check(f"{token} records {name}", status == 200, (status, d))
    status, d = post("admin-box", action="put", name="srv", **{"class": "server"}, trigger="on-demand", author="Ann", description="a server job", here=HERE)
    check("admin-box records srv", status == 200, (status, d))

    # the board view: their board's jobs, and of the user jobs their own alone
    status, rows = listed(token="guest-box")
    mine = {r["name"]: r for r in rows} if status == 200 else {}
    check("the second person's list holds their own job and their board's operations job alone", sorted(mine) == ["guest-job", "team-duty"], (status, rows))
    check("their job is recorded under their address, on their board", mine.get("guest-job", {}).get("member") == GUEST and mine["guest-job"]["board"] == "team" and mine["guest-job"]["member_left"] is False, mine)
    for machine, params in (("", {"member": "Ann", "operations": "1"}), ("box", {}), ("", {"board": "ann"})):
        status, text = read("jobs", "guest-box", {"machine": machine, **params})
        names = [r["name"] for r in json.loads(text)["jobs"]] if status == 200 else text
        check(f"no request words widen their list ({machine or 'every machine'}, {params})", names == ["guest-job", "team-duty"], (status, names))

    before = stored()
    for name in ("ann-job", "ann-own", "srv"):
        for what, body in (("switch off", {"action": "put", "enabled": False, "here": HERE}), ("change", {"action": "put", "description": "mine now"}), ("remove", {"action": "remove"})):
            status, d = post("guest-box", name=name, **body)
            check(f"the second person may not {what} {name}, and learns nothing of it", status == 400 and d.get("error") == jobs.HIDDEN, (status, d))
    for what, body in (("switch off their board's operations job", {"name": "team-duty", "enabled": False, "here": HERE}),
                       ("define an operations job", {**job, "name": "new-duty", "class": "operations", "author": GUEST}),
                       ("move their job to another board", {"name": "guest-job", "board": "ann", "runs_as": "ann-helper"})):
        status, d = post("guest-box", **{"action": "put", **body})
        check(f"the second person may not {what}", status == 400, (status, d))
    check("no refused write changed the record", stored() == before)

    said = invite_tool._removed(GUEST, INVITES, "Ann")
    check("removing the invite takes the board away", boards_of(GUEST) == [], (boards_of(GUEST), said))
    check("and revokes their machine token", "guest-box" not in json.loads(pathlib.Path(client.CLIENTS).read_text()), said)
    status, rows = listed(token="admin-box")
    after = {r["name"]: r for r in rows} if status == 200 else {}
    check("the very next read, the applier's included, says their job's member left", [n for n, r in after.items() if r["member_left"]] == ["guest-job"] and after["guest-job"]["member_now"] == "Ann", (status, rows))
    status, text = listed(token="guest-box")
    status2, d = post("guest-box", action="put", name="guest-job", description="still mine")
    check("the revoked token reads and writes nothing", (status, status2) == (400, 400) and "no member's" in text and "no member's" in d["error"], (text, d))
    cli("mint", "guest-again", "--member", GUEST)
    status, rows = listed(token="guest-again")
    status2, d = post("guest-again", action="put", name="guest-job", description="back again")
    check("a token made for them afterwards still reaches nothing of the board: the membership decides", (status, rows) == (200, []) and status2 == 400 and d.get("error") == jobs.HIDDEN, (rows, d))

    # a renamed machine: the rows written under its former name are read, changed and removed under either name
    table = T / "names.tsv"
    from stackshot.core import config as _cfg
    had = _cfg.CFG["paths"].get("fleet_names")
    try:
        post("admin-box", action="put", **{**NEW, "name": "moved"})
        post("admin-box", action="put", name="moved", machine="other", account="dev", here=HERE)
        table.write_text("crate\tcrate\ta\t\t\tid-1\tbox\n")
        _cfg.CFG["paths"]["fleet_names"] = str(table)
        status, rows = listed("crate", token="admin-box")
        got = [(r["name"], [m["machine"] for m in r["machines"]]) for r in rows if r["name"] == "moved"] if status == 200 else rows
        check("renamed: a read under the new name holds the job recorded under the old, shown under the new", got == [("moved", ["crate"])], (status, got))
        status, d = post("admin-box", action="put", name="moved", machine="crate", account="ops", here=HERE)
        check("renamed: a put under the new name changes that row and adds none", status == 200 and sorted((m["machine"], m["account"]) for m in d["job"]["machines"]) == [("crate", "ops"), ("other", "dev")], (status, d))
        status, d = post("admin-box", action="remove", name="moved", machine="crate")
        check("renamed: a remove under the new name takes that row", (status, d) == (200, {"removed": True}), (status, d))
        status, d = post("admin-box", action="remove", name="moved", machine="other")
        check("renamed: ...and the last row is still never removed alone", status == 400 and "only machine" in d["error"], (status, d))
    finally:
        _cfg.CFG["paths"]["fleet_names"] = had
        post("admin-box", action="remove", name="moved")

    pg_ctl("-m", "immediate", "stop"); started = False
    rc, out, err = cli("get", "job-drift")
    check("a record that cannot be read is exit 1, never no drift", rc == 1 and "not checked" in err and "0 drift" not in out, (rc, out, err))
finally:
    if started:
        subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-m", "immediate", "-w", "-t", "60", "stop"], capture_output=True, env=ENV, timeout=120)
    shutil.rmtree(T, ignore_errors=True)
finish()
