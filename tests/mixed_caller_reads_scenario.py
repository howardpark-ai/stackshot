"""Scenario: callers of different kinds read `GET /client/<read>` while each other's reads run, and each is answered as when it asks alone, with what its kind may see (service/member_scope.py,
service/client_reads.py, service/vm_reads.py).

Three callers: the owner's machine, the machine of a member who is no admin of the instance, and a VM's board token ([vm_github] names it, so it is held to this board and its answers are narrowed once more). The VM calls the
client API under the board's own name. Two boards on one machine give rows the held callers must not get; an email address, a key-shaped value and a planted record field are what the VM's answer must not carry.

Every client read is asked, first one at a time, then in rounds where the reads that reach a worker thread wait for each other inside the first one each takes (a VM's read takes a second, for its narrowing, after it): the same read for all three, then different ones. Before such a round runs,
an item is written and the redraw of the home rows that follows a write (web/home_rows.py) is started, so it draws while the reads run. A status that is not named for the read, or an answer without the rows
named for it, fails.

A VM-held mark on an agent key opens no client read (an agent key is no machine token); that is checked too.

Not proven here:
  * `config` and `whoami` are answered on the event loop, so no two of them meet in a thread.
  * `asks-named`, `consents`, `message-log` and `owners` answer with no rows; `jobs`, `decision-time`, `events`, `delivery` and `brains` answer an error (no database or feed). So the narrowing of `jobs` by member
    is not exercised, and `consents?member=` is asked for the member's own name alone.
  * the VM's field list for `project` (the record builder writes no other field), its `lead_agents` filter and its `page-ts` of a page outside the registry, the address parts other than an email address, the
    field names that are dropped, and the blanking of a session's url for a held caller.

    tests/run-suite mixed_caller_reads        -> exit 0 / 1"""
import concurrent.futures, datetime, hashlib, json, logging, os, pathlib, re, socket, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="mixedcallers-"); T = pathlib.Path(tmp)
SIDE = T / "boards/side-board"
BOARD = "https://board.example.org"
toml = _instance.apply(_instance.base_toml())
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}/bd"'), (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^machine = ""', r'\g<1>machine = "vmbox"'),
                 (r'(?ms)^(\[vm_github\][^\n]*\n.*?)^sessions = \[\]', r'\g<1>sessions = ["home-sparrow-main"]'),
                 (r'(?ms)^(\[background_agent\][^\n]*\n.*?)^enabled = false', r'\g<1>enabled = true')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'\n[web]\npath_prefix = "bd"\nclient_api_under_name = true\n[board_create]\nboards_dir = "{tmp}/boards"\n'
toml += '\n[[members]]\nname = "Pat Example"\nemails = ["owner@example.test"]\nadmin = true\n\n[[members]]\nname = "Sam Example"\nemails = ["second@example.test"]\n'
_env.write(tmp, toml, timezone=None, home=True, sessions="sala")
for d in ("store/a", "secrets", "brain/projects", "state/site", "state/clients", "home", "sala/a", "fleet/a", "fleet/b"):
    (T / d).mkdir(parents=True, exist_ok=True)
for d in ("store", "state"):
    (SIDE / d).mkdir(parents=True)

OWNER, MEMBER, VM = "owner", "member", "vm"
MACHINE = {OWNER: "patbox", MEMBER: "sambox", VM: "vmbox"}
TOKENS = {m: hashlib.sha256(m.encode()).hexdigest() for m in MACHINE.values()}
RECORDED = {"patbox": {"member": "Pat Example"}, "sambox": {"member": "Sam Example"}, "vmbox": {}}
(T / "secrets/clients.json").write_text(json.dumps({m: {**v, "sha256": hashlib.sha256(TOKENS[m].encode()).hexdigest()} for m, v in RECORDED.items()}))

NOW = time.time()
SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def uid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


