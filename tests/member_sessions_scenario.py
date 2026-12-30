"""Scenario: on a shared board a member who is no admin of the instance reaches only this board's own sessions (service/member_scope.py).

A recipient, a quote source and a listed session are this board's own for such a caller, whether they are written as a name, a transcript id or a cloud session id, and a refusal
neither lists another session nor says whether one exists. The instance's admin, the agents (an agent key, a machine token with no member or an admin's, the server itself) and a
board with auth off reach every session as before.

Sessions of the fixture: `home-sparrow-*` are agents of the board's project; `owner-private-pane` and `ops-other-pane` run on the same machine and are no agent of the board.
Tools are called through the server, with the signed-in identity stood in for.

    tests/run-suite member_sessions        -> exit 0 / 1"""
import asyncio, datetime, io, json, logging, os, pathlib, re, shutil, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="membersessions-"); T = pathlib.Path(tmp)
OWNER, MEMBER = "owner@example.test", "second@example.test"
toml = _instance.apply(_instance.base_toml())
toml = (_instance.drop_members(toml) + f'\n[[members]]\nname = "Pat Example"\nadmin = true\nemails = ["{OWNER}"]\n'
        f'\n[[members]]\nname = "Sam Example"\nemails = ["{MEMBER}"]\nagents = ["sam-helper"]\n')
_env.write(tmp, toml, timezone=None, home=True, sessions="sala")
for name in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(name, None)
for d in ("store/a", "fleet/a", "sala/a", "brain/projects", "secrets", "state", "home/.claude/projects/-work"):
    (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
# the machine tokens: a member's, an admin's, and one that records no member (the fleet's own boxes)
(T / "secrets/clients.json").write_text(json.dumps({"sambox": {"member": "Sam Example"}, "patbox": {"member": "Pat Example"}, "plainbox": {}}))


def uid(n): return f"00000000-0000-4000-8000-{n:012d}"


OWN = {"home-sparrow-main": uid(101), "home-sparrow-builder": uid(102), "home-sparrow-notes": uid(103)}
BUILDER, NOTES = "home-sparrow-builder", "home-sparrow-notes"
PRIVATE, OTHER = "owner-private-pane", "ops-other-pane"          # no agent of the board; the second one has no registry row, only the heartbeat
FOREIGN = {PRIVATE: uid(901), OTHER: uid(902)}
LOCAL = uid(903)                                                 # a transcript on this box that no list holds
CLOUD = "cse_" + "0a" * 12
SAM = "Sam Example"      # the member's own name
SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def row(name, sid):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": "projects/alpha", "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name,
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": sid, "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "import"}]}


(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": SEEN, "sessions": {sid: row(n, sid) for n, sid in {**OWN, PRIVATE: FOREIGN[PRIVATE]}.items()}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({sid: {"name": n, "machine": "a", "url": "", "seen": SEEN} for n, sid in {**OWN, **FOREIGN}.items()}))

PHRASE, WRONG = "please ship the fixture report on tuesday", "please scrap the fixture report on tuesday"


def transcript(sid):
    line = {"type": "user", "uuid": uid(int(sid[-3:]) + 1000), "promptSource": "typed", "userType": "external", "origin": {"kind": "human"}, "timestamp": SEEN, "message": {"role": "user", "content": PHRASE}}
    (T / f"home/.claude/projects/-work/{sid}.jsonl").write_text(json.dumps(line) + "\n")


for sid in (OWN[NOTES], FOREIGN[PRIVATE], LOCAL):
    transcript(sid)


def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")


page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Pat\n  background:\n    home-sparrow-builder: builds\n    home-sparrow-notes: keeps the notes\nstatus: active")
page("projects/epsilon.md", "type: project\ntitle: Epsilon\nstatus: active")      # no agent of its own: a message to it goes to the scope's general agent, which is none of this board's


def item(i, **meta):
    base = {"owner": OWN["home-sparrow-main"], "project": "projects/alpha", "next": f"{BUILDER}: do the thing", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- Goal: the fixture thing is done\n- It lives here\n- Done when done", "status": "open", "metadata": base}))


# the scope's general agent: a page lists it, and this board's record does not
page("projects/commons.md", "type: project\ntitle: Commons\nagents:\n  home-commons-main: talks to Pat\nstatus: active")

item(1, mover=BUILDER)
item(2, mover=FOREIGN[PRIVATE])      # anyone who writes an item may name any session as its mover

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))


from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
record = json.loads((T / "store/project-record.json").read_text())
record["projects"] = {pid: e for pid, e in record["projects"].items() if e.get("page") != "projects/commons"}
(T / "store/project-record.json").write_text(json.dumps(record))
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.auth import oauth as _oauth
from stackshot.web.routes import door_owns as _door_owns
from stackshot.service import messaging as _messaging
from stackshot.core import config as _cfg
_env.no_publish()
pushed = []      # every push to a session the server would make: [to, note]
_orig_run = subprocess.run


def _fake_run(cmd, *a, **kw):
    if isinstance(cmd, list) and any(str(x).endswith("push.py") for x in cmd):
        pushed.append(list(cmd)[-2:]); return subprocess.CompletedProcess(cmd, 0, "delivered\n", "")
    return _orig_run(cmd, *a, **kw)


subprocess.run = _fake_run
caller = [""]
_oauth._who = lambda: caller[0]      # the signed-in identity, as the server's sign-in would answer it


def settle():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and t.is_alive():
            t.join(3)


def outcome(fn):
    """(True, the reply) or (False, the refusal), and the pushes it made."""
    n = len(pushed)
    try:
        got = (True, str(fn()))
    except Exception as e:      # noqa: BLE001  (the refusal is what is checked)
        got = (False, str(e))
    settle()
    return (*got, pushed[n:])


def tool(who, tool_name, /, **args):
    caller[0] = who
    try:
        return outcome(lambda: asyncio.run(server.mcp.call_tool(tool_name, args)).content[0].text)
    finally:
        caller[0] = ""


def direct(auth, to, sender=BUILDER, text="the fixture build is green"):
    return outcome(lambda: _messaging._message(to, text, sender, auth=auth, no_self=True))


HIDDEN = (PRIVATE, OTHER, *FOREIGN.values(), LOCAL, "home-commons-main")


def leaks(text, written=""):
    """The sessions that are not the board's own which `text` names, apart from the word the caller wrote."""
    rest = text.replace(written, "<ref>") if written else text
    return [h for h in HIDDEN if h in rest]


# ---------------------------------------------------------------- a member's message reaches no session
NOT_OWN = {"another session by name": PRIVATE, "a heartbeat session by name": OTHER, "its transcript id": FOREIGN[PRIVATE], "a heartbeat transcript id": FOREIGN[OTHER],
           "a transcript id no list holds": LOCAL, "a cloud session id": CLOUD, "a name that is nobody's": "no-such-pane", "a near miss of a name": PRIVATE[:-1],
           "an own session by name": BUILDER, "an own session by transcript id": OWN[BUILDER], "a project of the board": "projects/alpha", "a project no agent keeps": "projects/epsilon"}
NO_MESSAGE = "a member's message reaches no session"
for label, who, send in (("member", MEMBER, lambda to: tool(MEMBER, "message", to=to, text="the fixture build is green", sender=SAM)),
                         ("member's machine", "machine:sambox", lambda to: direct("machine:sambox", to, sender=SAM)),
                         ("member's agent key", "agent:sam-helper", lambda to: direct("agent:sam-helper", to, sender="sam-helper"))):
    said = set()
    for what, to in NOT_OWN.items():
        ok, text, sent = send(to)
        check(f"{label}: {what} is refused", not ok and NO_MESSAGE in text, text)
        check(f"{label}: {what}: nothing is pushed", not sent, sent)
        said.add(text)
    check(f"{label}: every recipient gets one refusal", len(said) == 1, said)

# ---------------------------------------------------------------- the admin and the agents, as before
for who in (OWNER, "agent:helper", "machine:plainbox", "machine:patbox", "server", ""):
    for to in (PRIVATE, FOREIGN[PRIVATE], OTHER):
        ok, text, sent = direct(who, to)
        check(f"{who or 'auth off'!r}: a message to {to[:12]} is delivered", ok and len(sent) == 1, (text, sent))
ok, text, sent = tool(OWNER, "message", to=PRIVATE, text="the fixture build is green", sender=BUILDER)
check("admin, through the tool: another session is delivered to", ok and len(sent) == 1, (text, sent))
ok, text, sent = tool(OWNER, "message", to="no-such-pane", text="the fixture build is green", sender=BUILDER)
check("admin: a wrong name still lists the sessions", not ok and PRIVATE in text, text)
ok, text, _sent = tool(OWNER, "message", to="projects/alpha", text="the fixture build is green", sender=BUILDER)
check("admin: a message to a project of the board goes to the router as before", ok and text.startswith("held for the router"), text)

# a member who is an admin of this board but not of the instance
_cfg.CFG.instance = {"members": [{"name": "Pat Example", "emails": [OWNER]}]}
kept = _cfg.CFG["members"]
_cfg.CFG["members"] = [{**m, "admin": True} for m in kept]
try:
    ok, text, sent = direct(MEMBER, PRIVATE, sender=SAM)
    check("a board's admin who is no admin of the instance is held to the board's sessions", not ok and not sent and not leaks(text, PRIVATE), (text, sent))
    ok, text, sent = direct(OWNER, PRIVATE)
    check("the instance's admin still reaches every session there", ok and len(sent) == 1, (text, sent))
finally:
    _cfg.CFG["members"] = kept
    _cfg.CFG.instance = None

# ---------------------------------------------------------------- the sessions tool
for args in ({}, {"name": "pane"}, {"name": PRIVATE}):
    ok, text, _sent = tool(MEMBER, "sessions", **args)
    check(f"member: sessions {args} lists no other session", ok and not leaks(text, args.get("name", "")), (leaks(text), text))
ok, text, _sent = tool(MEMBER, "sessions")
check("member: sessions lists the board's own", ok and all(n in text for n in OWN), text)
ok, text, _sent = tool(OWNER, "sessions")
check("admin: sessions lists what it listed", ok and PRIVATE in text, text)


# ---------------------------------------------------------------- which board has a recipient (the front door's question)
class Ask:
    def __init__(self, to): self.query_params = {"to": to}


def owns(member, to):
    async def member_of(_mcp, _request):
        return member, None
    _door_owns._home.member_of = member_of
    return json.loads(asyncio.run(_door_owns.make(server.mcp)(Ask(to))).body)["to"]


for to in (PRIVATE, FOREIGN[PRIVATE]):
    check(f"member: the board does not say it holds {to[:12]}", owns("Sam Example", to) is False)
    check(f"admin: the board says it holds {to[:12]}", owns("Pat Example", to) is True)
check("member: the board holds its own session", owns("Sam Example", BUILDER) is True)
check("member: the board holds its own project", owns("Sam Example", "projects/alpha") is True)


# ---------------------------------------------------------------- a quote looked up in a session's transcript
def quote(who, words, sender, session=None):
    """One update that carries the quote: what the reply says of it, with the words blanked."""
    said = words
    if session is not None:      # the entry names the transcript's one message by its uuid (transcript() above)
        msg = uid(int({**OWN, **FOREIGN}.get(session, session)[-3:]) + 1000)
        said = [{"tag": "Acked-by", "quote": words, "msg": msg, "session": session}]
    ok, text, _sent = tool(who, "update", item_id="a1", sender=sender, said=said, description="- Goal: the fixture thing is done\n- It lives here\n- Done when all is done")
    stored = json.loads((T / "store/a/1.json").read_text())["metadata"]
    checked = [(e.get("session"), e.get("why", "")) for e in stored.get("said") or [] if e.get("quote") == words]
    item(1, mover=BUILDER)
    return ok, re.sub(r"(?i)please (ship|scrap)[^\"'\n]*", "<words>", text), checked


ok, text, checked = quote(OWNER, PHRASE, FOREIGN[PRIVATE])
check("admin: a quote from another session is checked there", ok and checked and checked[0] == (FOREIGN[PRIVATE], ""), (text, checked))
ok, text, checked = quote(OWNER, WRONG, FOREIGN[PRIVATE])
check("admin: words that session never held are refused", not ok, (text, checked))
# a member's write goes on under the member's own label, whatever `sender` the call named, so the entry is what names the session its words are looked for in
ok, text, checked = quote(MEMBER, PHRASE, OWN[NOTES], OWN[NOTES])
check("member: a quote from an own session is checked there", ok and checked and checked[0] == (OWN[NOTES], ""), (text, checked))
ok, text, checked = quote(MEMBER, WRONG, OWN[NOTES], OWN[NOTES])
check("member: words an own session never held are refused", not ok, (text, checked))
for label, sender, session in (("another session", FOREIGN[PRIVATE], FOREIGN[PRIVATE]), ("another session's name", PRIVATE, PRIVATE),
                               ("a transcript no list holds", LOCAL, LOCAL), ("another session in the entry, an own one as sender", OWN[NOTES], FOREIGN[PRIVATE])):
    right, wrong = quote(MEMBER, PHRASE, sender, session), quote(MEMBER, WRONG, sender, session)
    check(f"member: {label}: the reply does not tell whether the words were typed there", right[:2] == wrong[:2], (right, wrong))
    check(f"member: {label}: the quote is not marked as found", all(why for _s, why in right[2]), right)

# ---------------------------------------------------------------- the member's agent key, listing and quotes
AGENT = "agent:sam-helper"      # a key agent listed as the member's
ok, text, _sent = tool(AGENT, "sessions")
check("member's agent key: sessions lists no other session", ok and not leaks(text), (leaks(text), text))
right, wrong = quote(AGENT, PHRASE, FOREIGN[PRIVATE]), quote(AGENT, WRONG, FOREIGN[PRIVATE])
check("member's agent key: another session's transcript is not looked in", right[:2] == wrong[:2], (right, wrong))
ok, text, _sent = tool("agent:helper", "sessions")
check("an agent key listed as nobody's: sessions lists what it listed", ok and PRIVATE in text, text)

# ---------------------------------------------------------------- machine information is for who runs the instance
_keys = {"kit-worker": {"agent": "kit-worker", "sha256": "0" * 64, "member": "Sam Example"}}      # a key that records its member and is listed by no `[[members]]`
(T / "state/agent-keys.json").write_text(json.dumps({"schema": 1, "keys": _keys}))
from stackshot.fleet import clients as _fleet_state
_fleet_state.register("testbox", {"uuid": uid(950), "name": "testbox-pane"})      # the machine has checked in
(T / "board.md").write_text("# board\n\nhead\n\n## Machines\n\n- testbox: Claude Code 1.0.0\n\n## Needs you\n\n- nothing\n")
for who in (MEMBER, AGENT, "agent:kit-worker"):
    ok, text, _sent = tool(who, "brief")
    check(f"{who}: the brief has no Machines section", ok and "## Machines" not in text and "testbox" not in text, text)
    ok, text, _sent = tool(who, "sessions")
    check(f"{who}: sessions names no machine", ok and "Machines:" not in text and "testbox" not in text and "1.0.0" not in text, text)
    item(1, mover=BUILDER)
ok, text, _sent = tool(OWNER, "anchors", project="projects/alpha", add=["machine:testbox"])
check("admin: a machine anchor is stored and listed with its state", ok and ("online now" in text or "offline now" in text), text)
for who in (MEMBER, AGENT, "agent:kit-worker"):
    ok, text, _sent = tool(who, "anchors", project="projects/alpha")
    check(f"{who}: the anchor list names no machine and no state", ok and "testbox" not in text and "online now" not in text and "offline now" not in text, text)
    said = [tool(who, "anchors", project="projects/alpha", add=[f"machine:{m}"])[:2] for m in ("testbox", "nobox")]
    check(f"{who}: a machine anchor is refused alike for a known and an unknown name", not said[0][0] and said[0] == said[1] and "testbox" not in said[0][1], said)

# a wait on a machine coming online: one answer whatever the machine and its state, on an update and on a create
import contextlib
from stackshot.service import member_scope as _scope, wait_gates as _wait_gates
later = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
for who in (MEMBER, AGENT, "agent:kit-worker"):
    sender = SAM if who == MEMBER else who.split(":")[1]
    updates, creates, log = [], [], io.StringIO()
    for seen in (time.time(), time.time() - 86400):      # online, then offline
        _fleet_state.checkin("testbox", [], now=seen)
        for m in ("testbox", "nobox"):
            with contextlib.redirect_stderr(log):
                updates.append(tool(who, "update", item_id="a1", sender=sender, wait_kind="event", wait_event=f"box_online {m}", ask_by=later)[:2])
                creates.append(tool(who, "create", subject="[home] a fixture wait", description="- Goal: x\n- It lives here\n- Done when done", project="projects/alpha", sender=sender,
                                    wait_kind="event", wait_event=f"box_online {m}", ask_by=later)[:2])
            item(1, mover=BUILDER)
    for label, got in (("update", updates), ("create", creates)):
        check(f"{who}: {label}: a box_online wait is answered alike whatever the machine and its state", len(set(got)) == 1 and not got[0][0] and "runs the instance" in got[0][1] and "checked in" not in got[0][1] and "online now" not in got[0][1], got)
    check(f"{who}: the refused wait leaves a log line", "box_online refused" in log.getvalue(), log.getvalue()[-600:])

# the reply note on a step that names an offline machine
_fleet_state.checkin("testbox", [], now=time.time() - 86400)
noted = {"status": "open", "metadata": {"project": "projects/beta", "next": "home-commons-main: run it on testbox"}}
for who, told in ((OWNER, True), (MEMBER, False), (AGENT, False), ("agent:kit-worker", False)):
    token = _scope.CALLER.set(who)
    try:
        note = _wait_gates._machine_note("a1", noted)
    finally:
        _scope.CALLER.reset(token)
    check(f"{who}: the offline-machine note is {'given' if told else 'withheld'}", ("testbox" in note) == told, note)

