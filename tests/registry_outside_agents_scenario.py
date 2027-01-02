"""Scenario test for the record of outside agents (stackshot/registry/migrations/0011, registry/outside_agents.py, the calls of service/outside_agents.py, `client.py post outside-agent`, `get outside-agents`).
Only a THROWAWAY Postgres cluster: initdb in a scratch folder, a unix socket in that folder and no TCP, stopped and removed when the suite ends. No other cluster is ever connected to.

Covers: below 0011 the calls answer 503 with the command to run and the registry is still read; the table's own constraints; who may register, change, end and list what (a member, another member, an admin with
and without the operations mark, a token of no member); several agents of one member, two of one product among them; the names that are refused (an agent's, a member's, an alias, a board's, another member's in
use or ended); a renamed member keeps theirs; the cached read carries the record; the client's commands.

    tests/run-suite registry_outside_agents   -> exit 0 / 1
Skipped, with the reason printed, where there are no Postgres server binaries (initdb, pg_ctl) or the suite runs as root (Postgres refuses to run as root)."""
import asyncio, contextlib, glob, io, json, os, pathlib, re, shutil, socket, subprocess, sys, types
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)
def finish():
    print(("ok" if not fails else "FAILED") + f": registry outside agents scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""), flush=True)
    sys.exit(1 if fails else 0)

def pg_bin():
    for d in sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True) + [os.path.dirname(shutil.which("initdb") or "")]:
        if d and os.access(os.path.join(d, "initdb"), os.X_OK) and os.access(os.path.join(d, "pg_ctl"), os.X_OK): return d
    return None

PG = pg_bin()
if PG is None:
    print("skipped: the registry outside agents scenario (no Postgres server binaries: initdb and pg_ctl)", flush=True); sys.exit(0)
if os.geteuid() == 0:
    print("skipped: the registry outside agents scenario (running as root, which Postgres refuses)", flush=True); sys.exit(0)

import psycopg

T = pathlib.Path(_scratch.mkdtemp(prefix="regout-", short=True))
DATA, SOCK = T / "data", T / "sock"; SOCK.mkdir()
CONFIG = T / "stackshot.toml"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
ENV = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
PASSWORD = "-".join(["regout", "throwaway", "credential", "0123456789"])
PWFILE = T / "registry.password"
fd = os.open(PWFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, (PASSWORD + "\n").encode()); os.close(fd)
for d in ("store", "state", "home", "fleet"):
    (T / d).mkdir()
toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Ann")      # the config's one person is the instance's admin
for key, val in (("repo", T), ("store", T / "store"), ("markdown", T / "board.md"), ("brain", T / "pages"), ("state", T / "state"), ("secrets", T / "secrets"), ("project_touch", T / "touch"), ("rules", T / "RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
CONFIG.write_text(toml + f'\n[registry_database]\nhost = "{SOCK}"\nport = {PORT}\npassword_file = "{PWFILE}"\ncache_seconds = 0\n\n[board_create]\nmembers_file = "{T / "members.json"}"\n', encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=str(CONFIG), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet")); os.environ.pop("STACKSHOT_URL", None)
os.environ["HOME"] = str(T / "home")

from stackshot.fleet import client
from stackshot.registry import outside_agents as record, reader
from stackshot.service import agent_keys as ak, jobs as jobs_svc, outside_agents as svc
from stackshot.web.routes import client_api

HOMES = {"roster-only": "team"}      # an old name of an agent, say: the roster knows it and no row of `agents` does
WORLD = ak.World(board="team", board_of=HOMES.get, is_person=lambda w: False)
ak.load_world = lambda: WORLD

def provision(*extra):
    return subprocess.run([sys.executable, os.path.join(STACK, "tools", "registry_provision.py"), "--admin-dsn", f"host={SOCK} port={PORT} dbname=postgres user=postgres",
                           "--password-file", str(PWFILE), "--migrate", *extra], capture_output=True, text=True, env=ENV, timeout=300, stdin=subprocess.DEVNULL)
def pg_ctl(*args):
    return subprocess.run([f"{PG}/pg_ctl", "-D", str(DATA), "-w", "-t", "60", *args], capture_output=True, text=True, env=ENV, timeout=120)
def sql(q, *args):
    with psycopg.connect(f"host={SOCK} port={PORT} dbname=registry user=postgres", autocommit=True) as c:
        cur = c.execute(q, args)
        return cur.fetchall() if cur.description else []

jobs_svc._CLIENTS = T / "clients.json"      # what `mint --member [--operations]` writes
jobs_svc._CLIENTS.write_text(json.dumps({"box": {"member": "Ann", "operations": True}, "ann": {"member": "ann"}, "bo": {"member": "Bo"}, "bo-old": {"member": "bobby"}, "bo-ops": {"member": "Bo", "operations": True},
                                         "cy": {"member": "Cy"}, "bare": {}, "ops-only": {"operations": True}, "stranger": {"member": "dee"}}))
def put(token, name, product=None, **more): return svc.post(token, {"action": "put", "name": name, **({"product": product} if product is not None else {}), **more})
def end(token, name): return svc.post(token, {"action": "end", "name": name})
def listed(token):
    status, _, text = svc.listing(token)
    return status, (json.loads(text)["agents"] if status == 200 else text)
def names(token): return [r["name"] for r in listed(token)[1]]
def read():
    reader.reset()
    return reader.read()

CALLER = ["box"]
def via_post(what, body, timeout=20.0, raw=None): return client_api._client_post(CALLER[0], what, body)
def via_get(what, key="", timeout=10.0, **extra):
    resp = asyncio.run(client_api._client_api_read(types.SimpleNamespace(query_params={**({"key": key} if key else {}), **extra}), CALLER[0], what))
    return resp.status_code, resp.body.decode()
def cli(token, *argv):
    CALLER[0] = token
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = client.main(["client.py", *argv])
    return rc, out.getvalue(), err.getvalue()

def takes(**row):
    """Whether the table takes the row."""
    row = {"name": "x-app", "member": "Ann", "product": "chat app", **row}
    try:
        sql(f"INSERT INTO outside_agents ({', '.join(row)}) VALUES ({', '.join(['%s'] * len(row))})", *row.values())
        sql("DELETE FROM outside_agents WHERE name = %s", row["name"])
        return True
    except (psycopg.errors.CheckViolation, psycopg.errors.NotNullViolation, psycopg.errors.UniqueViolation):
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
    prov = provision("--through", "10")
    check("--migrate --through 10 applies", prov.returncode == 0, prov.stderr[-300:])
    sql("UPDATE registry_state SET loaded = true")
    sql("INSERT INTO boards (name, kind) VALUES ('ann', 'personal'), ('team', 'shared')")
    for i, name in enumerate(("Ann", "Bo", "Cy")):
        sql("INSERT INTO members (name, ord) VALUES (%s, %s)", name, i)
    sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'bobby', 0 FROM members WHERE name = 'Bo'")
    sql("INSERT INTO member_boards (member_id, board, ord, kind, role) SELECT id, 'team', 0, 'shared', 'owner' FROM members")
    sql("INSERT INTO agents (name, board) VALUES ('Team-Builder', 'team')")
    sql("INSERT INTO board_addresses (board, address) VALUES ('team', 'squad')")

    # ---------------------------------------------------------------- before the migration
    status, d = put("bo", "bo-app", "chat app")
    check("below 0011 a write is 503 and names the command", status == 503 and "registry_provision.py --migrate" in d["error"], (status, d))
    status, text = listed("bo")
    check("below 0011 a read is 503 and names the command", status == 503 and "registry_provision.py --migrate" in text, (status, text))
    got = read()
    check("below 0011 the registry is read as before, with no record", got.state == "database" and [n for n, _ in got.members] == ["Ann", "Bo", "Cy"] and got.outside is None, got)
    prov = provision("--through", "11")
    check("--migrate applies 11", prov.returncode == 0 and "11" in prov.stdout and sql("SELECT schema_version FROM registry_state") == [(11,)], (prov.stdout, prov.stderr[-300:]))

    sql("INSERT INTO members (name, ord) VALUES ('Dora Lee', 9)")

    # ---------------------------------------------------------------- the table's own rules
    check("the table takes a good row", takes())
    for what, row in (("an upper-case name", {"name": "My-App"}), ("a name of two words", {"name": "my app"}), ("a name with an owner in front", {"name": "ann/app"}), ("a name that ends with a hyphen", {"name": "app-"}),
                      ("a name of 41 letters", {"name": "a" * 41}), ("no member", {"member": ""}), ("no product", {"product": ""})):
        check(f"the table refuses {what}", not takes(**row))

    # ---------------------------------------------------------------- a member's own
    status, d = put("bo", "Bo-App", "Chat App")
    check("a member registers one, its name in lower case, for the member of the token", status == 200 and d["created"] and (d["agent"]["name"], d["agent"]["member"], d["agent"]["product"], d["agent"]["ended"]) == ("bo-app", "Bo", "Chat App", None), (status, d))
    check("and several, two of one product among them", put("bo", "bo-app-two", "Chat App")[0] == 200 and put("bo-old", "bo-helper", "assistant")[0] == 200 and names("bo") == ["bo-app", "bo-app-two", "bo-helper"], listed("bo"))
    status, d = put("bo", "cy-app", "chat app", member="Cy")
    check("the request's own word for the member counts for nothing", status == 200 and d["agent"]["member"] == "Bo", d)
    check("another member registers theirs", put("cy", "cy-real", "assistant")[0] == 200 and names("cy") == ["cy-real"], listed("cy"))
    status, d = put("bo", "bo-app", "another app")
    check("a later put changes the product alone", status == 200 and not d["created"] and d["agent"]["product"] == "another app", d)
    status, d = put("bo", "bo-app")
    check("and one that names no product changes nothing", status == 200 and d["agent"]["product"] == "another app", d)

    for what, token, name, product, why in (
            ("a new one with no product", "bo", "new-app", None, "needs product"), ("a product with a line break", "bo", "new-app", "a\nb", "product says"), ("a name of two words", "bo", "new app", "x", "one word"),
            ("no name", "bo", None, "x", "one word"), ("a token of no member", "bare", "new-app", "x", "no member's"), ("an operations token of no member", "ops-only", "new-app", "x", "no member's"),
            ("a token whose member is gone", "stranger", "new-app", "x", "no member's"), ("an unknown token", "nobody", "new-app", "x", "no member's"),
            ("an agent's name", "bo", "team-builder", "x", "taken"), ("a name only the roster has", "bo", "roster-only", "x", "taken"), ("the same with a number", "bo", "roster-only-2", "x", "taken"), ("a label of the checklist", "bo", "done", "x", "taken"), ("a member's name", "bo", "cy", "x", "taken"), ("their own name", "bo", "bo", "x", "taken"),
            ("a member's alias", "cy", "bobby", "x", "taken"), ("a board's name", "bo", "team", "x", "taken"), ("a board's address", "bo", "squad", "x", "taken"),
            ("a word of the checklist", "bo", "you", "x", "taken"), ("the cold call's label", "bo", "cold-call", "x", "taken"), ("a member's name in hyphens", "bo", "dora-lee", "x", "taken"), ("a member's name and `board`", "bo", "cy-board", "x", "taken"),
            ("a session's id", "bo", "00000000-0000-4000-8000-000000000001", "x", "never a session's id"), ("another member's agent", "cy", "bo-app", "x", "taken"),
            ("another member's agent, for the admin too", "box", "bo-app", "x", "taken")):
        before = sql("SELECT * FROM outside_agents ORDER BY name")
        status, d = put(token, name, product)
        check(f"{what} is refused and nothing is written", status == 400 and why in d["error"] and sql("SELECT * FROM outside_agents ORDER BY name") == before, (status, d))
    check("the refusal of a taken name does not say whose it is", "Bo" not in put("cy", "bo-app", "x")[1]["error"])
    check("an action that is none is refused", svc.post("bo", {"action": "remove", "name": "bo-app"})[0] == 400)

    # ---------------------------------------------------------------- end, and take up again
    before = sql("SELECT * FROM outside_agents ORDER BY name")
    for token in ("cy", "ann", "bo-ops", "bare"):
        status, d = end(token, "cy-real" if token == "bo-ops" else "bo-app")
        check(f"{token} may not end another member's", status == 400 and sql("SELECT * FROM outside_agents ORDER BY name") == before, (status, d))
    check("and is told the same of one that does not exist", end("cy", "bo-app")[1]["error"].replace("bo-app", "x") == end("cy", "no-such")[1]["error"].replace("no-such", "x"))
    check("a member ends theirs", end("bo", "bo-app") == (200, {"ended": True}) and end("bo", "bo-app") == (200, {"ended": False}))
    row = next(r for r in listed("bo")[1] if r["name"] == "bo-app")
    check("the row stays and says when", bool(row["ended"]), row)
    check("an ended name is never another member's", put("cy", "bo-app", "x")[0] == 400)
    status, d = put("bo", "bo-app")
    check("its member takes it up again", status == 200 and not d["created"] and d["agent"]["ended"] is None, d)
    check("the admin ends anyone's, with the operations mark", end("box", "bo-app") == (200, {"ended": True}))
    check("the admin lists everyone's, and without the mark their own", set(names("box")) == {"bo-app", "bo-app-two", "bo-helper", "cy-app", "cy-real"} and names("ann") == [], (listed("box"), listed("ann")))
    check("a token of no member lists none", listed("bare")[0] == 400)

    # ---------------------------------------------------------------- what moves under it
    sql("INSERT INTO agents (name, board) VALUES ('bo-helper', 'team')"); HOMES["bo-helper"] = "team"
    check("a name an agent of a board took since is said to have no effect", {r["name"]: r["taken_inside"] for r in listed("bo")[1]} == {"bo-app": False, "bo-app-two": False, "bo-helper": True, "cy-app": False}, listed("bo"))
    sql("UPDATE members SET name = 'Beau' WHERE name = 'Bo'"); sql("INSERT INTO member_aliases (member_id, alias, ord) SELECT id, 'Bo', 1 FROM members WHERE name = 'Beau'")
    check("a renamed member keeps theirs, listed under the new name", {r["member"] for r in listed("bo")[1]} == {"Beau"} and put("bo", "bo-app-two", "assistant")[0] == 200, listed("bo"))
    got = read()
    check("the cached read carries the record", got.outside["bo-app"].ended and got.outside["bo-app-two"] == record.Entry("bo-app-two", "Bo", "assistant", False), got.outside)
    sql("ALTER TABLE outside_agents RENAME COLUMN product TO other")
    got = read()
    check("a table that cannot be read costs its own record alone: the members are read", got.state == "database" and len(got.members) == 4 and got.outside is None, got)
    sql("ALTER TABLE outside_agents RENAME COLUMN other TO product")
    check("and is read again when it can be", read().outside is not None)
    for i in range(record.MAX):
        sql("INSERT INTO outside_agents (name, member, product) VALUES (%s, 'Cy', 'x')", f"many-{i}")
    status, d = put("cy", "one-too-many", "x")
    check("a member has a bounded number", status == 400 and str(record.MAX) in d["error"], d)
    sql("DELETE FROM outside_agents WHERE name LIKE 'many-%%'")

    # ---------------------------------------------------------------- the client's commands
    client.post, client.get = via_post, via_get
    rc, out, err = cli("cy", "post", "outside-agent", "put", "cy-chat", "--product", "chat app")
    check("post outside-agent put registers one", rc == 0 and out == "registered cy-chat: chat app, acts for Cy\n", (rc, out, err))
    rc, out, err = cli("cy", "post", "outside-agent", "put", "cy-chat", "--product", "assistant")
    check("and changes it", rc == 0 and out.startswith("updated cy-chat: assistant"), (rc, out, err))
    check("end stops it, and a second end says so", cli("cy", "post", "outside-agent", "end", "cy-chat")[:2] == (0, "ended cy-chat\n") and cli("cy", "post", "outside-agent", "end", "cy-chat")[:2] == (0, "cy-chat was ended already\n"))
    rc, out, err = cli("cy", "get", "outside-agents")
    check("get outside-agents lists the member's own, one line each", rc == 0 and out.splitlines() == ["cy-chat\tassistant\tCy\tended", "cy-real\tassistant\tCy\tin use"], (rc, out, err))
    rc, out, err = cli("cy", "get", "outside-agents", "--json")
    check("--json gives the records", rc == 0 and [r["name"] for r in json.loads(out)["agents"]] == ["cy-chat", "cy-real"], (rc, out, err))
    for argv in (("post", "outside-agent"), ("post", "outside-agent", "put"), ("post", "outside-agent", "put", "x", "--product"), ("post", "outside-agent", "end", "x", "--product", "y"), ("get", "outside-agents", "--all")):
        rc, out, err = cli("cy", *argv)
        check(f"{' '.join(argv)} prints the usage", rc == 1 and err.startswith("usage: client.py post outside-agent"), (rc, out, err))
    rc, out, err = cli("cy", "post", "outside-agent", "put", "cy")
    check("a refusal is exit 1 with the reason", rc == 1 and "the name is taken" in err, (rc, out, err))

    # ---------------------------------------------------------------- a database that is gone
    pg_ctl("stop", "-m", "immediate"); started = False
    status, d = put("bo", "late-app", "x")
    check("with the database down a write is 503 and names the error's class alone", status == 503 and str(SOCK) not in d["error"] and PASSWORD not in d["error"], (status, d))
    status, text = listed("bo")
    check("and so is a read", status == 503 and str(SOCK) not in text, (status, text))
finally:
    if started: pg_ctl("stop", "-m", "immediate")
    shutil.rmtree(T, ignore_errors=True)
finish()