OWN, SHARED, THIRD = "home-sparrow-main", "home-sparrow-builder", "home-sparrow-lead"      # this board's own; each caller's box reports one of them
THEIRS, PRIVATE, ALONE = "side-ferry-main", "owner-private-pane", "side-ferry-builder"
ADDRESS, KEYLIKE = "rio@example.test", "sk-" + "f" * 24
# letter b runs one of this board's sessions too, so a member whose box is letter a has another machine to be told the letter of alone
FLEET = {"a": {OWN: uid(101), THIRD: uid(103), THEIRS: uid(901), PRIVATE: uid(902)}, "b": {SHARED: uid(102), ALONE: uid(903)}}


def row(name, sid, machine):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": machine, "at": "2026-10-21T21:00:00Z", "why": "import"}]}


(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {sid: row(n, sid, L) for L, s in FLEET.items() for n, sid in s.items()}}))
for letter, sessions in FLEET.items():
    (T / f"fleet/{letter}/sessions.json").write_text(json.dumps({sid: {"name": n, "machine": letter, "url": "", "seen": SEEN} for n, sid in sessions.items()}))
    master = PRIVATE if letter == "a" else ALONE
    (T / f"fleet/{letter}/machine.json").write_text(json.dumps({"letter": letter, "fleet": {"a": "hostbox", "b": "ferrybox"}[letter], "claude": "1.0", "master": master, "master_session": master, "online": True, "setup": "s1", "updates": {}, "stackshot": "abc"}))
(T / "state/site/versions.json").write_text(json.dumps({"packages": [{"name": "tool", "machines": {"ferrybox": "1.0"}}]}))
# the three callers' boxes and one more, each with a puller that is behind; each caller's box reports one session of this board
(T / "state/clients/state.json").write_text(json.dumps({"machines": {m: {"letter": L, "fleet": m, "puller_version": "1", "seen": SEEN} for m, L in (("sambox", "a"), ("patbox", "d"), ("vmbox", "c"), ("ferrybox", "b"))},
                                                       "sessions": {uid(101): {"machine": "c", "name": OWN}, uid(102): {"machine": "a", "name": SHARED}, uid(103): {"machine": "d", "name": THIRD}}}))


def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")


page("projects/alpha.md", f"type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  {OWN}: talks to Pat\n  background:\n    {SHARED}: builds\nstatus: active")
page("projects/beta.md", f"type: project\ntitle: Beta\ndisplay-name: home-sparrow-beta\nagents:\n  {THIRD}: talks to Pat\nstatus: active")      # no background agent: it can be wanted
page("projects/moved.md", "type: project\ntitle: Moved\nstatus: archived")


def item(n, subject, updated, **meta):
    doc = {"id": str(n), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": updated, "state_updated": updated, "confirmed": updated,
           "metadata": {"owner": OWN, "mover": OWN, "project": "projects/alpha", "next": f"{OWN}: fixture-step for {ADDRESS} with {KEYLIKE}", **meta}}
    (T / f"store/a/{n}.json").write_text(json.dumps(doc))
    return doc


# item 1 is the one written during the run; it stays the newest, so a write never reorders a list
FIRST = item(1, "[work] fixture-item rev-0", NOW - 10, contact=OWN, observers=[OWN])
item(2, "[work] fixture-item second", NOW - 3600, mover="Pat Example", needs="decision", ask="Decide: fixture-ask · Recommend: yes · Stakes: none · By: today", contact=OWN)
item(3, "[work] fixture-item held", NOW - 7200, observers=[OWN], until="2027-06-01", answers=[{"ts": NOW - 50, "via": "web", "kind": "comment", "text": "fixture-answer"}])
# one item waiting on a pane recycle for the session each caller's box reports
RECYCLE_AT = {SHARED: int(NOW) - 300, OWN: int(NOW) - 200, THIRD: int(NOW) - 100}
for n, who in ((4, SHARED), (5, OWN), (6, THIRD)):
    item(n, f"[work] fixture-item recycle {n}", NOW - 7300 - n, mover=who, recycle=True, recycle_at=RECYCLE_AT[who])