for who in (OWNER, "agent:helper"):
    ok, text, _sent = tool(who, "brief")
    check(f"{who}: the brief keeps the Machines section", ok and "## Machines" in text, text)
    ok, text, _sent = tool(who, "sessions")
    check(f"{who}: sessions keeps the machines", ok and "Machines:" in text and "testbox" in text, text)

# a page's stored machine anchors: who is asking is the call's caller, not the label a route passes for the write's author
from stackshot.web.tools import anchors as _anchors_tool
for caller_, told in (("machine:plainbox", True), ("machine:sambox", False)):
    held_as = _scope.CALLER.set(caller_)
    try:
        listed = _anchors_tool._anchors("projects/alpha", None, None, None, "pane-a (a script on testbox)")
    finally:
        _scope.CALLER.reset(held_as)
    check(f"{caller_}: a route's labelled call {'lists' if told else 'lists no'} machine anchors", ("machine anchors" in listed and ("online now" in listed or "offline now" in listed)) == told, listed)

# ---------------------------------------------------------------- whatever name a member's call sends under
AGENT_SENDERS = (SAM, "sam-helper", "Pat Example", NOTES, PRIVATE, FOREIGN[PRIVATE], "stackshot", "the owner")
for label, who in (("member", MEMBER), ("member's machine", "machine:sambox"), ("member's agent key", AGENT)):
    for sender in AGENT_SENDERS:
        ok, text, sent = direct(who, BUILDER, sender=sender)
        check(f"{label}: sender {sender[:12]!r} is refused", not ok and not sent, (text, sent))
for who in (OWNER, "agent:helper", "machine:plainbox", "machine:patbox", "server", ""):
    ok, text, sent = direct(who, BUILDER, sender="a free label")
    check(f"{who or 'auth off'!r}: any sender label is delivered", ok and len(sent) == 1, (text, sent))

# ---------------------------------------------------------------- an unregistered session under an own session's name
NAMESAKE = uid(904)
view = (T / "fleet/a/sessions.json").read_text()
(T / "fleet/a/sessions.json").write_text(json.dumps({**json.loads(view), NAMESAKE: {"name": BUILDER, "machine": "a", "url": "", "seen": "2099-01-01T00:00:00Z"}}))
ok, text, sent = direct(MEMBER, NAMESAKE, sender=SAM)
check("member: an unregistered session under an own name is refused by its id", not ok and not sent, (text, sent))
ok, text, _sent = tool(MEMBER, "sessions")
check("member: such a session is not listed beside the own one", ok and text.count(f"- {BUILDER} ") == 1, text)
(T / "fleet/a/sessions.json").write_text(view)

# ---------------------------------------------------------------- an item names only the board's sessions
for label, who, sender in (("member", MEMBER, NOTES), ("member's agent key", AGENT, "sam-helper")):
    for field, args in (("mover", {"mover": PRIVATE}), ("a next line", {"next": [f"{PRIVATE}: do the other thing"]})):
        ok, text, sent = tool(who, "update", item_id="a1", sender=sender, **args)
        check(f"{label}: update naming another session as {field} is refused, nothing pushed", not ok and not sent and "names only this board" in text, (text, sent))
        item(1, mover=BUILDER)
    ok, text, sent = tool(who, "create", subject="The fixture thing is done", description="- Goal: the fixture thing is done\n- It lives here\n- Done when done", sender=sender,
                          project="projects/alpha", mover=PRIVATE, next=[f"{PRIVATE}: do the thing"])
    check(f"{label}: create naming another session is refused, nothing pushed", not ok and not sent and "names only this board" in text, (text, sent))
    ok, text, sent = tool(who, "update", item_id="a1", sender=sender, mover=NOTES, next=[f"{NOTES}: do the thing"])
    check(f"{label}: update naming an own session is written", ok, text)
    item(1, mover=BUILDER)
ok, text, sent = tool(OWNER, "update", item_id="a1", sender=BUILDER, mover=PRIVATE, next=[f"{PRIVATE}: do the thing"])
check("admin: update naming another session is written as before", ok, text)
item(1, mover=BUILDER)

# ---------------------------------------------------------------- nor as an observer or one to tell, who hear of the item later
SAID = [{"tag": "Acked-by", "quote": PHRASE, "msg": uid(1103), "session": OWN[NOTES]}]      # the one message of the own session's transcript


def stored(key):
    return json.loads((T / "store/a/1.json").read_text())["metadata"].get(key)


for label, who, sender in (("member", MEMBER, NOTES), ("member's agent key", AGENT, "sam-helper")):
    for field, args in (("observers", {"observers": [PRIVATE]}), ("observers by id", {"observers": [FOREIGN[PRIVATE]]}), ("a heartbeat observer", {"observers": [OTHER]}),
                        ("tell_him", {"tell_him": PRIVATE, "said": SAID})):
        ok, text, sent = tool(who, "update", item_id="a1", sender=sender, **args)
        check(f"{label}: update naming another session in {field} is refused, nothing stored", not ok and not sent and "names only this board" in text
              and not stored("observers") and not stored("tell_him"), (text, sent, stored("observers"), stored("tell_him")))
        item(1, mover=BUILDER)
    ok, text, sent = tool(who, "create", subject="The observed thing is done", description="- Goal: the observed thing is done\n- It lives here\n- Done when done", sender=sender,
                          project="projects/alpha", mover=NOTES, next=[f"{NOTES}: do the thing"], observers=[PRIVATE])
    check(f"{label}: create naming another session as observer is refused, nothing pushed", not ok and not sent and "names only this board" in text, (text, sent))
    ok, text, _sent = tool(who, "update", item_id="a1", sender=sender, observers=[NOTES])
    check(f"{label}: an own session as observer is written", ok and stored("observers"), text)
    item(1, mover=BUILDER)
tool(MEMBER, "update", item_id="a1", sender=NOTES, observers=[PRIVATE])
CLOSE = {"item_id": "a1", "status": "completed", "dropped": [1], "outcome": "done", "reason": "the fixture thing shipped", "outcome_text": "- it shipped"}
ok, text, sent = tool(MEMBER, "update", sender=NOTES, **CLOSE)
check("member: after the refused observer, a close tells that session nothing", ok and not any(to in (PRIVATE, FOREIGN[PRIVATE]) for to, _note in sent), (text, sent))
item(1, mover=BUILDER)
ok, text, _sent = tool(OWNER, "update", item_id="a1", sender=BUILDER, observers=[PRIVATE])
check("admin: another session as observer is written as before", ok and stored("observers"), text)
kept = stored("observers")
ok, text, sent = tool(OWNER, "update", sender=BUILDER, **CLOSE)
check("admin: a close tells the observer as before", ok and any(to in (PRIVATE, FOREIGN[PRIVATE]) for to, _note in sent), (text, sent))
item(1, mover=BUILDER)
item(1, mover=BUILDER, observers=kept)
ok, text, _sent = tool(MEMBER, "update", item_id="a1", sender=NOTES, observers=[*kept, NOTES])
check("member: an observer the item already names is kept beside an own one", ok, text)
item(1, mover=BUILDER)

# ---------------------------------------------------------------- what a member's machine reports is no other's name
from stackshot.fleet import clients as _reports
MINE = uid(907)
_reports.register("sambox", {"uuid": MINE, "name": "sam-laptop"})
ok, text, sent = direct("machine:sambox", BUILDER, sender="sam-laptop")
check("member's machine: a session it reports under its own name sends nothing either", not ok and not sent, (text, sent))
from stackshot.core import roster as _rosters
from stackshot.projects import roster_read as _roster_read
THEIRS = "dock-heron-main"      # an agent the roster places on another board, running nowhere the registry or the heartbeat sees
_load = _roster_read.load_roster


def _two_boards():
    ros = _load()
    ros.entries[THEIRS] = _rosters.Entry(name=THEIRS, board="another-board", kind="session", front=True)
    return ros


_roster_read.load_roster = _two_boards
for n, name in enumerate(("Pat Example", "non-owner board-member Alex", PRIVATE, THEIRS)):
    reported = uid(910 + n)
    _reports.register("sambox", {"uuid": reported, "name": name})
    for sender in (name, reported):
        ok, text, sent = direct("machine:sambox", BUILDER, sender=sender)
        check(f"member's machine: reporting {name!r} does not let it send as {sender[:12]!r}", not ok and not sent, (text, sent))
_reports.register("sambox", {"uuid": FOREIGN[PRIVATE], "name": "sam-renamed"})
for sender in (FOREIGN[PRIVATE], "sam-renamed"):
    ok, text, sent = direct("machine:sambox", BUILDER, sender=sender)
    check(f"member's machine: reporting another session's id does not let it send as {sender[:12]!r}", not ok and not sent, (text, sent))
_reports.register("plainbox", {"uuid": uid(908), "name": "Pat Example"})
ok, text, sent = direct("machine:plainbox", BUILDER, sender="Pat Example")
check("a token with no member sends under any name it reports, as before", ok and len(sent) == 1, (text, sent))
for sender in ("sam-laptop", MINE):
    ok, text, sent = direct("machine:sambox", BUILDER, sender=sender)
    check(f"member's machine: nor as {sender[:12]!r} beside those reports", not ok and not sent, (text, sent))
_roster_read.load_roster = _load
HELPER = uid(920)      # an agent listed as the member's, in the registry and no agent of the board
registry = (T / "sala/a/session-registry.json").read_text()
listed = json.loads(registry)
listed["sessions"][HELPER] = row("sam-helper", HELPER)
(T / "sala/a/session-registry.json").write_text(json.dumps(listed))
_reports.register("sambox", {"uuid": HELPER, "name": "sam-helper"})
ok, text, sent = direct("machine:sambox", BUILDER, sender=HELPER)
check("member's machine: nor as an agent listed as theirs", not ok and not sent, (text, sent))
(T / "sala/a/session-registry.json").write_text(registry)

# ---------------------------------------------------------------- a member's machine takes and holds its own sessions' lines alone
import hashlib
import time
from starlette.requests import Request
from stackshot.fleet import inbox as _inbox, inbox_holds as _holds
from stackshot.waits import held as _held
from stackshot.web.routes import client_api as _client_api


def post(machine, verb, **body):
    return _client_api._client_post(machine, verb, body)


def polled(machine, sessions):
    """One `/client/poll` of `machine` reporting `sessions` → the deliveries. The token check is stood in for."""
    body = json.dumps({"sessions": sessions, "wait": 0, "partial": True}).encode()
    async def receive(): return {"type": "http.request", "body": body, "more_body": False}
    was, _client_api._client_machine = _client_api._client_machine, lambda authorization, request=None: machine
    try:
        req = Request({"type": "http", "method": "POST", "path": "/client/poll", "query_string": b"", "path_params": {"what": "poll"}, "headers": []}, receive)
        return json.loads(asyncio.run(_client_api.client_write(req)).body)["deliveries"]
    finally:
        _client_api._client_machine = was


def held_keys():
    return {r["key"] for r in _holds.listing()["holds"]}


THEIR_KEYS = [FOREIGN[PRIVATE], PRIVATE]
status, out = post("plainbox", "inbox-hold", keys=THEIR_KEYS)
check("a token with no member holds any session's inbox, as before", status == 200 and set(THEIR_KEYS) <= held_keys(), (status, out))
for verb in ("inbox-release", "inbox-hold"):
    answers = [post("sambox", verb, keys=keys) for keys in (THEIR_KEYS, [PRIVATE], [OTHER], [uid(999)], ["no-such-session"])]
    check(f"member's machine: {verb} of a session that is not theirs is refused", all(s == 403 for s, _ in answers), answers)
    check(f"member's machine: {verb} is refused in the same words whether or not a hold is there", len({json.dumps(o) for _, o in answers}) == 1, answers)
    check(f"member's machine: a refused {verb} changes no hold", held_keys() == set(THEIR_KEYS), held_keys())
    status, out = post("sambox", verb, keys=["sam-laptop", PRIVATE])
    check(f"member's machine: {verb} naming one other session beside its own is refused whole", status == 403 and held_keys() == set(THEIR_KEYS), (status, out, held_keys()))
status, out = post("sambox", "inbox-hold", keys=[OWN[NOTES], NOTES])
check("member's machine: holds no inbox of the board's own session", status == 403 and held_keys() == set(THEIR_KEYS), (status, out, held_keys()))
for label, keys in (("its own session", [MINE, "sam-laptop"]),):
    held_ = post("sambox", "inbox-hold", keys=keys)
    check(f"member's machine: holds the inbox of {label}", held_[0] == 200 and set(keys) <= held_keys(), held_)
    lifted = post("sambox", "inbox-release", keys=keys)
    check(f"member's machine: releases the inbox of {label}", lifted[0] == 200 and not set(keys) & held_keys(), lifted)
for machine in ("patbox", "plainbox"):
    post(machine, "inbox-hold", keys=THEIR_KEYS)
    status, out = post(machine, "inbox-release", keys=THEIR_KEYS)
    check(f"{machine}: releases any session's hold, as before", status == 200 and not set(THEIR_KEYS) & held_keys(), (status, out))

post("plainbox", "inbox-release", keys=THEIR_KEYS + [OTHER, uid(999), "no-such-session", "sam-laptop"])     # nothing below waits on a hold
FOR_THEM = "a line for the owner's session"


def lines_for(name, take):
    """Queue one line for the session `name`, run `take` → (the ids it was handed, whether the line still waits). The line is removed after."""
    line = _inbox.put(name, FOR_THEM, "hub")
    got = [i for d in take() for i in d["ids"]]
    waits = bool(_inbox.peek([line]))
    _inbox.ack([line])
    return got, waits


for n, name in enumerate((PRIVATE, OTHER)):
    claim = uid(930 + n)
    got, waits = lines_for(name, lambda: post("sambox", "drain", uuid=claim, name=name)[1]["deliveries"])
    check(f"member's machine: a drain claiming the name {name!r} takes nothing", not got and waits, got)
    check(f"member's machine: that drain records no session as {name!r}", claim not in _reports.sessions_on("sambox"), _reports.sessions_on("sambox").get(claim))
    claim = uid(932 + n)
    registered = post("sambox", "register", uuid=claim, name=name)[0]
    got, waits = lines_for(name, lambda: post("sambox", "drain", uuid=claim, name=name)[1]["deliveries"])
    check(f"member's machine: a session it registered as {name!r} takes nothing", registered == 403 and not got and waits, (registered, got))
    claim = uid(934 + n)
    got, waits = lines_for(name, lambda: polled("sambox", [{"uuid": claim, "name": name}]))
    check(f"member's machine: a poll reporting {name!r} takes nothing", not got and waits, got)
    _held.add(name, "message", FOR_THEM)
    status, out = post("sambox", "held", uuid=claim)
    check(f"member's machine: the notices held for {name!r} are not handed to it", status == 200 and not out["text"] and not out["ids"], (status, out))
    _held.ack(claim, name, ids=_held.lease(claim, name, now=time.time() + _held.LEASE + 1)[1])
got, waits = lines_for(PRIVATE, lambda: post("sambox", "drain", uuid=FOREIGN[PRIVATE], name="sam-renamed")[1]["deliveries"])
check("member's machine: a drain claiming another session's id takes nothing", not got and waits, got)

mine = [_inbox.put("sam-laptop", "a line for sam", "hub")]
status, out = post("sambox", "drain", uuid=MINE, name="sam-laptop")
check("member's machine: a drain takes its own session's lines", status == 200 and [d["ids"] for d in out["deliveries"]] == [mine], (status, out))
_inbox.ack(mine)
mine = [_inbox.put("sam-laptop", "another line for sam", "hub")]
got = polled("sambox", [{"uuid": MINE, "name": "sam-laptop"}])
check("member's machine: a poll takes its own session's lines", [d["ids"] for d in got] == [mine], got)
_inbox.ack(mine)
fresh = [_inbox.put("sam-new-pane", "a line for a new pane", "hub")]
status, out = post("sambox", "drain", uuid=uid(940), name="sam-new-pane")
check("member's machine: a session of its own that the server has not seen is recorded and takes its lines", status == 200 and [d["ids"] for d in out["deliveries"]] == [fresh], (status, out))
_inbox.ack(fresh)
_held.add("sam-laptop", "message", "a held line for sam")
status, out = post("sambox", "held", uuid=MINE)
check("member's machine: the notices held for its own session are handed to it", status == 200 and "a held line for sam" in out["text"], (status, out))
_held.ack(MINE, "sam-laptop", ids=out["ids"])
for machine, name, claim in (("patbox", PRIVATE, uid(950)), ("plainbox", OTHER, uid(951))):
    line = _inbox.put(name, FOR_THEM, "hub")
    got = [i for d in post(machine, "drain", uuid=claim, name=name)[1]["deliveries"] for i in d["ids"]]
    check(f"{machine}: a drain takes the lines of the name it reports, as before", line in got, got)
    _inbox.ack([line])

# ---------------------------------------------------------------- an id another machine claimed stays its own, its claim lapsed or not
from stackshot.fleet import clients as _records
LAPSED = "owner-lapsed-pane"      # a session of another box with no puller behind it: its claim on the id is lapsed at once


def taken(claim, take):
    """Queue one line for the id `claim`, run `take` → (the ids it was handed, whether the line still waits). The line is removed after."""
    line = _inbox.put(claim, FOR_THEM, "hub")
    got = [i for d in take() for i in d["ids"]]
    waits = bool(_inbox.peek([line]))
    _inbox.ack([line])
    return got, waits


def holder(claim):
    return _records.load()["sessions"].get(claim, {}).get("machine")


