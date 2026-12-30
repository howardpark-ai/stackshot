"""Scenario: what a machine reads from the server is this board's own when its token records a member who is no admin of the instance (service/client_reads.py, the rule of service/member_scope.py).

Two boards on one machine: this one and `side-board` (a folder of boards_dir with its own page list, record and published files). The fleet view holds sessions of both. Every `GET /client/<read>` is asked with the member's
token, with the instance admin's, and with one that records no member. The member's answers name nothing of the other board and no session that is no agent of this board; the other two are answered as ever.

    tests/run-suite member_client_reads        -> exit 0 / 1"""
import contextlib, datetime, hashlib, json, logging, os, pathlib, re, socket, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="memberclient-"); T = pathlib.Path(tmp)
SIDE = T / "boards/side-board"
toml = _instance.apply(_instance.base_toml())
toml += f'\n[board_create]\nboards_dir = "{tmp}/boards"\n'
toml += '\n[[members]]\nname = "Pat Example"\nemails = ["owner@example.test"]\nadmin = true\n\n[[members]]\nname = "Sam Example"\nemails = ["second@example.test"]\n'
_env.write(tmp, toml, rulebook=False, timezone=None, home=True, sessions="sala")
for d in ("store/a", "secrets", "brain/projects", "state/site", "state/clients", "home", "sala/a", "fleet/a", "fleet/b"):
    (T / d).mkdir(parents=True, exist_ok=True)
for d in ("store", "state"):
    (SIDE / d).mkdir(parents=True)
TOKENS = {name: hashlib.sha256(name.encode()).hexdigest() for name in ("sambox", "patbox", "plainbox")}
MEMBERS = {"sambox": {"member": "Sam Example"}, "patbox": {"member": "Pat Example"}, "plainbox": {}}
(T / "secrets/clients.json").write_text(json.dumps({n: {**v, "sha256": hashlib.sha256(TOKENS[n].encode()).hexdigest()} for n, v in MEMBERS.items()}))

SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def uid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


OWN, SHARED = "home-sparrow-main", "home-sparrow-builder"
THEIRS, PRIVATE, ALONE = "side-ferry-main", "owner-private-pane", "side-ferry-builder"
# letter a runs this board's agents beside two sessions that are none of them; letter b runs the other board's alone
FLEET = {"a": {OWN: uid(101), SHARED: uid(102), THEIRS: uid(901), PRIVATE: uid(902)}, "b": {ALONE: uid(903)}}


def row(name, sid, machine):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": machine, "at": "2026-10-21T21:00:00Z", "why": "import"}]}


(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {sid: row(n, sid, L) for L, s in FLEET.items() for n, sid in s.items()}}))
for letter, sessions in FLEET.items():
    (T / f"fleet/{letter}/sessions.json").write_text(json.dumps({sid: {"name": n, "machine": letter, "url": "", "seen": SEEN} for n, sid in sessions.items()}))
    master = PRIVATE if letter == "a" else ALONE
    (T / f"fleet/{letter}/machine.json").write_text(json.dumps({"letter": letter, "fleet": {"a": "hostbox", "b": "ferrybox"}[letter], "claude": "1.0", "master": master, "master_session": master, "online": True, "setup": "s1", "updates": {}, "stackshot": "abc"}))
(T / "state/site/versions.json").write_text(json.dumps({"packages": [{"name": "tool", "machines": {"ferrybox": "1.0"}}]}))


def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")


page("projects/alpha.md", f"type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  {OWN}: talks to Pat\n  background:\n    {SHARED}: builds\nstatus: active")
page("projects/moved.md", "type: project\ntitle: Moved\nstatus: archived")      # this board's archived project whose live record the other board holds

