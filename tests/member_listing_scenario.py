"""Scenario: a member lists their own session as an agent after it has registered (service/member_scope.py `reports_alone`, service/projects.py `post project-agent`).

A session that registers or polls before it is listed is in the heartbeat and on no roster yet. Its name is listed when the machines of the listing member alone report it
and nothing else holds it: no registry row, no other board, no open item. A report counts for the member its token named then, and for the name it carried. A file that cannot be read
refuses. Every other name stays refused. The fleet view is the one the server writes from the reports itself
(no STACKSHOT_FLEET_DIR), so a report is seen here as in service.

    tests/run-suite member_listing        -> exit 0 / 1"""
import asyncio, contextlib, json, logging, os, pathlib, re, sys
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
from stackshot.fleet import client as _client_tool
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
    try:
        return write("sambox", "project-agent", project=project, name=name, role="main", front=True, mandate="talks to Sam", sender=SAM)
    except Exception as e:      # noqa: BLE001 - a crash is a failed check, not the end of the scenario
        return 500, {"error": repr(e)}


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

# ---------------------------------------------------------------- a report vouches for a name only when it carries it
SMEE = made("home-smee")
says("sambox", 32, "home-smee-main")
says("sambox", 32, "")
listed("a later report of the same machine with no name takes nothing away", SMEE, "home-smee-main")


def letter(machine):
    return (_clients.load()["machines"].get(machine) or {}).get("letter")


for n, bird, how in ((41, "crake", "registers"), (42, "snipe", "polls")):
    old, new, name = f"oldbox-{bird}", f"newbox-{bird}", f"home-{bird}-main"
    project = made(f"home-{bird}")
    _client_tool.mint(old, "Pat Example")
    says(old, n, name)
    was = letter(old)
    check(f"{old} is revoked", _client_tool.revoke(old))
    _client_tool.mint(new, SAM)
    says(new, n + 30, f"home-{bird}-own")      # a session of its own gives the box its machine letter
    if how == "registers":
        says(new, n, "")
    else:
        check(f"{new} polls", polled(new, [{"uuid": uid(n)}]) == 200)
    check(f"{new} has the letter {old} had, and the old name stands", was and letter(new) == was and _clients.load()["sessions"][uid(n)].get("name") == name, (was, letter(new)))
    refused(f"another's session a new member machine {how} with no name", project, name)

SHAG = made("home-shag")
says("sambox", 43, "home-shag-main")
check("another machine says it saw the session", write("patbox", "seen", uuid=uid(43))[1].get("ok") is True)
refused("a session another machine has touched without its name since", SHAG, "home-shag-main")

# ---------------------------------------------------------------- a token minted again under the same name for another member
_client_tool.mint("sparebox", SAM)
says("sparebox", 44, "home-kite-main")
_client_tool.mint("sparebox", "Kim Example")
status, out = write("sparebox", "project", name="home-kite", scope="work", sender="Kim Example")
check("the other member makes a project", status == 200, (status, out))
KITE = (out.get("project") or {}).get("id", "")


def kim_is_refused(label):
    status, out = write("sparebox", "project-agent", project=KITE, name="home-kite-main", role="main", front=True, mandate="talks to Kim", sender="Kim Example")
    check(f"{label}: not listed", status == 409 and "is a session that is not this board's" in str(out.get("error")) and agent_row("home-kite-main") is None, (status, out))


kim_is_refused("a session the token reported while it was another member's")
says("sparebox", 44, "")
kim_is_refused("... and after the token reports it with no name")

# ---------------------------------------------------------------- the report counts only while its token still names the member, and only for the name it carried
SWAN = made("home-swan")
_client_tool.mint("lostbox", SAM)
says("lostbox", 61, "home-swan-main")
check("lostbox is revoked", _client_tool.revoke("lostbox"))
refused("a name the member's since-revoked machine reported", SWAN, "home-swan-main")
_client_tool.mint("lostbox", SAM)
listed("... and listed once that machine has a token of theirs again", SWAN, "home-swan-main")

GREBE = made("home-grebe")
says("sambox", 62, "home-grebe-main")
links = T / "sala" / letter("sambox") / "sessions.json"      # the fleet tool's row of a session renamed while it sleeps: the view takes the new name, the server's record and its stamp keep the old
links.parent.mkdir(exist_ok=True)
links.write_text(json.dumps({uid(62): {"name": "home-grebe-renamed", "sleeping": "2026-10-22T21:00:00Z"}}), encoding="utf-8")
says("sambox", 63, "home-grebe-own")      # any report writes the view again
rec = _clients.load()["sessions"][uid(62)]
view = {v.get("name") for k, v in sr._sessions_index().items() if k == uid(62)}
check("the view has the new name and the record's stamp the old", view == {"home-grebe-renamed"} and rec.get("by", {}).get("name") == "home-grebe-main", (view, rec))
refused("a name no report of the member's machine has carried", GREBE, "home-grebe-renamed")
says("sambox", 62, "home-grebe-renamed")
listed("... and listed once the machine reports it under that name", GREBE, "home-grebe-renamed")
links.unlink()

# ---------------------------------------------------------------- what cannot be read answers no
@contextlib.contextmanager
def broken(path, text="{"):
    """`path` holds `text`, which does not parse; afterwards it is as it was."""
    was = path.read_text(encoding="utf-8") if path.exists() else None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    try:
        yield
    finally:
        path.unlink() if was is None else path.write_text(was, encoding="utf-8")




def refused_while(n, bird, label, breaking):
    """The member's session is refused while `breaking` holds a file unreadable, and listed once it reads again."""
    project, name = made(f"home-{bird}"), f"home-{bird}-main"
    says("sambox", n, name)
    with breaking:
        refused(label, project, name)
    listed(f"... and listed once that reads ({bird})", project, name)


@contextlib.contextmanager
def unlistable(folder):
    """`folder`, made for this, cannot be listed."""
    folder.mkdir()
    folder.chmod(0)
    try:
        yield
    finally:
        folder.chmod(0o700)
        folder.rmdir()


for n, bird, label, path, text in ((51, "tystie", "an item file that does not parse", T / "store/a/3.json", "{"),
                                   (52, "shank", "an item file that is no object", T / "store/a/3.json", "[]"),
                                   (53, "ouzel", "another board's record that does not parse", other / "store" / _boards.RECORD_FILE, "{"),
                                   (54, "plover", "another board's roles file that does not parse", other / "state" / _boards.ROLES_FILE, "{"),
                                   (55, "wader", "another board's config that does not parse", _boards.boards_dir() / "torn" / "stackshot.toml", "["),
                                   (56, "eider", "the home instance's config that does not parse", _boards.boards_dir().parent / "stackshot.toml", "[")):
    refused_while(n, bird, label, broken(path, text))
if os.geteuid():      # the superuser reads any folder
    refused_while(57, "egret", "a folder of item files that cannot be listed", unlistable(T / "store/b"))

print(f"member_listing: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