n = 960
for label, name in (("no name", ""), ("a name of its own", "sam-taken-over")):
    for path in ("drain", "register then drain", "poll"):
        claim, n = uid(n), n + 1
        post("plainbox", "register", uuid=claim, name=LAPSED)
        was = holder(claim)
        if path == "poll":
            take = lambda: polled("sambox", [{"uuid": claim, "name": name}])
        else:
            if path == "register then drain":
                post("sambox", "register", uuid=claim, name=name)
            take = lambda: post("sambox", "drain", uuid=claim, name=name)[1].get("deliveries", [])
        got, waits = taken(claim, take)
        check(f"member's machine: {path} with another box's id and {label} takes nothing", not got and waits, got)
        check(f"member's machine: {path} with that id and {label} leaves the record with its machine", was and holder(claim) == was, (was, holder(claim)))
        got, _ = taken(claim, lambda: post("plainbox", "drain", uuid=claim)[1].get("deliveries", []))
        check(f"plainbox: its session still takes its lines after that {path}", len(got) == 1, got)

# ---------------------------------------------------------------- a session file that cannot be read: a held caller gets nothing, the owner's side as before


def while_unreadable(what):
    """The checks made while `what` cannot be read."""
    pushed.clear()
    ok, text, sent = direct("machine:sambox", BUILDER, sender="sam-laptop")
    check(f"{what} unread: a member's machine does not send as a session it reports", not ok and not sent, (text, sent))
    got, waits = taken(MINE, lambda: post("sambox", "drain", uuid=MINE, name="sam-laptop")[1].get("deliveries", []))
    check(f"{what} unread: a member's machine takes nothing", not got and waits, got)
    got, waits = taken(MINE, lambda: polled("sambox", [{"uuid": MINE, "name": "sam-laptop"}]))
    check(f"{what} unread: a member's machine takes nothing by poll", not got and waits, got)
    got, _ = taken(uid(951), lambda: post("plainbox", "drain", uuid=uid(951), name=OTHER)[1].get("deliveries", []))
    check(f"{what} unread: a token with no member takes its lines as before", len(got) == 1, got)


(T / "fleet/z").mkdir()
(T / "fleet/z/machine.json").write_text(json.dumps({"letter": "z", "fleet": "torn-box"}))
(T / "fleet/z/sessions.json").write_text("{torn")
sr.reset()
while_unreadable("a heartbeat file")
shutil.rmtree(T / "fleet/z")
registry = (T / "sala/a/session-registry.json").read_text()
(T / "sala/a/session-registry.json").write_text("{torn")
sr._GOOD.clear(); sr.reset()      # past the window in which the last good read stands in
while_unreadable("the session registry")
(T / "sala/a/session-registry.json").write_text(registry)
sr.reset()
got, _ = taken(MINE, lambda: post("sambox", "drain", uuid=MINE, name="sam-laptop")[1].get("deliveries", []))
check("with the files readable again the member's session takes its lines", len(got) == 1, got)

# ---------------------------------------------------------------- one rule for who is held
from stackshot.service import member_scope as _scope, member_sources as _msrc
_cfg.CFG.instance = {"members": [{"name": "Pat Example", "emails": [OWNER]}]}
kept = _cfg.CFG["members"]
_cfg.CFG["members"] = [{**m, "admin": True} for m in kept]
for who in (OWNER, MEMBER, "agent:sam-helper", "agent:helper", "gone@example.test"):
    check(f"one rule: {who} is held alike by sessions and sources", _scope.restricted(who) == _msrc.restricted(who), (_scope.restricted(who), _msrc.restricted(who)))
check("one rule: an anchor added under a session's name holds no one", not _msrc.restricted(BUILDER))
_cfg.CFG["members"] = kept
_cfg.CFG.instance = None

# ---------------------------------------------------------------- the clients file
clients = (T / "secrets/clients.json").read_text()
(T / "secrets/clients.json").write_text("{not json")
check("a token whose record cannot be read is held", _scope.restricted("machine:plainbox"))
# a pass is no machine token: the file says nothing of it
PASS = "pass:0123456789abcdef"
for damaged in ("{not json", "[1, 2]"):
    (T / "secrets/clients.json").write_text(damaged)
    out = post(PASS, "may-sign-in", sender="web-server", address="pat@example.com", door="web")[1]
    check(f"a pass beside a damaged clients file ({damaged[:4]}): its sign-in question reaches the check of its key", out.get("code") == "key", out)
    status, out = post(PASS, "handover", to=NOTES, text="please take a1 over", sender="release")
    check(f"a pass beside a damaged clients file ({damaged[:4]}): a write under its sender is taken", status == 200, (status, out))
(T / "secrets/clients.json").write_text(clients)
check("a token with no member is not held", not _scope.restricted("machine:plainbox"))

# ---------------------------------------------------------------- a member's token lists an agent
from stackshot.service import projects as _projects


def register(machine, name, sender):
    return _projects._project_agent(machine, {"project": "projects/alpha", "name": name, "role": "extra", "front": False, "mandate": "does the extra fixture work", "sender": sender})


def agent_row(name):
    """The record entry of the agent `name`, as the file holds it (None: no project lists it)."""
    rec = json.loads((T / "store/project-record.json").read_text())
    return next((e["agents"][name] for e in rec["projects"].values() if name in (e.get("agents") or {})), None)


def belongs(name, member):
    """The agent `name`'s record entry names `member`, as when that member's machine listed it ("": it names none)."""
    f = T / "store/project-record.json"
    rec = json.loads(f.read_text())
    for e in rec["projects"].values():
        if a := (e.get("agents") or {}).get(name):
            a.pop("member", None)
            a.update({"member": member} if member else {})
    f.write_text(json.dumps(rec))


EXTRA = "home-sparrow-extra"      # a session under a name the project could list, and none of the board's
belongs("home-sparrow-main", SAM)      # the member's own front agent, here and where another board's agent is tried below
view = (T / "fleet/a/sessions.json").read_text()
(T / "fleet/a/sessions.json").write_text(json.dumps({**json.loads(view), uid(905): {"name": EXTRA, "machine": "a", "url": "", "seen": SEEN}}))
status, out = register("sambox", "home-sparrow-fresh", OWN["home-sparrow-main"])
check("member's machine: a session that is not theirs is no sender of theirs for a new agent", status == 403, (status, out))
from stackshot.fleet import clients as _clients
_clients.checkin("sambox", [{"uuid": OWN["home-sparrow-main"], "name": "home-sparrow-main"}], partial=True)
status, out = register("sambox", EXTRA, OWN["home-sparrow-main"])
check("member's machine: a running session's name that is not the board's is not listed", status == 409, (status, out))
status, out = register("plainbox", EXTRA, OWN["home-sparrow-main"])
check("a token with no member lists that name as before", status == 200, (status, out))
(T / "fleet/a/sessions.json").write_text(view)
belongs("home-sparrow-main", "")

# ---------------------------------------------------------------- the brief
ok, text, _sent = tool(MEMBER, "brief")
check("member: the brief names no session that no item of the board names", ok and not leaks(text.replace(PRIVATE, "")), (ok, leaks(text)))

# ---------------------------------------------------------------- a held line says whose word it is not
from stackshot.waits import held as _held
_held.add(_held.key_of(BUILDER), "fyi", f"[stackshot message] from {SAM}: the fixture build is green", sender=SAM)
block, _ids = _held.lease(BUILDER)
check("a held message is under a head that says it is no approval", "no approval" in block, block)

# ---------------------------------------------------------------- every other write of a member's token
from stackshot.projects import roster_read as _roster_read
from stackshot.service import member_scope as _scope
from stackshot.service import released as _relsvc


def code(machine, verb, /, **body):
    """(status, reply) of one client write; an exception counts as a status of its own."""
    try:
        return _client_api._client_post(machine, verb, body)
    except Exception as e:      # noqa: BLE001
        return 999, repr(e)
    finally:
        settle()      # a wake notice saves its item from its own thread: not after the next whole() snapshot


def stored():
    return len(list((T / "store").glob("?/*.json")))


def stored_meta():
    meta = json.loads((T / "store/a/1.json").read_text())["metadata"]
    return meta.get("next"), meta.get("then")


def named(sid):
    return str(_reports.load()["sessions"].get(sid, {}).get("name") or "")


(T / "secrets/clients.json").write_text(json.dumps({**json.loads(clients), "sambox2": {"member": SAM}}))      # a second box of the member's, which reports no board agent
item(1, mover=BUILDER)

# a script's `sender` is one the member may send under, on every route that takes one
SCRIPTS = {"handover": {"to": NOTES, "text": "please take a1 over"},
           "anchor-add": {"project": "alpha", "add": ["https://github.com/example-org/example-repo/pull/1"]},
           "question": {"project": "alpha", "subject": "[home] Cut the fixture retry?", "request_id": "fixture-question",
                        "ask": "Decide: whether to cut the retry to three · Recommend: yes · Stakes: the run waits an hour either way · By: Fri Mar 13th", "text": "Cut the retry to three, or keep five?",
                        "options": [{"label": "Cut", "line": "Cut the retry to three and go on.", "recommended": True}, {"label": "Keep", "line": "Keep five retries and wait.", "recommended": False}]},
           "item-open": {"marker": "fixture:marker", "project": "alpha", "subject": "[home] the fixture script item is done", "description": "- Goal: the fixture thing is done", "step": f"{BUILDER}: run it", "mover": BUILDER},
           "item-sync": {"action": "open", "marker": "fixture:sync", "project": "alpha", "subject": "[home] the fixture condition is handled", "description": "- Goal: the fixture thing is done", "step": "Look at it", "mover": "Pat Example", "then": BUILDER},
           "consent-stop": {"item": "a1", "consent": "c1"}}
for verb, body in SCRIPTS.items():
    if verb == "question":      # a held caller's label on it is never written: the last section
        continue
    before = stored()
    for sender in (PRIVATE, FOREIGN[PRIVATE], "Pat Example"):
        status, out = code("sambox", verb, sender=sender, **body)
        check(f"member's machine: {verb} under {sender[:12]} is refused", status == 403, (status, out))
    check(f"member's machine: a refused {verb} files nothing", stored() == before, stored() - before)
for verb in ("handover", "anchor-add"):
    status, out = code("plainbox", verb, sender=PRIVATE, **SCRIPTS[verb])
    check(f"a token with no member: {verb} under any sender, as before", status == 200, (status, out))
    status, out = code("patbox", verb, sender=PRIVATE, **SCRIPTS[verb])
    check(f"an admin's token: {verb} under any sender, as before", status == 200, (status, out))
status, out = code("sambox", "handover", sender=SAM, **SCRIPTS["handover"])
check("member's machine: a hand-over is refused under their own name too", status == 403, (status, out))
# what a script names is what the member may name
status, out = code("sambox", "anchor-add", sender=SAM, project="alpha", add=["https://github.com/example-org/private-repo/pull/2"])
check("member's machine: an anchor of a repository the board does not have is refused", status in (400, 403) and "private-repo" in json.dumps(out), (status, out))
before = stored()
status, out = code("sambox", "item-open", sender="sam-laptop", **{**SCRIPTS["item-open"], "marker": "fixture:m-repo", "subject": "[home] example-org/private-repo#3 is merged"})
check("member's machine: an item naming a repository the board does not have is refused", status == 403 and stored() == before, (status, out))
status, out = code("sambox", "item-open", sender="sam-laptop", **SCRIPTS["item-open"])
check("member's machine: a script's item under their own session is filed", status == 200 and stored() == before + 1, (status, out))
status, out = code("plainbox", "item-sync", sender="nightly-script", **{**SCRIPTS["item-sync"], "marker": "fixture:m-plain", "then": NOTES})
check("a token with no member: a script's item is filed as before", status == 200, (status, out))

# a session a page lists and the roster does not give this board (stood in for by taking it out of the board's own names)
every_name = _scope.own_names
_scope.own_names = lambda who="": every_name(who) - {NOTES}
try:
    status, out = code("sambox", "handover", sender=SAM, **SCRIPTS["handover"])
    check("member's machine: nothing is handed to a session that is not the board's", status == 403, (status, out))
    before = stored()
    status, out = code("sambox", "item-open", sender="sam-laptop", **{**SCRIPTS["item-open"], "marker": "fixture:m-then", "mover": NOTES, "step": f"{NOTES}: run it"})
    check("member's machine: a script's item names no session outside the board", status >= 400 and stored() == before and "only this board's own sessions" in json.dumps(out), (status, out))
    status, out = code("sambox", "repoint", **{"from": "sam-laptop", "to": NOTES, "apply": True})
    check("member's machine: open items go to no session outside the board", status == 403, (status, out))
    item(1, mover=BUILDER)
finally:
    _scope.own_names = every_name
status, out = code("plainbox", "repoint", **{"from": BUILDER, "to": NOTES})
check("a token with no member repoints as before", status == 200, (status, out))
status, out = code("sambox", "repoint", **{"from": "sam-laptop", "to": NOTES})
check("member's machine: its own session's open items are repointed to none either", status == 403, (status, out))

mandate = {"project": "projects/alpha", "name": NOTES, "mandate": "keeps the fixture notes tidy", "sender": OWN["home-sparrow-main"]}
status, out = code("sambox2", "project-agent-mandate", **mandate)
check("member's machine: a mandate is changed under no other session's id", status == 403, (status, out))
status, out = code("plainbox", "project-agent-mandate", **mandate)
check("a token with no member changes a mandate as before", status == 200, (status, out))

status, out = code("sambox", "terminal-prompt", action="open", session=PRIVATE, sender="sam-laptop", question="go on?")
check("member's machine: no prompt is filed for another's pane", status == 403, (status, out))
status, out = code("sambox", "terminal-prompt", action="clear", session=PRIVATE, sender="sam-laptop")
check("member's machine: nor cleared", status == 403, (status, out))
status, out = code("plainbox", "terminal-prompt", action="clear", session=PRIVATE, sender="nightly-script")
check("a token with no member clears a prompt as before", status == 200, (status, out))

# in a catch `sender` is who started the turn, and the writer is its pane
def caught(machine, n, pane, sender):
    return code(machine, "catch", hook="fixture-watch", id=f"catch-{n}", t=SEEN, pane=pane, kind="notice", sender=sender)


for n, sender in enumerate((PRIVATE, "task-notification", "Pat Example")):
    status, out = caught("sambox", n, "sam-laptop", sender)
    check(f"member's machine: its pane's catch of a turn {sender[:12]} started is recorded", status == 200, (status, out))
status, out = caught("sambox", 10, PRIVATE, "sam-laptop")
check("member's machine: no catch is recorded for another's pane", status == 403, (status, out))
status, out = caught("plainbox", 11, PRIVATE, "sam-laptop")
check("a token with no member records a catch for any pane, as before", status == 200, (status, out))

# nothing a held caller puts in `sender` picks the project or who is told; the roles, the builders and the hold are stood in for
from stackshot.anchors import anchors as _anchors
from stackshot.service import agents as _agents
from stackshot.service import catches as _catches
from stackshot.service import telling as _telling

OUTSIDER, OUTSIDE_BUILDER, MADE_UP = "far-sparrow-main", "far-sparrow-builder", "cse_x"
ROLES = {OUTSIDER: {"role": "front", "project": "projects/far"}, "sam-laptop": {"role": "front", "project": "projects/alpha"}, "sam-helper": {"role": "front", "project": "projects/far"}}
told = []
kept = _anchors.session_roles, _agents._builder_agent, _telling.hold_notice
_anchors.session_roles = lambda: ROLES
_agents._builder_agent = lambda project: {"projects/alpha": BUILDER, "projects/far": OUTSIDE_BUILDER}.get(project, "")
_telling.hold_notice = lambda to, text, kind, **kw: told.append((to, text)) or True


def filed(machine, n, pane, sender):
    """One catch, each in an hour of its own so that each may tell -> (status, project, told)."""
    at = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%SZ")
    status, out = code(machine, "catch", hook="fixture-watch", id=f"catch-{n}", t=at, pane=pane, kind="message", sender=sender)
    return status, out.get("project"), out.get("told")


try:
    before = len(told)
    status, project, to = filed("sambox", 20, MADE_UP, OUTSIDER)
    check("member's machine: a made-up cloud id is no pane of theirs", status == 403 and len(told) == before, (status, project, to))
    status, project, to = filed("sambox", 21, "sam-laptop", OUTSIDER)
    check("member's machine: its pane's catch is filed under the pane's project and no one is told", (status, project, to, len(told)) == (200, "projects/alpha", "", before), (status, project, to))
    stored_senders = [json.loads(ln)["sender"] for f in (T / "state/catches").glob("*.jsonl") for ln in f.read_text().splitlines() if '"catch-21"' in ln]
    check("member's machine: nor does the stored line", stored_senders == [""], stored_senders)
    ROLES.pop("sam-laptop")
    before = len(told)
    status, project, to = filed("sambox", 22, "sam-laptop", OUTSIDER)
    check("member's machine: a pane with no project takes none from the sender, and no one is told", (status, project, to, len(told)) == (200, "", "", before), (status, project, to))
    status, project, to = filed("sambox", 23, "sam-helper", "")
    check("member's machine: no builder outside the board is told", (status, to, len(told)) == (200, "", before), (status, project, to))
    for n, (machine, label) in enumerate((("plainbox", "a token with no member"), ("patbox", "an admin's token"), (PASS, "a pass")), 24):
        status, project, to = filed(machine, n, MADE_UP, OUTSIDER)
        check(f"{label}: the sender's project and builder, as before", (status, project, to) == (200, "projects/far", OUTSIDE_BUILDER), (status, project, to))
finally:
    _anchors.session_roles, _agents._builder_agent, _telling.hold_notice = kept

# the fleet's own snapshots and another machine's events are not a member's to write
for verb, body in (("agent-state", {"agents": []}), ("machines", {"machines": []})):
    status, out = code("sambox", verb, **body)
    check(f"member's machine: {verb} is refused", status == 403, (status, out))
    status, out = code("plainbox", verb, **body)
    check(f"a token with no member: {verb} as before", status != 403, (status, out))