item(7, "[work] fixture-item parked", NOW - 7400, hold=True)      # parked with nothing holding it: what `holds` lists
item(8, "[work] fixture-item proof", NOW - 7500, test=True)
item(9, "[work] fixture-item asked", NOW - 7600, request={"by": OWN, "to": OWN, "asked_at": int(NOW) - 400, "message": "m1"})
(T / "store/next-id").write_text("40")
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": "https://example.org/fixture-anchor", "items": ["a1", "a2"], "added": NOW - 100, "by": OWN}]}))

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
        fails.append(name)
        if len(fails) <= 40:
            print(f"FAIL {name}" + (f": {str(got)[:300]}" if got is not None else ""), flush=True)


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server
from stackshot.web import home_rows, member_reach as _reach
from stackshot.core import store as _store
from stackshot.projects import project_registry as PR
from stackshot.fleet import inbox_holds as _inbox_holds
from stackshot.notify.foryou import KINDS as _for_you_kinds
from stackshot.router import routing as _routing
from stackshot.service import background_want as _background_want, foryou as _for_you
from stackshot.service import agent_key_store as _keys, member_scope as _scope, outside_reads as _outside, vm_reads as _vm_reads
from stackshot.web.routes import client_api as _client_api
from starlette import concurrency
from starlette.testclient import TestClient

_env.no_publish()
PR._roles_sync_safe()
status, body = _inbox_holds.api_hold({"keys": [OWN, SHARED, THEIRS]})
assert status == 200, body
notice = _routing.record("projects/alpha", kind="message", to=OWN, who=OWN, text="fixture-notice")
assert _background_want.want_background("projects/beta", _background_want.KIND)
assert _for_you.add(key="fixture", kind=_for_you_kinds[0], gid="a2", project="projects/alpha", what="fixture-foryou")

# a field no VM answer names, in every record a VM reads: a member's answer carries it, the VM's must not
WITHHELD = "vm-withheld"


def plant(path, change):
    doc = json.loads(path.read_text())
    change(doc)
    path.write_text(json.dumps(doc))


def planted(rec):
    rec["unlisted"] = WITHHELD
    for key in ("agents", "agent_records"):
        for a in (rec.get(key) or {}).values():
            if isinstance(a, dict):
                a["unlisted"] = WITHHELD


PR._roster_sync_safe()
plant(T / "store/projects.json", lambda d: [planted(r) for r in d["pages"].values()])
for name in ("projects.json", "projects-own.json"):
    plant(T / "state" / name, lambda d: [planted(r) for r in d["projects"].values()])
plant(T / "state/roles.json", lambda d: [r.update(unlisted=WITHHELD) for r in d["sessions"].values()])
plant(T / "state/roster.json", lambda d: (d.update(unlisted=WITHHELD), [a.update(unlisted=WITHHELD) for a in d["agents"].values()]))

READS = ["registry", "roles", "roster", "projects-record", "project-fields?all=1", "project-fields?key=projects/alpha", "project-fields?key=projects/ferry", "state-files", "rules", "brief", "projects?scope=all",
         "project?key=projects/alpha", "project?key=projects/moved", "project?key=projects/ferry", "agent-name?key=projects/alpha&names=home-sparrow-next", "agent-listed?key=" + OWN, "page-ts?key=projects/alpha",
         "items?key=" + OWN, "involved?key=" + OWN, "open-records?key=" + OWN, "item-facts?key=" + OWN + "&ids=a1,a2", "item-record?key=a1", "asks-named?key=" + OWN + "&since=1000000000", "anchors-record",
         "answer?key=a3", "notice?key=" + notice, "for-you", "your-move", "test-items", "requests", "holds", "inbox-holds", "inbox-waiting?key=" + OWN, "inbox-waiting?key=" + THEIRS, "consents?member=Sam%20Example",
         "background-wanted", "project-activity", "recycle-wanted", "puller-lag", "config", "whoami", "search?q=fixture-item", "jobs", "outside-agents", "decision-time", "owners", *_outside.READS]
