"""Scenario test for the state a board's agents VM reports of its own sessions (service/session_state.py, `POST /client/session-state`) and the `sessions` tool that shows it to the board's owner.
Fixture sessions in a temporary folder, the real server's routes, keys issued by the real key store; no live store, no network, no model call.

  1  off unless `[session_state] boards` lists the board: the VM key is refused and nothing is shown
  2  the VM is the key's: one VM's push never overwrites or ends another's; a push creates no agent, board entry or permission; a name live on another machine is left out, unsaid
  3  fixed fields and words only: an unknown field or value refuses the whole body; the size and the number of sessions are capped
  4  `window` "unknown", `since` null and `activity` "asleep" or "unknown" are taken and shown as they are
  5  a report older than ten minutes reads "no report since", never idle
 12  one row per session: none for a gone one beside a running or reported one; "no report" for one the newest report leaves out; a startup window is shown
  6  a push starts no turn, notice or item move; nothing but the route and the tool imports the module (fleet/vm_sessions.py reads the file, vm_sessions_scenario.py)
  7  only the owner's own sign-in reads it
  8  the VM's key opens this one call and no other; no other key or token posts here
  9  `client.py post session-state --file` sends the file with the key in $STACKSHOT_CLIENT_PASS, and prints the key nowhere
 10  the main board is named like any other, with no `[agents_box]` entry: on when listed, off when not
 11  `[session_state] vms` names the VM of a VM-held key with no VM token, and of no other key; it never overrides the record of a key that has one

    tests/run-suite session_state       -> exit 0 / 1"""
import ast, contextlib, hashlib, io, json, logging, os, pathlib, sys, time, types, urllib.error, urllib.parse
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

OWNER, MEMBER = "pat@example.org", "rio@example.org"
tmp = _scratch.mkdtemp(prefix="sessionstate-"); T = pathlib.Path(tmp)
toml = _instance.set_emails(_instance.apply(_instance.base_toml()), [OWNER])
toml += f'\n[[members]]\nname = "Rio"\nemails = ["{MEMBER}"]\n'
_env.write(tmp, toml, person=True, require_marks=False, home=True)
for d in ("home", "store/a", "fleet/a", "fleet/b", "fleet/c", "state/clients", "secrets", "brain/projects"): (T / d).mkdir(parents=True)

NAMES = {"a": ("owner-build",), "b": ("vm-front", "vm-back", "vm-moved"), "c": ("other-build",)}      # the owner's box, one VM, another VM
now0 = time.time()
for letter, names in NAMES.items():
    (T / f"fleet/{letter}/machine.json").write_text(json.dumps({"letter": letter, "fleet": f"box-{letter}", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
    (T / f"fleet/{letter}/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{letter}{i}": {"name": n, "machine": letter, "seen": now0} for i, n in enumerate(names)}))
# sessions that moved into the VM and left a row on the owner's box: vm-back's is gone, vm-moved's is still live but released to the VM
old = json.loads((T / "fleet/a/sessions.json").read_text())
old.update({"00000000-0000-4000-8000-00000000000e": {"name": "vm-back", "machine": "a", "seen": now0, "gone": "2026-01-01T00:00:00Z"},
            "00000000-0000-4000-8000-00000000000f": {"name": "vm-moved", "machine": "a", "seen": now0}})
(T / "fleet/a/sessions.json").write_text(json.dumps(old))
# gone rows: vm-front (the mover of the item) left one on the VM and one on the owner's box; vm-gone, the board's agent, has no other
def gone(letter, key, name):
    p = T / f"fleet/{letter}/sessions.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), f"00000000-0000-4000-8000-0000000000{key}": {"name": name, "machine": letter, "seen": now0 - 86400, "gone": "2026-01-01T00:00:00Z"}}))
gone("a", "1d", "vm-front"); gone("b", "1e", "vm-front"); gone("b", "1f", "vm-gone")
(T / "state/clients/state.json").write_text(json.dumps({"machines": {"vm-one": {"letter": "b", "fleet": "box-b"}, "vm-two": {"letter": "c", "fleet": "box-c"}}, "sessions": {},
                                                       "released": {"vm-moved": {"name": "vm-moved", "to": "vm-one", "ids": []}}}))
AGENTS = {n: "builds it" for names in (*NAMES.values(), ("vm-gone", "vm-keyed", "vm-tabled", "vm-placed")) for n in names}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "owner-build", "status": "active",
                                                                              "board": [], "board_open": 0, "agents": AGENTS, "back_agents": AGENTS}}}))