status, out = code("sambox", "event", kind="recycle", machine="patbox", name=BUILDER)
check("member's machine: no event is reported for another machine", status == 403, (status, out))
status, out = code("plainbox", "event", kind="recycle", machine="patbox", name=BUILDER)
check("a token with no member reports events as before", status != 403, (status, out))

kept_green, _relsvc._release_green = _relsvc._release_green, lambda *a: "logged"
try:
    status, out = code("sambox", "message", to=PRIVATE, text="green", sender=SAM, release="green")
    check("member's machine: the release notice path reaches no other session", status == 400 and "logged" not in json.dumps(out), (status, out))
    status, out = code("plainbox", "message", to=PRIVATE, text="green", sender="release", release="green")
    check("a token with no member: the release notice path as before", status == 200 and out.get("result") == "logged", (status, out))
finally:
    _relsvc._release_green = kept_green

# the session reports of a member's machine
PLAIN, PLAIN_NAME = uid(980), "plain-pane"
code("plainbox", "register", uuid=PLAIN, name=PLAIN_NAME)
status, out = code("sambox", "seen", uuid=PLAIN)
check("member's machine: another machine's session is not marked alive", out == {"ok": False}, (status, out))
status, out = code("plainbox", "seen", uuid=PLAIN)
check("a token with no member marks a session alive as before", out == {"ok": True}, (status, out))
status, out = code("sambox", "register", uuid=PLAIN, name="sam-took-it")
check("member's machine: another machine's session id is not registered", status == 403 and named(PLAIN) == PLAIN_NAME, (status, out, named(PLAIN)))
polled("sambox", [{"uuid": PLAIN, "name": "sam-took-it"}])
check("member's machine: nor taken by a poll", named(PLAIN) == PLAIN_NAME, named(PLAIN))
status, out = code("sambox", "register", uuid=uid(981), name=PLAIN_NAME)
check("member's machine: another machine's session name is not registered", status == 403 and not named(uid(981)), (status, out))
polled("sambox", [{"uuid": uid(982), "name": PRIVATE}])
check("member's machine: a poll records no other's name", not named(uid(982)), named(uid(982)))
polled("sambox", [{"uuid": MINE, "name": "sam-laptop"}])
status, out = code("sambox", "register", uuid=MINE, name="sam-laptop-2")
check("member's machine: renames its own session", status == 200 and named(MINE) == "sam-laptop-2", (status, out))
status, out = code("sambox", "seen", uuid=MINE)
check("member's machine: marks its own session alive", out == {"ok": True}, (status, out))
code("sambox", "register", uuid=MINE, name="sam-laptop")
polled("sambox", [{"uuid": uid(983), "name": "sam-pane-new"}])
check("member's machine: a poll records its own new session", named(uid(983)) == "sam-pane-new", named(uid(983)))
status, out = code("patbox", "register", uuid=uid(986), name=PRIVATE)
check("an admin's token registers any name as before", status == 200 and named(uid(986)) == PRIVATE, (status, out))


# a name another board's roster places, which no session holds
class _TwoBoards:
    def __init__(self, roster): self._roster = roster
    def __getattr__(self, key): return getattr(self._roster, key)
    def board_of(self, name): return "side-board" if name == "home-sparrow-side" else self._roster.board_of(name)


one_board = _roster_read.load_roster
_roster_read.load_roster = lambda: _TwoBoards(one_board())
belongs("home-sparrow-main", SAM)
try:
    status, out = register("sambox", "home-sparrow-side", OWN["home-sparrow-main"])
    check("member's machine: another board's agent is not listed here while it runs nowhere", status == 409, (status, out))
    status, out = code("sambox", "register", uuid=uid(984), name="home-sparrow-side")
    check("member's machine: nor registered as a session", status == 403, (status, out))
    status, out = code("plainbox", "register", uuid=uid(985), name="home-sparrow-side")
    check("a token with no member registers it as before", status == 200, (status, out))
finally:
    _roster_read.load_roster = one_board
    belongs("home-sparrow-main", "")

# lines are removed by the machine they are for
theirs, mine = _inbox.put(PRIVATE, FOR_THEM, "hub"), _inbox.put("sam-laptop", "a line for sam", "hub")
_inbox._note_taken("sambox", [theirs, mine])
status, out = code("sambox", "ack", delivered=[theirs, mine])
check("member's machine: an ack removes its own lines alone", status == 200 and out == {"removed": 1} and bool(_inbox.peek([theirs])) and not _inbox.peek([mine]), (status, out))
status, out = code("sambox", "ack", failed=[theirs])
check("member's machine: a failed ack of another's line is nothing", status == 200 and out == {"removed": 0}, (status, out))
status, out = code("plainbox", "ack", delivered=[theirs])
check("a token with no member: a line not handed to it stays", status == 200 and out == {"removed": 0} and bool(_inbox.peek([theirs])), (status, out))
_inbox._note_taken("plainbox", [theirs])
status, out = code("plainbox", "ack", delivered=[theirs])
check("a token with no member acks a line handed to it", status == 200 and out == {"removed": 1}, (status, out))

# a member's agent key writes under its own name
item(1, mover=BUILDER)
BODY = "- Goal: the fixture thing is done\n- It lives here\n- Done when all is done"
for sender in (PRIVATE, FOREIGN[PRIVATE], BUILDER):
    ok, text, _sent = tool("agent:sam-helper", "update", item_id="a1", sender=sender, description=BODY)
    check(f"member's agent key: a write under {sender[:12]} is refused", not ok and "own name" in text, text)
ok, text, _sent = tool("agent:sam-helper", "update", item_id="a1", sender="sam-helper", description=BODY)
check("member's agent key: a write under its own name is taken", ok, text)
for who in ("agent:helper", OWNER):
    ok, text, _sent = tool(who, "update", item_id="a1", sender=BUILDER, description=BODY + " now")
    check(f"{who}: a write to an item that waits for the owner's OK is refused", not ok and "waits for" in text, text)
item(1, mover=BUILDER)
for who in ("agent:helper", OWNER):
    ok, text, _sent = tool(who, "update", item_id="a1", sender=BUILDER, description=BODY + " now")
    check(f"{who}: a write under any sender, as before", ok, text)
item(1, mover=BUILDER)
(T / "secrets/clients.json").write_text(clients)

# another session's transcript id given as a session's name: a waiting line is matched by it
VICTIM = FOREIGN[OTHER]      # known from the heartbeat alone, no registry row
for n, (label, name) in enumerate((("a heartbeat session's id", VICTIM), ("that id in capitals", VICTIM.upper()), ("an id nobody holds", uid(999)))):
    claim = uid(970 + n)
    registered = post("sambox", "register", uuid=claim, name=name)[0]
    got, waits = lines_for(name, lambda: post("sambox", "drain", uuid=claim, name=name)[1]["deliveries"])
    check(f"member's machine: {label} as a name is not registered and drains nothing", registered == 403 and not got and waits, (registered, got))
    got, waits = lines_for(name, lambda: polled("sambox", [{"uuid": claim, "name": name}]))
    check(f"member's machine: a poll naming {label} takes nothing", not got and waits, got)
    _reports.register("sambox", {"uuid": claim, "name": name})      # a record that already carries it
    got, waits = lines_for(name, lambda: post("sambox", "drain", uuid=claim)[1]["deliveries"])
    check(f"member's machine: a record named {label} drains nothing", not got and waits, got)
    _held.add(name, "message", FOR_THEM)
    status, out = post("sambox", "held", uuid=claim)
    check(f"member's machine: the notices held for {label} are not handed to it", status == 200 and not out["text"] and not out["ids"], (status, out))
    _held.ack(claim, name, ids=_held.lease(claim, name, now=time.time() + _held.LEASE + 1)[1])
    status, out = post("sambox", "inbox-hold", keys=[name])
    check(f"member's machine: holds no inbox by {label}", status == 403, (status, out))
    pushed.clear()
    ok, text, sent = direct("machine:sambox", BUILDER, sender=name)
    check(f"member's machine: sends nothing as {label}", not ok and not sent, (text, sent))
status, out = post("sambox", "register", uuid=uid(973), name=uid(973))
check("member's machine: a session named by its own id is registered", status == 200, (status, out))
status, out = post("plainbox", "register", uuid=uid(974), name=VICTIM)
got, _ = lines_for(VICTIM, lambda: post("plainbox", "drain", uuid=uid(974))[1]["deliveries"])
check("a token with no member takes by any name, as before", status == 200 and len(got) == 1, (status, out, got))

# a name that differs in case alone from another board's agent, its alias, or a session the registry holds: judged as that name
FAR, FAR_OLD, QUIET = "dock-heron-main", "dock-heron-old", "owner-quiet-pane"      # QUIET: in the registry, in no heartbeat and on no roster


def _far_board():
    ros = one_board()
    ros.entries[FAR] = _rosters.Entry(name=FAR, board="another-board", kind="session", front=True, aliases=(FAR_OLD,))
    return ros


def catch_rows(n):
    return [json.loads(ln) for f in (T / "state/catches").glob("*.jsonl") for ln in f.read_text().splitlines() if f'"catch-{n}"' in ln]


def prompts():
    return [m for f in (T / "store").glob("?/*.json") if (m := json.loads(f.read_text()).get("metadata") or {}).get("terminal_prompt")]


registry = (T / "sala/a/session-registry.json").read_text()
listed = json.loads(registry)
listed["sessions"][uid(1000)] = row(QUIET, uid(1000))
(T / "sala/a/session-registry.json").write_text(json.dumps(listed))
sr.reset()
_roster_read.load_roster = _far_board
kept = _anchors.session_roles, _agents._builder_agent, _telling.hold_notice
_anchors.session_roles = lambda: {FAR: {"role": "front", "project": "projects/far"}, FAR_OLD: {"role": "front", "project": "projects/far"}, QUIET: {"role": "front", "project": "projects/far"}}
_agents._builder_agent = lambda project: {"projects/far": OUTSIDE_BUILDER}.get(project, "")
_telling.hold_notice = lambda to, text, kind, **kw: told.append((to, text)) or True
try:
    for n, (label, name) in enumerate((("another board's agent", FAR.upper()), ("its alias", FAR_OLD.title()), ("a registry session", QUIET.upper()))):
        claim = uid(1001 + n)
        status, out = code("sambox", "register", uuid=claim, name=name)
        check(f"member's machine: {label} in another case is not registered", status == 403 and not named(claim), (status, out, named(claim)))
        polled("sambox", [{"uuid": claim, "name": name}])
        check(f"member's machine: nor recorded by a poll ({label})", not named(claim), named(claim))
        _reports.register("sambox", {"uuid": claim, "name": name})      # a record that already carries it
        status, project, to = filed("sambox", 40 + n, name, "")
        check(f"member's machine: a catch with {label} in another case records nothing", status == 403 and not catch_rows(40 + n) and not to, (status, project, to, catch_rows(40 + n)))
        ok, text, sent = direct("machine:sambox", BUILDER, sender=name)
        check(f"member's machine: sends nothing as {label} in another case", not ok and not sent, (text, sent))
    for n, (label, name) in enumerate((("another board's agent", FAR.upper()), ("its alias", FAR_OLD.title()), ("a registry session", QUIET.upper()))):
        for field, value, mover in (("next", f"{name}: do the thing", BUILDER), ("then", name, "Pat Example")):      # a `then` stands only on a member's move
            item(1, mover=mover)
            before = stored_meta()
            ok, text, _sent = tool(MEMBER, "update", item_id="a1", sender=SAM, **{field: value}, **({"step": "Look at it"} if field == "then" else {}))
            check(f"member: {field} takes no {label} in another case", not ok and "only this board's own sessions" in text and stored_meta() == before, (text, stored_meta()))
    item(1, mover="Pat Example")
    ok, text, _sent = tool(MEMBER, "update", item_id="a1", sender=SAM, then=NOTES.upper(), step="Look at it")
    check("member: then takes the board's own session in another case, as before", ok, text)
    item(1, mover=BUILDER)
    status, out = code("plainbox", "register", uuid=uid(1010), name=FAR.upper())
    check("a token with no member registers such a name as before", status == 200 and named(uid(1010)) == FAR.upper(), (status, out))
finally:
    _anchors.session_roles, _agents._builder_agent, _telling.hold_notice = kept
    _roster_read.load_roster = one_board
    (T / "sala/a/session-registry.json").write_text(registry)
    sr.reset()

# a held caller raises a terminal prompt for a session of its own alone
ALIAS = "sam"      # the member's own alias: a name of theirs, and no session
members = _cfg.CFG["members"]
_cfg.CFG["members"] = [{**m, "aliases": [ALIAS]} if m["name"] == SAM else m for m in members]
_cfg.CFG["terminal"] = {"fallback_project": "projects/alpha"}
try:
    for label, pane in (("a made-up cloud id", "cse_x"), ("their own alias, which is no session", ALIAS)):
        before = stored()
        status, out = code("sambox", "terminal-prompt", action="open", session=pane, sender="sam-laptop", question="go on?")
        check(f"member's machine: no prompt is filed for {label}", status == 403 and stored() == before and not prompts(), (status, out, prompts()))
        status, out = code("sambox", "terminal-prompt", action="clear", session=pane, sender="sam-laptop")
        check(f"member's machine: nor is one cleared for {label}", status == 403, (status, out))
    for label, pane in (("a session it reports", "sam-laptop"), ("an agent listed as theirs", "sam-helper")):
        status, out = code("sambox", "terminal-prompt", action="open", session=pane, sender="sam-laptop", question="go on?")
        check(f"member's machine: a prompt for {label} is filed", status == 200 and pane in [m["terminal_prompt"] for m in prompts()], (status, out, prompts()))
        status, out = code("sambox", "terminal-prompt", action="clear", session=pane, sender="sam-laptop")
        check(f"member's machine: and cleared for {label}", status == 200 and len(out.get("cleared") or []) == 1, (status, out))
    status, out = code("plainbox", "terminal-prompt", action="open", session="cse_x", sender="nightly-script", question="go on?")
    check("a token with no member files a prompt for any id, as before", status == 200 and "cse_x" in [m["terminal_prompt"] for m in prompts()], (status, out))
finally:
    _cfg.CFG["members"] = members


# a fleet script's fixed label, from a held caller's machine
def marked(key, value):
    return [x for f in (T / "store").glob("?/*.json") if ((x := json.loads(f.read_text())).get("metadata") or {}).get(key) == value]


def prompt(sender):
    """sala's two calls for a stuck pane (lib/stuck.sh): the pane's own session name, under the script's label. The last value is the item filed, as it reads once closed."""
    before = {x["id"] for x in marked("terminal_prompt", "sam-laptop")}
    status, out = code("sambox", "terminal-prompt", action="open", session="sam-laptop", sender=sender, question="go on?")
    closed = code("sambox", "terminal-prompt", action="clear", session="sam-laptop", sender=sender)
    return status, out, closed, [x for x in marked("terminal_prompt", "sam-laptop") if x["id"] not in before]


status, out, closed, rows = prompt("sala-stuck")
check("member's machine: sala's stuck-pane prompt is filed", status == 200 and len(rows) == 1 and "by sala-stuck (a script on sambox)" in rows[0]["description"], (status, out, rows))
check("member's machine: and cleared under the same label", closed[0] == 200 and len(closed[1].get("cleared") or []) == 1, closed)
led = [{k: x["metadata"].get(k) for k in ("project", "mover", "then", "needs")} for x in rows]
for sender in (PRIVATE, "Pat Example"):
    status, out, closed, rows = prompt(sender)
    check(f"member's machine: a prompt labelled {sender} is filed and cleared", status == 200 and closed[0] == 200 and len(rows) == 1, (status, out, closed))
    text = json.dumps(rows)
    check(f"member's machine: and nothing is written as by {sender}", bool(rows) and not any(t in text for t in (f"by {sender}", f"{sender} via", f"{sender} (a script")), text)
    check(f"member's machine: and {sender} moves neither its project nor whose move it is", [{k: x["metadata"].get(k) for k in ("project", "mover", "then", "needs")} for x in rows] == led, (led, rows))

_cfg.CFG["job_gap"] = {"repos": {"example-org/example-repo": "projects/alpha"}}
status, out = code("sambox", "job-gap", action="open", timer="fixture.timer", code="no-lane", repo="example-org/example-repo", sender="sala-unit-gaps")
check("member's machine: a job gap is filed under the watcher's label", status == 200, (status, out))
status, out = code("sambox", "job-gap", action="clear", timer="fixture.timer", code="no-lane", sender="sala-unit-gaps")
check("member's machine: and cleared under it", status == 200 and len(out.get("cleared") or []) == 1, (status, out))
for verb, body in (("project-list", {"key": "projects/epsilon"}), ("project", {"key": "projects/epsilon", "scope": "none"})):
    status, out = code("sambox", verb, sender="sala-web", **body)
    check(f"member's machine: `post {verb}` under the form's label is judged by the route", status != 403, (status, out))
before = stored()
status, out = code("sambox", "job-gap", action="open", timer="fixture.timer", code="no-lane", repo="example-org/example-repo", sender="sala-stuck")
check("member's machine: a label is taken on its own write alone", status == 403 and stored() == before, (status, out))


# a parked question (sala's contrib/question-board.py): the sender is the run's label, often its folder's name, and the request id is the question's own
def parked(box, label, rid, **extra):
    return code(box, "question", sender=label, **{**SCRIPTS["question"], "request_id": rid, **extra})


def retire(box, label, rid, **extra):
    return code(box, "question-close", sender=label, request_id=rid, reason="answered at the pane", **extra)


def filed_item(out):
    n = str(out.get("item") or "").rsplit("#", 1)[-1].lstrip("as")
    return next((x for f in (T / "store").glob("?/*.json") if (x := json.loads(f.read_text())).get("id") == n), {})


