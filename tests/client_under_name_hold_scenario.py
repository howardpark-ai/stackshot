"""Scenario: a board that serves its client API at its own name (`[web] client_api_under_name`) holds a machine token that records no member (service/member_scope.py `_board_only`): every token on a call that
came in by the name, and the machine [vm_github] names on every call.

Two boards on one machine: this one and `side-board`. The VM's token and another machine's (`plainbox`) record no member.

The allow-list (web/member_reach.py `VM_TOKEN_ROUTES`): such a token is refused on every /client route the app declares but the named ones, each verb of /client/{what} included; with the setting off, and for
an unheld token at the root, no route answers that refusal.

On the named ones: `poll` records and hands lines for the session names [vm_github] `sessions` assigns to the VM alone, `ack` removes lines addressed to those alone; `job-ok` / `job-failed` reach the alert
item of the machine's own host alone; every read answers for this board alone, with the fields listed here and no person's address. Each has its control.

    tests/run-suite client_under_name_hold        -> exit 0 / 1"""
import datetime, hashlib, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="client-name-hold-"); T = pathlib.Path(tmp)
SIDE = T / "boards/side-board"
VM, OTHER = "box-vm", "plainbox"
toml = _instance.set_person(_instance.apply(_instance.base_toml()), "Pat")
for pat, rep in ((r'(?ms)^(\[vm_github\][^\n]*\n.*?)^sessions = \[\]', r'\g<1>sessions = ["home-sparrow-notes", "home-sparrow-hand", "ops-away-pane"]'),
                 (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^machine = ""', rf'\g<1>machine = "{VM}"'), (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^app_dir = ""', rf'\g<1>app_dir = "{tmp}/no-app"'),
                 (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^write = \[\]', r'\g<1>write = ["example-org/example-repo"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
# both are listed as sala machines, so the list alone refuses neither: a refused claim or rename of the VM below comes from the hold
toml, n = re.subn(r'(?m)^sala_machines = \[\]', f'sala_machines = ["{VM}", "{OTHER}"]', toml); assert n == 1
toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n\n[web]\npath_prefix = "bd"\nclient_api_under_name = true\n'
if re.search(r"(?m)^\[job_alert\]", toml):      # a failed job of an unknown unit files its item at once
    toml = re.sub(r"(?m)^\[job_alert\]\n", "[job_alert]\ngrace_minutes = 0\n", toml, count=1)
else:
    toml += "\n[job_alert]\ngrace_minutes = 0\n"
toml = _env.write(tmp, toml, home=True, timezone=None, sessions="sala")
for d in ("store/a", "secrets", "brain/projects", "state/site", "state/clients", "home", "sala/a"):
    (T / d).mkdir(parents=True, exist_ok=True)
for d in ("store", "state"):
    (SIDE / d).mkdir(parents=True)
DELIVER = "sample-deliver"      # the VM's delivery key
TOKENS = {name: hashlib.sha256(name.encode()).hexdigest() for name in (VM, OTHER, DELIVER)}
(T / "secrets/clients.json").write_text(json.dumps({n: {"sha256": hashlib.sha256(t.encode()).hexdigest()} for n, t in TOKENS.items()}))
for name in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(name, None)

SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def uid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


MAIN, BUILDER, NOTES, HAND = "home-sparrow-main", "home-sparrow-builder", "home-sparrow-notes", "home-sparrow-hand"      # this board's agents
THEIRS, PRIVATE, ALONE = "side-ferry-main", "owner-private-pane", "side-ferry-builder"                                   # none of them this board's
ADDR = "pat@fixture.example"      # a person's address, written where a read would pick it up
AWAY = "ops-away-pane"                                                                                                   # a session the other machine registers itself
FLEET = {"a": {MAIN: uid(101), BUILDER: uid(102), THEIRS: uid(901), PRIVATE: uid(902)}, "b": {ALONE: uid(903)}}


def row(name, sid, machine):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": machine, "at": "2026-10-21T21:00:00Z", "why": "import"}]}


registry = {sid: row(n, sid, L) for L, s in FLEET.items() for n, sid in s.items()}
registry[uid(104)] = row(HAND, uid(104), "a")      # an agent of this board the registry knows and no heartbeat lists now
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": registry}))
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")


page("projects/alpha.md", f"type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  {MAIN}: talks to Pat\n  background:\n    {BUILDER}: builds\n    {NOTES}: keeps the notes for {ADDR}\n    {HAND}: helps\nstatus: active")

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
from stackshot.web import member_reach as _reach, server
from stackshot.web.routes import client_api as _capi
from stackshot.service import vm_reads as _vm_reads
from stackshot.service import outside_reads as _outside
from stackshot.projects import project_registry as PR
from stackshot.fleet import clients as _clients, inbox
from stackshot.service.store import _path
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
    LISTS = ("roster", "registry", "roles", "projects-record")

    def store():
        return {p.name: p.read_bytes() for p in sorted((T / "store").rglob("*.json"))}

    # ---------------------------------------------------------------- the allow-list: every declared /client route, and every verb of /client/{what}
    NAMED = {("POST", w) for w in ("poll", "ack", "job-failed", "job-ok")} | {("GET", w) for w in (
        "registry", "project", "projects-record", "roster", "roles", "items", "item-facts", "item-record", "asks-named", "page-ts", "inbox-waiting")}
    check("allow-list: the named routes are these and no other (a new name is added here too)", set(_reach.VM_TOKEN_ROUTES) == NAMED, sorted(set(_reach.VM_TOKEN_ROUTES) ^ NAMED))
    VERBS = {"GET": set(_reach.CLIENT_READS) | set(_outside.READS), "POST": set(_capi._VERBS) | set(_reach.CLIENT_WRITES)}
    declared = sorted({(m, r.path) for r in app.routes if str(getattr(r, "path", "")).startswith("/client/") for m in (r.methods or ()) if m != "HEAD"})
    check("allow-list: the app declares client routes", len(declared) > 8, declared)
    calls = []      # (method, what the allow-list judges, url)
    for method, path in declared:
        if path == "/client/{what}":
            calls += [(method, w, f"/client/{w}") for w in sorted(VERBS[method] | {"a-verb-added-later"})]
        else:
            calls.append((method, path, re.sub(r"\{[^}]+\}", "1", path)))

    def closed(machine, method, url_path, prefix):
        r = web.request(method, prefix + url_path, headers={"Authorization": "Bearer " + TOKENS[machine]}, follow_redirects=False, **({"json": {"wait": 0}} if method == "POST" else {}))
        settle()
        return r.status_code == 403 and _reach.VM_TOKEN_CLOSED in r.text, (r.status_code, r.text[:200])

    for who, machine, prefix in (("the VM by the name", VM, "/bd"), ("the VM at the root", VM, ""), ("another machine by the name", OTHER, "/bd")):
        for method, what, url_path in calls:
            before = store()
            got, answer = closed(machine, method, url_path, prefix)
            named = (method, what) in NAMED
            check(f"allow-list, {who}: {method} {what} is {'open' if named else 'refused'}", got != named and (named or store() == before), answer)
            if method == "GET" and not named:
                r = web.head(prefix + url_path, headers={"Authorization": "Bearer " + TOKENS[machine]}, follow_redirects=False)
                check(f"allow-list, {who}: HEAD {what} is refused", r.status_code in (403, 405), r.status_code)
    refused = {(m, w) for m, w, _ in calls if (m, w) not in NAMED}
    check("allow-list: message, anchor-add, held, register, the inbox holds, terminal-prompt, item-open, every consent route and the GitHub tokens are among the refused",
          {("POST", w) for w in ("message", "anchor-add", "held", "register", "drain", "inbox-hold", "inbox-release", "terminal-prompt", "item-open", "consent-verdict", "consent-twin",
                                 "consent-stop", "consent-twin-end", "/client/vm-github-tokens")} | {("GET", w) for w in ("brief", "open-records", "whoami", "config", "state-files")} <= refused, sorted(refused))
    check("allow-list: no VM token reaches the delivery key's routes", not {w.rsplit("/", 1)[-1] for _, w in NAMED} & set(_reach.DELIVERY_ROUTES), sorted(NAMED))
    for method, what, url_path in calls:
        got, answer = closed(OTHER, method, url_path, "")
        check(f"control: an unheld token at the root is not held to the allow-list: {method} {what}", not got, answer)
        setting(False)
        got, answer = closed(VM, method, url_path, "")
        setting(True)
        check(f"control, setting off: the VM's token is not held to the allow-list: {method} {what}", not got, answer)

    # ---------------------------------------------------------------- the GitHub tokens: for a VM's delivery key, and for no machine token
    held_table = _cfg.CFG["vm_github"]
    _cfg.CFG["vm_github"] = {**held_table, "machine": [VM, OTHER], "token_machines": [VM], "delivery": {VM: DELIVER}}

    def github(machine, prefix, method="POST"):
        r = web.request(method, prefix + "/client/vm-github-tokens", headers={"Authorization": "Bearer " + TOKENS[machine]}, follow_redirects=False)
        return r.status_code, r.text

    for door, prefix in DOORS:
        status, text = github(DELIVER, prefix)
        check(f"GitHub tokens {door}: the delivery key reaches the route", status == 503 and "vm_github.group" in text, (status, text))      # no group table here, so nothing is minted
        for machine in (VM, OTHER):
            status, text = github(machine, prefix)
            check(f"GitHub tokens {door}: a machine token is refused ({machine})", status == 403 and _reach.VM_TOKEN_CLOSED in text, (status, text))
        status, text = github(DELIVER, prefix, "GET")
        check(f"GitHub tokens {door}: no other method", status == 403 and _reach.DELIVERY_CLOSED in text, (status, text))
        for read in ("whoami", "roster"):
            status, text = get(DELIVER, read, prefix)
            check(f"the delivery key {door}: {read} is refused", status == 403 and _reach.DELIVERY_CLOSED in text, (status, text))
    _cfg.CFG["vm_github"] = held_table

    # ---------------------------------------------------------------- another machine's own session and the line that waits for it
    status, out = post(OTHER, "register", {"uuid": uid(301), "name": AWAY}, prefix="")
    check("control: another machine registers a session of its own at the root", status == 200, (status, out))
    inbox.put(AWAY, "a line that waits for its machine", "msg")

    def record(sid):
        st = _clients.load()["sessions"]
        return (st.get(sid) or {}).get("machine"), (st.get(sid) or {}).get("name")

    AWAY_RECORD = record(uid(301))
    check("control: the server holds that session for its machine", all(AWAY_RECORD), AWAY_RECORD)

    # ---------------------------------------------------------------- the session lists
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

    # ---------------------------------------------------------------- poll and ack: the sessions [vm_github] `sessions` assigns to the VM, and no other
    def poll(sid, name, machine=VM, prefix="/bd"):
        status, out = post(machine, "poll", {"wait": 0, "partial": True, "sessions": [{"uuid": sid, "name": name}]}, prefix)
        return status, [str(d) for d in (out.get("deliveries") or [])] if status == 200 else out, out

    def waiting(text):
        return [p for p in (T / "state").rglob("*") if p.is_file() and text.encode() in p.read_bytes()]

    status, lines, _ = poll(uid(201), NOTES)
    vm_at = record(uid(201))[0]      # the store writes a machine as a letter
    check("own: the VM reports an assigned session", status == 200 and record(uid(201))[1] == NOTES and vm_at and vm_at != AWAY_RECORD[0], (status, record(uid(201))))
    for door, prefix in DOORS:
        inbox.put(NOTES, f"one line for the VM agent {door}", "msg")
        status, lines, out = poll(uid(201), NOTES, prefix=prefix)
        check(f"own {door}: the poll hands the VM its assigned session's line", status == 200 and any(f"one line for the VM agent {door}" in d for d in lines), (status, lines))
        status, got = post(VM, "ack", {"delivered": out["deliveries"][0]["ids"], "failed": []}, prefix)
        check(f"own {door}: it acks that line", status == 200 and got.get("removed"), (status, got))
    # an agent of this board nobody reports and nobody assigned
    SPARE = "home-sparrow-spare"
    for door, prefix in DOORS:
        inbox.put(SPARE, "a line for an unassigned agent", "msg")
        status, lines, _ = poll(uid(204), SPARE, prefix=prefix)
        check(f"poll {door}: a name that is not assigned to the VM is neither recorded nor handed its line", status == 200 and lines == [] and record(uid(204))[0] is None, (status, lines, record(uid(204))))
        status, lines, _ = poll(uid(301), AWAY, prefix=prefix)
        check(f"poll {door}: an assigned name another machine reports as live is not taken", status == 200 and lines == [] and record(uid(301)) == AWAY_RECORD, (status, lines, record(uid(301))))
    status, out = post(OTHER, "poll", {"wait": 0, "partial": True, "sessions": [{"uuid": uid(205), "name": NOTES}]})
    check("poll by the name: another machine's token is assigned none of the VM's names", status == 200 and out["deliveries"] == [] and record(uid(205))[0] is None, (status, out, record(uid(205))))

    status, out = post(OTHER, "drain", {"uuid": uid(301), "name": AWAY}, prefix="")
    check("control: the other machine's line still waits for it", status == 200 and len(out["deliveries"]) == 1, (status, out))
    line = out["deliveries"][0] if out.get("deliveries") else {}
    for door, prefix in DOORS:
        status, got = post(VM, "ack", {"delivered": line.get("ids") or ["x"], "failed": []}, prefix)
        check(f"ack {door}: removes no line addressed to another machine's session", status == 200 and not got.get("removed"), (status, got, line))
    status, got = post(OTHER, "ack", {"delivered": line.get("ids") or ["x"], "failed": []}, prefix="")
    check("control: the machine it was sent to acks it", status == 200 and got.get("removed"), (status, got, line))
    # a session the VM had, its name no longer assigned
    status, out = post(VM, "register", {"uuid": uid(203), "name": HAND}, prefix="")
    check("register is refused: a session is reported by the poll", status == 403, (status, out))
    poll(uid(203), HAND)
    inbox.put(HAND, "a line for the helper", "msg")
    status, lines, out = poll(uid(203), HAND)
    ids = out["deliveries"][0]["ids"] if out.get("deliveries") else []
    check("own: the VM takes the helper's line", ids and record(uid(203)) == (vm_at, HAND), (status, out))
    names = _cfg.CFG["vm_github"]["sessions"]
    _cfg.CFG["vm_github"]["sessions"] = [NOTES]
    status, got = post(VM, "ack", {"delivered": ids or ["x"], "failed": []})
    check("ack: a name no longer assigned has its line left", status == 200 and not got.get("removed"), (status, got))
    _cfg.CFG["vm_github"]["sessions"] = []
    inbox.put(NOTES, "a line with nothing assigned", "msg")
    status, lines, _ = poll(uid(201), NOTES)
    check("poll: with no name assigned the VM is handed nothing", status == 200 and lines == [], (status, lines))
    _cfg.CFG["vm_github"]["sessions"] = names

    # ---------------------------------------------------------------- two VMs: `machine` a list, `sessions` one list a machine
    one = dict(_cfg.CFG["vm_github"])
    for door, prefix in DOORS:
        _cfg.CFG["vm_github"] = {**one, "machine": [VM, OTHER], "sessions": {VM: [NOTES], OTHER: [SPARE]}}
        inbox.put(SPARE, f"a line for the second VM {door}", "msg")
        status, lines, out = poll(uid(201), NOTES, prefix=prefix)
        check(f"two VMs {door}: the first is not handed the second's line", status == 200 and not any("second VM" in d for d in lines), (status, lines))
        status, lines, out = poll(uid(204), SPARE, machine=OTHER, prefix=prefix)
        check(f"two VMs {door}: the second is handed its own", status == 200 and any(f"a line for the second VM {door}" in d for d in lines), (status, lines))
        status, got = post(OTHER, "ack", {"delivered": out["deliveries"][0]["ids"], "failed": []}, prefix)
        check(f"two VMs {door}: it acks that line", status == 200 and got.get("removed"), (status, got))
        inbox.put(NOTES, f"a line for the first VM {door}", "msg")
        status, lines, _ = poll(uid(205), NOTES, machine=OTHER, prefix=prefix)
        check(f"two VMs {door}: the second is neither recorded under nor handed the first's name", status == 200 and lines == [] and record(uid(205))[0] is None, (status, lines))
        status, lines, out = poll(uid(201), NOTES, prefix=prefix)
        check(f"two VMs {door}: the first still takes its own", status == 200 and any(f"a line for the first VM {door}" in d for d in lines), (status, lines))
        post(VM, "ack", {"delivered": out["deliveries"][0]["ids"], "failed": []}, prefix)
    got, answer = closed(OTHER, "POST", "/client/message", "")
    check("two VMs: the second is held to the allow-list at the root, as the first is", got, answer)
    _cfg.CFG["vm_github"] = {**one, "machine": [VM, OTHER], "sessions": [NOTES, SPARE]}
    for machine, sid, name in ((VM, uid(201), NOTES), (OTHER, uid(204), SPARE)):
        inbox.put(name, "a line under one list", "msg")
        status, lines, _ = poll(sid, name, machine=machine)
        check(f"two VMs and one list: {machine} is assigned nothing", status == 200 and lines == [], (status, lines))
    check("two VMs and one list: the config says so", any("sessions is one list" in n for n in _cfg.notes()), _cfg.notes())
    _cfg.CFG["vm_github"] = one
    got, answer = closed(OTHER, "POST", "/client/message", "")
    check("control: named no more, the second is not held at the root", not got, answer)

    # ---------------------------------------------------------------- job-failed / job-ok: the alert item of the machine's own host
    def job(machine, what, host, unit, prefix="/bd", **body):
        return post(machine, what, {"unit": unit, "host": host, "time": SEEN, **({"project": "projects/alpha"} if what == "job-failed" else {}), **body}, prefix)

    def alerts(host):
        return sorted(k for k, v in store().items() if b"fixture-" in v and host.encode() in v and b'"completed"' not in v)

    status, out = job(OTHER, "job-failed", OTHER, "fixture-a.service", prefix="")
    check("control: another machine opens an alert item of its own job", status == 200 and alerts(OTHER), (status, out))
    for door, prefix in DOORS:
        for what, host in (("another machine's host", OTHER), ("its own name under another domain", VM + ".elsewhere.example"), ("no host", "")):
            for verb in ("job-ok", "job-failed"):
                before = store()
                status, out = job(VM, verb, host, "fixture-a.service", prefix)
                check(f"job {door}: {verb} with {what} is refused and writes nothing", status in (400, 403) and store() == before, (status, out))
    status, out = job(VM, "job-failed", VM, "fixture-b.service")
    check("own: the VM opens the alert item of a job on its host", status == 200 and alerts(VM), (status, out))
    status, out = job(VM, "job-ok", VM, "fixture-b.service")
    check("own: the job's next run closes it", status == 200 and not alerts(VM) and alerts(OTHER), (status, out, alerts(VM), alerts(OTHER)))

    # ---------------------------------------------------------------- a job whose project the VM's token cannot file
    # under: every form of the project ends as an item on this board, or exit 1
    import contextlib, io
    from stackshot.fleet import client as _cl
    from stackshot.service import job_alert as _ja
    side_record = SIDE / "state/projects-own.json"
    side_was, job_was = side_record.read_text(), dict(_cfg.CFG.get("job_alert") or {})
    real = _cl._boards, _cl._activate, _cl.post

    # the client's HTTP boundary: this board is the real app, the other one does not know the token
    def client_post(what, body, timeout=20.0, raw=None, headers=None):
        if _cl._CALL.get("board"):
            return 401, {"error": "unknown token"}
        hdr = {"Authorization": "Bearer " + TOKENS[VM], **(headers or {})}
        r = web.post(f"/bd/client/{what}", headers=hdr, json=body, follow_redirects=False)
        settle()
        return r.status_code, r.json()

    def client_job(unit, project):
        out, err = io.StringIO(), io.StringIO()
        _cl._CALL.clear(); _cl._CALL.update(cli=True, board="")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = _cl.job_failed([unit, VM, SEEN, project])
        return rc, out.getvalue().strip(), err.getvalue()

    def alert_text(unit):
        gids = _ja._jobalert_open_items(f"{unit} on {VM}")
        return "".join(json.loads(_path(g).read_text())["description"] for g in gids)

    try:
        _cl._boards = lambda: ("main", [], {"side-board": object()})
        _cl._activate = lambda name, board: (_cl._CALL.clear(), _cl._CALL.update(cli=True, board=name), "")[2]
        _cl.post = client_post
        _cfg.CFG["job_alert"] = {**job_was, "projects": {"shop/cart": "projects/ferry"},
                                 "fallback_project": "projects/alpha"}
        published = json.loads(side_was)
        published["by_key"]["projects/alpha"] = "prj_dev20002"      # one page both boards hold live
        published["projects"]["prj_dev20002"] = {"id": "prj_dev20002", "key": "projects/alpha", "keeper": "",
                                                 "agents": AGENTS, "retired": False, "status": "active"}
        side_record.write_text(json.dumps(published))
        refused = "; board side-board refused"
        forms = [("a page key of the other board", "projects/ferry", 409, "the job named projects/ferry" + refused),
                 ("a label the instance maps to the other board's page", "shop/cart", 409,
                  "the job named shop/cart" + refused),
                 ("a scope/project label of the other board", "ops/ferry", 200, "ops/ferry is no project page here"),
                 ("a page both boards have", "projects/alpha", 200, ""),
                 ("a page key no board has", "infra/lantern", 200, "infra/lantern is no project page here"),
                 ("a second page key no board has", "projects/teapot", 200,
                  "projects/teapot is no project page here")]
        for n, (form, project, answer, said) in enumerate(forms):
            unit = f"fixture-form-{n}.service"
            status, got = post(VM, "job-failed", {"unit": unit, "host": VM, "time": SEEN, "project": project})
            check(f"form {form}: this board answers the VM's token {answer}, with `board` when it is a 409",
                  status == answer and (answer != 409 or got.get("board") == "side-board"), (status, got))
            rc, out, err = client_job(unit, project)
            check(f"form {form}: it ends as one item on this board",
                  rc == 0 and out and len(_ja._jobalert_open_items(f"{unit} on {VM}")) == 1 and said in alert_text(unit),
                  (rc, out, err, alert_text(unit)))
            status, got = post(VM, "job-ok", {"unit": unit, "host": VM, "time": SEEN})
            check(f"form {form}: the job's next run closes it",
                  status == 200 and got["closed"] == [out], (status, got))
        del _cfg.CFG["job_alert"]["fallback_project"]
        for n, project in enumerate(("projects/ferry", "shop/cart", "infra/lantern")):
            rc, out, err = client_job(f"fixture-none-{n}.service", project)
            lines = [x for x in err.splitlines() if "job-failed not sent" in x]
            check(f"{project} with no fallback_project here: exit 1, one line that says each refusal, nothing filed",
                  rc == 1 and not out and len(lines) == 1 and "no general project is set" in lines[0]
                  and (project == "infra/lantern" or "board side-board refused [401] unknown token" in lines[0])
                  and not _ja._jobalert_open_items(f"fixture-none-{n}.service on {VM}"), (rc, out, err))
    finally:
        _cl._boards, _cl._activate, _cl.post = real
        _cl._CALL.clear()
        _cfg.CFG["job_alert"] = job_was
        side_record.write_text(side_was)

    # ---------------------------------------------------------------- the poll's `sleeping`: marks on the sessions the VM takes lines for alone
    OFF, OFF_ID, NAP_ID = "home-sparrow-unlisted", uid(105), uid(104)
    _clients.checkin(VM, [{"uuid": OFF_ID, "name": OFF}, {"uuid": NAP_ID, "name": HAND}])      # both on the VM's record; the list gives it HAND alone
    for door, prefix in DOORS:
        post(VM, "poll", {"sessions": [], "wait": 0}, prefix)
        post(VM, "poll", {"sessions": [], "sleeping": {OFF_ID: SEEN, NAP_ID: SEEN}, "wait": 0}, prefix)
        rows = _clients.load()["sessions"]
        check(f"sleeping {door}: its own session is marked", rows[NAP_ID].get("sleeping") == SEEN and not rows[NAP_ID].get("gone"), rows[NAP_ID])
        check(f"sleeping {door}: a gone session whose name is off its list stays gone and unmarked", "sleeping" not in rows[OFF_ID] and rows[OFF_ID].get("gone"), rows[OFF_ID])

    # ---------------------------------------------------------------- the reads: one allowed call each, this board alone, no person's address
    q = _path("g41"); q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text(json.dumps({"id": "g41", "subject": f"fixture for {ADDR}", "status": "open", "description": f"- write to {ADDR}",
                             "metadata": {"project": "projects/alpha", "mover": NOTES, "needs": [NOTES], "next": f"{NOTES}: write to {ADDR}", "requested_by": ADDR, "api_token": "fixture-value"}}), encoding="utf-8")
    READS = {"registry": "registry", "project": "project?key=projects/alpha", "projects-record": "projects-record", "roster": "roster", "roles": "roles", "items": f"items?key={NOTES}",
             "item-facts": f"item-facts?key={NOTES}&ids=g41", "item-record": "item-record?key=g41", "asks-named": f"asks-named?key={NOTES}&since=1", "page-ts": "page-ts?key=projects/alpha"}
    check("reads: one call for each named read", {("GET", w) for w in READS} | {("GET", "inbox-waiting")} == {c for c in NAMED if c[0] == "GET"}, READS)      # inbox-waiting: its own section below
    for door, prefix in DOORS:
        for read, call in READS.items():
            status, text = get(VM, call, prefix)
            check(f"read {door}: {read} answers", status == 200, (status, text[:300]))
            check(f"read {door}: {read} names no other board's session", not [w for w in FOREIGN if w in text], [w for w in FOREIGN if w in text])
            check(f"read {door}: {read} gives no person's address and no key, token or sign-in value", ADDR not in text and "fixture-value" not in text, text[:600])
    # ---------------------------------------------------------------- what comes back, by field name: the lists and the project's record carry these alone
    PAGE = {"id", "key", "title", "name", "org", "tags", "type", "status", "scope", "hub", "board", "board_row", "split_from", "updated", "mirror", "session", "role", "name_line", "agent_prefix",
            "agents", "back_agents", "surface_agents", "role_agents", "scoped_agents", "agent_records", "lead_agents", "keeper_agent", "keeper_source", "keeper_problems"}
    RECORD = {"id", "key", "title", "name", "type", "hub", "scope", "scope_set", "status", "retired", "listed", "listed_by", "sub_page", "items_30d", "keeper", "keeper_agent", "keeper_source",
              "keeper_problems", "legacy_session", "split_from", "agent_prefix", "agents", "archived", "archive", "live_on"}
    AGENT = {"front", "role", "mandate_line", "keeper", "surface", "page_owed"}

    def doc(read):
        return json.loads(get(VM, READS[read])[1])

    def keys(rows):
        return set().union(set(), *(set(r) for r in rows))

    reg_, one, rec, ros, rol = (doc(r) for r in ("registry", "project", "projects-record", "roster", "roles"))
    got = {"registry": set(reg_), "registry page": keys(reg_["pages"].values()), "registry agent": keys(a for p in reg_["pages"].values() for a in (p.get("agent_records") or {}).values()),
           "project": set(one), "project agent": keys(one["agents"].values()),
           "projects-record": set(rec), "projects-record project": keys(rec["projects"].values()), "projects-record agent": keys(a for r in rec["projects"].values() for a in r["agents"].values()),
           "roster": set(ros), "roster agent": keys(ros["agents"].values()), "roster membership": keys(m for a in ros["agents"].values() for m in a["projects"]), "roster project": keys(ros["projects"].values()),
           "roles": set(rol), "roles session": keys(rol["sessions"].values())}
    allowed = {"registry": {"pages"}, "registry page": PAGE, "registry agent": AGENT, "project": RECORD, "project agent": AGENT,
               "projects-record": {"schema", "generated", "projects", "by_key"}, "projects-record project": RECORD, "projects-record agent": AGENT,
               "roster": {"schema", "generated", "board", "agents", "projects", "drift", "fields"}, "roster agent": {"board", "kind", "front", "aliases", "projects"},
               "roster membership": {"project", "id", "front", "roles"}, "roster project": {"board", "id"},
               "roles": {"generated", "sessions", "ids"}, "roles session": {"role", "project", "keeper", "surface", "page_owed", "live", "renamed_to", "id", "board_agent"}}
    for name, have in got.items():
        print(f"  fields of {name}: {', '.join(sorted(have))}")
        check(f"fields: {name} gives only the named ones", have and have <= allowed[name], sorted(have - allowed[name]) or "none at all")

    later = json.dumps({"id": "prj_dev10001", "key": "projects/alpha", "a_field_added_later": "x", "agents": {NOTES: {"front": True, "a_field_added_later": "x"}},
                        "title": f"ask {ADDR}", "hub": "https://u:fixturepw@host.example/p?token=fixturevalue0001", "name": "Bearer fixturevalue000000002", "type": "ghp_" + "a" * 24})
    status, _, text = _vm_reads.answer("project", "projects/alpha", 200, "application/json", later)
    check("fields: one added later is withheld until it is named", status == 200 and "a_field_added_later" not in text, text)
    check("values: an address, a sign-in in a link, a bearer value and a token are blanked", not [w for w in (ADDR, "fixturepw", "fixturevalue0001", "fixturevalue000000002", "a" * 24) if w in text], text)
    status, _, text = _vm_reads.answer("roster", "", 200, "application/json", "not json " + ADDR)
    check("a body that cannot be narrowed is not sent", status == 503 and ADDR not in text, (status, text))

    for read in ("item-record", "items"):
        status, text = get(OTHER, READS[read], "")
        check(f"control: an unheld token reads the address in {read}", status == 200 and ADDR in text, (status, text[:300]))
    for what, call in (("another board's project", "project?key=projects/ferry"), ("another board's project by id", "project?key=prj_dev20001")):
        status, text = get(VM, call)
        check(f"read: {what} is not answered", status in (403, 404) and not [w for w in ("home-", "keeper", "agents") if w in text], (status, text[:300]))
    status, text = get(VM, "page-ts?key=projects/ferry")
    check("read: page-ts of a page that is not this board's gives no time", status in (403, 404) or json.loads(text).get("ts") is None, (status, text[:300]))

    # ---------------------------------------------------------------- does a line wait: yes or no, for the sessions the VM takes lines for alone
    post(VM, "poll", {"sessions": [{"uuid": uid(104), "name": HAND, "name_source": "user"}], "wait": 0})
    check("waiting: the VM's session is on its record", record(uid(104))[1] == HAND, record(uid(104)))
    inbox.ack([str(x["id"]) for x in inbox._items() if x.get("to") in (HAND, uid(104))])      # what an earlier section left for it
    for door, prefix in DOORS:
        status, text = get(VM, f"inbox-waiting?key={HAND},{uid(104)}", prefix)
        check(f"waiting {door}: nothing waits for its own session", status == 200 and json.loads(text) == {"keys": [HAND, uid(104)], "hub": 0, "msg": 0, "waiting": False}, (status, text))
    for n in (1, 2):
        inbox.put(HAND, f"secret line {n}", "msg", sender=BUILDER)
    for door, prefix in DOORS:
        for key in (HAND, uid(104), f"{HAND},{uid(104)}"):
            status, text = get(VM, f"inbox-waiting?key={key}", prefix)
            check(f"waiting {door}: yes for {key}, with no count, text, sender or hold", status == 200 and json.loads(text) == {"keys": key.split(","), "hub": 0, "msg": 1, "waiting": True}, (status, text))
        for label, key in (("another machine's session", AWAY), ("its transcript id", uid(301)), ("another board's session", THEIRS), ("this board's agent that is not assigned", BUILDER),
                           ("an assigned name no session of the VM holds", "ops-away-pane"), ("an id nothing holds", uid(999)), ("its own beside another's", f"{HAND},{AWAY}")):
            status, text = get(VM, f"inbox-waiting?key={key}", prefix)
            check(f"waiting {door}: {label} is refused", status == 403 and "waiting" not in text and "line" not in text.replace("takes lines for", ""), (status, text))
        status, text = get(OTHER, f"inbox-waiting?key={HAND}", "/bd")
        check("waiting: another token by the name is refused the VM's session", status == 403, (status, text))
    status, text = get(OTHER, f"inbox-waiting?key={HAND}", "")
    check("waiting, control: an unheld token at the root reads the count", status == 200 and json.loads(text)["msg"] == 2, (status, text))

    # ---------------------------------------------------------------- controls with the setting off: the hold is the setting's
    setting(False)
    status, out = post(VM, "message", {"to": AWAY, "sender": "any free label", "text": "the fixture build is green"}, prefix="")
    check("control, setting off: the VM's token messages another machine's session", status == 200, (status, out))
    seen = foreign_in(VM, "")
    check("control, setting off: the VM's token reads other boards' sessions", all(v for read, v in seen.items() if read != "registry"), seen)
    got = candidates(VM, ALONE, False)
    check("control, setting off: its quote is looked for in another board's transcript", uid(903) in got[1], got)
    setting(True)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