VM_OPEN = {what for method, what in _reach.VM_TOKEN_ROUTES if method == "GET"}
named = {r.split("?")[0] for r in READS}
check("every client read is asked", _reach.CLIENT_READS | set(_outside.READS) <= named, sorted((_reach.CLIENT_READS | set(_outside.READS)) - named))

# the words only the other board, or a session that is no agent of this board, would put in an answer
FOREIGN = ("ferry", "side-board", PRIVATE, uid(901), uid(902), uid(903), "prj_dev2000")
# what the owner's answer of a narrowed read carries and a held caller's does not
OWNER_SEES = {"roles": [THEIRS], "roster": [THEIRS], "projects-record": ["projects/ferry"], "project-fields?all=1": ["projects/ferry"], "project-fields?key=projects/ferry": [THEIRS],
              "state-files": ["ferrybox", PRIVATE, socket.gethostname()], "project?key=projects/moved": ["side-board"], "inbox-holds": [THEIRS], "puller-lag": ["ferrybox", "patbox", "vmbox"]}
# this board's own rows, which every caller that is answered gets: an empty answer is a failure
OWN_ROWS = {"registry": ["projects/alpha"], "roles": [OWN], "roster": [OWN], "projects-record": ["projects/alpha"], "project-fields?all=1": ["projects/alpha"], "project-fields?key=projects/alpha": [OWN],
            "project-fields?key=projects/ferry": [], "state-files": [OWN, "projects/alpha"], "rules": ["a rule the connector serves"], "brief": ["fixture-item"], "projects?scope=all": ["projects/alpha"],
            "project?key=projects/alpha": ["projects/alpha"], "project?key=projects/moved": ["projects/moved"], "project?key=projects/ferry": [], "agent-name?key=projects/alpha&names=home-sparrow-next": ["home-sparrow-next"],
            "agent-listed?key=" + OWN: ["listed on projects/alpha"], "page-ts?key=projects/alpha": ["projects/alpha"], "items?key=" + OWN: ["fixture-item"], "involved?key=" + OWN: ["fixture-item"],
            "open-records?key=" + OWN: ["fixture-item"], "item-facts?key=" + OWN + "&ids=a1,a2": ["projects/alpha"], "item-record?key=a1": ["fixture-item"], "anchors-record": ["fixture-anchor"],
            "answer?key=a3": ["fixture-answer"], "notice?key=" + notice: ["fixture-notice"], "for-you": ["fixture-foryou"], "your-move": ["fixture-item"], "test-items": ["fixture-item proof"],
            "requests": ["fixture-item asked"], "holds": ["fixture-item parked"], "inbox-holds": [SHARED], "inbox-waiting?key=" + OWN: [OWN], "inbox-waiting?key=" + THEIRS: [THEIRS],
            "background-wanted": ["projects/beta"], "project-activity": ["projects/alpha"], "recycle-wanted": [], "puller-lag": ["sambox"], "config": ['"instance"'], "whoami": ["box"],
            "search?q=fixture-item": ["fixture-item"], "keys-list": [OWN], "routing-log": [OWN], "boards": ["side-board"], "item-ids": ["a1"], "panel-status": ["ferrybox"],
            "item-lock": ["held"], "autonomy": ["levels"]}
# the reads this fixture gives no rows: they answer 200 with nothing of anyone's in them
NO_ROWS = {"asks-named?key=" + OWN + "&since=1000000000", "consents?member=Sam%20Example", "message-log", "owners"}
# the answers that are not 200, apart from the 403 refusals `wrong` names
NOT_200 = {(OWNER, "project?key=projects/ferry"): 404, (MEMBER, "project?key=projects/ferry"): 404, (VM, "project?key=projects/ferry"): 404, (MEMBER, "project-fields?key=projects/ferry"): 404,
           (OWNER, "jobs"): 503, (MEMBER, "jobs"): 503, (OWNER, "outside-agents"): 503, (MEMBER, "outside-agents"): 503, (OWNER, "decision-time"): 503, (OWNER, "events"): 404, (OWNER, "delivery"): 503, (OWNER, "brains"): 503}