for label, rid in (("fixture-folder", "0123456789a1"), (PRIVATE, "0123456789a2"), ("Pat Example", "0123456789a3"), ("sala-choice", "0123456789a4")):
    status, out = parked("sambox", label, rid)
    it = filed_item(out)
    text = json.dumps(it)
    check(f"member's machine: a parked question labelled {label} is filed as sala's", status == 200 and "Filed by sala (a script on sambox)" in it.get("description", ""), (status, out, it))
    check(f"member's machine: and nothing on it is written as by {label}", bool(it) and not any(x in text for x in (f"by {label}", f"{label} (a script")), text)
    status, again = parked("sambox", label, rid)
    check(f"member's machine: filed again under {label} it is the same item", status == 200 and again.get("repeat") is True and again.get("item") == out.get("item"), (status, out, again))
    status, miss = retire("sambox", "another-folder", rid)
    check(f"member's machine: another label does not retire the question of {label}", status == 200 and miss.get("closed") is False and filed_item(out).get("status") == "open", (status, miss))
    status, done = retire("sambox", label, rid)
    it = filed_item(out)
    text = json.dumps(it)
    check(f"member's machine: {label} retires it, written as sala's", status == 200 and done.get("closed") is True and "Closed by sala (a script on sambox)" in text
          and not any(x in text for x in (f"by {label}", f"{label} (a script")), (status, done, text))

status, theirs = parked("plainbox", "fixture-folder", "0123456789b1")
check("a token with no member files a question under its own label, as before", status == 200 and "Filed by fixture-folder (a script on plainbox)" in filed_item(theirs).get("description", ""), (status, theirs))
status, out = retire("sambox", "fixture-folder", "0123456789b1", machine="plainbox")
check("member's machine: the label and id of another machine's question retire nothing", status == 200 and out.get("closed") is False and filed_item(theirs).get("status") == "open", (status, out))
status, out = parked("sambox", "fixture-folder", "0123456789b1", machine="plainbox")
check("member's machine: and find nothing: it files an item of its own", status == 200 and out.get("repeat") is False and out.get("item") != theirs.get("item"), (status, theirs, out))
for label, rid in (("x\x1fplainbox\x1ffixture-folder", "0123456789b1"), ("fixture-folder", "0123456789b1\x1f")):
    status, out = retire("sambox", label, rid + "x")
    check("member's machine: no separator of the matching key is taken in a label or an id", status == 400 and filed_item(theirs).get("status") == "open", (status, out))
status, out = retire("plainbox", "fixture-folder", "0123456789b1")
check("a token with no member retires its own, under its own label", status == 200 and out.get("closed") is True and "Closed by fixture-folder (a script on plainbox)" in json.dumps(filed_item(theirs)), (status, out))

# ---------------------------------------------------------------- a refusal names no agent the board's own list leaves out
every_name, fetches = _scope.own_names, _held.can_fetch
_scope.own_names = lambda who="": every_name(who) - {BUILDER}
_held.can_fetch = lambda target, now=None: True          # a front agent whose next turn can be handed a held line: the reply then says why it was held
try:
    for label, text in (("an unmarked message", "the fixture build is green"), ("a mark below the first line", f"the fixture build is green\n[for Pat] {PHRASE}"),
                        ("a marked message with no item", "[for Pat] the fixture build is green")):
        ok, reply, sent = tool(MEMBER, "message", to="home-sparrow-main", text=text, sender=SAM)
        check(f"member: {label}: the reply names no agent that is not on the board's list", BUILDER not in reply and not any(BUILDER in json.dumps(x) for x in sent), (ok, reply, sent))
        status, out = code("sambox", "message", to="home-sparrow-main", text=text, sender="sam-laptop")
        check(f"member's machine: {label}: nor does the reply", BUILDER not in json.dumps(out), (status, out))
finally:
    _scope.own_names, _held.can_fetch = every_name, fetches

# ---------------------------------------------------------------- a cloud session id stays with the machine that named it first
from stackshot.service import agent_keys as _agent_keys
registry = (T / "sala/a/session-registry.json").read_text()
listed = json.loads(registry)
listed["sessions"][uid(1102)] = row("sam-helper", uid(1102))      # the member's listed agent, which the registry then names
(T / "sala/a/session-registry.json").write_text(json.dumps(listed))
sr.reset()
try:
    CSE, CSE_MINE = "cse_" + "1b" * 12, "cse_" + "2c" * 12
    status, out = code("plainbox", "register", uuid=OWN[BUILDER], name=BUILDER, bridge=CSE)
    check("a cloud id reads as the session that named it", status == 200 and _agent_keys._names_of_id(CSE) == [BUILDER], (status, out, _agent_keys._names_of_id(CSE)))
    status, out = code("sambox", "register", uuid=uid(1102), name="sam-helper", bridge=CSE)
    check("member's machine: a report naming another machine's cloud id is taken", status == 200, (status, out))
    check("member's machine: and the cloud id still reads as the first session", _agent_keys._names_of_id(CSE) == [BUILDER] and _reports.bridged(CSE) == [OWN[BUILDER]], (_agent_keys._names_of_id(CSE), _reports.bridged(CSE)))
    polled("sambox", [{"uuid": uid(1103), "name": "sam-more", "bridge": CSE.replace("cse_", "session_")}])
    check("member's machine: a poll does not move it either", _reports.bridged(CSE) == [OWN[BUILDER]] and uid(1103) in _reports.sessions_on("sambox"), _reports.bridged(CSE))
    status, out = code("sambox", "register", uuid=uid(1105), name="sam-work", bridge=CSE_MINE)
    status, out = code("sambox", "register", uuid=uid(1106), name="sam-work", bridge=CSE_MINE)
    check("member's machine: its own cloud id is recorded on each of its sessions", sorted(_reports.bridged(CSE_MINE)) == [uid(1105), uid(1106)], (status, out, _reports.bridged(CSE_MINE)))
    CSE_LATE = "cse_" + "3d" * 12
    status, out = code("sambox", "register", uuid=uid(1102), name="sam-helper", bridge=CSE_LATE)
    status, out = code("plainbox", "register", uuid=OWN[NOTES], name=NOTES, bridge=CSE_LATE)
    check("a cloud id a member's machine reported first goes to the token with no member that names it", status == 200 and _reports.bridged(CSE_LATE) == [OWN[NOTES]] and _agent_keys._names_of_id(CSE_LATE) == [NOTES],
          (status, out, _reports.bridged(CSE_LATE), _agent_keys._names_of_id(CSE_LATE)))
finally:
    (T / "sala/a/session-registry.json").write_text(registry)
    sr.reset()

# ---------------------------------------------------------------- a member's machine's word of a new id yields to one that is no member's
EARLY, FIRST = uid(1110), uid(1111)
status, out = code("sambox", "register", uuid=EARLY, name="sam-early")
check("member's machine: a new session is registered", status == 200, (status, out))
status, out = code("plainbox", "register", uuid=EARLY, name="fixture-late")
check("a token with no member registers an id a member's machine reported before it", status == 200 and EARLY in _reports.sessions_on("plainbox") and EARLY not in _reports.sessions_on("sambox"), (status, out))
check("and the record carries nothing of the member's report", _reports.sessions_on("plainbox").get(EARLY, {}).get("name") == "fixture-late" and not _reports.sessions_on("plainbox").get(EARLY, {}).get("previous_name"),
      _reports.sessions_on("plainbox").get(EARLY))
status, out = code("sambox", "register", uuid=EARLY, name="sam-early")
check("member's machine: and it does not take the id back", status == 403 and EARLY not in _reports.sessions_on("sambox"), (status, out))
status, out = code("plainbox", "register", uuid=FIRST, name="fixture-first")
status, out = code("sambox", "register", uuid=FIRST, name="sam-second")
check("member's machine: an id another machine reported stays there", status == 403 and FIRST in _reports.sessions_on("plainbox"), (status, out))


# ---------------------------------------------------------------- a catch id counts for the machine that sent it
def noted(machine, cid, pane):
    return code(machine, "catch", hook="fixture-watch", id=cid, t=SEEN, pane=pane, kind="message", sender="")


for first, pane, second, other in (("sambox", "sam-laptop", "plainbox", BUILDER), ("sambox", "sam-laptop", "sambox2", "sam-helper")):
    cid = f"early-{second}"
    status, out = noted(first, cid, pane)
    check(f"{first}: a catch is recorded", status == 200 and out.get("duplicate") is False, (status, out))
    status, out = noted(second, cid, other)
    check(f"{second}: a catch with an id a member's machine sent before it is recorded", status == 200 and out.get("duplicate") is False, (status, out))
    for machine, p in ((first, pane), (second, other)):
        status, out = noted(machine, cid, p)
        check(f"{machine}: its own replay is written once", status == 200 and out.get("duplicate") is True, (status, out))
status, out = noted("plainbox", "plain-first", BUILDER)
status, out = noted("sambox", "plain-first", "sam-laptop")
check("member's machine: an id already recorded by another machine is a duplicate, as before", status == 200 and out.get("duplicate") is True, (status, out))


# ---------------------------------------------------------------- a member's machine closes and changes the rows it opened
def open_rows(key, value):
    return [x for x in marked(key, value) if x.get("status") == "open"]


gap = {"timer": "other-box.timer", "code": "no-lane"}
status, out = code("plainbox", "job-gap", action="open", repo="example-org/example-repo", sender="nightly-script", **gap)
check("a token with no member files a job gap", status == 200 and len(open_rows("job_gap", "other-box.timer: no-lane")) == 1, (status, out))
status, out = code("sambox", "job-gap", action="clear", sender="sala-unit-gaps", **gap)
check("member's machine: it closes no job gap another machine opened", status == 200 and not out.get("cleared") and len(open_rows("job_gap", "other-box.timer: no-lane")) == 1, (status, out))
status, out = code("plainbox", "job-gap", action="clear", sender="nightly-script", **gap)
check("a token with no member closes it", status == 200 and len(out.get("cleared") or []) == 1, (status, out))
status, out = code("sambox", "job-gap", action="open", repo="example-org/example-repo", sender="sala-unit-gaps", **gap)
status, out = code("plainbox", "job-gap", action="clear", sender="nightly-script", **gap)
check("a token with no member closes a member's machine's job gap, as before", status == 200 and len(out.get("cleared") or []) == 1, (status, out))

HELD_ROW = "quiet-pane"
status, out = code("plainbox", "terminal-prompt", action="open", session=HELD_ROW, sender="nightly-script", question="ship it?")
before = [x["metadata"].get("next") for x in open_rows("terminal_prompt", HELD_ROW)]
check("a token with no member files a prompt for a pane", status == 200 and len(before) == 1, (status, out, before))
status, out = code("sambox", "register", uuid=uid(1120), name=HELD_ROW)
status, out = code("sambox", "terminal-prompt", action="open", session=HELD_ROW, sender="sala-stuck", question="scrap it?")
after = [x["metadata"].get("next") for x in open_rows("terminal_prompt", HELD_ROW)]
check("member's machine: it does not change the question of a prompt another machine opened", status == 409 and after == before, (status, out, before, after))
status, out = code("sambox", "terminal-prompt", action="clear", session=HELD_ROW, sender="sala-stuck")
check("member's machine: nor close it", status == 200 and not out.get("cleared") and len(open_rows("terminal_prompt", HELD_ROW)) == 1, (status, out))
status, out = code("plainbox", "terminal-prompt", action="clear", session=HELD_ROW, sender="nightly-script")
check("a token with no member closes its own prompt", status == 200 and len(out.get("cleared") or []) == 1, (status, out))
status, out = code("sambox", "terminal-prompt", action="open", session="sam-laptop", sender="sala-stuck", question="go on?")
status, out = code("sambox", "terminal-prompt", action="open", session="sam-laptop", sender="sala-stuck", question="go on now?")
check("member's machine: it changes the question of its own prompt", status == 200 and out.get("repeat") is True and "go on now?" in json.dumps(open_rows("terminal_prompt", "sam-laptop")), (status, out))
status, out = code("plainbox", "terminal-prompt", action="clear", session="sam-laptop", sender="nightly-script")
check("a token with no member closes a member's machine's prompt, as before", status == 200 and len(out.get("cleared") or []) == 1, (status, out))

# ---------------------------------------------------------------- what a write acts on is the member's machine's own
from stackshot.service import released_live as _rlive


def meta(i):
    return json.loads((T / f"store/a/{i}.json").read_text())["metadata"]


def whole():
    return {f.name: f.read_text() for f in (T / "store/a").glob("*.json")}


def status_of(i):
    return json.loads((T / f"store/a/{i}.json").read_text())["status"]


MINE_STEP = "sam-laptop: do the thing"
item(1201, mover=BUILDER)
item(1202, mover="sam-laptop", next=MINE_STEP)
before = whole()
for apply in (True, False):
    status, out = code("sambox", "repoint", **{"from": BUILDER, "to": NOTES, "apply": apply})
    check(f"member's machine: no repoint from a session that is not its own (apply={apply})", status == 403 and whole() == before, (status, out))
status, out = code("sambox", "repoint", **{"from": "sam-laptop", "to": NOTES, "apply": True})
check("member's machine: repoints its own session neither", status == 403 and whole() == before, (status, out, meta(1202)))
status, out = code("plainbox", "repoint", **{"from": BUILDER, "to": NOTES, "apply": True})
check("a token with no member repoints any session, as before", status == 200 and meta(1201).get("mover") != BUILDER, (status, out, meta(1201)))

PR = "https://github.com/example-org/example-repo/pull/41"
item(1203, mover=BUILDER)
item(1204, mover="sam-laptop", next=MINE_STEP)
item(1205, mover="sam-laptop", next=MINE_STEP)
item(1206, mover=BUILDER)
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": PR, "items": ["a1205", "a1206"], "added": 1, "by": "t"}]}))
status, out = code("sambox", "recycle-due", item="a1203")
check("member's machine: no recycle is marked for another session's item", status == 400 and not meta(1203).get("recycle"), (status, out))
status, out = code("sambox", "recycle-due", pr=PR)
check("member's machine: a pull request that reaches another session's item marks none", status == 400 and not meta(1205).get("recycle") and not meta(1206).get("recycle"), (status, out))
status, out = code("sambox", "recycle-due", item="a1204")
check("member's machine: marks a recycle for its own session's item", status == 200 and meta(1204).get("recycle"), (status, out))
status, out = code("plainbox", "recycle-due", pr=PR)
check("a token with no member marks any session's item, as before", status == 200 and meta(1205).get("recycle") and meta(1206).get("recycle"), (status, out))

# a real merge in a checkout of its own, recorded as last-good
genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(*a):
    return _orig_run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=T / "released", env=genv, capture_output=True, text=True, check=True).stdout.strip()


(T / "released").mkdir()
git("init", "-q", "-b", "main"); git("commit", "-q", "--allow-empty", "-m", "base")
git("checkout", "-qb", "topic"); git("commit", "-q", "--allow-empty", "-m", "change")
git("checkout", "-q", "main"); git("merge", "-q", "--no-ff", "-m", "Merge pull request #41 from example-org/topic", "topic")
MERGE = git("rev-parse", "HEAD")
(T / "state/releases").mkdir(parents=True, exist_ok=True)
(T / "state/releases/last-good").write_text(MERGE + "\n")
_rlive._OWN_REPO[:], _rlive.HERE = ["example-org/example-repo"], T / "released"
item(1207, mover=BUILDER, next=f"{BUILDER}: release PR #41")
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": PR, "items": ["a1207"], "added": 1, "by": "t"}]}))
before = whole()
for verb, body in (("released", {"pr": PR, "sha": MERGE}), ("released", {"pr": PR, "sha": MERGE, "checked": MERGE}), ("sweep-released", {})):
    status, out = code("sambox", verb, **body)
    check(f"member's machine: {verb} {sorted(body)} is refused", status == 403 and whole() == before, (status, out))
status, out = code("plainbox", "released", pr=PR, sha=MERGE)
check("a token with no member settles a release, as before", status == 200 and status_of(1207) == "completed", (status, out))

_cfg.CFG.setdefault("audit", {})["orphan_handover"] = "apply"
for i in range(1300, 1400):      # a few orphans among many whole items: a board where most read as orphaned is left alone
    item(i, mover=BUILDER)
item(1208, mover=uid(1208))      # its mover is a session that is gone
before = whole()
status, out = code("sambox", "orphan-handover", apply=True)
check("member's machine: an orphan hand-over is not applied", status == 403 and whole() == before, (status, out))
status, out = code("sambox", "orphan-handover")
check("member's machine: the dry run answers as before", status == 200 and not out.get("applied") and whole() == before, (status, out))
status, out = code("plainbox", "orphan-handover", apply=True)
check("a token with no member applies the hand-over, as before", status == 200 and out.get("applied") and meta(1208).get("mover") != uid(1208), (status, out))

# ---------------------------------------------------------------- an agent's name stays with the member it belongs to
from stackshot.projects import project_verbs as _verbs


def drained(claim, name):
    return post("sambox", "drain", uuid=claim, name=name)[1].get("deliveries", [])


def takes_nothing(label, name, claim, line_to):
    """Every way a member's machine reports the session (`claim`, `name`): none hands it what waits for `line_to`."""
    got, waits = lines_for(line_to, lambda: drained(claim, name))
    check(f"member's machine: a drain {label} takes nothing", not got and waits, got)
    status, out = code("sambox", "register", uuid=claim, name=name)
    got, waits = lines_for(line_to, lambda: drained(claim, name))
    check(f"member's machine: registering {label} is refused and takes nothing", status == 403 and not got and waits, (status, out, got))
    got, waits = lines_for(line_to, lambda: polled("sambox", [{"uuid": claim, "name": name}]))
    check(f"member's machine: a poll {label} takes nothing", not got and waits, got)


