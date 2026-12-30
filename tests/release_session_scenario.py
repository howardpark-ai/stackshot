"""Scenario test for releasing one named session to another machine (fleet/clients.py `release` / `restore`, tools/release_session.py). A scratch server state and the real poll checks; no network.

A session runs on the old machine, then moves to a builder VM (a board-held token). The server refuses the VM its id and name until an operator releases it.

  1  before    the VM is refused the id, the name and the lines
  2  release   one named session goes to one machine; lines are counted and none is dropped; the old row is saved
  3  holds     the old machine's heartbeat and hook, replayed, take nothing back; a third machine is refused; the VM gets no other session
  4  restore   the old rows come back as they were, and the pin is gone

    tests/run-suite release_session      -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, datetime, time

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
(T / "secrets/clients.json").write_text(json.dumps({**{m: {"sha256": "0" * 64} for m in ("oldbox", "vmbox", "thirdbox", "ghostbox")}, "memberbox": {"sha256": "0" * 64, "member": "Sam Example"}}))


def uid(n): return f"00000000-0000-4000-8000-{n:012d}"


NAME, SID, OTHER, OTHER_SID = "mover-one", uid(1), "stayer-two", uid(2)
SID0 = uid(3)      # the session's earlier conversation id
PERM = uid(50)
SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(perm, name, sid):
    return {"id": perm, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": i, "machine": "a", "at": at, "why": "import"} for i, at in ((SID0, "2026-10-20T21:00:00Z"), (sid, "2026-10-21T21:00:00Z"))]}


(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {PERM: row(PERM, NAME, SID)}}))

os.environ.pop("STACKSHOT_FLEET_DIR", None)      # the readers read the view the server writes from its client record, as on a server
# the session is one of this board's own agents, as its project's page and record say
(T / "brain/projects/alpha.md").write_text(f"---\ntype: project\ntitle: Alpha\nstatus: active\nagents:\n  background:\n    {NAME}: builds\n    {OTHER}: keeps the notes\n---\n\n# Alpha\n")
from stackshot.projects import pages as _pages
_stored_roles.follow(_pages, T / "store", T / "brain")
_pages.cmd_registry(quiet=True)
from stackshot.core import config as _cfg
from stackshot.fleet import clients as _clients, inbox as _inbox, inbox_holds as _inbox_holds, owners as _owners, push as _push, sessions_registry as _sr
from stackshot.service import member_scope as _scope
from stackshot.web.routes import client_api as _api

_sr.TTL = 0
# the fleet tool's store: the old machine's sleep mark on the old conversation, which it goes on publishing after the move
_cfg.CFG["client"] = {**_cfg.CFG.get("client", {}), "session_links": str(T / "sala")}
(T / "sala/a/sessions.json").write_text(json.dumps({i: {"name": NAME, "url": "", "sleeping": SEEN} for i in (SID, SID0)}))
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
poll("vmbox"); poll("thirdbox"); poll("memberbox"); poll("tokenless")
lines = [_inbox.put(NAME, "a line by name", kind="msg"), _inbox.put(PERM, "a line by permanent id", kind="msg"), _inbox.put(OTHER, "another session's", kind="msg")]


def waiting(): return {str(x["id"]): json.dumps(x, sort_keys=True) for x in _inbox._items()}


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


for label, argv, want in (("a machine with no token on this board", ("release", NAME, "--to", "tokenless"), "no client token"),
                          ("a machine that never checked in", ("release", NAME, "--to", "ghostbox"), "never checked in"), ("a session no other machine holds", ("release", "nobody-here", "--to", "vmbox"), "no other machine"),
                          ("no machine named", ("release", NAME), "--to"), ("a restore of nothing", ("restore", NAME), "not released")):
    before = _clients.STATE.read_bytes()
    code, out = run(*argv)
    check(f"refused: {label}", code not in (0, None) and want in out and _clients.STATE.read_bytes() == before, (code, out))

# an ownership record that names the old machine holds the lines back from every other one
_cfg.state(_owners.FILE).write_text(json.dumps({"owners": {NAME: {"machine": "oldbox", "epoch": 2, "state": "owned", "at": 0}}}))
saved_row = dict(rows()[SID])

# a line that arrives while the release runs, between its two counts
_real_release = _clients.release


def _with_an_arrival(*a, **kw):
    _inbox.put(NAME, "a line that arrived during the release", kind="msg")
    return _real_release(*a, **kw)


_clients.release = _with_an_arrival
code, out = run("release", NAME, "--to", "vmbox")
_clients.release = _real_release
NOW = waiting()
check("release: done", code == 0, (code, out))
check("release: the count before and after is printed", "waiting lines before: 2" in out and "waiting lines after: 3" in out, out)
check("release: every line that waited is there, unchanged, and the arrival too", len(NOW) == len(ALL) + 1 and all(NOW[i] == ALL[i] for i in ALL), NOW)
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
check("the sleep mark changes nothing: no mark read for either id, the row not freshened", not {SID, SID0} & set(_clients.sleeping_sessions()) and rows()[SID]["seen"] == "2026-01-01T00:00:00Z"
      and "sleeping" not in (_clients.VIEW / letter("vmbox") / "sessions.json").read_text(), (rows()[SID], _clients.sleeping_sessions()))
for label, sid in (("current", SID), ("earlier", SID0)):
    age()
    before = json.dumps({k: v for k, v in rows().items() if k != OTHER_SID}, sort_keys=True)
    poll("oldbox", (sid, NAME), (OTHER_SID, OTHER))
    with contextlib.suppress(ValueError):
        _clients.register("oldbox", {"uuid": sid, "name": NAME, "name_source": "user"})
    _clients.seen("oldbox", sid)
    after = json.dumps({k: v for k, v in rows().items() if k != OTHER_SID}, sort_keys=True)
    check(f"heartbeat, hook and stop hook under the {label} id change nothing", after == before, (before, after))
    check(f"... while the old machine's other session is reported as before ({label})", OTHER_SID in on("oldbox") and rows()[OTHER_SID]["seen"] != "2026-01-01T00:00:00Z" and not rows()[OTHER_SID].get("gone"), rows()[OTHER_SID])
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
check("the VM is handed every line of the session and no other", sorted(str(x) for d in taken for x in d["ids"]) == sorted(set(NOW) - {str(lines[2])}), taken)

# the released session sleeps on its new machine: that machine's poll says so, and the old machine's mark stays ignored
NAP_AT = "2026-10-22T01:00:00Z"
_clients.checkin("vmbox", [], sleeping={SID: NAP_AT, OTHER_SID: NAP_AT})
view = lambda: json.loads((_clients.VIEW / letter("vmbox") / "sessions.json").read_text())
check("released sleeper: the new machine's mark is honored", _clients.sleeping_sessions().get(SID) == NAP_AT and view()[SID].get("sleeping") == NAP_AT and not view()[SID].get("gone"), view().get(SID))
check("released sleeper: and marks no row another machine holds", OTHER_SID not in _clients.sleeping_sessions(), _clients.sleeping_sessions())
poll("oldbox", *HEARTBEAT); held("a released sleeper, the old heartbeat replayed")
# a line sent to it two hours after it fell asleep waits in the inbox for the wake; the same id with no mark is past the grace and refused
def send_after(marks):
    then = time.time() - 7200
    _clients.checkin("vmbox", [{"uuid": SID, "name": NAME, "name_source": "user"}], now=then)
    _clients.checkin("vmbox", [], now=then + 60, sleeping=marks)
    _clients.checkin("vmbox", [], sleeping=marks)
    before, out = len(_inbox._items()), io.StringIO()
    with contextlib.redirect_stdout(out):
        served = _push.inbox_serves(SID)
        if served:
            _push.deliver(SID, "a line for the sleeper", "stackshot")
    return served, len(_inbox._items()) - before, out.getvalue()


got = send_after({})
check("released, gone past the grace, no mark: the inbox does not serve it", got[:2] == (False, 0), got)
got = send_after({SID: NAP_AT})
check("released sleeper past the grace: a line sent to its id waits in the inbox", got[:2] == (True, 1) and "inbox" in got[2], got)
check("released sleeper: and the VM is told a line waits for it", _scope.may_take(VM, SID, NAME) and _inbox_holds.waiting([SID, NAME])["waiting"])

poll("vmbox", (SID, NAME))
check("released sleeper: woken", SID not in _clients.sleeping_sessions() and not view()[SID].get("sleeping"), view()[SID])

# ---- only the server runs it: no client route names it, for the VM's token or another
record = _clients.load()["released"]
for verb in ("release", "release-session", "release_session", "restore"):
    got = _api._client_post("vmbox", verb, {"name": OTHER, "to": "vmbox", "session": OTHER, "sender": NAME})
    check(f"no client route: {verb}", got[0] >= 400, got)
poll("vmbox", (SID, NAME), (OTHER_SID, OTHER))
check("the VM's calls neither make nor widen a release", _clients.load()["released"] == record and rows()[OTHER_SID]["machine"] == letter("oldbox"), _clients.load()["released"])

# ---- 4 restore
LEASED = waiting()
code, out = run("restore", NAME)
check("restore: done, with the count", code == 0 and "waiting lines before:" in out and "waiting lines after:" in out, (code, out))
check("restore: no line is written", waiting() == LEASED, waiting())
check("restore: the old row is back as it was", rows()[SID] == saved_row and SID in on("oldbox"), rows()[SID])
check("restore: the pin is gone", NAME not in _clients.load().get("released", {}))
check("restore: the ownership record names the old machine, its epoch higher", _owners._load()[NAME]["machine"] == "oldbox" and _owners._load()[NAME]["epoch"] == 4, _owners._load())
check("restore: the VM is refused again", not _scope.may_claim(VM, SID) and not _scope.may_take(VM, SID, NAME))
age(); poll("oldbox", *HEARTBEAT)
check("restore: the old machine reports it as before", rows()[SID]["machine"] == letter("oldbox") and not rows()[SID].get("gone"), rows()[SID])

# a release the server still answers with a NO exits 1
_cfg.CFG["vm_github"] = {**_cfg.CFG["vm_github"], "sessions": []}
code, out = run("release", NAME, "--to", "vmbox")
check("a NO exits 1 and says so", code == 1 and "may report: NO" in out and "still refused" in out, (code, out))

# ---- 5 released after the old machine stopped reporting it: the old machine's "gone" stamp says nothing about the new one
from stackshot.service import handoff as _handoff
run("restore", NAME)
_cfg.CFG["vm_github"] = {**_cfg.CFG["vm_github"], "sessions": [NAME]}
(T / "sala/a/sessions.json").write_text("{}")      # no sleep mark: the session simply stops being reported
poll("oldbox", *HEARTBEAT)
left_at = time.time() - 117 * 60
_clients.checkin("oldbox", [{"uuid": OTHER_SID, "name": OTHER, "name_source": "user"}], now=left_at)
poll("oldbox", (OTHER_SID, OTHER)); poll("vmbox")
check("moved: before the release the old pane reads as gone for 117 min", "gone for 117 min" in _handoff.handoff_pane(NAME), _handoff.handoff_pane(NAME))
code, out = run("release", NAME, "--to", "vmbox")
poll("vmbox")      # the VM has not reported the session yet
check("moved: after the release the old machine's gone stamp does not count against the new one", code == 0 and _handoff.handoff_pane(NAME) == "", (code, _handoff.handoff_pane(NAME), rows()[SID]))
_clients.checkin("vmbox", [], now=time.time() + 61 * 60)
check("moved: a session the new machine never reports goes gone from there on, not from the old stamp", _clients._ts(rows()[SID]["gone"]) > left_at + 3600, rows()[SID])
poll("vmbox", (uid(9), NAME))
check("moved: a new conversation id the VM reports under the name is a live pane", _handoff.handoff_pane(NAME) == "" and uid(9) in on("vmbox"), _handoff.handoff_pane(NAME))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