# the reads whose rows carry an item's text: the VM's answer has no address and no key-shaped value in them, the others have the address as written
TEXT_READS = ["items?key=" + OWN, "open-records?key=" + OWN, "item-record?key=a1"]
# the reads whose records hold the planted field
PLANTED = ["registry", "roles", "roster", "projects-record"]
HELD_MACHINE = {"letter", "fleet", "online", "master", "master_session"}
# the item a recycle of each caller's box would serve
RECYCLE = {OWNER: ("a6", THIRD), MEMBER: ("a4", SHARED)}


def wrong(who, read, status, text):
    """Why this answer is not the caller's own, "" when it is."""
    what = read.split("?")[0]
    if who == VM and (what not in VM_OPEN or read == "inbox-waiting?key=" + THEIRS):
        return "" if status == 403 else f"status {status}, not refused"
    if who != OWNER and (what in _outside.READS or what == "owners") or who == MEMBER and what == "decision-time":      # the whole fleet's, or an admin's
        return "" if status == 403 else f"status {status}, not refused"
    if status != (want_status := NOT_200.get((who, read), 200)):
        return f"status {status}, not {want_status}"
    if who != OWNER:
        rest = text
        if what == "inbox-waiting" and status == 200:
            rest = json.dumps({k: v for k, v in json.loads(text).items() if k != "keys"})      # the keys the caller asked about
        rest = rest.replace("'projects/ferry'", "")                                          # "no project '…'": the caller's own word
        if leak := [w for w in FOREIGN if w in rest]:
            return f"another's rows: {leak}"
    if status != 200:
        return ""
    if who == OWNER and (lost := [w for w in OWNER_SEES.get(read, []) if w not in text]):
        return f"the owner's rows are missing: {lost}"
    if read not in OWN_ROWS and read not in NO_ROWS:
        return "a read with no rows named for it"
    if lost := [w for w in OWN_ROWS.get(read, []) if w not in text]:
        return f"this board's rows are missing: {lost}"
    if read in TEXT_READS:
        if who == VM and (ADDRESS in text or KEYLIKE in text):
            return "an address or a key-shaped value reached the VM"
        if who != VM and (ADDRESS not in text or KEYLIKE not in text):
            return "the item's text is narrowed for a caller who is no VM"
    if read in PLANTED and (WITHHELD in text) == (who == VM):
        return "a field the VM is not named reached it" if who == VM else "the planted field is missing, so the VM check proves nothing"
    if read == "page-ts?key=projects/alpha" and not json.loads(text)["ts"]:
        return "no page time"
    if read == "state-files":
        doc = json.loads(text)
        a, b = doc["fleet"]["a"]["machine"], doc["fleet"]["b"]["machine"]
        if who == MEMBER and doc["host"] == socket.gethostname():
            return "the server's host is named to a member"
        if who == MEMBER and set(a) != HELD_MACHINE:
            return f"a held caller's own machine carries {sorted(a)}"
        if who == MEMBER and b != {"letter": "b"}:
            return f"a member is told more of another machine than its letter: {sorted(b)}"
        if who == OWNER and not ("claude" in a and "claude" in b):
            return "the owner's machines lost their fields"
    if read == "recycle-wanted":
        gid, mover = RECYCLE[who]
        if text != f"1 {gid}@{RECYCLE_AT[mover]}":
            return f"not this box's recycle: {text!r}"
    if read == "inbox-waiting?key=" + THEIRS and any(json.loads(text)["held"].values()) != (who == OWNER):
        return "another board's session: wrong held answer"
    if read == "inbox-waiting?key=" + OWN and who == VM and set(json.loads(text)) != {"keys", "hub", "msg", "waiting"}:
        return "the VM is told more of its inbox than yes or no"
    if read == "inbox-waiting?key=" + OWN and who != VM and not any(json.loads(text)["held"].values()):
        return "the hold on this board's session is missing"
    if read == "puller-lag" and who == MEMBER and len(text.strip().splitlines()) != 1:
        return "another machine's puller"
    if what == "whoami" and json.loads(text)["machine"] != MACHINE[who]:
        return "another caller's identity"
    return ""