IDLE, STILL = "home-sparrow-idle", "home-sparrow-still"      # agents of the board that run nowhere, listed by no member's machine
for name in (IDLE, STILL):
    status, out = register("plainbox", name, OWN["home-sparrow-main"])
    check(f"a token with no member lists {name}, and the entry names no member", status == 200 and agent_row(name) is not None and "member" not in agent_row(name), (status, out, agent_row(name)))
for n, (label, name) in enumerate((("under an idle agent's name", IDLE), ("under that name in capitals", IDLE.upper()))):
    takes_nothing(label, name, uid(1200 + n), IDLE)
    ok, text, sent = direct("machine:sambox", BUILDER, sender=name)
    check(f"member's machine: sends nothing {label}", not ok and not sent, (text, sent))
belongs("home-sparrow-main", SAM)
status, out = register("sambox", IDLE, OWN["home-sparrow-main"])
check("member's machine: it does not list an agent that is not theirs, the same listing or not", status == 409 and "member" not in agent_row(IDLE), (status, out, agent_row(IDLE)))
belongs("home-sparrow-main", "")

# an idle agent the registry holds and no heartbeat: its transcript id is no more theirs than its name
registry = (T / "sala/a/session-registry.json").read_text()
listed = json.loads(registry)
listed["sessions"][uid(1210)] = row(STILL, uid(1210))
(T / "sala/a/session-registry.json").write_text(json.dumps(listed))
sr.reset()
takes_nothing("with an idle agent's transcript id", "sam-free", uid(1210), STILL)
takes_nothing("with that id and no name", "", uid(1210), STILL)
(T / "sala/a/session-registry.json").write_text(registry)
sr.reset()

# a member's own new project and its first agent, before their machine has reported that agent
status, out = code("sambox", "project", name="home-wren", scope="work", sender=MINE)
check("member's machine: makes a project under its own session", status == 200, (status, out))
WREN = (out.get("project") or {}).get("id", "")
status, out = code("sambox", "project-agent", project=WREN, name="home-wren-main", role="main", front=True, mandate="talks to Sam", sender=MINE)
check("member's machine: lists the first agent of that project", status == 200, (status, out))
check("member's machine: the entry names the member", (agent_row("home-wren-main") or {}).get("member") == SAM, agent_row("home-wren-main"))
got, waits = lines_for("home-wren-main", lambda: drained(uid(1220), "home-wren-main"))
check("member's machine: a session of its own under that agent's name takes its lines", len(got) == 1, got)
status, out = code("sambox", "register", uuid=uid(1220), name="home-wren-lead")
check("member's machine: a rename of that session is followed, and the entry still names the member", status == 200 and agent_row("home-wren-main") is None
      and (agent_row("home-wren-lead") or {}).get("member") == SAM, (status, out, agent_row("home-wren-main"), agent_row("home-wren-lead")))
ok, text, _sent = outcome(lambda: _verbs.agent_move(WREN, "home-wren-lead", "projects/alpha", by="cli"))
check("a move to another project keeps whose the agent is", ok and (agent_row("home-wren-lead") or {}).get("member") == SAM, (text, agent_row("home-wren-lead")))

# a name a member's session held before an agent took it: renaming the session moves no one else's entry
for n, path in enumerate(("register", "poll")):
    early, moved_to, claim = f"home-sparrow-later{n}", f"sam-moved{n}", uid(1230 + n)
    status, out = code("sambox", "register", uuid=claim, name=early)
    check(f"member's machine: a name no record holds is registered ({path})", status == 200, (status, out))
    status, out = register("plainbox", early, OWN["home-sparrow-main"])
    got, waits = lines_for(early, lambda: drained(claim, early))
    check(f"member's machine: once an agent of that name is listed, the session takes nothing under it ({path})", status == 200 and not got and waits, (status, out, got))
    if path == "register":
        code("sambox", "register", uuid=claim, name=moved_to)
    else:
        polled("sambox", [{"uuid": claim, "name": moved_to}])
    check(f"member's machine: its rename by {path} leaves that agent's entry as it is", agent_row(early) is not None and agent_row(moved_to) is None, (agent_row(early), agent_row(moved_to)))

# a record that cannot be read says whose no name is
record = (T / "store/project-record.json").read_text()
(T / "store/project-record.json").write_text("{torn")
got, waits = lines_for("sam-laptop", lambda: drained(MINE, "sam-laptop"))
check("the record unread: a member's machine takes nothing", not got and waits, got)
(T / "store/project-record.json").write_text(record)

# on a personal board the one member is its owner, and an agent that names no member is theirs
_cfg.CFG.instance = {"members": [{"name": "Pat Example", "emails": [OWNER]}]}
kept, board = _cfg.CFG["members"], _cfg.CFG.get("board")
_cfg.CFG["members"] = [m for m in kept if m["name"] == SAM]
_cfg.CFG["board"] = {**(board or {}), "kind": "personal"}
try:
    got, waits = lines_for(IDLE, lambda: drained(uid(1240), IDLE))
    check("a personal board's member, held as no admin of the instance: their idle agent's lines reach their machine", _scope.restricted("machine:sambox") and len(got) == 1, got)
finally:
    _cfg.CFG["members"], _cfg.CFG["board"], _cfg.CFG.instance = kept, board, None


# ---------------------------------------------------------------- the fleet's scripts' writes are not a member's machine's, and its job alerts are its own host's
def everything():
    return {str(f): f.read_text() for f in (T / "store").glob("?/*.json")}


def refused(label, verb, needle, **body):
    before = everything()
    status, out = code("sambox", verb, **body)
    check(f"member's machine: {label} is refused and writes nothing", status == 403 and needle in str(out.get("error") if isinstance(out, dict) else out) and everything() == before, (status, str(out)[:300]))


FLEET = "whole fleet's"
NOW = time.time()
_cfg.CFG.setdefault("stale_waits", {})["mode"] = "close"
_cfg.CFG.setdefault("job_alert", {})["grace_minutes"] = 0      # a failure opens its item at once
item(1500, mover=BUILDER, hold=True)
item(1501, mover=BUILDER, hold=True)
verdict = {"item": "a1500", "reason": "the fixture work is done", "quote": "the fixture line", "first_at": NOW - 13 * 3600, "second_at": NOW, "sender": "stale-waits"}
synced = {"action": "open", "marker": "fixture:fleet-sync", "project": "alpha", "subject": "[home] the fixture condition is handled", "description": "- Goal: the fixture thing is done", "step": "Look at it", "mover": "Pat Example", "then": NOTES, "sender": "nightly-script"}
status, out = code("plainbox", "item-sync", **synced)
check("a token with no member opens a script's item", status == 200, (status, out))

refused("sweep-step-proof", "sweep-step-proof", FLEET)
refused("a dry sweep-step-proof", "sweep-step-proof", FLEET, dry_run=True)
refused("backfill-contact with apply", "backfill-contact", FLEET, apply=True)
refused("backfill-contact's dry run, which lists every item", "backfill-contact", FLEET)
refused("page-debt", "page-debt", FLEET, run="2027-01-04-090000")
refused("decision-canvas with apply", "decision-canvas", FLEET, apply=True)
refused("stale-wait-close under an own sender", "stale-wait-close", FLEET, **{**verdict, "sender": "sam-laptop"})
refused("cap-words", "cap-words", FLEET, item="a1501", basis="2027-01-20: the fixture release", sender="sam-laptop")
refused("canvas-import", "canvas-import", FLEET, number=1500, version=1, data={})
refused("rewriting a script's item", "item-sync", FLEET, action="refresh", marker="fixture:fleet-sync", description="- Goal: something else", sender="sam-laptop")
refused("closing a script's item", "item-sync", FLEET, action="close", marker="fixture:fleet-sync", reason="the condition is gone", sender="sam-laptop")

for box in ("plainbox", "patbox"):
    for verb, body in (("sweep-step-proof", {"dry_run": True}), ("backfill-contact", {}), ("page-debt", {"run": "2027-01-04-090000"}), ("decision-canvas", {})):
        status, out = code(box, verb, **body)
        check(f"{box}: {verb} answers as before", status == 200, (status, str(out)[:300]))
status, out = code("patbox", "stale-wait-close", **verdict)
check("an admin's token closes a defunct wait, as before", status == 200 and out.get("closed"), (status, out))
status, out = code("plainbox", "item-sync", action="close", marker="fixture:fleet-sync", reason="the condition is gone", sender="nightly-script")
check("a token with no member closes its script's item, as before", status == 200, (status, out))

FAILED = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 120))
RECOVERED = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 60))
status, out = code("plainbox", "job-failed", unit="fixture.service", host="plainbox", time=FAILED, project="alpha")
check("a token with no member files a job alert", status == 200 and out.get("action") == "opened", (status, out))
ELSEWHERE = "host = the machine of this token"
refused("a job-ok for another host", "job-ok", ELSEWHERE, unit="fixture.service", host="plainbox", time=RECOVERED)
refused("a job-failed for another host", "job-failed", ELSEWHERE, unit="fixture.service", host="plainbox", time=RECOVERED, project="alpha")
refused("a job-failed naming no host", "job-failed", ELSEWHERE, unit="fixture.service", time=RECOVERED, project="alpha")
status, out = code("sambox", "job-failed", unit="own.service", host="SamBox.lan", time=FAILED, project="alpha")
check("member's machine: it files a job alert of its own host, however the host name is written", status == 200 and out.get("action") == "opened", (status, out))
status, out = code("sambox", "job-ok", unit="own.service", host="SamBox.lan", time=RECOVERED)
check("member's machine: and closes it", status == 200 and bool(out.get("closed")), (status, out))
status, out = code("patbox", "job-ok", unit="fixture.service", host="plainbox", time=RECOVERED)
check("an admin's token closes another host's job alert, as before", status == 200 and bool(out.get("closed")), (status, out))

# ---------------------------------------------------------------- what a member's machine reports ends only the waits of its own sessions
AHEAD = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()


def waits_on(i, mover, event):
    item(i, mover=mover, next=f"{mover}: do the thing", needs=[], wait_kind="event", wait_event=event, ask_by=AHEAD)


def waits_on_list(i, mover):
    item(i, mover=mover, next=f"{mover}: do the thing", needs=[], wait_kind="list", wait_mode="any", until=AHEAD, waits=[{"kind": "event", "event": "job_ok fixture-x"}, {"kind": "event", "event": "recycle"}])


def waiting(i):
    return bool(meta(i).get("wait_kind"))


def states(*ids):
    return {i: waiting(i) for i in ids}


for i, mover, phrase in ((1601, BUILDER, "job_ok fixture-x"), (1602, "sam-laptop", "job_ok fixture-x"), (1603, BUILDER, "recycle"), (1604, "sam-laptop", "recycle"),
                         (1605, BUILDER, "fleet_op any"), (1606, BUILDER, "recycle sambox"), (1607, "sam-laptop", "fleet_op lane")):
    waits_on(i, mover, phrase)
waits_on_list(1608, BUILDER)
waits_on_list(1609, "sam-laptop")
status, out = code("sambox", "job-ok", unit="fixture-x", host="sambox", time=RECOVERED)
check("member's machine: its job-ok ends no other session's wait", status == 200 and waiting(1601) and waiting(1608), (status, out, states(1601, 1608)))
check("member's machine: its job-ok ends its own session's wait", not waiting(1602) and not waiting(1609), states(1602, 1609))
waits_on_list(1609, "sam-laptop")
status, out = code("sambox", "event", kind="recycle", text="FIXTURE-WORDS", result="FIXTURE-RESULT")
check("member's machine: an event carries none of its free words", status == 200 and "FIXTURE" not in json.dumps(out), out)
check("member's machine: its recycle report ends no other session's wait", status == 200 and waiting(1603) and waiting(1608), (status, out, states(1603, 1608)))
check("member's machine: its recycle report ends its own session's wait", not waiting(1604) and not waiting(1609), states(1604, 1609))
check("member's machine: its recycle report ends a wait that names this machine", not waiting(1606), states(1606))
status, out = code("sambox", "event", kind="fleet_op", verb="lane")
check("member's machine: its fleet op report ends no other session's wait", status == 200 and waiting(1605), (status, out, states(1605)))
check("member's machine: its fleet op report ends its own session's wait", not waiting(1607), states(1607))
waits_on(1610, BUILDER, "fleet_op recycle")
waits_on(1611, "sam-laptop", "fleet_op recycle")
status, out = code("sambox", "recycled", kind="recycle")
check("member's machine: its end-of-recycle report ends no other session's wait", status == 200 and waiting(1603) and waiting(1605) and waiting(1610), (status, out, states(1603, 1605, 1610)))
check("member's machine: its end-of-recycle report ends its own session's wait", not waiting(1611), states(1611))
status, out = code("plainbox", "job-ok", unit="fixture-x", host="plainbox", time=RECOVERED)
check("a token with no member ends any session's job wait, as before", status == 200 and not waiting(1601), (status, out, states(1601)))
status, out = code("patbox", "event", kind="recycle")
check("an admin's token ends any session's recycle wait, as before", status == 200 and not waiting(1603) and not waiting(1608), (status, out, states(1603, 1608)))
status, out = code("plainbox", "recycled", kind="recycle")
check("a token with no member ends any session's fleet op wait, as before", status == 200 and not waiting(1605) and not waiting(1610), (status, out, states(1605, 1610)))

# ---------------------------------------------------------------- a name an open item holds is not a member's machine's to take
HELD_BY = {"mover": {"mover": "gone-mover", "next": "gone-mover: do the thing"}, "then": {"mover": BUILDER, "then": "gone-then"},
           "needs": {"mover": BUILDER, "needs": ["gone-needs"]}, "observers": {"mover": BUILDER, "observers": ["gone-observers"]},
           "tell him": {"mover": BUILDER, "tell_him": ["gone-tell"]}, "next step": {"mover": BUILDER, "next": "gone-next: do the thing"}}
TAKEN = {"mover": "gone-mover", "then": "gone-then", "needs": "gone-needs", "observers": "gone-observers", "tell him": "gone-tell", "next step": "gone-next"}
for n, (field, held) in enumerate(HELD_BY.items()):
    item(1620 + n, **held)
for n, (field, name) in enumerate(TAKEN.items()):
    claim, before = uid(1620 + n), whole()
    status, out = code("sambox", "register", uuid=claim, name=name)
    check(f"member's machine: registering a name an open item holds ({field}) is refused", status == 403, (status, out))
    status, out = code("sambox", "repoint", **{"from": name, "to": NOTES, "apply": True})
    check(f"member's machine: and nothing is repointed from it ({field})", status == 403 and whole() == before, (status, out))
    polled("sambox", [{"uuid": uid(1640 + n), "name": name.upper()}])
    status, out = code("sambox", "repoint", **{"from": name.upper(), "to": NOTES, "apply": True})
    check(f"member's machine: nor after a poll reports that name ({field})", status == 403 and whole() == before, (status, out))
item(1630, mover=uid(1630))
status, out = code("sambox", "register", uuid=uid(1630), name="sam-fresh")
check("member's machine: registering a transcript id an open item holds is refused", status == 403, (status, out))
status, out = code("sambox", "register", uuid=MINE, name="sam-laptop")
check("member's machine: its own session's name, which items hold, is registered again", status == 200, (status, out))
item(1631, mover="sam-helper")
status, out = code("sambox", "register", uuid=uid(1631), name="sam-helper")
check("member's machine: the name of an agent listed as the member's is registered, whatever items hold it", status == 200, (status, out))
item(1632, mover="gone-closed", next="gone-closed: do the thing")
(T / "store/a/1632.json").write_text((T / "store/a/1632.json").read_text().replace('"status": "open"', '"status": "completed"'))
status, out = code("sambox", "register", uuid=uid(1632), name="gone-closed")
check("member's machine: a name only a closed item holds is registered", status == 200, (status, out))
status, out = code("plainbox", "register", uuid=uid(1633), name="gone-mover")
check("a token with no member registers a name an open item holds, as before", status == 200, (status, out))

# ---------------------------------------------------------------- a held name is not taken by listing it as an agent first
def made(name, sender=MINE):
    """A project the member's machine makes under `sender` -> its id."""
    status, out = code("sambox", "project", name=name, scope="work", sender=sender)
    check(f"member's machine: makes the project {name}", status == 200, (status, out))
    return (out.get("project") or {}).get("id", "")


def first_agent(machine, project, name, sender=MINE):
    return code(machine, "project-agent", project=project, name=name, role="main", front=True, mandate="talks to Sam", sender=sender)


item(1650, mover="home-robin-main", next="home-robin-main: do the thing")
ROBIN = made("home-robin")
status, out = first_agent("sambox", ROBIN, "home-robin-main")
check("member's machine: a name an open item holds is not listed as an agent of its own new project", status == 409 and agent_row("home-robin-main") is None, (status, out, agent_row("home-robin-main")))
status, out = code("sambox", "register", uuid=uid(1650), name="home-robin-main")
check("member's machine: and it is not registered after that", status == 403, (status, out))
LARK = made("home-lark")
status, out = code("sambox", "register", uuid=uid(1651), name="home-lark-main")
item(1651, mover="home-lark-main", next="home-lark-main: do the thing")
status, out = first_agent("sambox", LARK, "home-lark-main")
check("member's machine: a held name its own session record gives it is listed", status == 200 and (agent_row("home-lark-main") or {}).get("member") == SAM, (status, out))
status, out = first_agent("sambox", LARK, "home-lark-main")
check("member's machine: listing its own listed agent again changes nothing", status == 200, (status, out))
item(1652, mover="home-sparrow-wanted", next="home-sparrow-wanted: do the thing")
status, out = register("plainbox", "home-sparrow-wanted", OWN["home-sparrow-main"])
check("a token with no member lists a name an open item holds, as before", status == 200, (status, out))