_stored_roles.backfill(T / "store")
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\n---\n\n# alpha\n")
(T / "store/next-id").write_text("2"); (T / "store/anchors.json").write_text("{}")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "A thing", "description": "- A thing", "status": "open", "updated": now0, "created": now0, "confirmed": now0,
                                        "metadata": {"project": "projects/alpha", "mover": "vm-front"}}))

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

sys.path.insert(0, STACK); logging.disable(logging.INFO)
from starlette.testclient import TestClient
from stackshot.web import server
from stackshot.web.auth import oauth
from stackshot.web.tools import sessions as TOOL
from stackshot.core import config as _cfg
from stackshot.fleet import client
from stackshot.service import agent_key_store as KS, messaging as _messaging, session_state as SVC
_env.no_publish()
sent = []      # every message or notice the server was asked to send: none is expected
_messaging._message = lambda to, text, sender, *a, **k: (sent.append((to, text)), "delivered")[1]
_env.notices(lambda *a, **k: sent.append(("notice", a)))

_cfg.CFG["agent_keys"] = {"mode": "enforce"}
_cfg.CFG.setdefault("behind_frontdoor", {})["board_name"] = "testboard"
def turn(listed):
    """`[session_state] boards = listed`; None = no table."""
    _cfg.CFG.pop("session_state", None)
    if listed is not None: _cfg.CFG["session_state"] = {"boards": listed}

VM_TOKEN = {m: f"{m}-token-" + "t" * 40 for m in ("vm-one", "vm-two")}
records = {m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), "member": "Rio"} for m, t in VM_TOKEN.items()}
box_token = pathlib.Path(client.mint("box-a")).read_text().strip()
clients_file = T / "secrets/clients.json"
clients_file.write_text(json.dumps({**json.loads(clients_file.read_text()), **records}))
def vm_key(agent, machine):
    return KS.issue(agent, machine=machine, member="Rio", mark=KS.VM_HELD, vm_token=records[machine]["sha256"])
ONE, TWO = vm_key("vm-front", "vm-one"), vm_key("other-build", "vm-two")
PLAIN = KS.issue("owner-build", mark=KS.ORDINARY)
vm_key("vm-keyed", "vm-one")      # agents with a recorded VM and no row anywhere: by a key, by the table and by an ownership record (test 12)
(T / "state/owners.json").write_text(json.dumps({"owners": {"vm-placed": {"machine": "vm-two", "epoch": 1, "state": "owned", "at": int(now0)}}}))
BY_HAND = KS.issue("vm-back", mark=KS.VM_HELD)      # VM-held, but issued beside no VM token: it names this box

FILE = T / "state" / SVC.FILE
def entry(activity="working", mode="plan", window="none", since=now0 - 60):
    return {"mode": mode, "activity": activity, "since": since, "window": window}
def report(sessions, written=None, **over):
    return {"schema": 1, "written": time.time() if written is None else written, "sessions": sessions, **over}
def stored():
    return json.loads(FILE.read_text())["machines"] if FILE.exists() else {}
def untouched():
    """Every file a push could make an agent, an item or a permission in."""
    files = [T / "store/projects.json", T / "store/a/1.json", T / "store/anchors.json", clients_file, T / "state/clients/state.json", KS.path()]
    return [p.read_bytes() for p in files] + [sorted(p.name for p in (T / "store/a").iterdir())]
def listing(who):
    oauth._who = lambda: who
    return TOOL.stackshot_sessions()
def row(who, name):
    return next((ln for ln in listing(who).splitlines() if ln.startswith(f"- {name} ")), "")
def rows(who, name):
    return [ln for ln in listing(who).splitlines() if ln.startswith(f"- {name} ")]

