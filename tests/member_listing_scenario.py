"""Scenario: a member lists their own session as an agent after it has registered (service/member_scope.py `reports_alone`, service/projects.py `post project-agent`).

A session that registers or polls before it is listed is in the heartbeat and on no roster yet. Its name is listed when the machines of the listing member alone report it
and nothing else holds it: no registry row, no other board, no open item. Every other name stays refused. The fleet view is the one the server writes from the reports itself
(no STACKSHOT_FLEET_DIR), so a report is seen here as in service.

    tests/run-suite member_listing        -> exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles

tmp = _scratch.mkdtemp(prefix="memberlisting-"); T = pathlib.Path(tmp)
OWNER, MEMBER, THIRD = "owner@example.test", "second@example.test", "third@example.test"
SAM = "Sam Example"      # the listing member
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = (_instance.drop_members(toml) + f'\n[[members]]\nname = "Pat Example"\nadmin = true\nemails = ["{OWNER}"]\n'
        f'\n[[members]]\nname = "{SAM}"\nemails = ["{MEMBER}"]\nagents = ["sam-helper"]\n\n[[members]]\nname = "Kim Example"\nemails = ["{THIRD}"]\n')
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(HOME=f"{tmp}/home", STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
for name in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(name, None)
for d in ("store/a", "sala/a", "brain/projects", "secrets", "state", "home"):
    (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
(T / "secrets/clients.json").write_text(json.dumps({"sambox": {"member": SAM}, "kimbox": {"member": "Kim Example"}, "patbox": {"member": "Pat Example"}, "plainbox": {}}))


def registry(*names):
    """The fleet tool's registry: one retired session per name."""
    rows = {sid: {"id": sid, "name": name, "aliases": [], "state": "retired", "created": "2026-10-21T21:00:00Z", "retired_at": "2026-10-22T21:00:00Z",
                  "transcripts": [{"id": sid, "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "import"}]} for n, name in enumerate(names) for sid in (uid(800 + n),)}
    (T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T21:00:00Z", "sessions": rows}))


def uid(n): return f"00000000-0000-4000-8000-{n:012d}"


registry()
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.core import boards as _boards
from stackshot.fleet import clients as _clients
from stackshot.core import roster as _rosters
from stackshot.projects import roster_read as _roster_read
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import client_api as _client_api
_web_publish._publish = lambda: None
caller = [""]
_oauth._who = lambda: caller[0]      # the signed-in identity, as the server's sign-in would answer it


def write(machine, what, /, **body):
    """(status, reply) of one client write."""
    return _client_api._client_post(machine, what, body)


def polled(machine, sessions):
    """One `/client/poll` of `machine` reporting `sessions`. The token check is stood in for."""
    body = json.dumps({"sessions": sessions, "wait": 0}).encode()
    async def receive(): return {"type": "http.request", "body": body, "more_body": False}
    was, _client_api._client_machine = _client_api._client_machine, lambda authorization, request=None: machine
    try:
        req = _client_api.Request({"type": "http", "method": "POST", "path": "/client/poll", "query_string": b"", "path_params": {"what": "poll"}, "headers": []}, receive)
        return asyncio.run(_client_api.client_write(req)).status_code
    finally:
        _client_api._client_machine = was


def says(machine, n, name):
    """`machine` registers the session `n` under `name`; the report has to be taken, or the case below tries nothing."""
    status, out = write(machine, "register", uuid=uid(n), name=name)
    check(f"{machine} registers {name}", status == 200, (status, out))


def made(name):
    """A project the member's machine makes -> its id."""
    status, out = write("sambox", "project", name=name, scope="work", sender=SAM)
    check(f"the member makes the project {name}", status == 200, (status, out))
    return (out.get("project") or {}).get("id", "")


def listing(project, name):
    return write("sambox", "project-agent", project=project, name=name, role="main", front=True, mandate="talks to Sam", sender=SAM)


def agent_row(name):
    """The record entry of the agent `name` (None: no project lists it)."""
    rec = json.loads((T / "store/project-record.json").read_text())
    return next((a for e in rec["projects"].values() for n, a in (e.get("agents") or {}).items() if n.casefold() == name.casefold()), None)


def refused(label, project, name):
    status, out = listing(project, name)
    check(f"{label}: not listed", status == 409 and "is a session that is not this board's" in str(out.get("error")) and agent_row(name) is None, (status, out, agent_row(name)))


def listed(label, project, name):
    status, out = listing(project, name)
    check(f"{label}: listed as the member's", status == 200 and (agent_row(name) or {}).get("member") == SAM, (status, out, agent_row(name)))


# ---------------------------------------------------------------- the member's own machines alone report it
TERN = made("home-tern")
says("sambox", 1, "home-tern-main")
listed("a session the member's machine registered", TERN, "home-tern-main")
(T / "brain/projects/home-tern.md").write_text("---\ntype: project\ntitle: Tern\nstatus: active\n---\n\n# Tern\n", encoding="utf-8")
p.cmd_registry(quiet=True)
(T / "store/a/2.json").write_text(json.dumps({"id": "2", "subject": "[home] item 2", "description": "- Goal: done\n- It lives here\n- Done when done", "status": "open",
                                              "metadata": {"project": "projects/home-tern", "mover": "sam-helper", "next": "sam-helper: send it", "check": "unit_active fixture.service"}}))
caller[0] = MEMBER
try:
    res = str(asyncio.run(server.mcp.call_tool("update", {"item_id": "a2", "sender": SAM, "mover": "home-tern-main", "dropped": [1], "next": ["home-tern-main: send it"]})))
except Exception as e:      # noqa: BLE001
    res = str(e)
caller[0] = ""
meta = json.loads((T / "store/a/2.json").read_text())["metadata"]
check("... and the member then makes it an item's mover", meta.get("mover") == "home-tern-main", (res, meta))
TEAL = made("home-teal")
check("sambox polls", polled("sambox", [{"uuid": uid(1), "name": "home-tern-main"}, {"uuid": uid(2), "name": "home-teal-main"}]) == 200)
listed("a session the member's machine polled", TEAL, "home-teal-main")

# ---------------------------------------------------------------- someone else's report
for machine, n, bird, whose in (("kimbox", 11, "rail", "another member's machine"), ("patbox", 12, "gannet", "the owner's machine"), ("plainbox", 13, "skua", "a token with no member")):
    project = made(f"home-{bird}")
    says(machine, n, f"home-{bird}-main")
    refused(f"a name {whose} reports", project, f"home-{bird}-main")
AUK = made("home-auk")
says("sambox", 14, "home-auk-main")
says("patbox", 15, "Home-Auk-Main")
refused("a name both the member's machine and the owner's report, in another letter case", AUK, "home-auk-main")
SMEW = made("home-smew")
says("sambox", 16, "home-smew-main")
says("patbox", 16, "home-smew-main")
refused("a session the owner's machine reported after the member's", SMEW, "home-smew-main")

# ---------------------------------------------------------------- something else holds the name
PETREL = made("home-petrel")
says("sambox", 21, "home-petrel-main")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] item 1", "description": "- Goal: done\n- It lives here\n- Done when done", "status": "open",
                                              "metadata": {"project": "projects/home-tern", "mover": "home-petrel-main", "next": "home-petrel-main: do the thing"}}))
refused("a name an open item holds", PETREL, "home-petrel-main")
KNOT = made("home-knot")
says("sambox", 22, "home-knot-main")
registry("home-knot-main", "home-knot-main")      # two rows carry it, so it resolves to neither: the registry holds it all the same
refused("a name the registry holds, two retired sessions'", KNOT, "home-knot-main")
registry()

DUNLIN = made("home-dunlin")
says("sambox", 23, "home-dunlin-main")
other = _boards.boards_dir() / "other"
assert str(other).startswith(str(T)), other      # the isolated HOME's, never the box's own boards
for d in ("store", "state"):
    (other / d).mkdir(parents=True)
(other / "stackshot.toml").write_text(f'[paths]\nstore = "{other}/store"\nstate = "{other}/state"\n', encoding="utf-8")
(other / "store" / _boards.RECORD_FILE).write_text(json.dumps({_boards.RECORD_SECTION: {"p1": {"page": "projects/elsewhere", "status": "active", "agents": {"home-dunlin-main": {}}}}}))
refused("a name another board's record lists", DUNLIN, "home-dunlin-main")

SCAUP = made("home-scaup")
says("sambox", 24, "home-scaup-main")
_load = _roster_read.load_roster


def _placed_elsewhere():
    ros = _load()
    ros.entries["home-scaup-main"] = _rosters.Entry(name="home-scaup-main", board="another-board", kind="session", front=True)
    return ros


_roster_read.load_roster = _placed_elsewhere
refused("a name the roster places on another board", SCAUP, "home-scaup-main")
_roster_read.load_roster = _load

# ---------------------------------------------------------------- a record that does not say which machine reported it (written by an earlier server) counts for nobody
RUFF = made("home-ruff")
says("sambox", 31, "home-ruff-main")
st = _clients.load()
st["sessions"][uid(31)].pop("by", None)
_clients.STATE.write_text(json.dumps(st))
refused("a record that names no reporting machine", RUFF, "home-ruff-main")
says("sambox", 31, "home-ruff-main")
listed("the same session once its machine reports it again", RUFF, "home-ruff-main")

print(f"member_listing: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