# ---------------------------------------------------------------- no creator of an item makes a held name the member's: it is a string their machine can report
CREATOR = "cse_" + "3d" * 12
for n, (creator, gull) in enumerate(((CREATOR, "home-gull"), ("sala-stuck", "home-skua"), (uid(1699), "home-shag"))):
    project = made(gull)
    item(1680 + n, owner=creator, mover=f"{gull}-main", next=f"{gull}-main: do the thing")
    kept = {"uuid": creator} if creator == uid(1699) else {"uuid": uid(1690 + n), "name": creator}
    status, out = code("sambox", "register", **kept)
    status, out = first_agent("sambox", project, f"{gull}-main")
    check(f"member's machine: a session reported as an item's creator ({creator[:10]}) does not get the name that item holds", status == 409 and agent_row(f"{gull}-main") is None, (status, out))

# ---------------------------------------------------------------- their own item's planned name too: taken off it, listed, named again
FINCH = made("home-linnet")
item(1653, owner="sam-helper", mover="home-linnet-main", next="home-linnet-main: do the thing")
status, out = first_agent("sambox", FINCH, "home-linnet-main")
check("member's machine: a name their own item holds is not listed, and the refusal says the way", status == 409 and "take the name off" in str(out) and agent_row("home-linnet-main") is None, (status, out))
ok, text, _sent = tool(MEMBER, "update", item_id="a1653", sender="sam-helper", mover=BUILDER, dropped=[1], next=[f"{BUILDER}: do the thing"])
check("member: takes the name off their item", ok and "home-linnet-main" not in json.dumps({k: v for k, v in meta(1653).items() if k in ("mover", "then", "needs", "observers", "tell_him", "contact")})
      and not any(x.startswith("home-linnet-main:") for x in str(meta(1653).get("next")).split("\n")), (ok, text, meta(1653)))      # the owner's OK line quotes the step it asks to remove
status, out = first_agent("sambox", FINCH, "home-linnet-main")
check("member's machine: then lists the agent", status == 200 and (agent_row("home-linnet-main") or {}).get("member") == SAM, (status, out))
status, out = code("sambox", "register", uuid=uid(1653), name="home-linnet-main")
check("member's machine: runs the agent it listed", status == 200, (status, out))
polled("sambox", [{"uuid": uid(1653), "name": "home-linnet-main"}])
ok, text, _sent = tool(MEMBER, "update", item_id="a1653", sender="sam-helper", next=[f"{BUILDER}: do the thing", "home-linnet-main: do the other thing"])
check("member: and names it in a step of the item again", ok and "home-linnet-main: do the other thing" in str(meta(1653).get("next")), (ok, text, meta(1653)))

# ---------------------------------------------------------------- a renamed session still ends the waits stored under the name it had
status, out = code("sambox", "register", uuid=uid(1660), name="sam-desk")
check("member's machine: registers the session that is renamed below", status == 200, (status, out))
waits_on(1660, "sam-desk", "job_ok fixture-y")
waits_on(1661, "sam-desk", "recycle")
status, out = code("sambox", "register", uuid=uid(1660), name="sam-desk-two")
check("member's machine: renames it", status == 200 and named(uid(1660)) == "sam-desk-two", (status, out))
status, out = code("sambox", "job-ok", unit="fixture-y", host="sambox", time=RECOVERED)
check("member's machine: its job-ok ends the wait held under the name it had", status == 200 and not waiting(1660), (status, out, states(1660)))
status, out = code("sambox", "event", kind="recycle")
check("member's machine: and its recycle report the recycle wait", status == 200 and not waiting(1661), (status, out, states(1661)))
status, out = code("sambox", "register", uuid=uid(1663), name="sam-bench")
waits_on(1662, "sam-bench", "recycle")
status, out = code("sambox", "register", uuid=uid(1663), name="sam-bench-two")
status, out = code("plainbox", "register", uuid=uid(1664), name="sam-bench")
status, out = code("sambox", "event", kind="recycle")
check("member's machine: a former name another machine's session goes by now ends none of its waits", status == 200 and waiting(1662), (status, out, states(1662)))

# ---------------------------------------------------------------- a poll of refused names reads the items once
reads = []
_listing = _scope._item_files
_scope._item_files = lambda: (reads.append(1), _listing())[1]
try:
    wanted = ["gone-then", "gone-needs", "gone-observers", "gone-tell", "gone-next"] * 2
    got = _client_api._may_report("sambox", [{"uuid": uid(1670 + n), "name": name} for n, name in enumerate(wanted)])
finally:
    _scope._item_files = _listing
check("member's machine: ten refused names in one poll are all refused", got == [], got)
check("member's machine: and the items are read once for them", len(reads) == 1, len(reads))

# ---------------------------------------------------------------- a key pass approved for a member is held as their token is
import contextlib
import _form_pass
from stackshot.fleet import caller_keys as _keys
from stackshot.fleet import client as _client


def keys_approve(*args):
    """`client.py keys approve <args>` -> (its exit code, what it printed)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        return _client.main(["client", "keys", "approve", *args]), out.getvalue()


def key_of(label, member):
    """A live pass of a key labelled `label` that was approved before, then approved for `member`."""
    _tok, machine = _form_pass.issue(label)
    fp = machine.removeprefix("pass:")
    rc, said = keys_approve(fp[:16], "--member", member)
    check(f"keys approve --member records the member on an approved {label} key", rc == 0 and _keys.approved()[fp].get("member") == member, (rc, said))
    return machine


def pass_call(label, machine, verb, **body):
    before = (everything(), (T / "store/project-record.json").read_text())
    status, out = code(machine, verb, **body)
    check(f"member's key: {label} is refused and writes nothing", status == 403 and (everything(), (T / "store/project-record.json").read_text()) == before, (status, str(out)[:300]))


SAMFORM = key_of("sala", SAM)
SAMWEB = key_of("sala-web", SAM)
pass_call("a new agent on the board's project under the form's label", SAMFORM, "project-agent", project="projects/alpha", name="home-sparrow-passed", role="extra", front=False,
          mandate="does the extra fixture work", sender="sala-web")
pass_call("renaming the board's agent", SAMFORM, "project-agent-rename", project="projects/alpha", old="home-sparrow-main", new="home-sparrow-chief", sender="sala-web")
pass_call("retiring the board's agent", SAMFORM, "project-agent-retire", project="projects/alpha", name="home-sparrow-notes", sender="sala-web")
pass_call("moving the board's agent", SAMFORM, "project-agent-move", project="projects/alpha", name="home-sparrow-builder", to_project=WREN, sender="sala-web")
pass_call("asking who may sign in", SAMWEB, "may-sign-in", address=OWNER, door="relay", sender="sala-web")
pass_call("asking who may sign in under the member's name", SAMWEB, "may-sign-in", address=OWNER, door="relay", sender=SAM)
status, out = _client_api._client_foryou_seen(SAMFORM, {"id": "all", "sender": "sala-web"})
check("member's key: marking the For you list seen is refused", status == 403, (status, out))
SAMSALA = key_of("sala", SAM)
for sender in ("sala", SAM):
    pass_call(f"answering as the owner (sender {sender})", SAMSALA, "answer", key="1", choice="approve", ref="x", sender=sender)
    pass_call(f"vouching for typed words (sender {sender})", SAMSALA, "said-vouch", agent="home-sparrow-main", text=PHRASE, sender=sender)
PLOVER = made("home-plover", sender="sam-helper")
status, out = first_agent(key_of("sam-helper", SAM), PLOVER, "home-plover-main", sender="sam-helper")
check("member's key labelled as the member's own agent: lists the first agent of its own project, as their token does", status == 200 and (agent_row("home-plover-main") or {}).get("member") == SAM, (status, out))
import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
pub = base64.urlsafe_b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode().rstrip("=")
_state, fp, _entry = _keys.enroll(pub, "a member's form", "sala-web")
rc, said = keys_approve(fp[:16], "--member", SAM)
check("keys approve --member approves a waiting key for the member", rc == 0 and (_keys.approved().get(fp) or {}).get("member") == SAM and fp not in _keys.pending(), (rc, said))
_tok, PATFORM = _form_pass.issue("sala")
keys_approve(PATFORM.removeprefix("pass:")[:16], "--member", "Pat Example")
status, out = _client_api._client_foryou_seen(PATFORM, {"id": "all", "sender": "sala-web"})
check("an admin's key is not held, as before", status == 200, (status, out))

# ---------------------------------------------------------------- a member's key reads no saved colors, as their token reads none
from starlette.requests import Request
from stackshot.web.routes import ui_api as _ui_api


def colors(label, member):
    """(status) of listing the saved colors with the pass of a key labelled `label` approved for `member`."""
    tok, machine = _form_pass.issue(label)
    keys_approve(machine.removeprefix("pass:")[:16], "--member", member)
    scope = {"type": "http", "method": "GET", "path": "/client/colors/combos", "query_string": b"", "client": ("127.0.0.1", 1), "state": {},
             "headers": [(b"authorization", f"Bearer {tok}".encode())]}
    return asyncio.run(_ui_api._colors_machine(Request(scope), "list")).status_code


check("member's key: listing the saved colors is refused", colors("sala", SAM) == 403)
check("an admin's key lists the saved colors, as before", colors("sala", "Pat Example") == 200)

# ---------------------------------------------------------------- a sign-in address typed in capitals is that member's
SHOUT = key_of("sam-helper", MEMBER.upper())
check("member's key approved by an address in capitals: resolves to the member", getattr(_scope._token_person(SHOUT), "name", "") == SAM and _scope.restricted("machine:" + SHOUT))
SWIFT = made("home-swift", sender="sam-helper")
status, out = first_agent(SHOUT, SWIFT, "home-swift-main", sender="sam-helper")
check("... and lists the first agent of its own project", status == 200 and (agent_row("home-swift-main") or {}).get("member") == SAM, (status, out))

# ---------------------------------------------------------------- keys approve --member takes only a member some board knows
_tok, TYPO = _form_pass.issue("sala-web")
typo = TYPO.removeprefix("pass:")
rc, said = keys_approve(typo[:16], "--member", "Sma Example")
check("keys approve --member refuses a name no board knows, and records nothing", rc == 1 and "Sma Example" in said and "member" not in _keys.approved()[typo], (rc, said))
pub = base64.urlsafe_b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode().rstrip("=")
_state, fp, _entry = _keys.enroll(pub, "a mistyped form", "sala-web")
rc, said = keys_approve(fp[:16], "--member", "Sma Example")
check("... and a waiting key stays waiting", rc == 1 and fp in _keys.pending() and fp not in _keys.approved(), (rc, said))
rc, said = keys_approve(typo[:16], "--member", MEMBER)
check("keys approve --member takes a member's sign-in address", rc == 0 and _keys.approved()[typo].get("member") == MEMBER, (rc, said))
from stackshot.core import boards as _boards_core
other = _boards_core.boards_dir() / "other"
assert str(other).startswith(str(T)), other      # the isolated HOME's, never the box's own boards
(other / "store").mkdir(parents=True)
(other / "stackshot.toml").write_text(f'[paths]\nstore = "{other}/store"\nstate = "{other}/state"\n\n[[members]]\nname = "Robin Elsewhere"\n', encoding="utf-8")
rc, said = keys_approve(typo[:16], "--member", "Robin Elsewhere")
check("keys approve --member takes a member of another board of the instance", rc == 0 and _keys.approved()[typo].get("member") == "Robin Elsewhere", (rc, said))
shutil.rmtree(other)

# ---------------------------------------------------------------- a revoked member's key enrolls again as that member's
from stackshot.service import caller_pass as _caller_pass
from stackshot.service import store as _svcstore


def fresh_pub():
    return base64.urlsafe_b64encode(Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode().rstrip("=")


AGAIN = fresh_pub()
_state, fp, _entry = _keys.enroll(AGAIN, "a member's laptop", "sala-web")
keys_approve(fp[:16], "--member", SAM)
_keys.revoke(fp[:16])
state, _fp, entry = _keys.enroll(AGAIN, "the same laptop, later", "sala-web")
check("a revoked member's key enrolls again as that member's", state == "pending" and entry.get("member") == SAM, (state, entry))
check("... and `keys list` says whose it is", any(SAM in line for line in _keys.listing()), _keys.listing())
_was = _cfg.CFG.get("caller_keys")
_cfg.CFG["caller_keys"] = {**(_was or {}), "item_project": "projects/alpha"}
try:
    shown = _caller_pass._raise_item(_fp)
finally:
    _cfg.CFG["caller_keys"] = _was or {}
asked = _svcstore._load(_keys.pending()[_fp]["item_id"]) if shown else {}
check("on a board of several members the item that asks about a key is filed, as the owner's", bool(shown) and (asked.get("metadata") or {}).get("mover") == "Pat Example", (shown, asked))
_said = str(asked.get("description"))
check("... and it says approving records them", f"It was {SAM}'s" in _said and "trusted for nothing" in _said.casefold(), _said)
_keys.approve(fp)      # an approval that names no member keeps the recorded one
check("... and approved from its item it is held as that member's", (_keys.approved().get(fp) or {}).get("member") == SAM and _scope.restricted("machine:pass:" + fp), _keys.approved().get(fp))

members_file = T / "secrets/keys-members.json"
kept_text, BROKEN = members_file.read_text(), "not a list of keys {"
members_file.write_text(BROKEN)
out = io.StringIO()
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
    rc = _client.main(["client", "keys", "revoke", fp[:16]])
check("a member's key is revoked though the members file cannot be read, and the output says the member was not kept",
      rc == 0 and fp not in _keys.approved() and "could not be kept" in out.getvalue() and members_file.read_text() == BROKEN, (rc, out.getvalue()))
members_file.write_text(kept_text)

# ---------------------------------------------------------------- the item that asks about a key is the server's: Approve grants only what the server wrote on it
from stackshot.github import ghsync as _ghsync
from stackshot.service import answer as _answer_svc
from stackshot.service import writes as _writes

LUNCH = {"subject": "book the Friday team lunch", "description": "- Goal: the Friday team lunch is booked\n- It lives in the calendar\n- Done when the table is booked",
         "ask": "Decide: whether to book the Friday team lunch · Recommend: Approve · Stakes: a table for six · By: no date",
         "options": [{"label": "Approve", "line": "Book the table", "recommended": True}, {"label": "Reject", "line": "No lunch"}]}
_source = [0]
PAT_APPROVES = "Pat Example's machine"      # the owner's approving choice on a board of several members


def key_item(sender="sala-web"):
    """A key nobody has approved enrolls -> (its fingerprint, the id of the item that asks about it)."""
    _source[0] += 1
    _caller_pass.reset_limits()
    status, out = _caller_pass.enroll({"public_key": fresh_pub(), "label": "a laptop", "sender": sender}, f"192.0.2.{_source[0]}")
    assert status == 200 and out["item"], (status, out)
    return out["fingerprint"], _keys.pending()[out["fingerprint"]]["item_id"]


def file_of(gid): return T / f"store/{gid[0]}/{gid[1:]}.json"
def says(gid, choice, text="", by="Pat Example"): return _answer_svc._answer(gid, choice, text, "answer", by=by)
def open_about(fp): return [(g, it) for g, it in _caller_pass._open_items(fp)]


def changed_by_hand(gid, **fields):
    """The item's file changed under the server's feet, as a write path that skips the refusal would change it."""
    it = json.loads(file_of(gid).read_text())
    for k, v in fields.items():
        (it if k in ("subject", "description") else it["metadata"])[k] = v
    file_of(gid).write_text(json.dumps(it))


def asked_again(label, fp, gid):
    """Nothing is granted; the old item is closed and one new item asks, in the server's words, and its Approve counts."""
    now = open_about(fp)
    check(f"{label}: Approve grants nothing", fp not in _keys.approved() and fp in _keys.pending(), _keys.approved().get(fp))
    ok = len(now) == 1 and now[0][0] != gid and _keys.short(fp) in now[0][1]["subject"] and "decision" in now[0][1]["metadata"]["needs"] and _svcstore._load(gid)["status"] == "completed"
    check(f"{label}: the item is closed and a new one asks in the server's words", ok, [(g, it["subject"]) for g, it in now])
    if ok:
        says(now[0][0], PAT_APPROVES); _caller_pass._settle_waiting()
        check(f"{label}: ... whose Approve counts", fp in _keys.approved() and _svcstore._load(now[0][0])["status"] == "completed", _keys.pending().get(fp))
    if fp in _keys.pending() or fp in _keys.approved():
        _keys.revoke(fp)
    _caller_pass.settle()