def settled(text):
    """`text` without what a write or a second of the clock changes."""
    text = re.sub(r"rev-\d+", "rev-N", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2}T[\d:.]+(?:Z|\+\d\d:\d\d)?", "TIME", text)
    text = re.sub(r"\b\d\d:\d\d\b", "HH:MM", text)
    text = re.sub(r"\b1\d{9}(?:\.\d+)?\b", "EPOCH", text)
    return re.sub(r"\b\d+[smh]( ago)?\b", "AGE", text)


# ---------------------------------------------------------------- where the reads meet, and the redraw that runs beside them
lock = threading.Lock()
meeting = None          # the barrier of the round in hand
hits = []               # one per dispatch to a worker thread: (machine, the function's name)
arrived = set()         # the callers whose request in the round in hand has reached its first worker thread
inside, together = {}, []      # machine -> its reads now past the barrier; and the callers in flight as each began
real_threadpool = concurrency.run_in_threadpool


async def met(fn, *args, **kwargs):
    who = _scope.CALLER.get().removeprefix(_scope.MACHINE)

    def work():
        hits.append((who, fn.__name__))
        with lock:
            inside[who] = inside.get(who, 0) + 1
            first = who not in arrived      # one request per caller in a round: its later dispatches follow this one, so they are no further party
            arrived.add(who)
        if first and meeting is not None:
            try:
                meeting.wait()
            except threading.BrokenBarrierError:
                broken.append(who)
        with lock:
            together.append(frozenset(m for m, n in inside.items() if n))
        try:
            return fn(*args, **kwargs)
        finally:
            with lock:
                inside[who] -= 1
    return await real_threadpool(work)


gate = threading.Event(); gate.set()
entered = threading.Condition()
drawing = []            # the store's write count as each background redraw began, under its gate
real_draw = home_rows._draw


def draw(*args, **kwargs):
    if threading.current_thread().name != "home-rows-redraw":
        return real_draw(*args, **kwargs)
    mine, seen = gate, _store.writes()
    with entered:
        drawing.append((mine, seen))
        entered.notify_all()
    if seen >= want:      # a redraw that began before this round's write runs on: holding it would keep the next one from starting
        mine.wait(20)
    return real_draw(*args, **kwargs)


rev, want, missed, broken = 0, 0, [], []


def write_and_redraw():
    """Run by the barrier while every read of the round waits: an item is written, the redraw of the drawn home rows that follows begins, and both it and the reads are let go."""
    global gate, rev, want
    want = _store.writes() + 1
    gate = threading.Event()
    rev += 1
    try:      # an error here would break the barrier and lose its reason
        _store._write_item(T / "store/a/1.json", {**FIRST, "subject": f"[work] fixture-item rev-{rev}", "updated": FIRST["updated"] + rev / 1000})
        with entered:
            if not entered.wait_for(lambda: any(g is gate and n >= want for g, n in drawing), 20):
                missed.append(f"round {rev}: no redraw began")
    except Exception as e:  # noqa: BLE001
        missed.append(f"round {rev}: {e!r}")
    finally:
        gate.set()


