"""Scenario test for releasing one named session to another machine (fleet/clients.py `release` / `restore`, tools/release_session.py). A scratch server state and the real poll checks; no network.

A session runs on the old machine, then moves to a builder VM (a board-held token). The server refuses the VM its id and name until an operator releases it.

  1  before    the VM is refused the id, the name and the lines
  2  release   one named session goes to one machine; lines are counted and none is dropped; the old row is saved
  3  holds     the old machine's heartbeat and hook, replayed, take nothing back; a third machine is refused; the VM gets no other session
  4  restore   the old rows come back as they were, and the pin is gone

    tests/run-suite release_session      -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, time, datetime

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="releasesession-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()), timezone=None, home=True, sessions="sala")
for name in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(name, None)
for d in ("store/a", "sala/a", "brain/projects", "secrets", "state"):
    (T / d).mkdir(parents=True, exist_ok=True)
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
(T / "secrets/clients.json").write_text(json.dumps({"oldbox": {}, "vmbox": {}, "thirdbox": {}, "memberbox": {"member": "Sam Example"}}))


def uid(n): return f"00000000-0000-4000-8000-{n:012d}"


NAME, SID, OTHER, OTHER_SID = "mover-one", uid(1), "stayer-two", uid(2)
PERM = uid(50)
SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(perm, name, sid):
    return {"id": perm, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "import"}]}


(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {PERM: row(PERM, NAME, SID)}}))

os.environ.pop("STACKSHOT_FLEET_DIR", None)      # the readers read the view the server writes from its client record, as on a server
# the session is one of this board's own agents, as its project's page and record say
(T / "brain/projects/alpha.md").write_text(f"---\ntype: project\ntitle: Alpha\nstatus: active\nagents:\n  background:\n    {NAME}: builds\n    {OTHER}: keeps the notes\n---\n\n# Alpha\n")
from stackshot.projects import pages as _pages
_stored_roles.follow(_pages, T / "store", T / "brain")
_pages.cmd_registry(quiet=True)
from stackshot.core import config as _cfg
from stackshot.fleet import clients as _clients, inbox as _inbox, owners as _owners, sessions_registry as _sr
from stackshot.service import member_scope as _scope
from stackshot.web.routes import client_api as _api

_sr.TTL = 0
# the fleet tool's store: the old machine's sleep mark on the old conversation, which it goes on publishing after the move
_cfg.CFG["client"] = {**_cfg.CFG.get("client", {}), "session_links": str(T / "sala")}
(T / "sala/a/sessions.json").write_text(json.dumps({SID: {"name": NAME, "url": "", "sleeping": SEEN}}))
_cfg.CFG["vm_github"] = {**_cfg.CFG.get("vm_github", {}), "machine": "vmbox", "sessions": [NAME]}
_cfg.CFG["web"] = {**_cfg.CFG.get("web", {}), "client_api_under_name": True}

ran, fails = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


def rows(): return _clients.load()["sessions"]
def letter(machine): return _clients.load()["machines"][machine]["letter"]
def on(machine): return set(_clients.sessions_on(machine))


def poll(machine, *sessions):
    """What the poll route does with a machine's heartbeat."""
    recs = [{"uuid": sid, "name": name, "name_source": "user"} for sid, name in sessions]
    _clients.checkin(machine, _api._may_report(machine, recs))


VM = "machine:vmbox"
HEARTBEAT = ((SID, NAME), (OTHER_SID, OTHER))      # the old machine's last word, replayed below
poll("oldbox", *HEARTBEAT)
poll("vmbox"); poll("thirdbox"); poll("memberbox")
lines = [_inbox.put(NAME, "a line by name", kind="msg"), _inbox.put(PERM, "a line by permanent id", kind="msg"), _inbox.put(OTHER, "another session's", kind="msg")]


def waiting(): return sorted(str(x["id"]) for x in _inbox._items())


ALL = waiting()

check("before: the old machine's sleep mark is read", SID in _clients.sleeping_sessions(), _clients.sleeping_sessions())

# ---- 1 before
check("before: the VM is refused the id", not _scope.may_claim(VM, SID))
check("before: and the name, under a new id too", not _scope.may_report(VM, uid(9), NAME))
check("before: and its lines", not _scope.may_take(VM, SID, NAME))

# ---- 2 release
sys.path.insert(0, os.path.join(STACK, "tools"))
import release_session as tool


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = tool.main(list(argv))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


for label, argv, want in (("a machine that never checked in", ("release", NAME, "--to", "nobox"), "never checked in"), ("a session no other machine holds", ("release", "nobody-here", "--to", "vmbox"), "no other machine"),
                          ("no machine named", ("release", NAME), "--to"), ("a restore of nothing", ("restore", NAME), "not released")):
    before = _clients.STATE.read_bytes()
    code, out = run(*argv)
    check(f"refused: {label}", code not in (0, None) and want in out and _clients.STATE.read_bytes() == before, (code, out))

# an ownership record that names the old machine holds the lines back from every other one
_cfg.state(_owners.FILE).write_text(json.dumps({"owners": {NAME: {"machine": "oldbox", "epoch": 2, "state": "owned", "at": 0}}}))
saved_row = dict(rows()[SID])