# ---------------------------------------------------------------- the other board, as its server publishes it
(SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
AGENTS = {THEIRS: {"front": True, "role": "front", "mandate_line": "talks to the ferry member"}, ALONE: {"front": False, "role": "builder", "mandate_line": "builds the ferry"}}
PUBLISHED = {pid: {"id": pid, "key": key, "keeper": "", "agents": AGENTS, "retired": False, "status": "active"} for pid, key in (("prj_dev20001", "projects/ferry"), ("prj_dev20002", "projects/moved"))}
(SIDE / "state/projects-own.json").write_text(json.dumps({"projects": PUBLISHED, "by_key": {r["key"]: i for i, r in PUBLISHED.items()}}))
(SIDE / "state/roles-own.json").write_text(json.dumps({"sessions": {n: {"role": a["role"], "project": "projects/ferry"} for n, a in AGENTS.items()}, "ids": {}}))
(SIDE / "store/projects.json").write_text(json.dumps({"pages": {k: {"title": k, "status": "active"} for k in ("projects/ferry", "projects/moved")}}))
(SIDE / "store/project-record.json").write_text(json.dumps({"projects": {pid: {"page": r["key"], "status": "active", "agents": AGENTS} for pid, r in PUBLISHED.items()}}))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server
from stackshot.projects import project_registry as PR
from stackshot.fleet import clients as _clients, inbox_holds as _inbox_holds
from stackshot.service import jobs as jobs_svc
from starlette.testclient import TestClient

PR._roles_sync_safe()
status, body = _inbox_holds.api_hold({"keys": [SHARED, THEIRS]})
assert status == 200, body
_clients.puller_lag = lambda st=None: [("sambox", "1", "2"), ("ferrybox", "1", "2")]

# the words only the other board, or a session that is no agent of this board, would put in an answer
FOREIGN = ("ferry", "side-board", PRIVATE, uid(901), uid(902), uid(903), "prj_dev2000")
READS = ["registry", "roles", "roster", "projects-record", "project-fields?all=1", "state-files", "rules", "brief", "projects?scope=all", "project?key=projects/alpha", "project?key=projects/moved",
         "agent-name?key=projects/moved&names=home-sparrow-next", "agent-name?key=projects/alpha&names=home-sparrow-next", "items?key=" + OWN, "involved?key=" + OWN, "open-records?key=" + OWN, "anchors-record", "for-you",
         "your-move", "test-items", "requests", "holds", "inbox-holds", "consents?member=Sam%20Example", "background-wanted", "project-activity", "recycle-wanted", "puller-lag", "config", "whoami", "search?q=ferry"]
app = server.mcp.http_app()

with TestClient(app) as web:
    def get(machine, read):
        r = web.get("/client/" + read, headers={"Authorization": "Bearer " + TOKENS[machine]})
        return r.status_code, r.text

    def leaks(read, text):
        rest = re.sub(r'"query": ?"ferry"', "", text)      # the caller's own search word
        return [w for w in FOREIGN if w in rest]

    for read in READS:
        status, text = get("sambox", read)
        check(f"member: {read} is answered", status == 200, (status, text))
        check(f"member: {read} names nothing that is not this board's", not leaks(read, text), (leaks(read, text), text))

    status, text = get("sambox", "consents?member=Pat%20Example")
    check("member: consents of another member are refused", status == 403, (status, text))
    for machine in ("patbox", "plainbox"):
        check(f"{machine}: consents answers for any member", get(machine, "consents?member=Sam%20Example")[0] == 200)

    for read in ("project-fields?key=projects/ferry", "project?key=projects/ferry"):
        status, text = get("sambox", read)
        check(f"member: {read} finds no such project", status == 404, (status, text))
    status, text = get("sambox", f"inbox-waiting?key={THEIRS}")
    got = json.loads(text)
    check("member: inbox-waiting says nothing of another board's session", status == 200 and not any(got["held"].values()) and not got["waiting"], (status, text))
    status, text = get("sambox", f"inbox-holds?key={THEIRS}")
    check("member: inbox-holds of another board's session is empty", status == 200 and json.loads(text)["holds"] == [], (status, text))

    # ---------------------------------------------------------------- and the member keeps this board's own rows
    state = json.loads(get("sambox", "state-files")[1])
    check("member: state-files keeps this board's sessions", sorted(r["name"] for r in state["fleet"]["a"]["sessions"].values()) == sorted([OWN, SHARED]), state["fleet"])
    check("member: state-files gives no machine that runs none of them", sorted(state["fleet"]) == ["a"], sorted(state["fleet"]))
    check("member: state-files gives of another machine its letter alone", state["fleet"]["a"]["machine"] == {"letter": "a"}, state["fleet"]["a"]["machine"])
    check("member: state-files does not name the server's host", state["host"] and state["host"] != socket.gethostname(), state["host"])
    (T / "state/clients/state.json").write_text(json.dumps({"machines": {"sambox": {"letter": "a", "fleet": "hostbox"}}, "sessions": {}}))
    own = json.loads(get("sambox", "state-files")[1])["fleet"]["a"]["machine"]
    check("member: state-files gives of the member's own machine its name and whether it is up, no version or setup record", own.get("fleet") == "hostbox" and own.get("online") is True
          and not {"claude", "setup", "updates", "stackshot"} & set(own), own)
    check("member: state-files keeps this board's projects", "projects/alpha" in (state["projects"] or {}).get("by_key", {}), state["projects"])
    roles = json.loads(get("sambox", "roles")[1])
    check("member: roles keeps this board's agents", {OWN, SHARED} <= set(roles["sessions"]), roles)
    roster = json.loads(get("sambox", "roster")[1])
    check("member: roster keeps this board's agents and projects", {OWN, SHARED} <= set(roster["agents"]) and "projects/alpha" in roster["projects"], roster)
    check("member: project-fields keeps this board's project", '"projects/alpha"' in get("sambox", "project-fields?key=projects/alpha")[1])
    check("member: projects-record keeps this board's project", "projects/alpha" in json.loads(get("sambox", "projects-record")[1])["by_key"])
    check("member: inbox-holds keeps the hold on this board's session", [h["key"] for h in json.loads(get("sambox", "inbox-holds")[1])["holds"] if h["key"] == SHARED], get("sambox", "inbox-holds"))
    check("member: inbox-waiting answers for this board's session", any(json.loads(get("sambox", f"inbox-waiting?key={SHARED}")[1])["held"].values()))
    check("member: puller-lag keeps the member's own machine", get("sambox", "puller-lag")[1] == "sambox 1 2\n", get("sambox", "puller-lag"))

    # ---------------------------------------------------------------- the admin's machine and one that records no member lose nothing
    for machine in ("patbox", "plainbox"):
        state = json.loads(get(machine, "state-files")[1])
        check(f"{machine}: state-files names the server's host and every machine", state["host"] == socket.gethostname() and state["fleet"]["b"]["machine"]["fleet"] == "ferrybox", (state["host"], state["fleet"]["b"]["machine"]))
        check(f"{machine}: state-files carries every machine and session", sorted(state["fleet"]) == ["a", "b"] and len(state["fleet"]["a"]["sessions"]) == 4 and state["fleet"]["a"]["machine"]["master_session"] == PRIVATE, state["fleet"])
        check(f"{machine}: state-files carries the versions", (state["versions"] or {}).get("packages"), state["versions"])
        check(f"{machine}: state-files carries the other board's projects", "projects/ferry" in state["projects"]["by_key"], state["projects"])
        check(f"{machine}: projects-record carries them", "projects/ferry" in json.loads(get(machine, "projects-record")[1])["by_key"])
        check(f"{machine}: roles carries the other board's agents", {THEIRS, ALONE} <= set(json.loads(get(machine, "roles")[1])["sessions"]))
        check(f"{machine}: roster carries them", THEIRS in json.loads(get(machine, "roster")[1])["agents"])
        check(f"{machine}: project-fields answers the other board's project", THEIRS in get(machine, "project-fields?key=projects/ferry")[1], get(machine, "project-fields?key=projects/ferry"))
        check(f"{machine}: project-fields all carries it", "projects/ferry" in get(machine, "project-fields?all=1")[1])
        check(f"{machine}: an archived project names the board that holds it live", "side-board" in get(machine, "project?key=projects/moved")[1], get(machine, "project?key=projects/moved"))
        check(f"{machine}: every hold is listed", {SHARED, THEIRS} <= {h["key"] for h in json.loads(get(machine, "inbox-holds")[1])["holds"]})
        check(f"{machine}: inbox-waiting answers for any session", any(json.loads(get(machine, f"inbox-waiting?key={THEIRS}")[1])["held"].values()))
        check(f"{machine}: puller-lag lists every machine", get(machine, "puller-lag")[1] == "sambox 1 2\nferrybox 1 2\n", get(machine, "puller-lag"))

    # ---------------------------------------------------------------- the jobs read asks the record for the token's member; the request narrows the machine alone
    # no database here: the record's calls are stood in for, and what it then shows a member is tests/registry_jobs_scenario.py
    asked = []
    jobs_svc._connect.settings = lambda: object()
    jobs_svc._connect.connect = lambda s: contextlib.nullcontext()
    jobs_svc._jobs.has_table = lambda conn: True
    jobs_svc._jobs.rows = lambda conn, machine, member, admins: asked.append((machine, member, admins)) or []
    for machine, member in (("sambox", "Sam Example"), ("patbox", "Pat Example"), ("plainbox", "")):
        asked.clear()
        status, text = get(machine, "jobs?machine=hostbox&member=Pat%20Example&operations=1")
        check(f"{machine}: jobs is read for the token's own member, whatever the request says", status == 200 and asked == [("hostbox", member, ())], (status, text, asked))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