switch = sys.getswitchinterval()
app = server.mcp.http_app()
try:
    concurrency.run_in_threadpool = met
    home_rows._draw = draw
    home_rows.REDRAW_AFTER, home_rows.POLL_SECONDS = 0.0, 0.01
    with TestClient(app, base_url=BOARD) as web:
        def get(who, read):
            path = ("/bd" if who == VM else "") + "/client/" + read
            r = web.get(path, headers={"Authorization": "Bearer " + TOKENS[MACHINE[who]]})
            return r.status_code, r.text

        for viewer in ("", "Pat Example", "Sam Example"):      # a key read lately is one the board redraws after a write
            home_rows.read(viewer)

        key = _keys.issue(OWN, mark=_keys.VM_HELD)
        check("the agent key is marked VM-held", _keys.mark_of_agent(OWN) == _keys.VM_HELD)
        for read in ("items?key=" + OWN, "roster"):
            r = web.get("/client/" + read, headers={"Authorization": "Bearer " + str(key)})
            check(f"an agent key marked VM-held opens no client read: {read}", r.status_code == 401, (r.status_code, r.text))

        # ------------------------------------------------------------ one at a time: what each caller's answer is, and which reads run in a worker thread
        alone, threaded = {}, {}      # threaded: the functions that read dispatched
        for who in (OWNER, MEMBER, VM):
            for read in READS:
                before = len(hits)
                status, text = get(who, read)
                threaded[who, read] = [fn for _who, fn in hits[before:]]
                alone[who, read] = (status, settled(text))
                why = wrong(who, read, status, text)
                check(f"alone: {who} {read}", not why, (why, text))
        reading = [r for r in READS if _client_api._client_read.__name__ in threaded[VM, r]]
        unnarrowed = [r for r in reading if _vm_reads.answer.__name__ not in threaded[VM, r]]
        check("the VM's answers are narrowed in a worker thread too", reading and not unnarrowed, unnarrowed)
        for read in OWNER_SEES:
            check(f"the fixture tells the callers apart: {read}", alone[OWNER, read] != alone[MEMBER, read], alone[OWNER, read])

        # ------------------------------------------------------------ at the same time
        sys.setswitchinterval(1e-5)
        met_by, leaks = [], []
        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            for shift in (0, 7, 13):      # 0: the three ask the same read; else three different ones
                for i in range(len(READS)):
                    asks = [(who, READS[(i + k * shift) % len(READS)]) for k, who in enumerate((OWNER, MEMBER, VM))]
                    parties = sum(bool(threaded[a]) for a in asks)
                    meeting = threading.Barrier(parties, action=write_and_redraw, timeout=30) if parties else None
                    before = len(hits)
                    arrived.clear()
                    for (who, read), (status, text) in zip(asks, pool.map(lambda a: get(*a), asks), strict=True):
                        why = wrong(who, read, status, text)
                        check(f"together: {who} {read}", not why, (why, text))
                        check(f"together: {who} {read} answers as it does alone", (status, settled(text)) == alone[who, read], (status, settled(text), alone[who, read]))
                    meeting = None
                    met_by.append((shift, asks[0][1], parties, frozenset(who for who, _fn in hits[before:])))
                    if missed or broken:      # the rest of the rounds would only wait out the same time
                        break
                if missed or broken:
                    break
finally:
    concurrency.run_in_threadpool = real_threadpool
    home_rows._draw = real_draw
    sys.setswitchinterval(switch)
    gate.set()

everyone = frozenset(MACHINE.values())
all_three = [m for m in met_by if m[3] == everyone and m[2] == 3]
check("every read of a round reached the others", not broken, broken)
check("the three callers' reads ran at the same time, every read the VM may ask", {m[1].split("?")[0] for m in all_three if m[0] == 0} >= VM_OPEN, sorted({m[1] for m in all_three}))
check("the three were in flight together", together.count(everyone) >= len(all_three) > 0, (together.count(everyone), len(all_three)))
check("every round that reached a thread had a write and a redraw begun after it", rev == sum(1 for m in met_by if m[2]) > 0 and not missed, (rev, missed))
print(f"{len(all_three)} rounds with all three callers in flight, {rev} writes each followed by a redraw, {len(READS)} reads")
if fails:
    print("failed: " + ", ".join(f"{sum(f.startswith(k) for f in fails)} {k}" for k in ("alone", "together")))
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