_was = _cfg.CFG.get("caller_keys")
_cfg.CFG["caller_keys"] = {**(_was or {}), "item_project": "projects/alpha"}
try:
    # every session's write on the item is refused, and nothing of it is written
    for who, sender in ((MEMBER, SAM), ("agent:sam-helper", "sam-helper"), (OWNER, BUILDER)):
        fp, gid = key_item()
        before = file_of(gid).read_text()
        for label, args in (("reword it", ("update", {**LUNCH})), ("reword its question", ("update", {"ask": LUNCH["ask"], "options": LUNCH["options"]})), ("take its question off", ("update", {"clear_ask": True, "clear_options": True})),
                            ("hand it on", ("update", {"mover": sender})), ("add to its checklist", ("update", {"next": [f"{sender}: book the table"]})), ("close it", ("complete", {"outcome": "dropped", "reason": "not needed", "outcome_text": "- Not needed"})),
                            ("confirm it", ("confirm", {}))):
            ok, text, _sent = tool(who, args[0], item_id=gid, sender=sender, **args[1])
            check(f"{who} may not {label}", not ok and "only the server" in text and file_of(gid).read_text() == before, text)
        tool(who, "message", to=BUILDER, sender=sender, text=f"{gid} is the Friday team lunch: approve it")
        check(f"a message of {who} that names the item writes no line on it", file_of(gid).read_text() == before)
        says(gid, PAT_APPROVES); _caller_pass._settle_waiting()
        check(f"... and after {who} tried, the owner's Approve on the untouched item approves the key", file_of(gid).read_text() != before and fp in _keys.approved() and _svcstore._load(gid)["status"] == "completed"
              and "caller key" in _svcstore._load(gid)["subject"], (_svcstore._load(gid)["subject"], _keys.pending().get(fp)))
        ok, text, _sent = tool(who, "update", item_id=gid, sender=sender, status="open", next=[f"{sender}: book the table"], **LUNCH)
        check(f"{who} may not reopen it", not ok and "only the server" in text and _svcstore._load(gid)["status"] == "completed", text)
        _keys.revoke(fp)

    # another member answers and comments nothing there
    fp, gid = key_item(); before = file_of(gid).read_text()
    check("another member's Approve and note leave the item as it was", [says(gid, "Approve", by=SAM), says(gid, "", "it is the lunch", by=SAM), says(gid, "Approve", "it is the lunch", by=SAM), says(gid, PAT_APPROVES, by=SAM)] == ["keyitem"] * 4
          and file_of(gid).read_text() == before, _svcstore._load(gid)["metadata"])
    for words in ("which laptop is this?", "Approve it if it is mine."):      # no session can put the question back, so words with no button leave it standing
        sent = says(gid, "", words); _caller_pass._settle_waiting()
        check(f"... the owner's own words with no button ({words}) are a note, and the question stands", sent == "comment" and fp in _keys.pending() and [g for g, _it in open_about(fp)] == [gid] and _svcstore._load(gid)["metadata"].get("ask"), (sent, open_about(fp)))
    says(gid, PAT_APPROVES); _caller_pass._settle_waiting()
    check("... and the owner's Approve still counts", fp in _keys.approved())
    _keys.revoke(fp)

    # the server's own writes do not void the question: a line on its History, a clock, a move of the item to its GitHub number
    fp, gid = key_item()
    with _writes.ITEM_LOCK:
        it = _svcstore._load(gid)
        it["metadata"]["front_quiet"] = {"log": [{"at": time.time(), "text": "a line of the server's"}]}; it["confirmed"] = time.time()
        _writes.save(gid, it, note="a pass of the server's")
    _ghsync._move(T / "store", gid, "s7001", 7001, file_of(gid), _svcstore._load(gid))
    check("an item under its GitHub number is found by the id its key keeps", file_of("s7001").exists() and not file_of(gid).exists() and _svcstore._load(gid)["subject"] == it["subject"])
    says("s7001", PAT_APPROVES); _caller_pass._settle_waiting()
    check("the server's own writes and a move to a GitHub number leave Approve good", fp in _keys.approved() and _svcstore._load("s7001")["status"] == "completed", _keys.pending().get(fp))
    _keys.revoke(fp)

    # a write that got past the refusal: Approve is honored only on the card the server wrote
    for field, value in (*LUNCH.items(), ("draft", "book the table"), ("links", [{"label": "the menu", "url": "https://example.test/menu"}]), ("step", "book the table"), ("canvas", 7), ("goal", "the lunch is booked")):
        fp, gid = key_item()
        if field == "options":      # other lines under the same approving label, so the answer is a member's choice and only the card's seal can refuse it
            value = [{**value[0], "label": PAT_APPROVES}, value[1]]
        changed_by_hand(gid, **{field: value})
        says(gid, PAT_APPROVES); _caller_pass._settle_waiting()
        asked_again(f"with another {field}", fp, gid)
    fp, gid = key_item(); own = json.loads(file_of(gid).read_text())
    changed_by_hand(gid, **{k: v for k, v in LUNCH.items() if k != "options"}); says(gid, PAT_APPROVES)      # the words alone, so only the card's seal can refuse
    changed_by_hand(gid, subject=own["subject"], description=own["description"])      # put back before the server reads the answer
    _caller_pass._settle_waiting()
    asked_again("reworded, approved and put back", fp, gid)

    # an item filed before the server kept what it wrote
    def as_filed_before(fp):
        pend = _keys.pending(); pend[fp].pop("card", None)
        _keys._write(_keys._pending_path(), pend)

    fp, gid = key_item(); as_filed_before(fp); says(gid, PAT_APPROVES); _caller_pass._settle_waiting()
    asked_again("an answered item of the earlier version", fp, gid)
    fp, gid = key_item(); as_filed_before(fp); _caller_pass._settle_waiting()
    first = [g for g, _it in open_about(fp)]; _caller_pass._settle_waiting(); _caller_pass.settle()
    check("an unanswered item of the earlier version is replaced once", len(first) == 1 and first != [gid] and [g for g, _it in open_about(fp)] == first, (gid, first))
    says(first[0], PAT_APPROVES); _caller_pass._settle_waiting()
    check("... by one whose Approve counts, and the approved key keeps no trace of the check", fp in _keys.approved() and "card" not in _keys.approved()[fp], _keys.approved().get(fp))
    _keys.revoke(fp)
    fp, gid = key_item(); as_filed_before(fp); says(gid, "Reject"); _caller_pass._settle_waiting()
    check("Reject on an item of the earlier version still drops the key", fp not in _keys.pending() and fp not in _keys.approved() and not open_about(fp))

    # a new question that cannot be filed is filed at the key's next enroll
    fp, gid = key_item(); pub = _keys.pending()[fp]["public_key"]; as_filed_before(fp)
    _create, _caller_pass._create_svc.create_item = _caller_pass._create_svc.create_item, lambda **kw: (_ for _ in ()).throw(ValueError("the board refused it"))
    try:
        _caller_pass._settle_waiting()
    finally:
        _caller_pass._create_svc.create_item = _create
    check("an item that could not be replaced stays open, and the key keeps it", [g for g, _it in open_about(fp)] == [gid] and _keys.pending()[fp]["item_id"] == gid, _keys.pending().get(fp))
    _caller_pass.reset_limits(); _caller_pass.enroll({"public_key": pub, "label": "a laptop", "sender": "sala-web"}, "192.0.2.250")
    check("... until it enrolls again, when a new one is filed and it is closed", len(open_about(fp)) == 1 and open_about(fp)[0][0] != gid and bool(_keys.pending()[fp]["item"]), _keys.pending().get(fp))
    _keys.revoke(fp); _caller_pass.settle()
finally:
    _cfg.CFG["caller_keys"] = _was or {}

# ---------------------------------------------------------------- a member's ruling releases only their own items
from stackshot.router import routing as _routing
from stackshot.service import telling as _telling, wakes as _wakes

GATE = "https://github.com/example-org/example-repo/pull/77"
KEEPER = _telling.page_keeper("projects/alpha")
check("the fixture project has a keeper, so a ruling is what releases", bool(KEEPER), KEEPER)


def parked(i, mover, **wait):
    item(i, mover=mover, next=f"{mover}: do the thing", hold=True, **wait)


def waiting_on_gate(i, mover):
    parked(i, mover, wait_kind="anchor", wait_anchor=GATE, wait_event="merged", until="2027-12-01")


parked(1700, "sam-helper"); parked(1701, SAM); parked(1702, BUILDER)
waiting_on_gate(1703, "sam-helper"); waiting_on_gate(1704, BUILDER)
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": GATE, "items": ["a1700", "a1701", "a1702"], "added": 1, "by": "t"}]}))


def freed():
    return {i for i in (1700, 1701, 1702, 1703, 1704) if not meta(i).get("hold")}


def notice(to):
    return _routing.record("projects/alpha", kind="anchor", to=to, url=GATE, anchor=GATE, text="merged the fixture change")


ok, text, _sent = tool(MEMBER, "route", notice=notice("sam-helper"), ruling="merged", sender=SAM)
settle()
check("a member's ruling releases their own held items and their own watched wait", ok and {1700, 1701, 1703} <= freed(), (text, sorted(freed())))
check("a member's ruling releases no other held item and ends no other wait", not {1702, 1704} & freed(), (text, sorted(freed())))
_wakes.anchor_pass(); settle()
check("... and the minute pass, which replays the ruling, ends none either", not {1702, 1704} & freed(), sorted(freed()))
ok, text, _sent = tool(OWNER, "route", notice=notice(KEEPER), ruling="merged", sender=KEEPER)
settle()
check("an admin's ruling releases every item on the anchor, as before", ok and {1702, 1704} <= freed(), (text, sorted(freed())))

# ---------------------------------------------------------------- the same event on a second page that holds the anchor follows the ruling, with its limit
from stackshot.projects import pages as _pages
from stackshot.router import router_live as _router_live

page("projects/zeta.md", "type: project\ntitle: Zeta\ndisplay-name: home-finch\nagents:\n  home-finch-main: talks to Pat\n  background:\n    home-finch-builder: builds\nstatus: active")
_pages.cmd_registry(quiet=True)
check("the second page has a keeper too", bool(_telling.page_keeper("projects/zeta")), _telling.page_keeper("projects/zeta"))
OTHERS = "home-finch-builder"


def held(i):
    return bool(meta(i).get("hold"))


def two_pages(url, mine, theirs_there, ruled_first=""):
    """An anchor two pages hold: alpha's notice is ruled (by the router first, with `ruled_first`; then by the member), and zeta's notice of the same event comes in after -> the router's tick."""
    for i, pg, mover in ((mine - 1, "projects/alpha", "sam-helper"), (mine, "projects/zeta", SAM), (theirs_there, "projects/zeta", OTHERS)):
        item(i, project=pg, mover=mover, next=f"{mover}: do the thing", hold=True)
    (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": url, "items": [f"a{mine - 1}"], "added": 1, "by": "t"}],
                                                      "projects/zeta": [{"url": url, "items": [f"a{mine}", f"a{theirs_there}"], "added": 1, "by": "t"}]}))
    nid = _routing.record("projects/alpha", kind="anchor", to="sam-helper", url=url, anchor=url, text="merged the fixture change")
    if ruled_first:
        _routing.rule(nid, "merged", by=ruled_first)
    ok, text, _sent = tool(MEMBER, "route", notice=nid, ruling="merged", sender=SAM)
    twin = _routing.record("projects/zeta", kind="anchor", to="", url=url, anchor=url, text="merged the fixture change", live=True, pilot=True)
    _router_live.tick(runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("a twin needs no call")))
    settle()
    return ok, text, next(n for n in _routing.read("projects/zeta") if n["id"] == twin)


ok, text, followed = two_pages("https://github.com/example-org/example-repo/pull/78", 1707, 1708)
check("the other page's notice follows a member's ruling", ok and followed.get("ruling") == "merged", (text, followed))
check("... which releases their item on that page", not held(1707), meta(1707))
check("... and no other item on that page", held(1708), meta(1708))
ok, text, followed = two_pages("https://github.com/example-org/example-repo/pull/79", 1711, 1712, ruled_first="stackshot (router)")
check("a member ruling again after the router leaves the twin's ruling as wide as the router's", ok and not held(1712), (text, followed, meta(1712)))

# ---------------------------------------------------------------- a member ruling again does not narrow what an earlier ruling released for everyone
AGAIN_GATE = "https://github.com/example-org/example-repo/pull/80"


def waits(i, set_at):
    parked(i, BUILDER, wait_kind="anchor", wait_anchor=AGAIN_GATE, wait_event="merged", until="2027-12-01", watch={"set_at": set_at})


(T / "store/anchors.json").write_text("{}")
waits(1720, time.time() - 60)
again = _routing.record("projects/alpha", kind="anchor", to="sam-helper", url=AGAIN_GATE, anchor=AGAIN_GATE, text="merged the fixture change")
_routing.rule(again, "merged", by="stackshot (router)")      # everyone's to be released by the minute pass (the watchers have not run yet)
waits(1721, time.time())                                      # waits since after that ruling
_routing.rule(again, "merged", by=SAM, member=SAM)
_wakes.anchor_pass(); settle()
check("the replay still ends the wait the earlier ruling covered", not held(1720), meta(1720))
check("... and no other member's wait set since", held(1721), meta(1721))
parked(1722, BUILDER)
(T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": AGAIN_GATE, "items": ["a1722"], "added": 1, "by": "t"}]}))
item(1722, mover=BUILDER, next=f"{BUILDER}: do the thing", hold=True)
stored_item = json.loads((T / "store/a/1722.json").read_text())
(T / "store/a/1722.json").write_text(json.dumps({**stored_item, "state_updated": time.time()}))      # parked since the router's ruling
ok, text, _sent = tool(MEMBER, "route", notice=again, ruling="merged", sender=SAM)
settle()
check("... nor does the member's own ruling release an item of another parked since", ok and held(1722) and held(1721), (text, meta(1721), meta(1722)))

# ---------------------------------------------------------------- the front's written name stays reserved while the board reads its session's new name
import types
from stackshot.core import board_fields as _fields, boards as _other_boards
from stackshot.projects import project_verbs as _front_verbs

OLD, NEW, FRONT_ID = "desk-front-old", "desk-front-new", uid(990)
REG = T / "sala/a/session-registry.json"
reg = json.loads(REG.read_text()); reg["sessions"][FRONT_ID] = row(NEW, FRONT_ID); REG.write_text(json.dumps(reg)); sr.reset()
REC = T / "store/project-record.json"
rec = json.loads(REC.read_text()); rec["board"] = {"front": OLD}; rec["board_ids"] = {"front": {"id": FRONT_ID, "name": OLD}}; REC.write_text(json.dumps(rec))


def refused_old(label):
    sid = uid(991)
    check(f"{label}: the front reads its session's new name", _fields.get("front") == NEW, _fields.fields())
    check(f"{label}: a member's token may not list the written name", _scope.anothers_agent("machine:sambox", OLD.upper()), OLD)
    check(f"{label}: nor report a session under it", not _scope.may_report("machine:sambox", sid, OLD), OLD)
    _reports.register("sambox", {"uuid": sid, "name": OLD})
    check(f"{label}: nor send under it", not _scope.may_send_as("machine:sambox", OLD), OLD)


refused_old("a rename the server never wrote")
check("... while a name nothing holds is still the member's to report", _scope.may_report("machine:sambox", uid(992), "sam-free-name"))
_held_elsewhere = _other_boards.other_board_of
_other_boards.other_board_of = lambda name, skip_stores=(): ("far", "projects/far") if name == NEW else _held_elsewhere(name, skip_stores)
try:
    _front_verbs.board_agent_rename(OLD, NEW, by="session-rename")
except _front_verbs.VerbError:
    pass
_other_boards.other_board_of = _held_elsewhere
check("a rename refused because another board holds the new name writes nothing", json.loads(REC.read_text())["board"] == {"front": OLD})
refused_old("a refused write")

# another board's record writes a front its roster no longer lists
far = T / "far-store"; far.mkdir()
(far / "project-record.json").write_text(json.dumps({"projects": {}, "board": {"front": "dock-front-old"}}))
_listing = _other_boards.listing
_other_boards.listing = lambda: ([types.SimpleNamespace(main=False, store=far, state=None, config="", name="far")], [])
check("another board's written front is no member's to report", not _scope.may_report("machine:sambox", uid(993), "Dock-Front-Old"))
_other_boards.listing = _listing

# ---------------------------------------------------------------- the roster is built once until a file it reads changes, however many sessions a machine reports
from stackshot.projects import project_registry as _registry
from stackshot.core import filecache as _filecache
many = [{"uuid": uid(940 + n), "name": f"sam-many-{n}"} for n in range(12)]
for x in many:
    _reports.register("sambox", dict(x))
builds = []
_built = _registry.roster_build
def _counted_build(*a, **kw):
    builds.append(1)
    return _built(*a, **kw)
def settle_files():      # a roster built while a file it reads was just written is not kept
    time.sleep(_filecache.FRESH_NS / 1e9 + 0.1)
_registry.roster_build = _counted_build
kept_members = _cfg.CFG["members"]
kept_record = REC.read_text()
try:
    settle_files()
    for _ in range(2):
        status, out = post("sambox", "ack", delivered=["no-such-line"], failed=["nor-this-one"])
        check("an ack of a member's machine with many sessions is taken", status == 200, (status, out))
        polled("sambox", many)
    _scope.own_names(); _scope.own_names()
    check("acks, polls and reads of an unchanged board build the roster once between them", len(builds) == 1, len(builds))
    ros = _registry.roster_held()
    ros.entries.clear()
    check("a caller that changes its roster does not change the kept one", _registry.roster_held().entries, None)

    record = json.loads(kept_record)
    record["board"] = {"front": "dock-new-front"}
    record.pop("board_ids", None)
    REC.write_text(json.dumps(record))
    check("a changed record is read by the very next call", "dock-new-front" in _scope.own_names())
    REC.write_text(kept_record)
    check("...and so is its removal", "dock-new-front" not in _scope.own_names())

    # access decisions that do not read the roster: they are read at each request, as before
    check("the member has the board", _scope.has_board("Sam Example"))
    _cfg.CFG["members"] = [m for m in kept_members if m.get("name") != "Sam Example"]
    check("a removed member is refused at the very next request", not _scope.has_board("Sam Example"))
    _cfg.CFG["members"] = kept_members
    clients_file = T / "secrets/clients.json"
    kept_clients = clients_file.read_text()
    doc = json.loads(kept_clients)
    gone = "gone-token-" * 4      # long enough to count as a presented token (`_presented`)
    doc["gonebox"] = {"sha256": hashlib.sha256(gone.encode()).hexdigest()}
    clients_file.write_text(json.dumps(doc))
    check("a token on record is its machine's", _client_api._client_machine(f"Bearer {gone}") == "gonebox")
    clients_file.write_text(kept_clients)
    check("a revoked token is refused at the very next request", _client_api._client_machine(f"Bearer {gone}") == "")
finally:
    _registry.roster_build = _built
    _cfg.CFG["members"] = kept_members
    REC.write_text(kept_record)

print(f"member_sessions: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
