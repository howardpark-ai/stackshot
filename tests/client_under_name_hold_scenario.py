"""Scenario: a board that serves its client API at its own name (`[web] client_api_under_name`) holds a machine token that records no member to the board's own sessions (service/member_scope.py
`_board_only`): every token on a call that came in by the name, and the machine [vm_github] names on every call. Without the hold such a token reaches the fleet's sessions of every board.

Two boards on one machine: this one and `side-board`. The VM's token and another machine's (`plainbox`) record no member. Refused for the VM's token, by the name and at the root: the session list, another
session's transcript, a message or a push to another session, a sender that is not its own, another machine's session record (register, poll, drain, ack, inbox hold), a session owner record, the
instance-wide reads and the fleet-wide writes. Each has its control: `plainbox` at the root, or the VM's token with the setting off, reaches it. Kept: the VM registers, is polled for, receives and sends
for this board's own agents, also after one restarts under a new transcript id.

    tests/run-suite client_under_name_hold        -> exit 0 / 1"""
import datetime, hashlib, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="client-name-hold-"); T = pathlib.Path(tmp)
SIDE = T / "boards/side-board"
VM, OTHER = "box-vm", "plainbox"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?ms)^(\[vm_github\][^\n]*\n.*?)^machine = ""', rf'\g<1>machine = "{VM}"'), (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^app_dir = ""', rf'\g<1>app_dir = "{tmp}/no-app"'),
                 (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^write = \[\]', r'\g<1>write = ["example-org/example-repo"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
# both are listed as sala machines, so the list alone refuses neither: a refused claim or rename of the VM below comes from the hold
toml, n = re.subn(r'(?m)^sala_machines = \[\]', f'sala_machines = ["{VM}", "{OTHER}"]', toml); assert n == 1
toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n\n[web]\npath_prefix = "bd"\nclient_api_under_name = true\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
for d in ("store/a", "secrets", "brain/projects", "state/site", "state/clients", "home", "sala/a"):
    (T / d).mkdir(parents=True, exist_ok=True)
for d in ("store", "state"):
    (SIDE / d).mkdir(parents=True)
TOKENS = {name: hashlib.sha256(name.encode()).hexdigest() for name in (VM, OTHER)}
(T / "secrets/clients.json").write_text(json.dumps({n: {"sha256": hashlib.sha256(t.encode()).hexdigest()} for n, t in TOKENS.items()}))
os.environ.update(HOME=f"{tmp}/home", STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off")
for name in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(name, None)

SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def uid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


MAIN, BUILDER, NOTES, HAND = "home-sparrow-main", "home-sparrow-builder", "home-sparrow-notes", "home-sparrow-hand"      # this board's agents
THEIRS, PRIVATE, ALONE = "side-ferry-main", "owner-private-pane", "side-ferry-builder"                                   # none of them this board's
AWAY = "ops-away-pane"                                                                                                   # a session the other machine registers itself
CLOUD = "cse_" + "0a" * 12
FLEET = {"a": {MAIN: uid(101), BUILDER: uid(102), THEIRS: uid(901), PRIVATE: uid(902)}, "b": {ALONE: uid(903)}}


def row(name, sid, machine):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": machine, "at": "2026-10-21T21:00:00Z", "why": "import"}]}


registry = {sid: row(n, sid, L) for L, s in FLEET.items() for n, sid in s.items()}
registry[uid(104)] = row(HAND, uid(104), "a")      # an agent of this board the registry knows and no heartbeat lists now
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": registry}))
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")


page("projects/alpha.md", f"type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  {MAIN}: talks to Pat\n  background:\n    {BUILDER}: builds\n    {NOTES}: keeps the notes\n    {HAND}: helps\nstatus: active")

# the other board, as its server publishes it
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
AGENTS = {THEIRS: {"front": True, "role": "front", "mandate_line": "talks to the ferry member"}, ALONE: {"front": False, "role": "builder", "mandate_line": "builds the ferry"}}
PUBLISHED = {"prj_dev20001": {"id": "prj_dev20001", "key": "projects/ferry", "keeper": "", "agents": AGENTS, "retired": False, "status": "active"}}
(SIDE / "state/projects-own.json").write_text(json.dumps({"projects": PUBLISHED, "by_key": {"projects/ferry": "prj_dev20001"}}))
(SIDE / "state/roles-own.json").write_text(json.dumps({"sessions": {n: {"role": a["role"], "project": "projects/ferry"} for n, a in AGENTS.items()}, "ids": {}}))
(SIDE / "store/projects.json").write_text(json.dumps({"pages": {"projects/ferry": {"title": "Ferry", "status": "active"}}}))
(SIDE / "store/project-record.json").write_text(json.dumps({"projects": {"prj_dev20001": {"page": "projects/ferry", "status": "active", "agents": AGENTS}}}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""), flush=True)


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server
from stackshot.projects import project_registry as PR
from stackshot.fleet import clients as _clients, inbox
from stackshot.service import gates as _gates, member_scope as _scope
from stackshot.core import config as _cfg
from starlette.testclient import TestClient

_env.no_publish()
pushed = []      # every push to a session the server would make: [to, note]
_orig_run = subprocess.run


def _fake_run(cmd, *a, **kw):
    if isinstance(cmd, list) and any(str(x).endswith("push.py") for x in cmd):
        pushed.append(list(cmd)[-2:]); return subprocess.CompletedProcess(cmd, 0, "delivered\n", "")
    return _orig_run(cmd, *a, **kw)


subprocess.run = _fake_run
# the fleet's live sessions, reported as each box's puller does (a box's letter is given in this order: "a", then "b")
for box, letter in (("hostbox", "a"), ("ferrybox", "b")):
    _clients.checkin(box, [{"uuid": sid, "name": n} for n, sid in FLEET[letter].items()])
PR._roles_sync_safe()
app = server.mcp.http_app()

FOREIGN = (THEIRS, ALONE, PRIVATE, AWAY, uid(901), uid(902), uid(903), uid(301), "prj_dev2000")      # words only the other board, or a session that is no agent of this one, would put in an answer


def setting(value):
    _cfg.CFG["web"]["client_api_under_name"] = value


LIVES_ON = set()      # a worker that stays up once started: waited for once, not after every request


def settle():
    """Wait for the helper threads a request starts (a push runs in one of its own)."""
    end = time.time() + 3
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and t.is_alive() and t not in LIVES_ON:
            t.join(max(0, end - time.time()))
            if t.is_alive():
                LIVES_ON.add(t)


with TestClient(app, raise_server_exceptions=False) as web:
    def get(machine, read, prefix="/bd"):
        r = web.get(f"{prefix}/client/{read}", headers={"Authorization": "Bearer " + TOKENS[machine]}, follow_redirects=False)
        return r.status_code, r.text

    def post(machine, what, body, prefix="/bd"):
        r = web.post(f"{prefix}/client/{what}", headers={"Authorization": "Bearer " + TOKENS[machine]}, json=body, follow_redirects=False)
        settle()
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text

    DOORS = (("by the name", "/bd"), ("at the root", ""))      # the VM's machine is held at both
    LISTS = ("roster", "registry", "roles", "state-files", "projects-record")

    # ---------------------------------------------------------------- the other machine, no member either, is held by neither: its own records, and a line waiting for one of them
    status, out = post(OTHER, "register", {"uuid": uid(301), "name": AWAY}, prefix="")
    check("control: another machine registers a session of its own at the root", status == 200, (status, out))
    status, out = post(OTHER, "message", {"to": AWAY, "sender": "any free label", "text": "the fixture build is green"}, prefix="")
    check("control: an unheld token sends to that session under any sender", status == 200, (status, out))
    inbox.put(AWAY, "a line that waits for its machine", "msg")      # the line the takeover cases go after (the push that would queue it is faked here)

    def record(sid):
        st = _clients.load()["sessions"]
        return (st.get(sid) or {}).get("machine"), (st.get(sid) or {}).get("name")

    AWAY_RECORD = record(uid(301))
    check("control: the server holds that session for its machine", all(AWAY_RECORD), AWAY_RECORD)

    # ---------------------------------------------------------------- 1. the session list
    for read in LISTS:
        for door, prefix in DOORS:
            status, text = get(VM, read, prefix)
            check(f"session list {door}: {read} names no session but this board's", status == 200 and not [w for w in FOREIGN if w in text], (status, [w for w in FOREIGN if w in text], text[:400]))
    def foreign_in(machine, prefix):
        return {read: [w for w in FOREIGN if w in get(machine, read, prefix)[1]] for read in LISTS}

    seen = foreign_in(OTHER, "")
    check("control: an unheld token reads other boards' sessions in the lists", all(v for read, v in seen.items() if read != "registry"), seen)      # `registry` holds this board's pages alone
    seen = foreign_in(OTHER, "/bd")
    check("by the name every machine token is held, not the VM's alone", not any(seen.values()), seen)

    # ---------------------------------------------------------------- 2. another session's transcript (the server reads one only to check a quote, through this gate)
    def candidates(machine, sess, by_name):
        a, b = _scope.CALLER.set(_scope.MACHINE + machine), _scope.BY_NAME.set(by_name)
        try:
            return _gates._said_candidates(sess)
        finally:
            _scope.BY_NAME.reset(b); _scope.CALLER.reset(a)

    for door, by_name in (("by the name", True), ("at the root", False)):
        for what, sess in (("another board's session", ALONE), ("its transcript id", uid(903)), ("a session of no board", PRIVATE)):
            got = candidates(VM, sess, by_name)
            check(f"transcript {door}: {what} is not read", got == ("", []), got)
        got = candidates(VM, MAIN, by_name)
        check(f"transcript {door}: an agent of this board is", uid(101) in got[1], got)
    got = candidates(OTHER, ALONE, False)
    check("control: an unheld token's quote is looked for in another board's transcript", uid(903) in got[1], got)

    # ---------------------------------------------------------------- 3. a message and a push
    status, out = post(VM, "register", {"uuid": uid(201), "name": NOTES})
    check("own: the VM registers an agent of this board", status == 200 and out.get("name") == NOTES, (status, out))
    for door, prefix in DOORS:
        for what, to in (("another board's session by name", ALONE), ("its transcript id", uid(903)), ("a session on a shared machine", THEIRS), ("a session of no board", PRIVATE),
                         ("another machine's registered session", AWAY), ("a cloud session", CLOUD)):
            before = list(pushed)
            status, out = post(VM, "message", {"to": to, "sender": NOTES, "text": "the fixture build is green"}, prefix)
            check(f"message {door}: to {what} is refused", status == 400 and "not a session of this board" in str(out), (status, out))
            check(f"message {door}: to {what}: nothing is pushed", pushed == before, pushed[len(before):])
        for what, sender in (("a free label", "hp-front"), ("another board's session", THEIRS), ("another machine's session", AWAY)):
            status, out = post(VM, "message", {"to": MAIN, "sender": sender, "text": "the fixture build is green"}, prefix)
            check(f"message {door}: under {what} as sender is refused", status == 400 and "your own name" in str(out), (status, out))
    status, out = post(VM, "message", {"to": BUILDER, "sender": NOTES, "text": "the fixture build is green"})
    check("own: the VM sends as its agent to an agent of this board", status == 200, (status, out))

    # ---------------------------------------------------------------- another machine's session record, its waiting line and its hold
    for door, prefix in DOORS:
        for what, body in (("by its transcript id", {"uuid": uid(301), "name": NOTES}), ("by its name", {"uuid": uid(302), "name": AWAY}),
                           ("another board's session", {"uuid": uid(903), "name": ALONE})):
            status, out = post(VM, "register", body, prefix)
            check(f"takeover {door}: register {what} is refused", status == 403, (status, out))
        status, out = post(VM, "poll", {"wait": 0, "partial": True, "sessions": [{"uuid": uid(301), "name": AWAY}]}, prefix)
        check(f"takeover {door}: poll is handed none of its lines", status == 200 and out["deliveries"] == [], (status, out))
        status, out = post(VM, "drain", {"uuid": uid(301), "name": AWAY}, prefix)
        check(f"takeover {door}: drain is handed none", status == 200 and out["deliveries"] == [], (status, out))
        check(f"takeover {door}: the record stays the other machine's", record(uid(301)) == AWAY_RECORD, (record(uid(301)), AWAY_RECORD))
        for what in ("inbox-hold", "inbox-release"):
            status, out = post(VM, what, {"keys": [AWAY]}, prefix)
            check(f"takeover {door}: {what} of its session is refused", status == 403, (status, out))
    status, out = post(OTHER, "drain", {"uuid": uid(301), "name": AWAY}, prefix="")
    check("control: its line still waits for the machine it was sent to", status == 200 and len(out["deliveries"]) == 1, (status, out))
    line = out["deliveries"][0] if out.get("deliveries") else {}
    status, got = post(VM, "ack", {"delivered": line.get("ids") or ["x"], "failed": []})
    check("takeover: ack removes no line of another machine's session", status == 200 and not got.get("removed"), (status, got, line))
    status, got = post(OTHER, "ack", {"delivered": line.get("ids") or ["x"], "failed": []}, prefix="")
    check("control: the machine it was sent to acks it", status == 200 and got.get("removed"), (status, got, line))

    # ---------------------------------------------------------------- session owner records
    for door, prefix in DOORS:
        for op in ("claim", "set", "rename", "release"):
            status, out = post(VM, "owner", {"op": op, "name": AWAY, "epoch": 1, "to": VM, "state": "owned", "new": "another-name"}, prefix)
            check(f"owner {door}: {op} is refused", status == 403, (status, out))
        status, text = get(VM, "owners", prefix)
        check(f"owner {door}: the records are not read", status == 403, (status, text))
    status, text = get(OTHER, "owners", "")
    check("control: an unheld token reads the records, and none was claimed", status == 200 and AWAY not in text, (status, text))
    status, out = post(OTHER, "owner", {"op": "claim", "name": AWAY}, prefix="")
    check("control: an unheld token claims one", status == 200, (status, out))

    # ---------------------------------------------------------------- the instance-wide reads and the fleet-wide writes
    for door, prefix in DOORS:
        for read in ("message-log", "routing-log", "events", "delivery", "keys-list", "boards"):
            status, text = get(VM, read, prefix)
            check(f"wide {door}: {read} is refused", status == 403, (status, text[:300]))
        for what in ("released", "item-sync", "handover", "delivery-points"):
            status, out = post(VM, what, {}, prefix)
            check(f"wide {door}: {what} is refused", status == 403, (status, out))
    status, text = get(OTHER, "message-log", "")
    check("control: an unheld token is not refused the message log", status != 403, (status, text[:300]))

    # ---------------------------------------------------------------- own: a line for the VM's agent, and the agent back under a new transcript id
    post(VM, "poll", {"wait": 0, "sessions": [{"uuid": uid(201), "name": NOTES}]})
    inbox.put(NOTES, "one line for the VM agent", "msg")
    status, out = post(VM, "poll", {"wait": 0, "sessions": [{"uuid": uid(201), "name": NOTES}]})
    check("own: the poll hands the VM its agent's line", status == 200 and any("one line for the VM agent" in str(d) for d in out["deliveries"]), (status, out))
    status, out = post(VM, "register", {"uuid": uid(202), "name": NOTES})
    check("own: the agent restarted on the VM under a new transcript id registers", status == 200, (status, out))
    status, out = post(VM, "register", {"uuid": uid(203), "name": HAND})
    check("own: an agent of this board the registry holds under another id registers", status == 200, (status, out))
    status, out = post(VM, "register", {"uuid": uid(204), "name": BUILDER})
    check("own: not one another machine reports as live now", status == 403, (status, out))
    status, text = get(VM, "whoami")
    check("own: whoami", status == 200 and json.loads(text) == {"machine": VM}, (status, text))
    status, out = post(VM, "vm-github-tokens", {})
    check("own: the GitHub token route is still the VM's (its app folder is missing here)", status == 503, (status, out))

    # ---------------------------------------------------------------- controls with the setting off: the hold is the setting's
    setting(False)
    seen = foreign_in(VM, "")
    check("control, setting off: the VM's token reads other boards' sessions", all(v for read, v in seen.items() if read != "registry"), seen)
    got = candidates(VM, ALONE, False)
    check("control, setting off: its quote is looked for in another board's transcript", uid(903) in got[1], got)
    status, out = post(VM, "message", {"to": AWAY, "sender": "any free label", "text": "the fixture build is green"}, prefix="")
    check("control, setting off: it messages another machine's session", status == 200, (status, out))
    setting(True)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
