"""Scenario test for the brain records (stackshot/registry/migrations/0010, registry/brains.py, core/brain_records.py, `stackshot brains`) and the fixed job `stackshot personal-boards`
(core/personal_job.py). Only a THROWAWAY Postgres cluster on a unix socket in the scratch folder, stopped when the suite ends. The brain database server and the token maker are stand-ins, and
`systemctl` is a stand-in program on PATH that writes down its arguments: no unit is linked, enabled or started.

Covers: below 0010 a board is made and the run says the record was not written; `brains seed` (a dry run writes nothing, --apply writes, a repeat keeps what is there, a destination given is written);
owners read from the memberships; board-create writes the record; the job is off unless set, makes nothing while a setting is missing, makes and finishes a due personal board (cap, Google client, units,
front door entries, the sign-in service's token check and verify secret, record), changes nothing on a second run, finishes on the next run a board whose units failed, and will not write a backend list that would replace an included one.

    tests/run-suite brain_records   -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root."""
import contextlib, glob, io, json, os, pathlib, re, shutil, socket, subprocess, sys, tomllib, traceback
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": brain records scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

PG = next((d for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")] if d and os.access(os.path.join(d, "initdb"), os.X_OK)), None)
if PG is None:
    print("skipped: the brain records scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the brain records scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="brains-", short=True))
DATA, SOCK = T / "data", T / "sock"; SOCK.mkdir()
CONFIG, MEMBERS, BOARDS, CALLS = T / "stackshot.toml", T / "members.json", T / "boards", T / "systemctl.log"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, ("-".join(["brains", "throwaway", "credential", "0123456789"]) + "\n").encode()); os.close(fd)
for d in ("store", "state", "home", "bin"):
    (T / d).mkdir()
VOYAGE, GOOGLE = T / "voyage.env", T / "google.env"
for path, text in ((VOYAGE, "VOYAGE_API_KEY=" + "v" * 20), (GOOGLE, "STACKSHOT_GOOGLE_CLIENT_ID=" + "client-id-fixture\nSTACKSHOT_GOOGLE_CLIENT_SECRET=" + "c" * 24)):
    path.write_text(text + "\n"); path.chmod(0o600)
fake = T / "bin" / "systemctl"
fake.write_text(f'#!/bin/sh\necho "$@" >> "{CALLS}"\n[ -e "{T}/systemctl.fails" ] && exit 1\nexit 0\n'); fake.chmod(0o755)

toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Ann")
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "pages"), ("state", T / "state"), ("secrets", T / "secrets"), ("project_touch", T / "touch"), ("rules", T / "RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
DOOR = (f'\n[frontdoor]\nidentity_secret_file = "{T}/identity.key"\nmembers_file = "{MEMBERS}"\n'
        f'[[frontdoor.backends]]\nname = "main"\nkind = "board"\nurl = "http://127.0.0.1:8010/mcp"\ntoken_file = "{T}/main.token"\n'
        f'[[frontdoor.backends]]\nname = "main-brain"\nkind = "brain"\nboard = "main"\nurl = "http://127.0.0.1:3001/mcp"\ntoken_file = "{T}/main-brain.token"\n'
        f'[frontdoor_signin]\nboard_verify_url = "http://127.0.0.1:8010/frontdoor/verify"\nverify_secret_file = "{T}/verify.key"\n'
        f'board_verify_urls = {{ old = "http://127.0.0.1:8011/frontdoor/verify" }}\n'
        f'[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n')
MADE = (f'[board_create]\nboards_dir = "{BOARDS}"\ngbrain_program = "{sys.executable}"\nvoyage_env_file = "{VOYAGE}"\ngoogle_env_file = "{GOOGLE}"\npersonal_port_base = 18100\n'
        f'personal_backup_destination = "operator"\n[board_create.brain_server]\nhost = "127.0.0.1"\nport = 5999\nadmin_user = "admin"\n')
def configure(job):
    CONFIG.write_text(toml + DOOR + MADE.replace("personal_port_base", ("personal_job = true\n" if job else "") + "personal_port_base"), encoding="utf-8")
configure(False)
os.environ.update(STACKSHOT_CONFIG=str(CONFIG), STACKSHOT_AUTH="off", HOME=str(T / "home"), PATH=f"{T / 'bin'}{os.pathsep}{os.environ['PATH']}")
for k in ("STACKSHOT_URL", "STACKSHOT_FLEET_DIR"): os.environ.pop(k, None)
for k in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"): os.environ[k] = os.devnull
MEMBERS.write_text(json.dumps({"Ann": {"boards": ["main", "main-brain"], "emails": ["ann@example.com"]}}), encoding="utf-8"); MEMBERS.chmod(0o640)

from stackshot import cli
from stackshot.core import access_log, invites
from stackshot.core import board_create as bc


class Server:
    def __init__(self): self.roles, self.dbs = set(), set()
    def state(self, login, database): return login in self.roles, database in self.dbs
    def create(self, login, database, comment, password): self.roles.add(login); self.dbs.add(database)
    def drop(self, login, database): self.roles.discard(login); self.dbs.discard(database)
    def address(self, login, database): return f"postgresql://{login}@127.0.0.1:5999/{database}"
    def admin_address(self, database): return self.address("admin", database)
    def env(self, login, password): return {}
    def admin_env(self): return {}
    def prepare(self, database): pass
    def hand_over(self, database, login): pass


class Minter:
    def mint(self, name, url, gbrain_home, env=None): return "gbrain_" + "t" * 32


SERVER = Server()
bc.PsqlServer, bc.GbrainMinter = (lambda settings: SERVER), (lambda program: Minter())


SAID = []                                            # what every `personal-boards` run wrote: the job's unit logs all of it
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}")      # not the `login@127.0.0.1` of a database address

def run(*argv):
    out = io.StringIO()
    access_log.LOG.handlers.clear(); access_log._handler_ready = False      # its journal lines go where this run's output goes, as in a unit
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = cli.main(list(argv))
        except SystemExit as e:
            code = e.code
        except Exception:      # noqa: BLE001  (a crash is a failed check with its trace, not the end of the suite)
            code = "crash"; out.write(traceback.format_exc())
    if argv[0] == "personal-boards":
        SAID.append(out.getvalue())
    return code, out.getvalue()

def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)