app = server.mcp.http_app()
with TestClient(app) as c:
    def post(token, body, path="/client/session-state"):
        content = body if isinstance(body, (str, bytes)) else json.dumps(body)
        return c.post(path, content=content, headers={"authorization": f"Bearer {token}"})

    # ------------------------------------------------------------ 1. off by default
    for value in (None, True, "testboard", [], ["main"], ["nosuch"]):
        turn(value)
        r = post(ONE, report({"vm-front": entry()}))
        check(f"1 boards = {value!r}: a VM key is refused and nothing is stored", r.status_code == 401 and not FILE.exists(), (r.status_code, r.text))
    _cfg.CFG["session_state"] = ["testboard"]
    check("1 a session_state that is no table is off", not SVC.enabled())
    check("1 the table is the instance config's on every board", "session_state" in _cfg.INSTANCE_TABLES)
    turn(["testboard"])
    check("1 no state is shown before any report", row(OWNER, "vm-front") and "VM reports" not in listing(OWNER), listing(OWNER))

    # ------------------------------------------------------------ 2. the VM is the key's
    before = untouched()
    r = post(ONE, report({"vm-front": entry(), "vm-back": entry("idle")}))
    check("2 a VM's push is stored under the VM its key names", r.status_code == 200 and r.json() == {"ok": True, "sessions": 2} and set(stored()) == {"vm-one"}, (r.status_code, r.text))
    check("2 the file is mode 0600", (FILE.stat().st_mode & 0o777) == 0o600)
    first = stored()["vm-one"]
    r = post(TWO, report({"other-build": entry()}))
    check("2 another VM's push leaves the first one's as it was", r.status_code == 200 and stored()["vm-one"] == first, (r.text, stored()))
    r = post(TWO, report({}))
    check("2 ... and an empty push ends its own report alone", r.status_code == 200 and stored()["vm-one"] == first and stored()["vm-two"]["sessions"] == {})
    kept = stored()
    r = post(TWO, report({}, machine="vm-one"))
    check("2 a machine named in the body is refused", r.status_code == 400 and stored() == kept, (r.status_code, r.text))
    for name in ("owner-build", "OWNER-BUILD", "other-build"):
        r = post(ONE, report({"vm-front": entry(), name: entry()}))
        check(f"2 a name live on another machine is left out, and the answer does not say so: {name}",
              r.status_code == 200 and r.json() == {"ok": True, "sessions": 2} and set(stored()["vm-one"]["sessions"]) == {"vm-front"}, (r.status_code, r.text, stored()))
    r = post(ONE, report({"vm-front": entry(), "vm-back": entry(), "vm-moved": entry()}))
    check("2 a name whose row elsewhere is gone or released is kept", r.status_code == 200 and set(stored()["vm-one"]["sessions"]) == {"vm-front", "vm-back", "vm-moved"}, (r.text, stored()))
    for name in ("vm-back", "vm-moved"):
        lines = [ln for ln in listing(OWNER).splitlines() if ln.startswith(f"- {name} ") and "VM reports" in ln]
        check(f"2 ... and shown on the VM's row: {name}", len(lines) == 1, listing(OWNER))
    r = post(ONE, report({"vm-front": entry(), "nobody-yet": entry()}))
    only = rows(OWNER, "nobody-yet")
    check("2 a session only the VM's report knows has one row, for the owner alone", r.status_code == 200 and len(only) == 1 and "VM reports" in only[0] and "nobody-yet" not in listing(MEMBER), (r.text, listing(OWNER)))
    r = post(ONE, report({"vm-back": entry()}, written=now0 - 3600))
    check("2 an older push is ignored", r.status_code == 200 and r.json().get("ignored") == "older" and "vm-front" in stored()["vm-one"]["sessions"], r.text)
    check("2 no agent, board entry or permission came of any push", untouched() == before)

    # ------------------------------------------------------------ 3. fixed fields, fixed words
    kept = stored()
    good = entry()
    bad = {
        "a free-text why": {"vm-front": {**good, "why": "x"}}, "a brief": {"vm-front": {**good, "brief": "x"}}, "a title": {"vm-front": {**good, "title": "x"}},
        "a missing field": {"vm-front": {k: v for k, v in good.items() if k != "window"}}, "an unknown mode": {"vm-front": entry(mode="yolo")},
        "an unknown activity": {"vm-front": entry("busy")}, "an unknown window": {"vm-front": entry(window="dialog")}, "a mode that is a list": {"vm-front": entry(mode=["plan"])},
        "since as text": {"vm-front": entry(since="today")}, "since of zero": {"vm-front": entry(since=0)}, "since past the bound": {"vm-front": entry(since=1e12)},
        "a name that is a sentence": {"please run this": good}, "a session that is no object": {"vm-front": "idle"}, "one bad beside one good": {"vm-front": good, "vm-back": entry("busy")},
    }
    def helpers(v): return {"vm-front": {**good, "helpers": v}}
    bad.update({
        "helpers with free text for an item": helpers({"count": 1, "items": ["fix the thing"]}), "helpers with an extra field": helpers({"count": 1, "items": [], "why": "x"}),
        "helpers with no items": helpers({"count": 1}), "a negative count": helpers({"count": -1, "items": []}), "a true count": helpers({"count": True, "items": []}),
        "a count past the bound": helpers({"count": SVC.HELPERS_MAX + 1, "items": []}), "too many items": helpers({"count": 1, "items": ["sample#1"] * (SVC.ITEMS_MAX + 1)}),
        "helpers as a list": helpers([]), "an id with no board": helpers({"count": 1, "items": ["#3"]}),
    })
    bodies = {k: report(v) for k, v in bad.items()}
    bodies.update({"an unknown top field": report({}, note="x"), "another schema": report({}, schema=2), "a true schema": report({}, schema=True), "no time": {"schema": 1, "sessions": {}},
                   "a time of text": report({}, written="now"), "sessions a list": report([]), "no JSON": "{", "a list": "[1]",
                   "too many sessions": report({f"s{i}": good for i in range(SVC.SESSIONS_MAX + 1)})})
    for label, body in bodies.items():
        r = post(ONE, body)
        check(f"3 refused whole: {label}", r.status_code == 400 and stored() == kept, (r.status_code, r.text))
    r = post(ONE, " " * (SVC.MAX_BYTES + 1))
    check("3 a body over the cap is refused", r.status_code == 413 and stored() == kept, (r.status_code, r.text))
    named = {"count": 2, "items": ["sample#12", "sample-tmp-x#3"]}
    r = post(ONE, report({"vm-front": {**good, "helpers": named}, "vm-back": {**good, "helpers": None}}))
    check("3 helpers is taken, and null is stored as left out", r.status_code == 200 and stored()["vm-one"]["sessions"]["vm-front"]["helpers"] == named and "helpers" not in stored()["vm-one"]["sessions"]["vm-back"], (r.status_code, r.text))

    # ------------------------------------------------------------ 4. unknown window, unknown since, asleep
    for mode in SVC.MODES:
        check(f"4 mode {mode} is taken", post(ONE, report({"vm-front": entry(mode=mode)})).status_code == 200)
    post(ONE, report({"vm-front": entry("unknown")}))
    check("4 activity unknown is taken and shown as it is", "VM reports unknown" in row(OWNER, "vm-front"), row(OWNER, "vm-front"))
    post(ONE, report({"vm-front": entry(window="unknown"), "vm-back": entry()}))
    check("4 window unknown is shown as unknown, never none", "window unknown" in row(OWNER, "vm-front") and "window none" not in row(OWNER, "vm-front"), row(OWNER, "vm-front"))
    post(ONE, report({"vm-front": entry(since=None)}))
    check("4 since null is kept and shown as unknown", stored()["vm-one"]["sessions"]["vm-front"]["since"] is None and "(since unknown)" in row(OWNER, "vm-front"), row(OWNER, "vm-front"))
    post(ONE, report({"vm-front": entry("asleep")}))
    check("4 activity asleep is taken and shown", "VM reports asleep" in row(OWNER, "vm-front"), row(OWNER, "vm-front"))

    # ------------------------------------------------------------ 5. an old report
    post(ONE, report({"vm-front": entry("idle")}, written=time.time() - SVC.STALE_S + 30))
    FILE.unlink()
    post(ONE, report({"vm-front": entry("idle")}, written=time.time() - SVC.STALE_S - 30))
    line = row(OWNER, "vm-front")
    check("5 a report older than ten minutes reads no report since, never idle", "no report since " in line and "idle" not in line and "VM reports" not in line, line)
    post(ONE, report({"vm-front": entry("idle")}, written=time.time() - SVC.STALE_S + 30))
    check("5 ... and one just inside ten minutes reads as it was sent", "VM reports idle" in row(OWNER, "vm-front"), row(OWNER, "vm-front"))
    post(ONE, report({"vm-front": entry("working")}, written=time.time() + 3600))
    later = TOOL._sessions_listing(now=time.time() + SVC.STALE_S + 5, reports=SVC.reported())
    check("5 a sender's fast clock does not keep a report fresh", "no report since " in later and "VM reports" not in later, later)

    # ------------------------------------------------------------ 12. one row per session
    FILE.unlink()
    check("12 a running session has no second row for a gone one of its name", len(rows(OWNER, "vm-front")) == 1 and "not running" not in rows(OWNER, "vm-front")[0], listing(OWNER))
    post(ONE, report({"vm-front": entry(), "vm-gone": entry("idle")}))
    front, only = rows(OWNER, "vm-front"), rows(OWNER, "vm-gone")
    check("12 ... with a report too", len(front) == 1 and "VM reports" in front[0] and "not running" not in front[0], listing(OWNER))
    check("12 a reported session whose only row is gone has one row, with the state and not as not running", len(only) == 1 and "VM reports idle" in only[0] and "not running" not in only[0], listing(OWNER))
    left = rows(OWNER, "vm-back")
    check("12 a session the newest report leaves out reads no report", len(left) == 1 and left[0].endswith(" · no report"), listing(OWNER))
    FILE.unlink()
    post(ONE, report({"vm-gone": entry("idle")}, written=time.time() - SVC.STALE_S - 30))
    only = rows(OWNER, "vm-gone")
    check("12 a row that reads not running is given no state", len(only) == 1 and "not running" in only[0] and only[0].endswith(" · no report"), listing(OWNER))
    turn(["testboard"])
    _cfg.CFG["session_state"]["vms"] = {"vm-tabled": "vm-one"}
    for name in ("vm-keyed", "vm-tabled", "vm-placed"):
        lost = rows(OWNER, name)
        check(f"12 a board agent with a recorded VM and no row reads no report: {name}", len(lost) == 1 and lost[0].endswith(" · no report") and name not in listing(MEMBER), listing(OWNER))
    turn(["testboard"])
    post(ONE, report({"vm-front": entry(window="startup")}))
    check("12 a session held at a startup window shows as that", "window startup" in row(OWNER, "vm-front"), listing(OWNER))

    # ------------------------------------------------------------ 6. storing it does nothing else (what the file then decides is vm_sessions_scenario.py)
    check("6 no notice or message was sent, and no item moved", not sent and untouched() == before, sent)
    users = set()
    for p in pathlib.Path(STACK, "stackshot").rglob("*.py"):
        for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + [getattr(node, "module", None) or ""]
                if any(n.split(".")[-1] == "session_state" for n in names):
                    users.add(p.relative_to(STACK).as_posix())
    check("6 only the route and the sessions tool import the module", users == {"stackshot/web/routes/client_api.py", "stackshot/web/tools/sessions.py"}, users)

    # ------------------------------------------------------------ 7. who reads it
    FILE.unlink()
    post(ONE, report({"vm-front": entry(window="permission"), "vm-back": entry()}))
    check("7 the owner's sign-in reads it, on the VM's sessions alone", "window permission" in row(OWNER, "vm-front") and "VM reports" not in row(OWNER, "owner-build"), listing(OWNER))
    for who in (MEMBER, "agent:vm-front", "agent:owner-build", "machine:box-a", ""):
        check(f"7 not read by {who!r}", not SVC.read_by(who))
    with_report = listing(MEMBER)
    turn([])
    check("7 another member sees what they saw before", with_report == listing(MEMBER) and "VM reports" not in with_report, with_report)
    check("7 turned off, the owner sees nothing of it", "VM reports" not in listing(OWNER))
    turn(["testboard"])

    # ------------------------------------------------------------ 9. the script client (before 8, which ends by revoking the VM's token)
    def through(req, timeout=None):
        """The client's request, handed to the app in this process."""
        r = c.post(urllib.parse.urlsplit(req.full_url).path, content=req.data, headers=dict(req.header_items()))
        if r.status_code >= 400:
            raise urllib.error.HTTPError(req.full_url, r.status_code, "", r.headers, io.BytesIO(r.content))
        return contextlib.nullcontext(types.SimpleNamespace(status=r.status_code, headers=r.headers, read=lambda: r.content))
    def cli(key, path):
        os.environ[client.PASS_ENV] = key
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = client.main(["client.py", "post", "session-state", "--file", str(path)])
        return rc, out.getvalue(), err.getvalue()
    sending = T / "report.json"
    sending.write_text(json.dumps(report({"vm-front": entry("unknown")})))
    env_was = {k: os.environ.get(k) for k in ("STACKSHOT_URL", client.PASS_ENV)}; local_was = client._local
    try:
        os.environ["STACKSHOT_URL"] = "http://stub.invalid"
        client._local = types.SimpleNamespace(urlopen=through)
        FILE.unlink()
        rc, out, err = cli(ONE, sending)
        check("9 the client's post is taken with the VM's key", rc == 0 and json.loads(out or "{}") == {"ok": True, "sessions": 1} and stored()["vm-one"]["sessions"]["vm-front"]["activity"] == "unknown", (rc, out, err))
        check("9 the key is printed nowhere", ONE not in out + err)
        kept = stored()
        rc, out, err = cli(PLAIN, sending)
        check("9 a refused key exits 1, stores nothing and is printed nowhere", rc == 1 and "[401]" in err and PLAIN not in out + err and stored() == kept, (rc, out, err))
        sending.write_text(" " * (SVC.MAX_BYTES + 1))
        rc, out, err = cli(ONE, sending)
        check("9 a file over the server's cap is not sent", rc == 1 and f"over the {SVC.MAX_BYTES}-byte limit" in err and stored() == kept, (rc, out, err))
    finally:
        client._local = local_was
        for k, v in env_was.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    # ------------------------------------------------------------ 11. the table of VMs (before 8, which ends by revoking the VM's token)
    def table(vms, board="testboard"):
        turn([board])
        _cfg.CFG["session_state"]["vms"] = vms
    record = KS._load()["vm-back"]      # issued as tools/agent_keys.py issues one: no VM token, no member, this box as its machine
    check("11 the key's record names no VM", record["mark"] == KS.VM_HELD and "vm_token" not in record and "member" not in record and record["machine"] not in VM_TOKEN, sorted(record))
    FILE.unlink(missing_ok=True)
    post(TWO, report({"other-build": entry()}))
    two = stored()["vm-two"]
    table({"VM-Back": "vm-one"})
    r = post(BY_HAND, report({"vm-back": entry(), "other-build": entry("idle")}))
    check("11 a listed key is taken as the VM the table names, and another VM's rows stay", r.status_code == 200 and set(stored()["vm-one"]["sessions"]) == {"vm-back"} and stored()["vm-two"] == two, (r.status_code, r.text, stored()))
    r = post(BY_HAND, report({}))
    check("11 ... and its empty push ends its VM's report alone", r.status_code == 200 and stored()["vm-one"]["sessions"] == {} and stored()["vm-two"] == two, (r.status_code, r.text, stored()))
    kept = stored()
    r = post(BY_HAND, report({}, machine="vm-two"))
    check("11 a machine in the body is refused", r.status_code == 400 and stored() == kept, (r.status_code, r.text))
    for value in (None, "vm-one", ["vm-back"], {}, {"vm-back": 1}, {"vm-back": ["vm-one"]}, {"vm-back": ""}, {"vm-front": "vm-one"}, {"vm-back": "vm-one", "VM-BACK": "vm-two"}):
        table(value)
        r = post(BY_HAND, report({}))
        check(f"11 refused with vms = {value!r}", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    listed = {"vm-back": "vm-one", NAMES["a"][0]: "vm-one"}
    table(listed)
    for label, token, codes in (("a listed ordinary key", PLAIN, (401,)), ("this box's machine token", box_token, (403, 404)), ("the VM's machine token", VM_TOKEN["vm-one"], (403, 404))):
        r = post(token, report({}))
        check(f"11 refused: {label}", r.status_code in codes and stored() == kept, (r.status_code, r.text))
    table(listed, "nosuch")
    r = post(BY_HAND, report({}))
    check("11 refused while the board is not listed", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    _cfg.CFG["behind_frontdoor"]["board_name"] = "otherboard"
    table(listed, "otherboard")
    r = post(BY_HAND, report({}))
    check("11 refused on a board the key's record does not name", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    _cfg.CFG["behind_frontdoor"]["board_name"] = "testboard"
    table({"vm-front": "vm-two"})
    r = post(ONE, report({}))
    check("11 refused: the table and the record of a VM's key disagree", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    table({"vm-front": "vm-one"})
    r = post(ONE, report({"vm-front": entry()}))
    check("11 taken: the table and the record agree", r.status_code == 200 and set(stored()["vm-one"]["sessions"]) == {"vm-front"}, (r.status_code, r.text))
    kept = stored()
    table({"vm-moved": "vm-one"})
    r = post(KS.issue("vm-moved", member="Nobody", mark=KS.VM_HELD), report({}))
    check("11 refused: a listed key of a member who does not have the board", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    turn(["testboard"])

    # ------------------------------------------------------------ 8. one call for one key
    kept = stored()
    for path in ("/client/agent-state", "/client/message", "/client/register", "/client/event", "/client/poll", "/client/vm-github-tokens", "/client/for-you/seen"):
        r = post(ONE, {}, path)
        refused = (401, 404) if path == "/client/vm-github-tokens" else (401,)      # that route answers "no such write" while it is off
        check(f"8 the VM key is refused on POST {path}", r.status_code in refused, (r.status_code, r.text))
    for path in ("/client/items/a1", "/client/whoami", "/client/session-state"):
        r = c.get(path, headers={"authorization": f"Bearer {ONE}"})
        check(f"8 the VM key is refused on GET {path}", r.status_code == 401, (r.status_code, r.text))
    for label, token in (("an ordinary key", PLAIN), ("a VM-held key with no VM token", BY_HAND), ("a key nobody issued", KS.PREFIX + "x" * 43)):
        r = post(token, report({}))
        check(f"8 refused: {label}", r.status_code == 401 and stored() == kept, (r.status_code, r.text))
    for label, token in (("this box's machine token", box_token), ("the VM's machine token", VM_TOKEN["vm-one"])):
        r = post(token, report({}))
        check(f"8 refused: {label}", r.status_code in (403, 404) and stored() == kept, (r.status_code, r.text))
    clients_file.write_text(json.dumps({k: v for k, v in json.loads(clients_file.read_text()).items() if k != "vm-one"}))
    r = post(ONE, report({}))
    check("8 refused: the key of a VM whose token was revoked", r.status_code == 401 and stored() == kept, (r.status_code, r.text))

    # ------------------------------------------------------------ 10. the main board
    _cfg.CFG.pop("agents_box", None)
    _cfg.CFG["behind_frontdoor"]["board_name"] = "main"
    main_key = vm_key("vm-moved", "vm-two")      # a key signs in on the board it was issued on
    FILE.unlink()
    turn(["testboard"])
    r = post(main_key, report({"other-build": entry()}))
    check("10 main board not listed: the VM key is refused, nothing stored or shown", r.status_code == 401 and not FILE.exists() and not SVC.read_by(OWNER), (r.status_code, r.text))
    turn(["main"])
    r = post(main_key, report({"other-build": entry()}))
    check("10 main board listed: taken with no [agents_box], and shown to the owner", r.status_code == 200 and set(stored()) == {"vm-two"} and "VM reports working" in row(OWNER, "other-build"), (r.status_code, r.text, listing(OWNER)))

    del _cfg.CFG["behind_frontdoor"]["board_name"]
    was_door, was_instance = _cfg.CFG.get("frontdoor"), _cfg.INSTANCE_CONFIG
    try:
        _cfg.CFG["frontdoor"] = {}
        check("10 the front door's config with no board_name is `main`", SVC.enabled())
        del _cfg.CFG["frontdoor"]
        _cfg.INSTANCE_CONFIG = str(_cfg.PATH)
        check("10 the instance config with no front door is `main`", SVC.enabled())
        _cfg.INSTANCE_CONFIG = str(T / "another.toml")
        check("10 a config nothing names is off", not SVC.enabled())
    finally:
        _cfg.INSTANCE_CONFIG = was_instance
        if was_door is not None: _cfg.CFG["frontdoor"] = was_door

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