code, out = run("release", NAME, "--to", "vmbox")
check("release: done", code == 0, (code, out))
check("release: the count before and after is printed", "waiting lines before: 2" in out and "waiting lines after: 2" in out, out)
check("release: no line is dropped", waiting() == ALL, waiting())
check("release: the old row is saved", _clients.load()["released"][NAME]["rows"][SID] == saved_row, _clients.load().get("released"))
check("release: the row is the VM's", SID in on("vmbox") and SID not in on("oldbox"))
check("release: the other session stays", OTHER_SID in on("oldbox") and OTHER_SID not in on("vmbox"))
check("release: the VM may claim the id", _scope.may_claim(VM, SID))
check("release: and report the name, under a new id too", _scope.may_report(VM, SID, NAME) and _scope.may_report(VM, uid(9), NAME))
check("release: and take its lines", _scope.may_take(VM, SID, NAME))
check("release: the ownership record follows", _owners.deliverable("vmbox", {SID: NAME}) == {SID: NAME} and _owners.deliverable("oldbox", {SID: NAME}) == {})
code, out = run("release", NAME, "--to", "thirdbox")
check("release: a second one is refused until a restore", code != 0 and "already released" in out and SID in on("vmbox"), out)


# ---- 3 holds, with the VM offline (the claim guard of an online machine is not what keeps the row)
def age():
    st = _clients.load()
    for m in st["machines"].values():
        m.pop("puller", None)
    for s in st["sessions"].values():
        s["seen"] = "2026-01-01T00:00:00Z"
    _clients._write(_clients.STATE, st)


def held(label):
    check(f"{label}: the row is still the VM's", rows()[SID]["machine"] == letter("vmbox") and SID not in on("oldbox"), rows()[SID])
    check(f"{label}: no row of another machine has the name", {s["machine"] for s in rows().values() if s.get("name") == NAME} == {letter("vmbox")}, rows())


age(); poll("oldbox", *HEARTBEAT); held("old heartbeat replayed")
age(); _clients.tick(); held("the sleep mark read again")
def listed(): return sorted(p.parent.name for p in _clients.VIEW.glob("*/sessions.json") if SID in json.loads(p.read_text()))
check("the sleep mark: the view lists the session under the VM's letter alone", listed() == [letter("vmbox")], listed())
check("old heartbeat replayed: the machine's other session is still recorded", OTHER_SID in on("oldbox"))
for label, rec in (("its hook", {"uuid": SID, "name": NAME}), ("its hook with no name", {"uuid": SID}), ("its hook under a new id", {"uuid": uid(10), "name": NAME.upper()}),
                   ("a heartbeat under another name", {"uuid": SID, "name": "renamed-one"})):
    age()
    with contextlib.suppress(ValueError):
        _clients.register("oldbox", {**rec, "name_source": "user"})
    held(label)
age()
with contextlib.suppress(ValueError):
    _clients.register("thirdbox", {"uuid": SID, "name": NAME})
poll("thirdbox", (SID, NAME), (uid(11), NAME)); held("a third machine")
check("a third machine: neither the id nor the name is recorded for it", SID not in on("thirdbox") and uid(11) not in rows())
poll("memberbox", (SID, NAME), (uid(13), NAME)); held("a member's machine")
check("a member's machine: refused the id and the name", not _scope.may_claim("machine:memberbox", SID) and not _scope.may_report("machine:memberbox", uid(13), NAME)
      and not _scope.may_take("machine:memberbox", SID, NAME) and uid(13) not in rows())
check("the VM gets no other session", not _scope.may_claim(VM, OTHER_SID) and not _scope.may_report(VM, uid(12), OTHER) and not _scope.may_take(VM, OTHER_SID, OTHER))
poll("vmbox", (SID, NAME)); held("the VM's own heartbeat")
check("the VM's poll keeps the session", _scope.may_take(VM, SID, NAME) and not rows()[SID].get("gone"), rows()[SID])
taken = _inbox.take(_owners.deliverable("vmbox", {SID: NAME}))
check("the VM is handed both lines of the session and no other", sorted(str(x) for d in taken for x in d["ids"]) == sorted(map(str, lines[:2])), taken)

# ---- 4 restore
code, out = run("restore", NAME)
check("restore: done, with the count", code == 0 and "waiting lines before:" in out and "waiting lines after:" in out, (code, out))
check("restore: the old row is back as it was", rows()[SID] == saved_row and SID in on("oldbox"), rows()[SID])
check("restore: the pin is gone", NAME not in _clients.load().get("released", {}))
check("restore: the ownership record names the old machine, its epoch higher", _owners._load()[NAME]["machine"] == "oldbox" and _owners._load()[NAME]["epoch"] == 4, _owners._load())
check("restore: the VM is refused again", not _scope.may_claim(VM, SID) and not _scope.may_take(VM, SID, NAME))
age(); poll("oldbox", *HEARTBEAT)
check("restore: the old machine reports it as before", rows()[SID]["machine"] == letter("oldbox") and not rows()[SID].get("gone"), rows()[SID])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