def sql(q, *args):
    with psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres", autocommit=True) as c:
        cur = c.execute(q, args)
        return cur.fetchall() if cur.description else []

def provision(*extra):
    return subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                           "--password-file", str(PWFILE), "--migrate", *extra], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)

def records():
    code, out = run("brains", "list", "--json")
    return {r["board"]: r for r in json.loads(out)} if code == 0 else {"_failed": out}

def board_names():
    return sorted(d.name for d in BOARDS.iterdir()) if BOARDS.is_dir() else []


started = False
try:
    init = subprocess.run([f"{PG}/initdb", "-D", str(DATA), "-U", "postgres", "--auth-local=trust", "-E", "UTF8", "--no-instructions"], capture_output=True, text=True, env=ENV, timeout=300)
    check("initdb makes the throwaway cluster", init.returncode == 0, init.stderr[-400:])
    if init.returncode != 0: finish()
    (DATA / "pg_hba.conf").write_text("local all postgres trust\nlocal all all scram-sha-256\n")
    st = pg_ctl("-l", str(T / "pg.log"), "-o", f"-c listen_addresses= -c unix_socket_directories={SOCK} -c port={PORT} -c fsync=off -c log_statement=none", "start"); started = st.returncode == 0
    check("the throwaway cluster starts", started, st.stderr[-300:])
    if not started: finish()
    check("--migrate --through 9 applies", provision("--through", "9").returncode == 0)
    code, out = run("registry", "import", "--write")
    check("the registry is loaded from the members file", code == 0, out)

    code, out = run("board-create", "team", "ann@example.com", "--port", "18010", "--yes")
    check("below 0010 a board is made and the record is said not written", code == 0 and "brain record of team not written" in out and "--migrate" in out, out)
    code, out = run("brains", "list")
    check("below 0010 the listing names the command", code == 1 and "registry_provision.py --migrate" in out, out)

    p = provision("--through", "10")
    check("--migrate applies 10", p.returncode == 0 and "10" in p.stdout and sql("SELECT schema_version FROM registry_state") == [(10,)], (p.stdout, p.stderr[-300:]))

    code, out = run("brains", "seed")
    check("a dry run says what it would record and writes nothing", code == 0 and "main: would record" in out and "team: would record" in out and sql("SELECT count(*) FROM brains") == [(0,)], out)
    code, out = run("brains", "seed", "--apply", "--backup", "nosuch=operator")
    check("a destination for no board here is refused", code == 2 and sql("SELECT count(*) FROM brains") == [(0,)], out)
    code, out = run("brains", "seed", "--apply", "--backup", "main=own-drive")
    got = records()
    team_id = (BOARDS / "team" / "board.id").read_text().strip() if (BOARDS / "team" / "board.id").is_file() else "?"
    check("--apply records each board with a brain", code == 0 and set(got) == {"main", "team"}, (out, got))
    check("a hosted record says the database, login, port and address", got.get("team", {}) == {"board": "team", "mode": "hosted", "cluster": "127.0.0.1:5999", "database": "brain_" + team_id, "login": "brain_" + team_id,
          "port": 18011, "url": "http://127.0.0.1:18011/mcp", "daily_cap_usd": None, "maintenance": True, "backup_destination": None, "owners": got.get("team", {}).get("owners")}, got.get("team"))
    check("a board whose brain runs already is attached, with the destination given", got.get("main", {}).get("mode") == "attached" and got["main"]["url"] == "http://127.0.0.1:3001/mcp" and got["main"]["backup_destination"] == "own-drive", got.get("main"))
    check("the owners are the board's members with the role owner", got.get("team", {}).get("owners") == [n for (n,) in sql("SELECT m.name FROM member_boards l JOIN members m ON m.id = l.member_id WHERE l.board = 'team' AND l.role = 'owner'")], got.get("team"))
    code, out = run("brains", "seed", "--apply", "--backup", "team=company-drive")
    check("a repeat keeps what is there and writes a destination given", code == 0 and "main: kept" in out and records()["team"]["backup_destination"] == "company-drive" and records()["main"]["backup_destination"] == "own-drive", out)

    code, out = run("board-create", "lab", "ann@example.com", "--port", "18020", "--yes")
    check("board-create writes the record", code == 0 and "brain record of lab: written" in out and records().get("lab", {}).get("port") == 18021, out)

    sql("UPDATE member_emails SET email = email")
    MEMBERS_BEFORE = board_names()
    from stackshot.core import invites
    invites.register("bo@example.com", "Ann", invites.Settings(board="main", members_file=str(MEMBERS)))
    bo = next((n for (n,) in sql("SELECT m.name FROM members m JOIN member_emails e ON e.member_id = m.id WHERE e.email = 'bo@example.com'")), "")
    CONFIG.write_text(CONFIG.read_text().replace('personal_backup_destination = "operator"\n', 'personal_backup_destination = "operator"\npersonal_accounts = "registered"\n'))
    MADE = MADE.replace('personal_backup_destination = "operator"\n', 'personal_backup_destination = "operator"\npersonal_accounts = "registered"\n')
    code, out = run("personal-boards")
    check("the job is off unless set", code == 0 and "off" in out and board_names() == MEMBERS_BEFORE, out)
    configure(True)
    CONFIG.write_text(CONFIG.read_text().replace(f'google_env_file = "{GOOGLE}"\n', ""))
    code, out = run("personal-boards")
    check("while a setting is missing the job names it and makes nothing", code == 2 and "google_env_file" in out and board_names() == MEMBERS_BEFORE, out)

    configure(True)
    (T / "systemctl.fails").touch()
    code, out = run("personal-boards")
    made = [n for n in board_names() if n not in MEMBERS_BEFORE]
    name = next((n for n in made if n.startswith("bo")), "none")
    home = BOARDS / name
    check("each due member's board is made, and marked unfinished where its units fail", code == 1 and len(made) == 2 and all((BOARDS / n / bc.PENDING).is_file() for n in made) and "not finished" in out, out[-900:])
    check("and its front door entry is not written yet", f'name = "{name}"' not in CONFIG.read_text())
    (T / "systemctl.fails").unlink(); CALLS.write_text("")
    code, out = run("personal-boards")
    check("the next run finishes it", code == 0 and not (home / bc.PENDING).exists() and f"{name} is finished" in out, out)
    config = tomllib.loads((home / "stackshot.toml").read_text()) if home.is_dir() else {}
    check("its brain has the daily cap", config.get("brain_db", {}).get("spend_cap_usd_per_day") == 10, config.get("brain_db"))
    env = (home / "secrets" / "oauth.env").read_text() if home.is_dir() else ""
    check("it has the Google sign-in client, no placeholder", "client-id-fixture" in env and "REPLACE-WITH" not in env.split("\n# STACKSHOT_PORTAL_TOKEN")[-1].replace("placeholders", ""), None)
    calls = CALLS.read_text()
    check("its units are linked, enabled and started, and the front door restarted", "--user link " in calls and all(f"--user enable --now stackshot-{k}-{name}.service" in calls for k in ("board", "brain", "spend"))
          and "--user try-restart stackshot-frontdoor.service" in calls, calls)
    backends = {b["name"]: b for b in tomllib.loads(CONFIG.read_text())["frontdoor"]["backends"]}
    check("both front door entries are in the config, the brain's marked personal", {name, f"{name}-brain"} <= set(backends) and backends.get(f"{name}-brain", {}).get("personal") is True and {"main", "main-brain"} <= set(backends), sorted(backends))
    signin = tomllib.loads(CONFIG.read_text()).get("frontdoor_signin", {})
    urls = signin.get("board_verify_urls", {})
    wanted = {"old": "http://127.0.0.1:8011/frontdoor/verify"}
    for n in made:
        port = tomllib.loads((BOARDS / n / "stackshot.toml").read_text())["server"]["port"]
        wanted[n] = f"http://127.0.0.1:{port}/frontdoor/verify"
    check("the sign-in service is told each new board's token check, and keeps the ones it had", urls == wanted, urls)
    check("each new board reads the sign-in service's verify secret",
          all(tomllib.loads((BOARDS / n / "stackshot.toml").read_text())["behind_frontdoor"]["verify_secret_file"] == signin.get("verify_secret_file") for n in made), None)
    check("the sign-in service is restarted", "--user try-restart stackshot-signin.service" in calls, calls)
    r = records().get(name, {})
    check("its record has the owner, the cap and the destination", bool(bo) and r.get("owners") == [bo.split("@")[0]] and r.get("daily_cap_usd") == 10 and r.get("backup_destination") == "operator", r)
    before, listed = CONFIG.read_bytes(), board_names(); CALLS.write_text("")
    code, out = run("personal-boards")
    check("a second run changes nothing", code == 0 and CONFIG.read_bytes() == before and board_names() == listed and CALLS.read_text() == "", (out, CALLS.read_text()))

    def theirs(start):
        return [n for n in board_names() if n == start or n.startswith(start + "-")]

    def finished(start):
        got = theirs(start)
        return len(got) == 1 and not (BOARDS / got[0] / bc.PENDING).exists() and f'name = "{got[0]}-brain"' in CONFIG.read_text()

    # a member link that fails once
    invites.register("cy@example.com", "Ann", invites.Settings(board="main", members_file=str(MEMBERS)))
    real_join = invites.join
    def refused(*a, **k): raise invites.InviteError("the entry of cy@example.com is busy")
    invites.join = refused
    code, out = run("personal-boards")
    invites.join = real_join
    check("a failed member link is said, and the board stays unfinished", code == 1 and len(theirs("cy")) == 1 and (BOARDS / theirs("cy")[0] / bc.PENDING).is_file(), out[-900:])
    code, out = run("personal-boards")
    check("the next run resumes that board, links the member and finishes it", code == 0 and finished("cy"), (theirs("cy"), out[-900:]))

    # a process killed after the board's config is written: nothing is taken away
    class Killed(BaseException): pass
    def die(*a, **k): raise Killed()
    invites.register("dee@example.com", "Ann", invites.Settings(board="main", members_file=str(MEMBERS)))
    real = bc._git_init, bc.shutil.rmtree, SERVER.drop
    bc._git_init, bc.shutil.rmtree, SERVER.drop = die, (lambda *a, **k: None), (lambda *a: None)
    try:
        run("personal-boards")
    except Killed:
        pass
    bc._git_init, bc.shutil.rmtree, SERVER.drop = real
    check("a killed run leaves a half-made board", len(theirs("dee")) == 1 and (BOARDS / theirs("dee")[0] / "stackshot.toml").is_file() and not (BOARDS / theirs("dee")[0] / "brain.token").exists(), theirs("dee"))
    code, out = run("personal-boards")
    check("the next run resumes that board and finishes it", code == 0 and finished("dee"), (theirs("dee"), out[-900:]))

    said = "".join(SAID)
    check("no run of the job writes a member's address", "personal-boards" in said and not ADDRESS.search(said), sorted(set(ADDRESS.findall(said))))
    check("no run of the job asks for steps it takes itself", "Next, by hand" not in said and "Nothing is started" not in said and "not installed, enabled or started" not in said, said[-600:])
    listed = run("brains", "list")[1] + run("brains", "list", "--json")[1]
    check("the listing names an owner without an address", "owners" in listed and not ADDRESS.search(listed), sorted(set(ADDRESS.findall(listed))))

    from stackshot.core import personal_job as job
    forms = T / "signin-forms.toml"
    head = f'[frontdoor_signin]\nboard_verify_url = "http://127.0.0.1:8010/frontdoor/verify"\n'
    south, east = "http://127.0.0.1:8011/frontdoor/verify", "http://127.0.0.1:8012/frontdoor/verify"
    for what, body, had in (("no table yet", head, {}),
                            ("an inline table", head + f'board_verify_urls = {{ south = "{south}" }}  # kept\n[other]\nx = 1\n', {"south": south}),
                            ("a table of its own", head + f'[frontdoor_signin.board_verify_urls]\nsouth = "{south}"\n', {"south": south})):
        forms.write_text(body)
        wrote, again = job.add_verify_url(forms, "east", east), job.add_verify_url(forms, "east", east)
        got = tomllib.loads(forms.read_text())["frontdoor_signin"].get("board_verify_urls")
        check(f"board_verify_urls takes a new board: {what}", wrote and not again and got == {**had, "east": east}, forms.read_text())
    forms.write_text("[server]\nport = 1\n")
    check("a config with no sign-in service is left alone", not job.add_verify_url(forms, "east", east) and forms.read_text() == "[server]\nport = 1\n")
    inc, base = T / "inc.toml", T / "base.toml"
    base.write_text(DOOR); inc.write_text(f'include = "{base}"\n')
    try:
        job.add_entries(inc, "zed", bc.edge_text("zed", 18300, T, 18301, "", True))
        said = ""
    except job.JobError as e:
        said = str(e)
    check("a backend list that would replace an included one is not written", "would replace" in said and inc.read_text() == f'include = "{base}"\n', said)
except Exception:      # noqa: BLE001
    check("no error outside a check", False, traceback.format_exc()[-900:])
finally:
    if started:
        pg_ctl("-m", "immediate", "stop")
finish()
